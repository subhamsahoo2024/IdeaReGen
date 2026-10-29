"""
FastAPI Router for Research Paper Generator (Pipeline B).

Provides endpoints for:
1. POST /api/projects/{project_id}/ieee/plan: Proposes research paper section outline & word budgeting.
2. POST /api/projects/{project_id}/ieee/generate: Enqueues background research paper synthesis.
3. GET  /api/projects/{project_id}/ieee/{doc_id}/progress: Real-time generation tracking.
4. GET  /api/projects/{project_id}/ieee/{doc_id}/download: Streams completed deliverable (.pdf, .tex, .md, .bib).
"""

import logging
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import (
    ensure_project_storage,
    safe_resolve_path,
    sanitize_filename,
)
from app.db.database import get_db
from app.db.models import GeneratedDocument, Project
from app.schemas.ieee_paper import (
    IEEEConfiguration,
    IEEEGenerationProgress,
    IEEEPlanRequest,
    IEEEPlanResponse,
    IEEESectionSpec,
)
from app.services.ieee_generator import run_ieee_pipeline
from app.services.ieee_planner import get_ieee_section_plan

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects/{project_id}/ieee", tags=["ieee"])

MIME_TYPES: Dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "tex": "application/x-tex",
    "md": "text/markdown",
    "bib": "application/x-bibtex",
}

# Global in-memory research paper generation progress tracker:
# doc_id -> IEEEGenerationProgress dict
_IEEE_PROGRESS: Dict[str, Dict[str, Any]] = {}


# ─── Background Worker ───────────────────────────────────────────────────────

async def _background_ieee_worker(
    config: IEEEConfiguration,
    doc_id: str,
) -> None:
    """
    Background task wrapper that executes run_ieee_pipeline and tracks progress.
    """
    logger.info(f"Starting background research paper pipeline for doc_id='{doc_id}', project='{config.project_id}'")

    async def on_progress(payload: Dict[str, Any]):
        step = payload.get("step", "drafting")
        section = payload.get("section", "")
        pct = payload.get("percent", 0)
        err = payload.get("error")

        current_entry = _IEEE_PROGRESS.get(doc_id, {})
        completed = list(current_entry.get("completed_sections", []))
        if step == "drafting" and section and section not in completed:
            completed.append(section)

        _IEEE_PROGRESS[doc_id] = {
            "doc_id": doc_id,
            "project_id": config.project_id,
            "status": step,
            "progress_percent": pct,
            "current_section": section,
            "completed_sections": completed,
            "total_sections": current_entry.get("total_sections", 6),
            "file_path": current_entry.get("file_path"),
            "tex_path": current_entry.get("tex_path"),
            "bib_path": current_entry.get("bib_path"),
            "error": err,
        }

    try:
        deliverable_path = await run_ieee_pipeline(
            config=config,
            progress_callback=on_progress,
            doc_id=doc_id,
        )

        _, output_dir = ensure_project_storage(config.project_id)
        proj_title = config.title or "paper"
        safe_title = sanitize_filename(proj_title.replace(" ", "_"))

        tex_candidate = output_dir / f"{safe_title}_research_paper.tex"
        bib_candidate = output_dir / "references.bib"

        _IEEE_PROGRESS[doc_id]["status"] = "ready"
        _IEEE_PROGRESS[doc_id]["progress_percent"] = 100
        _IEEE_PROGRESS[doc_id]["file_path"] = deliverable_path
        if tex_candidate.exists():
            _IEEE_PROGRESS[doc_id]["tex_path"] = str(tex_candidate)
        if bib_candidate.exists():
            _IEEE_PROGRESS[doc_id]["bib_path"] = str(bib_candidate)

        logger.info(f"Background research paper pipeline completed successfully for doc_id='{doc_id}'")

    except Exception as exc:
        logger.error(f"Background research paper pipeline failed for doc_id='{doc_id}': {exc}", exc_info=True)
        _IEEE_PROGRESS[doc_id]["status"] = "failed"
        _IEEE_PROGRESS[doc_id]["error"] = str(exc)


# ─── Endpoints ───────────────────────────────────────────────────────────────

