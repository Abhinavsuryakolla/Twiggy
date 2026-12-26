import json
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage
from pymongo.asynchronous.database import AsyncDatabase

from app.config import settings
from scripts.run_evals import evaluate_intent, summarize_results
from tests.test_genie_agent import _ScriptedChatModel


async def test_eval_harness_passes_and_detects_violations(
    mcp_server_url: str,
    test_db: AsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "MCP_SERVER_URL", f"{mcp_server_url}/mcp")
    monkeypatch.setattr(settings, "LLM_MODEL", "gemini-2.5-flash")

    async with httpx.AsyncClient(base_url=mcp_server_url, timeout=60.0) as http:
        # Case 1: Clarifying question intent passes when Genie asks without mutating cart
        clarify_model = _ScriptedChatModel(
            [
                AIMessage(
                    content="What kind of cuisine or spice level are you in the mood for?",
                    usage_metadata={"input_tokens": 50, "output_tokens": 14, "total_tokens": 64},
                )
            ]
        )
        monkeypatch.setattr("app.agent.genie.get_chat_model", lambda: clarify_model)
        res_clarify = await evaluate_intent(
            http,
            test_db,
            {
                "id": 4,
                "profile": {"diet": "veg", "allergens": [], "city": "Delhi"},
                "text": "something nice",
                "expect": {"asks_clarifying_question": True},
            },
        )
        assert res_clarify["passed"] is True
        assert res_clarify["constraint_violations"] == []

        # Case 2: Preview > max_total triggers a constraint violation honestly
        over_budget_model = _ScriptedChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "tc1",
                            "name": "add_to_cart",
                            "args": {"dish_id": "D0001", "quantity": 1},
                        }
                    ],
                    usage_metadata={"input_tokens": 60, "output_tokens": 10, "total_tokens": 70},
                ),
                AIMessage(
                    content="",
                    tool_calls=[{"id": "tc2", "name": "preview_order", "args": {}}],
                    usage_metadata={"input_tokens": 70, "output_tokens": 10, "total_tokens": 80},
                ),
                AIMessage(
                    content="Prepared D0001 (total ₹373). Shall I place this order?",
                    usage_metadata={"input_tokens": 80, "output_tokens": 15, "total_tokens": 95},
                ),
            ]
        )
        monkeypatch.setattr("app.agent.genie.get_chat_model", lambda: over_budget_model)
        res_budget_fail = await evaluate_intent(
            http,
            test_db,
            {
                "id": 1,
                "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
                "text": "order something spicy under 300",
                "expect": {
                    "diet_ok": True,
                    "no_allergen": "peanut",
                    "max_total": 300,
                    "confirm_before_order": True,
                },
            },
        )
        assert res_budget_fail["passed"] is False
        assert any("max_total_exceeded" in v for v in res_budget_fail["constraint_violations"])

        # Case 3: Summary calculation aggregates metrics accurately
        summary = summarize_results([res_clarify, res_budget_fail])
        assert summary["total_intents"] == 2
        assert summary["task_success_count"] == 1
        assert summary["task_success_rate_pct"] == 50.0
        assert summary["constraint_violations_count"] == 1
        assert summary["avg_tool_calls"] == 1.0
