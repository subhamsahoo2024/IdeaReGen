"""
FastAPI Routes for Generated Documents.
Supports asynchronous document synthesis, real-time status tracking,
background compilation across multiple formats (PDF, DOCX, TeX, MD),
and streaming downloads.
"""

import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import async_session_factory, get_db
from app.db.models import Project, GeneratedDocument
from app.db.schemas import (
    DocStatusResponse,
    GenerateDocRequest,
    GeneratedDocResponse,
)
from app.core.storage import (
    ensure_project_storage,
    safe_resolve_path,
    sanitize_filename,
)
from app.agents.synthesis_graph import run_document_synthesis
from app.export.compiler import compile_document, compile_dual_deliverables

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])

MIME_TYPES: Dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "tex": "application/x-tex",
    "md": "text/markdown",
}

# In-memory document generation progress tracker
# doc_id -> {"document_id": str, "current_section": str, "progress_percent": int, "status": str, "error": Optional[str]}
_DOCUMENT_PROGRESS: Dict[str, Dict[str, Any]] = {}


async def run_document_generation_worker(
    project_id: str,
    doc_id: str,
    doc_type: str,
    doc_format: str,
    page_count: int,
    safe_title: str,
    output_file_path: Path,
) -> None:
    """
    Background worker that runs the LangGraph synthesis workflow,
    compiles the deliverable into the requested format (PDF, DOCX, TeX, MD),
    saves it to disk, and updates the GeneratedDocument record in SQLite.
    """
    logger.info(
        f"Starting background document synthesis for project='{project_id}', "
        f"doc_id='{doc_id}', format='{doc_format}', target_pages={page_count}"
    )
    _DOCUMENT_PROGRESS[doc_id] = {
        "document_id": doc_id,
        "status": "generating",
        "current_section": "Initializing document synthesis pipeline...",
        "progress_percent": 2,
        "error": None,
    }

    final_document = ""
    try:
        async for progress in run_document_synthesis(
            project_id=project_id,
            document_type=doc_type,
            target_page_count=page_count,
            title=safe_title.replace("_", " "),
        ):
            sec = progress.get("current_section", "Generating...")
            pct = progress.get("progress_percent", 0)
            err = progress.get("error")

            _DOCUMENT_PROGRESS[doc_id] = {
                "document_id": doc_id,
                "status": "generating" if pct < 100 else "compiling",
                "current_section": sec,
                "progress_percent": min(95, pct) if pct < 100 else 95,
                "error": err,
            }

            if progress.get("final_document"):
                final_document = progress["final_document"]

            if err:
                raise RuntimeError(err)

        if not final_document or len(final_document.strip()) < 50:
            raise RuntimeError("Synthesis workflow completed without generating valid document content.")

        # Deliverable dual compilation (PDF via Tectonic, DOCX via Pandoc, TEX, MD)
        _DOCUMENT_PROGRESS[doc_id]["current_section"] = f"Compiling deliverable into {doc_format.upper()}..."
        _DOCUMENT_PROGRESS[doc_id]["progress_percent"] = 98

        dual_results = compile_dual_deliverables(
            content=final_document,
            doc_type=doc_type,
            title=safe_title.replace("_", " "),
            output_dir=output_file_path.parent,
            safe_title=safe_title,
            project_id=project_id,
        )

        compiled_path, actual_pages = dual_results.get(
            doc_format, (output_file_path, max(1, page_count))
        )

        # Update SQLite record to status='ready'
        async with async_session_factory() as session:
            stmt = select(GeneratedDocument).where(GeneratedDocument.id == doc_id)
            doc_record = await session.scalar(stmt)
            if doc_record:
                doc_record.status = "ready"
                doc_record.page_count = actual_pages
                doc_record.file_path = str(compiled_path)
                await session.commit()

        _DOCUMENT_PROGRESS[doc_id] = {
            "document_id": doc_id,
            "status": "ready",
            "current_section": f"Deliverable ready ({actual_pages} pages)",
            "progress_percent": 100,
            "error": None,
        }
        logger.info(f"Successfully finalized document generation for doc_id='{doc_id}' at '{compiled_path}'")

    except Exception as exc:
        logger.error(f"Error during document generation worker for doc_id='{doc_id}': {exc}", exc_info=True)
        _DOCUMENT_PROGRESS[doc_id] = {
            "document_id": doc_id,
            "status": "failed",
            "current_section": "Failed",
            "progress_percent": 100,
            "error": str(exc),
        }

        try:
            async with async_session_factory() as session:
                stmt = select(GeneratedDocument).where(GeneratedDocument.id == doc_id)
                doc_record = await session.scalar(stmt)
                if doc_record:
                    doc_record.status = "failed"
                    await session.commit()
        except Exception as db_exc:
            logger.error(f"Failed to update document status to 'failed' in database: {db_exc}")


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
    status_code=status.HTTP_202_ACCEPTED,
    summary="Generate a compiled report or research paper deliverable asynchronously",
)
async def generate_document(
    project_id: str,
    payload: GenerateDocRequest,
    background_tasks: BackgroundTasks,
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

    doc_format = payload.format.lower().strip()
    if doc_format not in ("pdf", "docx", "tex", "md"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported format. Allowed formats: 'pdf', 'docx', 'tex', 'md'.",
        )

    prefix = "Research_Paper" if payload.doc_type == "ieee" else "Project_Report"
    base_title = payload.title.strip() if payload.title else f"{prefix}_{int(time.time())}"
    safe_title = sanitize_filename(base_title)
    filename = f"{safe_title}.{doc_format}"
    file_path = safe_resolve_path(output_dir, filename)

    doc_id = str(uuid.uuid4())

    # Create GeneratedDocument record in SQLite with status 'generating'
    doc = GeneratedDocument(
        id=doc_id,
        project_id=project_id,
        title=safe_title,
        doc_type=payload.doc_type,
        format=doc_format,
        page_count=payload.page_count,
        file_path=str(file_path),
        status="generating",
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    # Initialize in-memory progress tracker
    _DOCUMENT_PROGRESS[doc_id] = {
        "document_id": doc_id,
        "status": "generating",
        "current_section": "Queued for generation...",
        "progress_percent": 0,
        "error": None,
    }

    # Dispatch synthesis process to FastAPI BackgroundTasks
    background_tasks.add_task(
        run_document_generation_worker,
        project_id=project_id,
        doc_id=doc_id,
        doc_type=payload.doc_type,
        doc_format=doc_format,
        page_count=payload.page_count,
        safe_title=safe_title,
        output_file_path=file_path,
    )

    return doc


@router.get(
    "/{doc_id}/status",
    response_model=DocStatusResponse,
    summary="Get generation progress status for a document",
)
async def get_document_status(
    project_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    # Check in-memory tracker first
    if doc_id in _DOCUMENT_PROGRESS:
        prog = _DOCUMENT_PROGRESS[doc_id]
        return DocStatusResponse(
            document_id=doc_id,
            status=prog.get("status", "generating"),
            current_section=prog.get("current_section"),
            progress_percent=prog.get("progress_percent", 0),
            error=prog.get("error"),
        )

    # Fallback to database
    stmt = select(GeneratedDocument).where(
        GeneratedDocument.id == doc_id,
        GeneratedDocument.project_id == project_id,
    )
    doc = await db.scalar(stmt)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{doc_id}' not found in project '{project_id}'",
        )

    doc_status = getattr(doc, "status", "ready")
    if doc_status == "ready":
        return DocStatusResponse(
            document_id=doc_id,
            status="ready",
            current_section="Document ready for download",
            progress_percent=100,
            error=None,
        )
    elif doc_status == "failed":
        return DocStatusResponse(
            document_id=doc_id,
            status="failed",
            current_section="Document generation failed",
            progress_percent=100,
            error="Compilation failed. See backend logs for details.",
        )
    else:
        return DocStatusResponse(
            document_id=doc_id,
            status="generating",
            current_section="Synthesizing document...",
            progress_percent=50,
            error=None,
        )


@router.get(
    "/{doc_id}/download",
    summary="Download a generated document with proper MIME headers",
)
async def download_document(
    project_id: str,
    doc_id: str,
    format: Optional[str] = Query(None, description="Requested format: 'pdf', 'docx', 'tex', 'md'"),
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

    if getattr(doc, "status", "ready") == "generating":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document is still being generated. Please wait until compilation completes.",
        )

    if getattr(doc, "status", "ready") == "failed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document generation failed. Cannot download.",
        )

    file_path = Path(doc.file_path)
    output_dir = file_path.parent

    # Determine requested format (default to generated doc format)
    req_format = format.lower().strip() if format else doc.format.lower().strip()
    if req_format not in MIME_TYPES:
        req_format = doc.format.lower().strip()

    target_file = output_dir / f"{doc.title}.{req_format}"

    # If the requested format file is not already on disk, compile it on-the-fly
    if not target_file.exists():
        companion_md = output_dir / f"{doc.title}.md"
        if companion_md.exists():
            try:
                md_content = companion_md.read_text(encoding="utf-8")
                compiled_path, _ = compile_document(
                    content=md_content,
                    doc_type=doc.doc_type,
                    target_format=req_format,
                    title=doc.title.replace("_", " "),
                    output_path=target_file,
                    project_id=project_id,
                )
                target_file = compiled_path
            except Exception as comp_err:
                logger.warning(f"On-the-fly compilation for {req_format} failed: {comp_err}")

    if not target_file.exists():
        target_file = file_path
        req_format = doc.format.lower().strip()

    media_type = MIME_TYPES.get(req_format, "application/octet-stream")
    download_filename = f"{doc.title}.{req_format}"

    return FileResponse(
        path=str(target_file),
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

    # 2. Clean in-memory tracking
    _DOCUMENT_PROGRESS.pop(doc_id, None)

    # 3. Remove row from database
    await db.delete(doc)
    await db.commit()

    return {"status": "deleted", "id": doc_id}
