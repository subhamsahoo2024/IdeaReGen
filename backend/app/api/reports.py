"""
FastAPI Router for Comprehensive Project Report Generation (Pipeline A).

Provides endpoints for:
1. POST /api/projects/{project_id}/reports/plan: Proposes chapter outline and word budgeting.
2. POST /api/projects/{project_id}/reports/generate: Enqueues background report synthesis.
3. GET  /api/projects/{project_id}/reports/{doc_id}/progress: Real-time generation tracking.
4. GET  /api/projects/{project_id}/reports/{doc_id}/download: Streams completed report deliverable.
"""

import logging
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import (
    ensure_project_storage,
    safe_resolve_path,
    sanitize_filename,
)
from app.db.database import async_session_factory, get_db
from app.db.models import GeneratedDocument, Project
from app.schemas.report import (
    ChapterSpec,
    ReportConfiguration,
    ReportGenerationStatus,
    ReportPlanRequest,
    ReportPlanResponse,
)
from app.services.report_generator import run_report_pipeline
from app.services.report_planner import generate_report_plan

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects/{project_id}/reports", tags=["reports"])

MIME_TYPES: Dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "tex": "application/x-tex",
    "md": "text/markdown",
}

# Global in-memory report generation progress tracker:
# doc_id -> ReportGenerationStatus dict
_REPORT_PROGRESS: Dict[str, Dict[str, Any]] = {}


# ─── Background Worker ───────────────────────────────────────────────────────

async def _background_report_worker(
    config: ReportConfiguration,
    doc_id: str,
) -> None:
    """
    Background task wrapper that executes run_report_pipeline and updates progress.
    """
    logger.info(f"Starting background report pipeline for doc_id='{doc_id}', project='{config.project_id}'")

    async def on_progress(payload: Dict[str, Any]):
        step = payload.get("step", "drafting")
        chapter = payload.get("chapter", "")
        pct = payload.get("percent", 0)
        err = payload.get("error")

        current_entry = _REPORT_PROGRESS.get(doc_id, {})
        completed = list(current_entry.get("completed_chapters", []))
        if step == "drafting" and chapter and chapter not in completed:
            completed.append(chapter)

        _REPORT_PROGRESS[doc_id] = {
            "doc_id": doc_id,
            "project_id": config.project_id,
            "status": step,
            "progress_percent": pct,
            "current_chapter": chapter,
            "completed_chapters": completed,
            "total_chapters": current_entry.get("total_chapters", 7),
            "file_path": current_entry.get("file_path"),
            "error": err,
        }

    try:
        deliverable_path = await run_report_pipeline(
            config=config,
            progress_callback=on_progress,
            doc_id=doc_id,
        )

        _REPORT_PROGRESS[doc_id]["status"] = "ready"
        _REPORT_PROGRESS[doc_id]["progress_percent"] = 100
        _REPORT_PROGRESS[doc_id]["file_path"] = deliverable_path
        logger.info(f"Background report pipeline completed successfully for doc_id='{doc_id}'")

    except Exception as exc:
        logger.error(f"Background report pipeline failed for doc_id='{doc_id}': {exc}", exc_info=True)
        _REPORT_PROGRESS[doc_id]["status"] = "failed"
        _REPORT_PROGRESS[doc_id]["error"] = str(exc)


# ─── Endpoints ───────────────────────────────────────────────────────────────

