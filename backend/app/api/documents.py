import time
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import Project, GeneratedDocument
from app.db.schemas import GenerateDocRequest, GeneratedDocResponse
from app.core.storage import (
    ensure_project_storage,
    safe_resolve_path,
    sanitize_filename,
)

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])


MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@router.get(
    "/",
    response_model=List[GeneratedDocResponse],
    summary="List all generated documents for a project",
)
async def list_documents(
    project_id: str,
    db: AsyncSession = Depends(get_db),
):
    stmt_p = select(Project.id).where(Project.id == project_id)
    p_res = await db.scalar(stmt_p)
    if not p_res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' not found",
        )

    stmt = (
        select(GeneratedDocument)
        .where(GeneratedDocument.project_id == project_id)
        .order_by(GeneratedDocument.created_at.desc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post(
    "/generate",
    response_model=GeneratedDocResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a compiled report or IEEE paper deliverable",
)
async def generate_document(
    project_id: str,
    payload: GenerateDocRequest,
    db: AsyncSession = Depends(get_db),
):
    stmt_p = select(Project).where(Project.id == project_id)
    project = await db.scalar(stmt_p)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' not found",
        )

    _, output_dir = ensure_project_storage(project_id)

    # Construct safe filename
    doc_format = payload.format.lower()
    if doc_format not in ("pdf", "docx"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported format. Only 'pdf' and 'docx' are allowed.",
        )

    prefix = "IEEE_Paper" if payload.doc_type == "ieee" else "Project_Report"
    base_title = payload.title.strip() if payload.title else f"{prefix}_{int(time.time())}"
    safe_title = sanitize_filename(base_title)
    filename = f"{safe_title}.{doc_format}"
    file_path = safe_resolve_path(output_dir, filename)

    # Phase 1 scaffolding: generate a structured placeholder document
    content_lines = [
        f"==================================================================",
        f"DELIVERABLE: {prefix.replace('_', ' ').upper()}",
        f"PROJECT: {project.title}",
        f"TARGET FORMAT: {doc_format.upper()}",
        f"ESTIMATED PAGES: {payload.page_count}",
        f"GENERATED: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}",
        f"==================================================================",
        "",
        "ABSTRACT",
        "--------",
        f"This document was compiled by the Academic & Innovation Copilot Workbench.",
        f"It synthesizes project artifacts, experimental datasets, and consultation dialogue.",
        "",
        "1. INTRODUCTION & SCOPE",
        "-----------------------",
        f"{project.description or 'Comprehensive exploration of project methodology and findings.'}",
        "",
        "2. SYSTEM ARCHITECTURE & METHODOLOGY",
        "-------------------------------------",
        "Automated aggregation of uploaded code, data, and academic literature.",
        "",
        "3. PRELIMINARY RESULTS & DISCUSSION",
        "------------------------------------",
        "Derived from analyzed project artifacts and verified with citation anchors.",
        "",
        "4. CONCLUSION & FUTURE WORK",
        "---------------------------",
        "Synthesized deliverables ready for academic review.",
    ]

    try:
        with open(file_path, "w", encoding="utf-8") as f:
            f.write("\n".join(content_lines))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate output file: {exc}",
        )

    # Save to database
    doc = GeneratedDocument(
        project_id=project_id,
        title=safe_title,
        doc_type=payload.doc_type,
        format=doc_format,
        page_count=payload.page_count,
        file_path=str(file_path),
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    return doc


@router.get(
    "/{doc_id}/download",
    summary="Download a generated document with proper MIME headers",
)
async def download_document(
    project_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(GeneratedDocument).where(
        GeneratedDocument.id == doc_id,
        GeneratedDocument.project_id == project_id,
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()

    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{doc_id}' not found in project '{project_id}'",
        )

    file_path = Path(doc.file_path)
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document file not found on disk at '{doc.file_path}'",
        )

    media_type = MIME_TYPES.get(doc.format.lower(), "application/octet-stream")
    download_filename = f"{doc.title}.{doc.format}"

    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=download_filename,
    )


@router.delete(
    "/{doc_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a generated document deliverable from disk and database",
)
async def delete_document(
    project_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(GeneratedDocument).where(
        GeneratedDocument.id == doc_id,
        GeneratedDocument.project_id == project_id,
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()

    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{doc_id}' not found in project '{project_id}'",
        )

    # 1. Remove compiled file from disk if it exists
    file_path = Path(doc.file_path)
    if file_path.exists() and file_path.is_file():
        try:
            file_path.unlink(missing_ok=True)
        except Exception:
            pass

    # 2. Remove row from database
    await db.delete(doc)
    await db.commit()

    return {"status": "deleted", "id": doc_id}

