import os
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import Project, ProjectArtifact
from app.db.schemas import ArtifactResponse
from app.core.storage import (
    ensure_project_storage,
    safe_resolve_path,
    sanitize_filename,
    format_file_size,
    detect_file_type,
)

router = APIRouter(prefix="/projects/{project_id}/artifacts", tags=["artifacts"])


@router.get(
    "/",
    response_model=List[ArtifactResponse],
    summary="List all artifacts uploaded to a project",
)
async def list_artifacts(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    # Verify project exists
    stmt_p = select(Project.id).where(Project.id == project_id)
    p_res = await db.scalar(stmt_p)
    if not p_res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' not found",
        )

    stmt = (
        select(ProjectArtifact)
        .where(ProjectArtifact.project_id == project_id)
        .order_by(ProjectArtifact.uploaded_at.desc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post(
    "/",
    response_model=ArtifactResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload an artifact file (PDF, DOCX, image, notes, code, etc.)",
)
async def upload_artifact(
    project_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    # Verify project exists
    stmt_p = select(Project.id).where(Project.id == project_id)
    p_res = await db.scalar(stmt_p)
    if not p_res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' not found",
        )

    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename cannot be empty",
        )

    # Ensure uploads directory
    uploads_dir, _ = ensure_project_storage(project_id)

    # Sanitize filename and prevent traversal
    safe_name = sanitize_filename(file.filename)
    dest_path = safe_resolve_path(uploads_dir, safe_name)

    # If file exists, avoid accidental clobbering by appending count
    counter = 1
    base_stem = dest_path.stem
    ext = dest_path.suffix
    while dest_path.exists():
        new_name = f"{base_stem}_{counter}{ext}"
        dest_path = safe_resolve_path(uploads_dir, new_name)
        safe_name = new_name
        counter += 1

    # Stream write binary file
    total_bytes = 0
    try:
        with open(dest_path, "wb") as buffer:
            while chunk := await file.read(1024 * 64):  # 64 KB chunks
                buffer.write(chunk)
                total_bytes += len(chunk)
    except Exception as exc:
        if dest_path.exists():
            dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save file: {exc}",
        )

    human_size = format_file_size(total_bytes)
    file_type = detect_file_type(safe_name)

    # Create DB record
    artifact = ProjectArtifact(
        project_id=project_id,
        file_name=safe_name,
        file_type=file_type,
        file_path=str(dest_path),
        file_size=human_size,
    )
    db.add(artifact)
    await db.commit()
    await db.refresh(artifact)

    return artifact


@router.delete(
    "/{artifact_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete an artifact from disk and database",
)
async def delete_artifact(
    project_id: str,
    artifact_id: str,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ProjectArtifact).where(
        ProjectArtifact.id == artifact_id,
        ProjectArtifact.project_id == project_id,
    )
    result = await db.execute(stmt)
    artifact = result.scalar_one_or_none()

    if not artifact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Artifact '{artifact_id}' not found in project '{project_id}'",
        )

    # Remove file from disk if exists
    try:
        file_path = Path(artifact.file_path)
        if file_path.exists() and file_path.is_file():
            file_path.unlink(missing_ok=True)
    except Exception:
        pass

    # Remove from DB
    await db.delete(artifact)
    await db.commit()

    return {"status": "deleted", "id": artifact_id}
