"""
Continuous Copilot Streaming Chat Route.
Implements POST /api/projects/{project_id}/chat/stream using sse-starlette.
"""
import asyncio
import json
import logging
from typing import AsyncGenerator, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.agents.graph import run_agent_stream
from app.db.database import async_session_factory, get_db
from app.db.models import ChatMessage, Project
from app.db.schemas import ChatStreamRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects/{project_id}/chat", tags=["chat"])


@router.post(
    "/stream",
    summary="Continuous agentic copilot streaming consultation",
    description=(
        "Streams LLM mentor advice using LangGraph and two-stage hierarchical retrieval. "
        "Emits 'token' events during generation and a 'done' event upon completion."
    ),
)
async def chat_stream(
    project_id: str,
    payload: ChatStreamRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    # 1. Validate that project_id exists in SQLite
    stmt_p = select(Project.id).where(Project.id == project_id)
    project_exists = await db.scalar(stmt_p)
    if not project_exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' not found",
        )

    # 2. Immediately insert the user's message into ChatMessage table in SQLite (role='user')
    user_content = (payload.content or payload.message or "").strip()
    if not user_content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content cannot be empty",
        )
    attached_json = json.dumps(payload.attached_files or [])
    user_msg = ChatMessage(
        project_id=project_id,
        role="user",
        content=user_content,
        attached_files=attached_json,
    )
    db.add(user_msg)
    await db.commit()

    # 3. Load strictly the last 4 to 6 messages (2-3 conversation turns) to prevent token bloat
    stmt_history = (
        select(ChatMessage)
        .where(ChatMessage.project_id == project_id)
        .order_by(ChatMessage.timestamp.desc())
        .limit(7)  # Retrieve up to 7 to extract at most 6 previous messages excluding the newly inserted one
    )
    res_history = await db.execute(stmt_history)
    all_recent = list(reversed(res_history.scalars().all()))

    # Build history list of previous turns strictly capped to the last 6 messages
    history_turns = [
        {"role": m.role, "content": m.content}
        for m in all_recent[:-1]
    ][-6:]

    # Generator for Server-Sent Events
    async def event_generator() -> AsyncGenerator[Dict[str, str], None]:
        accumulated_chunks: List[str] = []
        is_completed = False

        try:
            # 4. Call run_agent_stream(project_id, history, user_message)
            async for token in run_agent_stream(
                project_id=project_id,
                chat_history=history_turns,
                current_message=user_content,
            ):
                # Disconnect check
                if await request.is_disconnected():
                    logger.warning(
                        f"Client disconnected during streaming for project '{project_id}'"
                    )
                    break

                accumulated_chunks.append(token)

                # 5. Yield SSE events: {"event": "token", "data": json.dumps({"token": chunk})}
                yield {
                    "event": "token",
                    "data": json.dumps({"token": token}),
                }
            else:
                is_completed = True

            # 6. Accumulate full response and insert into SQLite upon stream completion (role='assistant')
            full_response = "".join(accumulated_chunks).strip()
            if full_response:
                async with async_session_factory() as session:
                    assistant_msg = ChatMessage(
                        project_id=project_id,
                        role="assistant",
                        content=full_response,
                        attached_files="[]",
                    )
                    session.add(assistant_msg)
                    await session.commit()
                    logger.info(
                        f"Persisted assistant response ({len(full_response)} chars) for project '{project_id}'"
                    )

            # 7. Yield completion event: {"event": "done", "data": json.dumps({"status": "completed"})}
            if is_completed:
                yield {
                    "event": "done",
                    "data": json.dumps({"status": "completed"}),
                }

        except asyncio.CancelledError:
            logger.info(f"Stream task cancelled for project '{project_id}'")
            # Persist partial response on client disconnect / cancellation
            full_response = "".join(accumulated_chunks).strip()
            if full_response:
                try:
                    async with async_session_factory() as session:
                        assistant_msg = ChatMessage(
                            project_id=project_id,
                            role="assistant",
                            content=full_response,
                            attached_files="[]",
                        )
                        session.add(assistant_msg)
                        await session.commit()
                        logger.info(
                            f"Persisted partial assistant response ({len(full_response)} chars) upon cancellation"
                        )
                except Exception as save_err:
                    logger.error(f"Failed to persist partial assistant response: {save_err}")
            raise

        except Exception as exc:
            logger.exception(f"Unhandled error during agent stream for project '{project_id}': {exc}")
            yield {
                "event": "error",
                "data": json.dumps({"error": str(exc)}),
            }

    return EventSourceResponse(
        event_generator(),
        media_type="text/event-stream",
        ping=15,
    )
