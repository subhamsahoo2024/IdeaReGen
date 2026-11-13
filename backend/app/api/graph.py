"""
FastAPI Router for Project Knowledge Graph Operations.
Provides endpoints for React Flow graph visualization, on-demand text extraction,
and candidate AI decision confirmation/rejection governance.
"""
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.schemas.graph import ConfirmNodeRequest, TextIngestRequest
from app.services.graph_service import ProjectGraphService, rebuild_all_project_graphs

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects/{project_id}/graph", tags=["Knowledge Graph"])


@router.get("", summary="Get Knowledge Graph for project in React Flow format")
def get_project_graph(project_id: str):
    """
    Returns React Flow formatted nodes and edges for the Knowledge Graph UI screen.
    Includes node positions, categories, candidate/confirmed statuses, and source citations.
    """
    try:
        service = ProjectGraphService(project_id)
        return service.to_react_flow()
    except Exception as exc:
        logger.error(f"Failed to fetch knowledge graph for '{project_id}': {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch knowledge graph: {str(exc)}",
        )


@router.post("/extract", summary="Extract entities and relations into project graph")
async def extract_knowledge(project_id: str, req: TextIngestRequest):
    """
    Extracts entities and relations into the project's NetworkX graph.
    If speaker_role == 'assistant' and source_type == 'chat', nodes are staged as 'candidate'.
    """
    try:
        service = ProjectGraphService(project_id)
        result = await service.extract_from_text(
            text=req.text,
            source_type=req.source_type,
            source_name=req.source_name,
            page_number=req.page_number,
            speaker_role=req.speaker_role,
        )
        return {"status": "ok", **result}
    except Exception as exc:
        logger.error(f"Knowledge extraction error for project '{project_id}': {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Extraction failed: {str(exc)}",
        )


@router.patch("/nodes/{node_id:path}", summary="Confirm, update, or reject candidate node")
def confirm_or_reject_node(project_id: str, node_id: str, body: ConfirmNodeRequest):
    """
    Confirms a candidate AI decision or removes it if rejected.
    Optionally updates the canonical label if an updated label is supplied.
    """
    service = ProjectGraphService(project_id)
    updated = service.update_node_status(
        node_id=node_id,
        approved=body.approved,
        updated_label=body.updated_label,
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{node_id}' not found in project knowledge graph",
        )
    return {"status": "updated", "node_id": node_id, "approved": body.approved}


@router.delete("/nodes/{node_id:path}", summary="Delete an individual node from the graph")
def delete_graph_node(project_id: str, node_id: str):
    """Deletes an individual node and all its connected edges from the project graph."""
    service = ProjectGraphService(project_id)
    updated = service.update_node_status(node_id=node_id, approved=False)
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{node_id}' not found in project knowledge graph",
        )
    return {"status": "deleted", "node_id": node_id}


@router.post("/rebuild", summary="Build or backfill knowledge graph from preexisting assets and chat")
async def rebuild_project_graph(
    project_id: str,
    clear_existing: bool = False,
):
    """
    Backfills and constructs the Knowledge Graph for a preexisting project
    by scanning all its saved artifacts (PDFs, notes, diagrams) and historical chat messages.
    """
    try:
        service = ProjectGraphService(project_id)
        result = await service.build_from_project_assets(clear_existing=clear_existing)
        return result
    except Exception as exc:
        logger.error(f"Failed to rebuild graph for project '{project_id}': {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Graph rebuild failed: {str(exc)}",
        )


