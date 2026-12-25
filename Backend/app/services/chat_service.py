from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.core.exceptions import NotFoundError
from app.schemas.chat import ChatMessage, ChatSessionDetail, ChatSessionSummary

DEFAULT_SESSION_TITLE = "New chat"
MAX_TITLE_LENGTH = 60


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _derive_session_title(first_message: str) -> str:
    collapsed = " ".join((first_message or "").split())
    if not collapsed:
        return DEFAULT_SESSION_TITLE
    if len(collapsed) <= MAX_TITLE_LENGTH:
        return collapsed
    return collapsed[: MAX_TITLE_LENGTH - 3].rstrip() + "..."


def _normalize_session_state(session_state: dict[str, Any] | None) -> dict[str, Any]:
    raw = session_state or {}
    raw_total = raw.get("pending_total")
    return {
        "pending_confirmation_id": raw.get("pending_confirmation_id"),
        "pending_total": float(raw_total) if raw_total is not None else None,
        "high_value_warned": bool(raw.get("high_value_warned", False)),
    }


async def get_or_create_session(
    db: AsyncDatabase,
    user_id: str,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Fetch a user-owned chat session or create a fresh one when session_id is None."""
    if session_id is not None:
        doc = await db["chat_sessions"].find_one(
            {"_id": session_id, "user_id": user_id}
        )
        if doc is None:
            raise NotFoundError(f"Chat session '{session_id}' not found.")
        return doc

    now = datetime.now(timezone.utc)
    new_session_id = f"chat_{uuid4().hex[:12]}"
    doc = {
        "_id": new_session_id,
        "user_id": user_id,
        "title": DEFAULT_SESSION_TITLE,
        "messages": [],
        "session_state": _normalize_session_state(None),
        "created_at": now,
        "updated_at": now,
    }
    await db["chat_sessions"].insert_one(doc)
    return doc


async def append_turn(
    db: AsyncDatabase,
    session_id: str,
    user_id: str,
    user_message: str,
    assistant_text: str,
    tool_calls: list[dict[str, Any]] | None,
    session_state: dict[str, Any] | None,
) -> dict[str, Any]:
    """Persist user + assistant messages, updated session_state, and title."""
    existing = await db["chat_sessions"].find_one(
        {"_id": session_id, "user_id": user_id},
        {"title": 1, "messages": 1},
    )
    if existing is None:
        raise NotFoundError(f"Chat session '{session_id}' not found.")

    now = datetime.now(timezone.utc)
    user_msg = {
        "role": "user",
        "content": user_message,
        "tool_calls": [],
        "created_at": now,
    }
    assistant_msg = {
        "role": "assistant",
        "content": assistant_text,
        "tool_calls": list(tool_calls or []),
        "created_at": now + timedelta(milliseconds=1),
    }

    current_title = existing.get("title") or DEFAULT_SESSION_TITLE
    has_messages = bool(existing.get("messages"))
    new_title = (
        _derive_session_title(user_message)
        if (not has_messages or current_title == DEFAULT_SESSION_TITLE)
        else current_title
    )

    normalized_state = _normalize_session_state(session_state)
    updated = await db["chat_sessions"].find_one_and_update(
        {"_id": session_id, "user_id": user_id},
        {
            "$push": {"messages": {"$each": [user_msg, assistant_msg]}},
            "$set": {
                "title": new_title,
                "session_state": normalized_state,
                "updated_at": now,
            },
        },
        return_document=True,
    )
    if updated is None:
        raise NotFoundError(f"Chat session '{session_id}' not found.")
    return updated


async def list_sessions(
    db: AsyncDatabase,
    user_id: str,
    limit: int = 20,
) -> list[ChatSessionSummary]:
    """List a user's chat sessions ordered newest-first."""
    docs = (
        await db["chat_sessions"]
        .find({"user_id": user_id})
        .sort("updated_at", DESCENDING)
        .limit(limit)
        .to_list(length=limit)
    )
    return [
        ChatSessionSummary(
            session_id=doc["_id"],
            title=doc.get("title", DEFAULT_SESSION_TITLE),
            updated_at=_ensure_utc(doc["updated_at"]),
            message_count=len(doc.get("messages", [])),
        )
        for doc in docs
    ]


async def get_session_detail(
    db: AsyncDatabase,
    user_id: str,
    session_id: str,
) -> ChatSessionDetail:
    """Return full message history and pending confirmation for a user-owned session."""
    doc = await db["chat_sessions"].find_one(
        {"_id": session_id, "user_id": user_id}
    )
    if doc is None:
        raise NotFoundError(f"Chat session '{session_id}' not found.")

    messages = [
        ChatMessage(
            role=msg["role"],
            content=msg.get("content", ""),
            tool_calls=list(msg.get("tool_calls", [])),
            created_at=_ensure_utc(msg["created_at"]),
        )
        for msg in doc.get("messages", [])
    ]
    state = doc.get("session_state") or {}
    return ChatSessionDetail(
        session_id=doc["_id"],
        title=doc.get("title", DEFAULT_SESSION_TITLE),
        messages=messages,
        pending_confirmation_id=state.get("pending_confirmation_id"),
        updated_at=_ensure_utc(doc["updated_at"]),
    )


async def delete_session(
    db: AsyncDatabase,
    user_id: str,
    session_id: str,
) -> dict[str, Any]:
    """Delete a user-owned chat session."""
    result = await db["chat_sessions"].delete_one(
        {"_id": session_id, "user_id": user_id}
    )
    if result.deleted_count == 0:
        raise NotFoundError(f"Chat session '{session_id}' not found.")
    return {"deleted": True, "session_id": session_id}
