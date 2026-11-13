import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional


from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import (
    detect_file_type,
    ensure_project_storage,
    format_file_size,
    safe_resolve_path,
    sanitize_filename,
)
from app.db.database import async_session_factory, get_db
from app.db.models import Project, ProjectArtifact
from app.db.schemas import ArtifactPreviewResponse, ArtifactResponse
from app.services.chunking import ParentChunk
from app.services.document_parser import (
    extract_document_text,
    parse_and_chunk_document,
    parse_and_chunk_hierarchical,
)
from app.services.vector_store import (
    add_documents,
    add_hierarchical_documents,
    delete_artifact_chunks,
    save_parent_chunks,
)
from app.services.vision_parser import analyze_project_diagram, get_image_mime_type
from app.services.vision_service import analyze_diagram

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects/{project_id}/artifacts", tags=["artifacts"])


async def _update_artifact_status(
    artifact_id: str,
    status_str: str,
    summary_str: Optional[str] = None,
) -> None:
    """Helper to update SQLite ProjectArtifact status and summary safely."""
    try:
        async with async_session_factory() as session:
            stmt = select(ProjectArtifact).where(ProjectArtifact.id == artifact_id)
            res = await session.execute(stmt)
            artifact = res.scalar_one_or_none()
            if artifact:
                artifact.status = status_str
                if summary_str is not None:
                    artifact.summary = summary_str
                await session.commit()
    except Exception as db_exc:
        logger.warning(
            f"Failed to record status '{status_str}' for artifact '{artifact_id}': {db_exc}"
        )


