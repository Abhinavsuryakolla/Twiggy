from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None

    @field_validator("message", mode="before")
    @classmethod
    def _strip_message(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime


class ChatSessionSummary(BaseModel):
    session_id: str
    title: str
    updated_at: datetime
    message_count: int


class ChatSessionDetail(BaseModel):
    session_id: str
    title: str
    messages: list[ChatMessage]
    pending_confirmation_id: str | None = None
    updated_at: datetime
