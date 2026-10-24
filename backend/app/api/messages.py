import json
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import Project, ChatMessage
from app.db.schemas import ChatMessageCreate, ChatMessageResponse

router = APIRouter(prefix="/projects/{project_id}/messages", tags=["chat"])


@router.get(
    "/",
    response_model=List[ChatMessageResponse],
    summary="List all chat messages for a project",
)
async def list_messages(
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
        select(ChatMessage)
        .where(ChatMessage.project_id == project_id)
        .order_by(ChatMessage.timestamp.asc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post(
    "/",
    response_model=ChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Post a chat message to the copilot session",
)
async def create_message(
    project_id: str,
    payload: ChatMessageCreate,
    db: AsyncSession = Depends(get_db),
):
    stmt_p = select(Project).where(Project.id == project_id)
    project = await db.scalar(stmt_p)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' not found",
        )

    attached_json = json.dumps(payload.attached_files or [])
    user_msg = ChatMessage(
        project_id=project_id,
        role=payload.role,
        content=payload.content.strip(),
        attached_files=attached_json,
    )
    db.add(user_msg)
    await db.commit()
    await db.refresh(user_msg)

    # Optional: If incoming role is user, we can optionally generate a mock assistant response in background or return user msg
    # The requirement says: "For Phase 1, if role is 'user', return the saved message. You can optionally append a mock assistant response"
    return user_msg