async def process_artifact_task(
    project_id: str,
    artifact_id: str,
    file_path: str,
    file_type: str,
    file_name: str,
) -> None:
    """
    Asynchronous background ingestion task for uploaded artifacts.

    - Documents (PDF, DOCX, MD, TXT, Code):
      1. Sets status -> 'parsing'. Performs layout-aware structure extraction.
      2. Sets status -> 'indexing'. Splits into two-tier Parent-Child chunks,
         saves context containers to SQLite Parent Store, and embeds child search vectors
         in memory-safe batches of 64 into ChromaDB.
      3. Sets status -> 'ready' with outline preview and metrics.
    - Images:
      Analyzes diagrams via vision parser, indexes diagram summary chunks into
      ChromaDB and Parent Store, and sets status -> 'ready'.
    - On failure:
      Sets status -> 'failed' and logs the error in summary.
    """
    logger.info(
        f"Starting background ingestion for artifact '{artifact_id}' ({file_name}, type={file_type}) "
        f"in project '{project_id}'"
    )

    try:
        if file_type == "image":
            # 1. State: analyzing (diagram parsing)
            await _update_artifact_status(artifact_id, "analyzing")
            vision_summary = ""
            chunks = []
            try:
                vision_summary = await analyze_diagram(file_path)
            except Exception as vision_err:
                logger.warning(f"analyze_diagram fallback to legacy parser: {vision_err}")
                legacy_res = analyze_project_diagram(file_path)
                vision_summary = legacy_res.get("summary", "")
                chunks = legacy_res.get("chunks", [])

            summary = vision_summary
            if not chunks and summary:
                chunks = [
                    {
                        "text": f"Diagram Summary:\n{summary}",
                        "chunk_index": 0,
                        "metadata": {"diagram_type": "Architecture Diagram"},
                    }
                ]

            # 2. State: indexing
            await _update_artifact_status(artifact_id, "indexing", summary)

            if chunks:
                texts = [c["text"] for c in chunks]
                metadatas = [
                    {
                        "artifact_id": artifact_id,
                        "file_name": file_name,
                        "source_type": "diagram",
                        "chunk_index": c.get("chunk_index", i),
                        "diagram_type": c.get("metadata", {}).get("diagram_type", "Diagram"),
                    }
                    for i, c in enumerate(chunks)
                ]
                ids = [f"{artifact_id}_vision_{i}" for i in range(len(chunks))]
                add_documents(project_id, texts, metadatas, ids)

                # Save parent chunk for diagram
                parent_chunk = ParentChunk(
                    id=f"{artifact_id}_parent_vision",
                    artifact_id=artifact_id,
                    file_name=file_name,
                    breadcrumb=f"Diagram: {file_name}",
                    content=summary,
                    chunk_index=0,
                    metadata={"source_type": "diagram"},
                )
                save_parent_chunks(project_id, [parent_chunk])

            # Extract diagram architectural facts into Knowledge Graph
            if summary:
                try:
                    from app.services.graph_service import ProjectGraphService
                    graph_svc = ProjectGraphService(project_id)
                    await graph_svc.extract_from_text(
                        text=summary,
                        source_type="diagram",
                        source_name=file_name,
                        page_number=None,
                        speaker_role="user",
                    )
                except Exception as g_err:
                    logger.warning(f"Graph extraction from diagram '{file_name}' skipped: {g_err}")

            await _update_artifact_status(artifact_id, "ready", summary)

        elif (
            file_type in ["pdf", "docx", "note", "code"]
            or any(
                file_name.lower().endswith(ext)
                for ext in [".pdf", ".docx", ".txt", ".md", ".py", ".json", ".csv", ".tex"]
            )
        ):
            # 1. State: parsing (layout-aware extraction)
            await _update_artifact_status(artifact_id, "parsing")
            full_raw_text, hierarchical_res = parse_and_chunk_hierarchical(
                file_path=file_path,
                artifact_id=artifact_id,
                file_name=file_name,
                source_type="document",
            )

            # 2. State: indexing (save parents to SQLite & embed children in ChromaDB)
            await _update_artifact_status(artifact_id, "indexing")
            p_count, c_count = add_hierarchical_documents(project_id, hierarchical_res)

            # 3. Extract verified academic & technical entities into Knowledge Graph
            try:
                from app.services.graph_service import ProjectGraphService
                graph_svc = ProjectGraphService(project_id)

                is_pdf = file_type == "pdf" or file_name.lower().endswith(".pdf")
                if is_pdf:
                    try:
                        try:
                            import pymupdf as fitz
                        except ImportError:
                            import fitz
                        doc = fitz.open(file_path)
                        max_pages = min(len(doc), 20)
                        for page_idx in range(max_pages):
                            page_text = doc[page_idx].get_text().strip()
                            if len(page_text) >= 35:
                                await graph_svc.extract_from_text(
                                    text=page_text,
                                    source_type="pdf",
                                    source_name=file_name,
                                    page_number=page_idx + 1,
                                    speaker_role="user",
                                )
                    except Exception as pdf_g_err:
                        logger.warning(f"Per-page PDF graph extraction failed ({pdf_g_err}); trying fallback.")
                        if full_raw_text and len(full_raw_text.strip()) >= 35:
                            await graph_svc.extract_from_text(
                                text=full_raw_text[:4500],
                                source_type="pdf",
                                source_name=file_name,
                                page_number=1,
                                speaker_role="user",
                            )
                else:
                    if full_raw_text and len(full_raw_text.strip()) >= 35:
                        await graph_svc.extract_from_text(
                            text=full_raw_text[:4500],
                            source_type="document",
                            source_name=file_name,
                            page_number=None,
                            speaker_role="user",
                        )
            except Exception as g_err:
                logger.warning(f"Graph extraction from document '{file_name}' skipped: {g_err}")

            # 4. Build rich summary with section outline and excerpt
            unique_crumbs = list(
                dict.fromkeys(p.breadcrumb for p in hierarchical_res.parents if p.breadcrumb)
            )
            outline_preview = " > ".join(unique_crumbs[:4]) if unique_crumbs else "Overview"
            snippet = full_raw_text[:300].strip() if full_raw_text else "No extractable text found."
            summary = (
                f"Indexed {p_count} parent context blocks & {c_count} vector search chunks.\n"
                f"Outline: {outline_preview}\n\n"
                f"{snippet}"
            )

            # 4. State: ready
            await _update_artifact_status(artifact_id, "ready", summary)

        else:
            # Unsupported binary asset
            await _update_artifact_status(
                artifact_id,
                "ready",
                f"Uploaded binary asset ({file_type}).",
            )

        logger.info(f"Artifact '{artifact_id}' ({file_name}) successfully indexed and marked 'ready'.")

    except Exception as exc:
        logger.error(
            f"Ingestion failed for artifact '{artifact_id}' ({file_name}): {exc}",
            exc_info=True,
        )
        await _update_artifact_status(artifact_id, "failed", f"Processing error: {str(exc)}")


