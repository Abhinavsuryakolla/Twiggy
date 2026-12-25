import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pymongo.asynchronous.database import AsyncDatabase

from app.agent.genie import stream_genie_turn
from app.db.mongo import get_db
from app.routers.deps import get_bearer_token, get_current_user
from app.schemas.auth import UserProfileResponse
from app.schemas.chat import ChatRequest, ChatSessionDetail, ChatSessionSummary
from app.services import cart_service, chat_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

_CART_REFRESH_TOOLS = {
    "add_to_cart",
    "update_cart_item",
    "remove_from_cart",
    "clear_cart",
    "preview_order",
    "place_order",
}


def _sse_frame(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, default=str, ensure_ascii=False)}\n\n"


@router.post("")
async def chat_stream(
    payload: ChatRequest,
    current_user: UserProfileResponse = Depends(get_current_user),
    bearer_token: str = Depends(get_bearer_token),
    db: AsyncDatabase = Depends(get_db),
) -> StreamingResponse:
    """Stream Genie AI Agent responses and live cart/order events over SSE."""
    session_doc = await chat_service.get_or_create_session(
        db, current_user.id, payload.session_id
    )
    session_id = session_doc["_id"]
    history_messages: list[dict[str, Any]] = [
        {"role": msg["role"], "content": msg.get("content", "")}
        for msg in session_doc.get("messages", [])
    ]
    history_messages.append({"role": "user", "content": payload.message})
    session_state = dict(session_doc.get("session_state") or {})
    user_dict = {**current_user.model_dump(), "_id": current_user.id}

    async def event_generator() -> AsyncIterator[str]:
        yield _sse_frame({"type": "session", "session_id": session_id})
        try:
            async for event in stream_genie_turn(
                db=db,
                user=user_dict,
                bearer_token=bearer_token,
                messages=history_messages,
                session_state=session_state,
            ):
                event_type = event.get("type")

                if event_type in ("token", "tool_start", "tool_end"):
                    yield _sse_frame(event)

                    if event_type == "tool_end" and not event.get("is_error"):
                        tool_name = event.get("tool")
                        if tool_name in _CART_REFRESH_TOOLS:
                            fresh_cart = await cart_service.get_cart(
                                db, current_user
                            )
                            yield _sse_frame(
                                {
                                    "type": "cart_updated",
                                    "cart": fresh_cart.model_dump(mode="json"),
                                }
                            )
                        if tool_name == "place_order" and isinstance(
                            event.get("output"), dict
                        ):
                            yield _sse_frame(
                                {
                                    "type": "order_placed",
                                    "order": event["output"],
                                }
                            )

                elif event_type == "turn_complete":
                    await chat_service.append_turn(
                        db=db,
                        session_id=session_id,
                        user_id=current_user.id,
                        user_message=payload.message,
                        assistant_text=event.get("assistant_text", ""),
                        tool_calls=event.get("tool_calls", []),
                        session_state=event.get("updated_session_state"),
                    )
                    yield _sse_frame(
                        {
                            "type": "done",
                            "session_id": session_id,
                            "metrics": event.get("metrics", {}),
                        }
                    )
        except Exception as exc:
            logger.exception("Error streaming Genie turn for session %s", session_id)
            yield _sse_frame({"type": "error", "message": str(exc)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get("/sessions", response_model=list[ChatSessionSummary])
async def list_chat_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> list[ChatSessionSummary]:
    return await chat_service.list_sessions(db, current_user.id, limit=limit)


@router.get("/sessions/{session_id}", response_model=ChatSessionDetail)
async def get_chat_session(
    session_id: str,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> ChatSessionDetail:
    return await chat_service.get_session_detail(
        db, current_user.id, session_id
    )


@router.delete("/sessions/{session_id}")
async def delete_chat_session(
    session_id: str,
    current_user: UserProfileResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_db),
) -> dict[str, Any]:
    return await chat_service.delete_session(db, current_user.id, session_id)
