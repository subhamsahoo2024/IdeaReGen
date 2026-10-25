from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.db.models import Project, ProjectArtifact, GeneratedDocument
from app.db.schemas import (
    ProjectCreate,
    ProjectUpdate,
    ProjectResponse,
    ProjectDetailResponse,
    LiteratureReferenceResponse,
    LiteratureSearchRequest,
)

from app.core.storage import ensure_project_storage, delete_project_storage
from app.services.vector_store import delete_project_collection

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post(
    "/",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new research project",
)
async def create_project(
    payload: ProjectCreate,
    db: AsyncSession = Depends(get_db),
):
    project = Project(
        title=payload.title.strip(),
        description=payload.description.strip() if payload.description else None,
        target_type=payload.target_type,
    )
    db.add(project)
    await db.flush()  # assign project.id

    # Create isolated disk storage: uploads/ and output/
    try:
        ensure_project_storage(project.id)
    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to initialize project storage: {exc}",
        )

    await db.commit()
    await db.refresh(project)

    return ProjectResponse(
        id=project.id,
        title=project.title,
        description=project.description,
        target_type=project.target_type,
        created_at=project.created_at,
        status=project.status,
        artifact_count=0,
        document_count=0,
    )


@router.get(
    "/",
    response_model=List[ProjectResponse],
    summary="List all projects with artifact and document counts",
)
async def list_projects(
    search: Optional[str] = Query(None, description="Search term for title or description"),
    db: AsyncSession = Depends(get_db),
):
    # Subqueries for counts
    artifact_count_subq = (
        select(func.count(ProjectArtifact.id))
        .where(ProjectArtifact.project_id == Project.id)
        .scalar_subquery()
    )
    document_count_subq = (
        select(func.count(GeneratedDocument.id))
        .where(GeneratedDocument.project_id == Project.id)
        .scalar_subquery()
    )

    stmt = select(
        Project,
        artifact_count_subq.label("artifact_count"),
        document_count_subq.label("document_count"),
    ).order_by(Project.created_at.desc())

    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Project.title.ilike(term),
                Project.description.ilike(term),
            )
        )

    result = await db.execute(stmt)
    rows = result.all()

    return [
        ProjectResponse(
            id=proj.id,
            title=proj.title,
            description=proj.description,
            target_type=proj.target_type,
            created_at=proj.created_at,
            status=proj.status,
            artifact_count=art_count or 0,
            document_count=doc_count or 0,
        )
        for proj, art_count, doc_count in rows
    ]


@router.get(
    "/{id}",
    response_model=ProjectDetailResponse,
    summary="Get complete project payload including artifacts, messages, and documents",
)
async def get_project(
    id: str,
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Project)
        .where(Project.id == id)
        .options(
            selectinload(Project.artifacts),
            selectinload(Project.messages),
            selectinload(Project.documents),
        )
    )
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{id}' not found",
        )

    return ProjectDetailResponse(
        id=project.id,
        title=project.title,
        description=project.description,
        target_type=project.target_type,
        created_at=project.created_at,
        status=project.status,
        artifact_count=len(project.artifacts),
        document_count=len(project.documents),
        artifacts=project.artifacts,
        messages=project.messages,
        documents=project.documents,
    )


@router.patch(
    "/{id}",
    response_model=ProjectResponse,
    summary="Update project title, description, or target deliverable",
)
async def update_project(
    id: str,
    payload: ProjectUpdate,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Project).where(Project.id == id)
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{id}' not found",
        )

    if payload.title is not None:
        project.title = payload.title.strip()
    if payload.description is not None:
        project.description = payload.description.strip()
    if payload.target_type is not None:
        project.target_type = payload.target_type
    if payload.status is not None:
        project.status = payload.status

    await db.commit()
    await db.refresh(project)

    # Get counts
    art_count = await db.scalar(
        select(func.count(ProjectArtifact.id)).where(ProjectArtifact.project_id == id)
    )
    doc_count = await db.scalar(
        select(func.count(GeneratedDocument.id)).where(GeneratedDocument.project_id == id)
    )

    return ProjectResponse(
        id=project.id,
        title=project.title,
        description=project.description,
        target_type=project.target_type,
        created_at=project.created_at,
        status=project.status,
        artifact_count=art_count or 0,
        document_count=doc_count or 0,
    )


@router.delete(
    "/{id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a project, cascading DB children, and wiping disk storage",
)
async def delete_project(
    id: str,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Project).where(Project.id == id)
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{id}' not found",
        )

    # Delete from DB (cascading children)
    await db.delete(project)
    await db.commit()

    # Safely wipe project storage from disk
    try:
        delete_project_storage(id)
    except Exception as exc:
        pass

    # Wipe ChromaDB vector collection
    try:
        delete_project_collection(id)
    except Exception as exc:
        pass

    return {"status": "deleted", "id": id}


@router.get(
    "/{id}/literature",
    response_model=List[LiteratureReferenceResponse],
    status_code=status.HTTP_200_OK,
    summary="Fetch validated academic literature and references cached for a project",
)
async def get_project_literature(
    id: str,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Project.id).where(Project.id == id)
    exists = await db.scalar(stmt)
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{id}' not found",
        )

    from app.services.academic_search import async_get_cached_references
    cached = await async_get_cached_references(id, limit=limit)
    return cached


@router.post(
    "/{id}/literature/search",
    response_model=List[LiteratureReferenceResponse],
    status_code=status.HTTP_200_OK,
    summary="Search arXiv and Semantic Scholar on-demand and cache references for a project",
)
async def search_and_cache_project_literature(
    id: str,
    payload: LiteratureSearchRequest,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Project.id).where(Project.id == id)
    exists = await db.scalar(stmt)
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{id}' not found",
        )

    from app.services.academic_search import async_search_and_cache_literature
    results = await async_search_and_cache_literature(
        id,
        query=payload.query,
        max_results=payload.max_results,
        sources=payload.sources,
    )
    return results