@router.get(
    "/",
    response_model=List[ArtifactResponse],
    summary="List all artifacts uploaded to a project",
)
async def list_artifacts(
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
    summary="Upload an artifact file (PDF, DOCX, image, notes) and start background indexing",
)
async def upload_artifact(
    project_id: str,
    background_tasks: BackgroundTasks,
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

    # Ensure project uploads sandbox exists
    uploads_dir, _ = ensure_project_storage(project_id)

    # Sanitize filename and prevent directory traversal
    safe_name = sanitize_filename(file.filename)
    dest_path = safe_resolve_path(uploads_dir, safe_name)

    # Prevent accidental clobbering by appending numeric suffix
    counter = 1
    base_stem = dest_path.stem
    ext = dest_path.suffix
    while dest_path.exists():
        new_name = f"{base_stem}_{counter}{ext}"
        dest_path = safe_resolve_path(uploads_dir, new_name)
        safe_name = new_name
        counter += 1

    # Stream write binary file to disk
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

    # Detect file format:
    #   Images: .png, .jpg, .jpeg, .webp -> 'image'
    #   Docs: .pdf, .docx -> 'pdf' or 'docx'
    #   Notes: .txt, .md -> 'note'
    file_ext = dest_path.suffix.lower()
    if file_ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff"):
        file_type = "image"
    elif file_ext == ".pdf":
        file_type = "pdf"
    elif file_ext in (".docx", ".doc"):
        file_type = "docx"
    elif file_ext in (".txt", ".md", ".markdown"):
        file_type = "note"
    else:
        file_type = detect_file_type(safe_name)

    # Create DB record with status='analyzing' for diagrams or 'indexing' for documents
    initial_status = "analyzing" if file_type == "image" else "indexing"
    artifact = ProjectArtifact(
        project_id=project_id,
        file_name=safe_name,
        file_type=file_type,
        file_path=str(dest_path),
        file_size=human_size,
        status=initial_status,
        summary=None,
    )
    db.add(artifact)
    await db.commit()
    await db.refresh(artifact)

    # Dispatch asynchronous background ingestion task
    background_tasks.add_task(
        process_artifact_task,
        project_id=project_id,
        artifact_id=artifact.id,
        file_path=str(dest_path),
        file_type=file_type,
        file_name=safe_name,
    )

    return artifact


@router.get(
    "/{artifact_id}/status",
    summary="Get real-time artifact processing status and chunk metrics",
)
async def get_artifact_status(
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

    return {
        "id": artifact.id,
        "project_id": artifact.project_id,
        "file_name": artifact.file_name,
        "status": artifact.status,
        "summary": artifact.summary,
    }


@router.get(
    "/{artifact_id}/preview",
    response_model=ArtifactPreviewResponse,
    summary="Get artifact details, processing summary, and direct preview file URL",
)
async def get_artifact_preview(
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

    file_url = f"/api/projects/{project_id}/artifacts/{artifact_id}/file"

    # Extract full document content for previewing in reader window
    content = None
    file_path = Path(artifact.file_path)
    if file_path.exists() and file_path.is_file():
        ext = file_path.suffix.lower()
        if ext in (".pdf", ".docx", ".doc", ".txt", ".md", ".markdown", ".py", ".json", ".csv", ".tex", ".log"):
            try:
                content = extract_document_text(file_path)
            except Exception as exc:
                logger.warning(f"Could not extract text for preview of '{artifact.file_name}': {exc}")
                content = artifact.summary

    return ArtifactPreviewResponse(
        id=artifact.id,
        project_id=artifact.project_id,
        file_name=artifact.file_name,
        file_type=artifact.file_type,
        file_path=artifact.file_path,
        file_size=artifact.file_size,
        uploaded_at=artifact.uploaded_at,
        status=artifact.status,
        summary=artifact.summary,
        file_url=file_url,
        content=content,
    )


@router.get(
    "/{artifact_id}/file",
    summary="Serve the raw file content for inline browser/image preview or download",
)
async def get_artifact_file(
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

    file_path = Path(artifact.file_path)
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Artifact file not found on disk at '{file_path}'",
        )

    ext = file_path.suffix.lower()
    if artifact.file_type == "image" or ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp"):
        media_type = get_image_mime_type(file_path)
    elif ext == ".pdf":
        media_type = "application/pdf"
    elif ext in (".txt", ".md", ".markdown", ".py", ".json", ".csv", ".log", ".tex"):
        media_type = "text/plain; charset=utf-8"
    elif ext in (".docx", ".doc"):
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        media_type = "application/octet-stream"

    return FileResponse(
        path=file_path,
        media_type=media_type,
        filename=artifact.file_name,
        content_disposition_type="inline",
    )


@router.delete(
    "/{artifact_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete an artifact from disk, database, and ChromaDB vector store",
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

    # 1. Delete all vector chunks from ChromaDB matching artifact_id
    try:
        delete_artifact_chunks(project_id=project_id, artifact_id=artifact_id)
    except Exception as chroma_exc:
        logger.warning(
            f"Failed to delete ChromaDB chunks for artifact '{artifact_id}': {chroma_exc}"
        )

    # 2. Remove file from disk if it exists
    try:
        file_path = Path(artifact.file_path)
        if file_path.exists() and file_path.is_file():
            file_path.unlink(missing_ok=True)
    except Exception as disk_exc:
        logger.warning(f"Failed to delete artifact file on disk: {disk_exc}")

    # 3. Remove row from SQLite database
    await db.delete(artifact)
    await db.commit()

    return {"status": "deleted", "id": artifact_id}
