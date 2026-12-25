import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import PrivateAttr
from pymongo.asynchronous.database import AsyncDatabase

from app.config import settings


class _StreamedFakeModel(BaseChatModel):
    _responses: list[AIMessage] = PrivateAttr(default_factory=list)

    def __init__(self, responses: list[AIMessage], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._responses = list(responses)

    @property
    def _llm_type(self) -> str:
        return "streamed-fake-chat-model"

    def bind_tools(self, tools: list[Any], **kwargs: Any) -> "_StreamedFakeModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        msg = self._responses.pop(0) if self._responses else AIMessage(content="Done.")
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        msg = self._responses.pop(0) if self._responses else AIMessage(content="Done.")
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        msg = self._responses.pop(0) if self._responses else AIMessage(content="Done.")
        if msg.tool_calls:
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {
                            "name": tc["name"],
                            "args": json.dumps(tc["args"]),
                            "id": tc["id"],
                            "index": idx,
                        }
                        for idx, tc in enumerate(msg.tool_calls)
                    ],
                    usage_metadata=msg.usage_metadata,
                )
            )
            return

        text = str(msg.content)
        mid = max(1, len(text) // 2)
        parts = [text[:mid], text[mid:]] if len(text) > 1 else [text]
        for idx, part in enumerate(parts):
            usage = msg.usage_metadata if idx == len(parts) - 1 else None
            chunk = AIMessageChunk(content=part, usage_metadata=usage)
            if run_manager and part:
                await run_manager.on_llm_new_token(
                    part, chunk=ChatGenerationChunk(message=chunk)
                )
            yield ChatGenerationChunk(message=chunk)


def _parse_sse_events(body: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for raw_frame in body.split("\n\n"):
        line = raw_frame.strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("data:"):
            events.append(json.loads(line[len("data:") :].strip()))
    return events


async def test_chat_sessions_index_exists(test_db: AsyncDatabase) -> None:
    index_info = await test_db["chat_sessions"].index_information()
    keys = [tuple(spec["key"]) for spec in index_info.values()]
    assert (("user_id", 1), ("updated_at", -1)) in keys


async def test_chat_sse_persistence_and_user_isolation(
    mcp_server_url: str,
    test_db: AsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "MCP_SERVER_URL", f"{mcp_server_url}/mcp")
    monkeypatch.setattr(settings, "LLM_MODEL", "gemini-2.5-flash")

    async with httpx.AsyncClient(base_url=mcp_server_url, timeout=60.0) as http:
        tok_a = (
            await http.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        tok_b = (
            await http.post(
                "/api/eval/token",
                json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]

        headers_a = {"Authorization": f"Bearer {tok_a}"}
        headers_b = {"Authorization": f"Bearer {tok_b}"}

        # Turn 1: add_to_cart(D0001) -> preview_order -> response (emits cart_updated + persists session)
        model_t1 = _StreamedFakeModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "c1", "name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 1}}],
                    usage_metadata={"input_tokens": 50, "output_tokens": 10, "total_tokens": 60},
                ),
                AIMessage(
                    content="",
                    tool_calls=[{"id": "c2", "name": "preview_order", "args": {}}],
                    usage_metadata={"input_tokens": 60, "output_tokens": 10, "total_tokens": 70},
                ),
                AIMessage(
                    content="Preview ready! Shall I place this order?",
                    usage_metadata={"input_tokens": 70, "output_tokens": 15, "total_tokens": 85},
                ),
            ]
        )
        monkeypatch.setattr("app.agent.genie.get_chat_model", lambda: model_t1)

        res_t1 = await http.post(
            "/api/chat",
            headers=headers_a,
            json={"message": "order me a veg dish D0001"},
        )
        assert res_t1.status_code == 200
        assert res_t1.headers["content-type"].startswith("text/event-stream")
        assert res_t1.headers["cache-control"] == "no-cache"

        events_t1 = _parse_sse_events(res_t1.text)
        types_t1 = [e["type"] for e in events_t1]
        assert types_t1[0] == "session"
        assert "token" in types_t1
        assert "tool_start" in types_t1
        assert "tool_end" in types_t1
        assert types_t1.count("cart_updated") == 2
        assert types_t1[-1] == "done"

        session_id = events_t1[0]["session_id"]
        assert session_id.startswith("chat_")

        # Check persisted session detail and pending_confirmation_id
        detail_res = await http.get(f"/api/chat/sessions/{session_id}", headers=headers_a)
        assert detail_res.status_code == 200
        detail = detail_res.json()
        assert detail["session_id"] == session_id
        assert detail["title"].startswith("order me a veg dish")
        assert len(detail["messages"]) == 2
        conf_id = detail["pending_confirmation_id"]
        assert conf_id and conf_id.startswith("conf_")

        # User B isolation checks across chat endpoints
        assert (await http.get("/api/chat/sessions", headers=headers_b)).json() == []
        assert (await http.get(f"/api/chat/sessions/{session_id}", headers=headers_b)).status_code == 404
        assert (await http.delete(f"/api/chat/sessions/{session_id}", headers=headers_b)).status_code == 404
        assert (
            await http.post(
                "/api/chat",
                headers=headers_b,
                json={"message": "hi", "session_id": session_id},
            )
        ).status_code == 404

        # Turn 2: user says "yes" -> place_order succeeds -> emits cart_updated + order_placed + done
        model_t2 = _StreamedFakeModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "c3", "name": "place_order", "args": {"confirmation_id": conf_id}}],
                    usage_metadata={"input_tokens": 80, "output_tokens": 12, "total_tokens": 92},
                ),
                AIMessage(
                    content="Order placed!",
                    usage_metadata={"input_tokens": 90, "output_tokens": 10, "total_tokens": 100},
                ),
            ]
        )
        monkeypatch.setattr("app.agent.genie.get_chat_model", lambda: model_t2)

        res_t2 = await http.post(
            "/api/chat",
            headers=headers_a,
            json={"message": "yes", "session_id": session_id},
        )
        assert res_t2.status_code == 200
        events_t2 = _parse_sse_events(res_t2.text)
        types_t2 = [e["type"] for e in events_t2]
        assert "cart_updated" in types_t2
        assert "order_placed" in types_t2
        assert types_t2[-1] == "done"

        cart_evt = [e for e in events_t2 if e["type"] == "cart_updated"][0]
        assert cart_evt["cart"]["items"] == []
        order_evt = [e for e in events_t2 if e["type"] == "order_placed"][0]
        assert order_evt["order"]["id"].startswith("ORD_")

        # List sessions + delete session
        list_res = await http.get("/api/chat/sessions", headers=headers_a)
        assert list_res.status_code == 200
        sessions = list_res.json()
        assert len(sessions) == 1
        assert sessions[0]["message_count"] == 4

        # Error stream check (does not crash stream)
        async def _boom(*args: Any, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
            raise RuntimeError("Simulated LLM outage")
            yield {}

        monkeypatch.setattr("app.routers.chat.stream_genie_turn", _boom)
        err_res = await http.post(
            "/api/chat",
            headers=headers_a,
            json={"message": "hello", "session_id": session_id},
        )
        assert err_res.status_code == 200
        err_events = _parse_sse_events(err_res.text)
        assert err_events[0]["type"] == "session"
        assert err_events[-1] == {"type": "error", "message": "Simulated LLM outage"}

        del_res = await http.delete(f"/api/chat/sessions/{session_id}", headers=headers_a)
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
        assert (await http.get(f"/api/chat/sessions/{session_id}", headers=headers_a)).status_code == 404


async def test_order_status_sse_stream_and_isolation(
    mcp_server_url: str,
    test_db: AsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.routers.orders.ORDER_STREAM_POLL_SECONDS", 0.05)
    monkeypatch.setattr("app.routers.orders.ORDER_STREAM_HEARTBEAT_SECONDS", 0.08)

    async with httpx.AsyncClient(base_url=mcp_server_url, timeout=30.0) as http:
        tok_a = (
            await http.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        tok_b = (
            await http.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]

        headers_a = {"Authorization": f"Bearer {tok_a}"}
        headers_b = {"Authorization": f"Bearer {tok_b}"}

        await http.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0001", "quantity": 1})
        conf_id = (await http.post("/api/orders/preview", headers=headers_a)).json()["confirmation_id"]
        order_id = (
            await http.post(
                "/api/orders",
                headers=headers_a,
                json={"confirmation_id": conf_id, "confirm_high_value": False},
            )
        ).json()["id"]

        # User B cannot stream User A's order
        assert (await http.get(f"/api/orders/{order_id}/stream", headers=headers_b)).status_code == 404

        # Backdate placed_at on second poll so simulator advances to DELIVERED and closes stream
        seen_statuses: list[str] = []
        seen_pings = 0
        async with http.stream("GET", f"/api/orders/{order_id}/stream", headers=headers_a) as resp:
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("text/event-stream")
            async for line in resp.aiter_lines():
                if line == ": ping":
                    seen_pings += 1
                elif line.startswith("data:"):
                    payload = json.loads(line[len("data:") :].strip())
                    assert payload["type"] == "order_status"
                    seen_statuses.append(payload["order"]["status"])
                    if len(seen_statuses) == 1:
                        # Advance placed_at to 160s ago after a short delay to trigger ping + DELIVERED
                        await test_db["orders"].update_one(
                            {"_id": order_id},
                            {"$set": {"placed_at": datetime.now(timezone.utc) - timedelta(seconds=160)}},
                        )

        assert seen_statuses[0] == "PLACED"
        assert seen_statuses[-1] == "DELIVERED"