@router.post(
    "/plan",
    response_model=IEEEPlanResponse,
    summary="Propose Research Paper Section Plan & Word Counts",
)
async def get_ieee_plan(
    project_id: str,
    payload: Optional[IEEEPlanRequest] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Computes a standard research paper section outline (Abstract, I-V) with word counts
    scaled to the target page count (~800 words/page in 2-column format).
    """
    stmt = select(Project).where(Project.id == project_id)
    project = await db.scalar(stmt)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' does not exist.",
        )

    target_pages = payload.target_page_count if payload else 6
    custom_title = payload.title if payload and payload.title else project.title
    author_name = payload.author_name if payload and payload.author_name else "IdeaReGen - Ideate, Research, Generate Team"
    affiliation = payload.author_affiliation if payload and payload.author_affiliation else "Autonomous Systems and AI Laboratory"

    config = IEEEConfiguration(
        project_id=project_id,
        title=custom_title,
        target_page_count=target_pages,
        author_name=author_name,
        author_affiliation=affiliation,
    )

    sections = get_ieee_section_plan(config)
    total_words = target_pages * 800

    return IEEEPlanResponse(
        project_id=project_id,
        project_title=custom_title,
        target_page_count=target_pages,
        total_target_words=total_words,
        sections=sections,
    )


@router.post(
    "/generate",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Enqueues Research Paper Generation",
)
async def generate_ieee_paper(
    project_id: str,
    config: IEEEConfiguration,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Enqueues the complete sequential drafting, LaTeX stitching, and compilation pipeline for a research paper.
    Returns status 202 Accepted with the document tracking ID immediately.
    """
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

    _, output_dir = ensure_project_storage(project_id)
    ext = (config.format or "pdf").lower()
    dest_path = str(safe_resolve_path(output_dir, f"{safe_title}_research_paper.{ext}"))
    tex_path = str(safe_resolve_path(output_dir, f"{safe_title}_research_paper.tex"))
    bib_path = str(safe_resolve_path(output_dir, "references.bib"))

    # Create initial GeneratedDocument record in SQLite with status='generating'
    new_doc = GeneratedDocument(
        id=doc_id,
        project_id=project_id,
        title=f"{safe_title}_research_paper",
        doc_type="ieee",
        format=ext,
        page_count=config.target_page_count,
        file_path=dest_path,
        status="generating",
    )
    db.add(new_doc)
    await db.commit()

    # Initialize tracking in memory
    _IEEE_PROGRESS[doc_id] = {
        "doc_id": doc_id,
        "project_id": project_id,
        "status": "planning",
        "progress_percent": 5,
        "current_section": "Initializing Research Paper Generation Pipeline...",
        "completed_sections": [],
        "total_sections": len(config.custom_sections) if config.custom_sections else 6,
        "file_path": dest_path,
        "tex_path": tex_path,
        "bib_path": bib_path,
        "error": None,
    }

    # Enqueue background execution
    background_tasks.add_task(_background_ieee_worker, config, doc_id)

    return {
        "doc_id": doc_id,
        "project_id": project_id,
        "status": "generating",
        "message": f"Research paper generation enqueued for '{proj_title}'.",
    }


@router.get(
    "/{doc_id}/progress",
    response_model=IEEEGenerationProgress,
    summary="Get Research Paper Generation Progress",
)
async def get_ieee_progress(
    project_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieves real-time progress percentage, active section, and completion status.
    """
    # 1. Check in-memory tracking
    if doc_id in _IEEE_PROGRESS:
        entry = _IEEE_PROGRESS[doc_id]
        return IEEEGenerationProgress(
            doc_id=doc_id,
            project_id=project_id,
            status=entry.get("status", "planning"),
            progress_percent=entry.get("progress_percent", 0),
            current_section=entry.get("current_section"),
            completed_sections=entry.get("completed_sections", []),
            total_sections=entry.get("total_sections", 6),
            file_path=entry.get("file_path"),
            tex_path=entry.get("tex_path"),
            bib_path=entry.get("bib_path"),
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
            detail=f"Research paper document with ID '{doc_id}' not found.",
        )

    doc_status = getattr(doc_rec, "status", "ready")
    pct = 100 if doc_status == "ready" else (0 if doc_status == "failed" else 50)

    _, output_dir = ensure_project_storage(project_id)
    doc_title = getattr(doc_rec, "title", "paper")
    tex_cand = output_dir / f"{doc_title}.tex"
    bib_cand = output_dir / "references.bib"

    return IEEEGenerationProgress(
        doc_id=doc_id,
        project_id=project_id,
        status="ready" if doc_status == "ready" else ("failed" if doc_status == "failed" else "drafting"),
        progress_percent=pct,
        current_section="Completed" if doc_status == "ready" else None,
        completed_sections=[],
        total_sections=6,
        file_path=doc_rec.file_path,
        tex_path=str(tex_cand) if tex_cand.exists() else None,
        bib_path=str(bib_cand) if bib_cand.exists() else None,
        error=None,
    )


@router.get(
    "/{doc_id}/download",
    summary="Download Completed Research Paper Deliverable",
)
async def download_ieee_paper(
    project_id: str,
    doc_id: str,
    fmt: Optional[str] = Query(None, description="Optional override format e.g. 'tex', 'bib', 'md', 'pdf'"),
    db: AsyncSession = Depends(get_db),
):
    """
    Streams the completed research paper deliverable:
    - Default: compiled deliverable (.pdf or requested format)
    - With ?fmt=tex: downloads LaTeX source (paper.tex)
    - With ?fmt=bib: downloads BibTeX bibliography (references.bib)
    - With ?fmt=md: downloads companion Markdown (paper.md)
    """
    stmt = select(GeneratedDocument).where(
        GeneratedDocument.id == doc_id,
        GeneratedDocument.project_id == project_id,
    )
    doc_rec = await db.scalar(stmt)
    if not doc_rec:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Research paper document with ID '{doc_id}' not found in project '{project_id}'.",
        )

    doc_status = getattr(doc_rec, "status", "ready")
    if doc_status == "generating":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Research paper is still being drafted. Please check progress endpoint.",
        )
    elif doc_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Research paper generation failed. Please regenerate.",
        )

    file_path = Path(doc_rec.file_path)
    output_dir = file_path.parent

    # Handle explicit format override (e.g. download source .tex or .bib)
    if fmt:
        requested_ext = fmt.lower().strip().lstrip(".")
        if requested_ext == "bib":
            target_file = output_dir / "references.bib"
        elif requested_ext == "tex":
            target_file = file_path.with_suffix(".tex")
        elif requested_ext == "md":
            target_file = file_path.with_suffix(".md")
        elif requested_ext == "pdf":
            target_file = file_path.with_suffix(".pdf")
        else:
            target_file = file_path.with_suffix(f".{requested_ext}")

        if target_file.exists():
            file_path = target_file
            media_type = MIME_TYPES.get(requested_ext, "application/octet-stream")
            return FileResponse(
                path=file_path,
                media_type=media_type,
                filename=file_path.name,
            )

    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Deliverable file does not exist on disk at '{file_path}'.",
        )

    ext = file_path.suffix.lstrip(".").lower()
    media_type = MIME_TYPES.get(ext, "application/octet-stream")

    return FileResponse(
        path=file_path,
        media_type=media_type,
        filename=file_path.name,
    )