@router.post(
    "/plan",
    response_model=ReportPlanResponse,
    summary="Propose Report Outline & Word Counts",
)
async def get_report_plan(
    project_id: str,
    payload: Optional[ReportPlanRequest] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Computes a tailored chapter outline with allocated word counts for review or customization.
    """
    # Verify project exists
    stmt = select(Project).where(Project.id == project_id)
    project = await db.scalar(stmt)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' does not exist.",
        )

    target_pages = payload.target_page_count if payload else 10
    custom_title = payload.title if payload and payload.title else project.title

    config = ReportConfiguration(
        project_id=project_id,
        title=custom_title,
        target_page_count=target_pages,
    )

    chapters = generate_report_plan(config)
    total_words = target_pages * 450

    return ReportPlanResponse(
        project_id=project_id,
        project_title=custom_title,
        target_page_count=target_pages,
        total_target_words=total_words,
        chapters=chapters,
    )


@router.post(
    "/generate",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Enqueues Comprehensive Project Report Generation",
)
async def generate_report(
    project_id: str,
    config: ReportConfiguration,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Enqueues the complete sequential drafting and stitching pipeline for a project report.
    Returns status 202 Accepted with the document tracking ID immediately.
    """
    # Verify project exists
    stmt = select(Project).where(Project.id == project_id)
    project = await db.scalar(stmt)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' does not exist.",
        )

    config.project_id = project_id
    doc_id = str(uuid.uuid4())
    proj_title = config.title or project.title
    safe_title = sanitize_filename(proj_title.replace(" ", "_"))

    # Destination storage resolution
    _, output_dir = ensure_project_storage(project_id)
    ext = (config.format or "md").lower()
    dest_path = str(safe_resolve_path(output_dir, f"{safe_title}_report.{ext}"))

    # Create initial GeneratedDocument record in SQLite with status='generating'
    new_doc = GeneratedDocument(
        id=doc_id,
        project_id=project_id,
        title=f"{safe_title}_report",
        doc_type="report",
        format=ext,
        page_count=config.target_page_count,
        file_path=dest_path,
        status="generating",
    )
    db.add(new_doc)
    await db.commit()

    # Initialize tracking in memory
    _REPORT_PROGRESS[doc_id] = {
        "doc_id": doc_id,
        "project_id": project_id,
        "status": "planning",
        "progress_percent": 5,
        "current_chapter": "Initializing Report Generation Pipeline...",
        "completed_chapters": [],
        "total_chapters": len(config.custom_chapters) if config.custom_chapters else 7,
        "file_path": dest_path,
        "error": None,
    }

    # Enqueue background execution
    background_tasks.add_task(_background_report_worker, config, doc_id)

    return {
        "doc_id": doc_id,
        "project_id": project_id,
        "status": "generating",
        "message": f"Comprehensive report generation enqueued for '{proj_title}'.",
    }


@router.get(
    "/{doc_id}/progress",
    response_model=ReportGenerationStatus,
    summary="Get Report Generation Progress",
)
async def get_report_progress(
    project_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieves real-time progress percentage, active chapter, and completion status.
    """
    # 1. Check in-memory tracking
    if doc_id in _REPORT_PROGRESS:
        entry = _REPORT_PROGRESS[doc_id]
        return ReportGenerationStatus(
            doc_id=doc_id,
            project_id=project_id,
            status=entry.get("status", "planning"),
            progress_percent=entry.get("progress_percent", 0),
            current_chapter=entry.get("current_chapter"),
            completed_chapters=entry.get("completed_chapters", []),
            total_chapters=entry.get("total_chapters", 7),
            file_path=entry.get("file_path"),
            error=entry.get("error"),
        )

    # 2. Check SQLite persistent state
    stmt = select(GeneratedDocument).where(
        GeneratedDocument.id == doc_id,
        GeneratedDocument.project_id == project_id,
    )
    doc_rec = await db.scalar(stmt)
    if not doc_rec:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report document with ID '{doc_id}' not found.",
        )

    doc_status = getattr(doc_rec, "status", "ready")
    pct = 100 if doc_status == "ready" else (0 if doc_status == "failed" else 50)

    return ReportGenerationStatus(
        doc_id=doc_id,
        project_id=project_id,
        status="ready" if doc_status == "ready" else ("failed" if doc_status == "failed" else "drafting"),
        progress_percent=pct,
        current_chapter="Completed" if doc_status == "ready" else None,
        completed_chapters=[],
        total_chapters=7,
        file_path=doc_rec.file_path,
        error=None,
    )


@router.get(
    "/{doc_id}/download",
    summary="Download Completed Report Deliverable",
)
async def download_report(
    project_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Streams the completed Markdown or compiled report deliverable (.md, .pdf, .docx, .tex).
    """
    stmt = select(GeneratedDocument).where(
        GeneratedDocument.id == doc_id,
        GeneratedDocument.project_id == project_id,
    )
    doc_rec = await db.scalar(stmt)
    if not doc_rec:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report document with ID '{doc_id}' not found in project '{project_id}'.",
        )

    doc_status = getattr(doc_rec, "status", "ready")
    if doc_status == "generating":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Report is still being drafted. Please check progress endpoint.",
        )
    elif doc_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Report generation failed. Please regenerate.",
        )

    file_path = Path(doc_rec.file_path)
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Compiled deliverable file does not exist on disk at '{file_path}'.",
        )

    ext = doc_rec.format.lower() if doc_rec.format else file_path.suffix.lstrip(".").lower()
    media_type = MIME_TYPES.get(ext, "application/octet-stream")

    return FileResponse(
        path=file_path,
        media_type=media_type,
        filename=file_path.name,
    )
