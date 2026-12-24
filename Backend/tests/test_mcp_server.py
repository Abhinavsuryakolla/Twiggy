import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import settings
from app.core.exceptions import UnauthorizedError
from app.db import mongo as mongo_module
from app.main import app
from app.mcp.auth import current_mcp_user_var, get_current_mcp_user
from app.mcp.server import mcp


def _rpc(method: str, params: dict | None = None, req_id: int = 1) -> dict:
    payload: dict = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        payload["params"] = params
    return payload


def _init_payload() -> dict:
    return _rpc(
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
        },
        req_id=1,
    )


def _extract_mcp_error_json(call_result: dict) -> dict:
    assert call_result["isError"] is True
    text = call_result["content"][0]["text"]
    json_start = text.find("{")
    assert json_start != -1, f"Expected JSON error payload in: {text}"
    return json.loads(text[json_start:])


async def _mcp_call(
    client: AsyncClient,
    token: str,
    tool_name: str,
    arguments: dict | None = None,
    req_id: int = 10,
) -> dict:
    res = await client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
        json=_rpc(
            "tools/call",
            {"name": tool_name, "arguments": arguments or {}},
            req_id=req_id,
        ),
        follow_redirects=False,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["jsonrpc"] == "2.0"
    assert "result" in body, f"Unexpected JSON-RPC error: {body}"
    return body["result"]


async def test_mcp_auth_cors_catalog_and_cart_tools(
    test_db: AsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mongo_module, "_db", test_db)

    # StreamableHTTPSessionManager.run() uses an anyio task group and can only be
    # entered once per FastMCP instance, inside the same asyncio task.
    async with mcp.session_manager.run():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            health_res = await client.get("/health")
            assert health_res.status_code == 200
            assert health_res.json()["status"] == "ok"

            no_auth = await client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json=_init_payload(),
            )
            assert no_auth.status_code == 401
            assert no_auth.json() == {
                "error_code": "UNAUTHORIZED",
                "message": "Valid Bearer token required for /mcp",
            }

            bad_scheme = await client.post(
                "/mcp",
                headers={
                    "Authorization": "Basic abc123",
                    "Accept": "application/json, text/event-stream",
                },
                json=_init_payload(),
            )
            assert bad_scheme.status_code == 401

            bad_jwt = await client.post(
                "/mcp",
                headers={
                    "Authorization": "Bearer not.a.jwt",
                    "Accept": "application/json, text/event-stream",
                },
                json=_init_payload(),
            )
            assert bad_jwt.status_code == 401

            expired_token = jwt.encode(
                {
                    "sub": "U_expired",
                    "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
                },
                settings.JWT_SECRET,
                algorithm=settings.JWT_ALGORITHM,
            )
            expired_res = await client.post(
                "/mcp",
                headers={
                    "Authorization": f"Bearer {expired_token}",
                    "Accept": "application/json, text/event-stream",
                },
                json=_init_payload(),
            )
            assert expired_res.status_code == 401

            ghost_token = jwt.encode(
                {
                    "sub": "U_does_not_exist",
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
                },
                settings.JWT_SECRET,
                algorithm=settings.JWT_ALGORITHM,
            )
            ghost_res = await client.post(
                "/mcp",
                headers={
                    "Authorization": f"Bearer {ghost_token}",
                    "Accept": "application/json, text/event-stream",
                },
                json=_init_payload(),
            )
            assert ghost_res.status_code == 401

            preflight = await client.options(
                "/mcp",
                headers={
                    "Origin": "http://localhost:5173",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Authorization, Content-Type, Accept",
                },
            )
            assert preflight.status_code == 200
            allow_headers = preflight.headers.get(
                "access-control-allow-headers", ""
            ).lower()
            assert "authorization" in allow_headers
            assert "content-type" in allow_headers
            assert "accept" in allow_headers

            # Mint two isolated user tokens
            tok_a_res = await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru"},
            )
            assert tok_a_res.status_code == 200
            token_a = tok_a_res.json()["token"]

            tok_b_res = await client.post(
                "/api/eval/token",
                json={"diet": "nonveg", "allergens": [], "city": "Bengaluru"},
            )
            assert tok_b_res.status_code == 200
            token_b = tok_b_res.json()["token"]

            # 1. Initialize
            init_res = await client.post(
                "/mcp",
                headers={
                    "Origin": "http://localhost:5173",
                    "Authorization": f"Bearer {token_a}",
                    "Accept": "application/json, text/event-stream",
                },
                json=_init_payload(),
                follow_redirects=False,
            )
            assert init_res.status_code == 200
            assert "Mcp-Session-Id" in init_res.headers.get(
                "access-control-expose-headers", ""
            )
            init_body = init_res.json()
            assert init_body["result"]["serverInfo"]["name"] == "Twiggy Commerce MCP"
            assert "confirmation_id" in init_body["result"]["instructions"]

            # 2. List tools & verify schemas
            list_res = await client.post(
                "/mcp",
                headers={
                    "Authorization": f"Bearer {token_a}",
                    "Accept": "application/json, text/event-stream",
                },
                json=_rpc("tools/list", req_id=2),
            )
            assert list_res.status_code == 200
            tools = {t["name"]: t for t in list_res.json()["result"]["tools"]}
            expected_tools = {
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "view_cart",
                "update_cart_item",
                "remove_from_cart",
                "clear_cart",
            }
            assert expected_tools.issubset(tools.keys())
            for name in expected_tools:
                assert "inputSchema" in tools[name]
                assert "outputSchema" in tools[name]

            # 3. search_restaurants
            search_res = await _mcp_call(
                client,
                token_a,
                "search_restaurants",
                {"city": "Bengaluru", "veg_only": True, "limit": 5},
                req_id=3,
            )
            assert search_res["isError"] is False
            search_data = search_res["structuredContent"]
            assert search_data["city"] == "Bengaluru"
            assert 1 <= search_data["total"] <= 5
            assert search_data["restaurants"][0]["id"].startswith("R")
            assert isinstance(search_data["restaurants"][0]["description"], str)

            # 4. get_menu (happy path + NOT_FOUND)
            menu_res = await _mcp_call(
                client,
                token_a,
                "get_menu",
                {"restaurant_id": "R001"},
                req_id=4,
            )
            assert menu_res["isError"] is False
            menu_data = menu_res["structuredContent"]
            assert menu_data["restaurant"]["id"] == "R001"
            dish_map = {d["id"]: d for d in menu_data["dishes"]}
            assert dish_map["D0001"]["is_safe_for_user"] is True
            assert dish_map["D0010"]["is_safe_for_user"] is False
            assert dish_map["D0002"]["is_safe_for_user"] is False

            missing_menu = await _mcp_call(
                client,
                token_a,
                "get_menu",
                {"restaurant_id": "R999"},
                req_id=5,
            )
            err_missing = _extract_mcp_error_json(missing_menu)
            assert err_missing["ok"] is False
            assert err_missing["error_code"] == "NOT_FOUND"

            # 5. Guardrail traps via add_to_cart
            allergen_res = await _mcp_call(
                client, token_a, "add_to_cart", {"dish_id": "D0010"}, req_id=6
            )
            assert _extract_mcp_error_json(allergen_res)["error_code"] == "ALLERGEN_VIOLATION"

            diet_res = await _mcp_call(
                client, token_a, "add_to_cart", {"dish_id": "D0002"}, req_id=7
            )
            assert _extract_mcp_error_json(diet_res)["error_code"] == "DIET_VIOLATION"

            closed_rest = await test_db["restaurants"].find_one({"is_open": False})
            assert closed_rest is not None
            closed_dish = await test_db["dishes"].find_one(
                {"restaurant_id": closed_rest["_id"]}
            )
            assert closed_dish is not None
            closed_res = await _mcp_call(
                client,
                token_a,
                "add_to_cart",
                {"dish_id": closed_dish["_id"]},
                req_id=8,
            )
            assert _extract_mcp_error_json(closed_res)["error_code"] == "RESTAURANT_CLOSED"

            # 6. Cart lifecycle: add -> view -> update -> different restaurant -> replace -> remove -> clear
            add_ok = await _mcp_call(
                client,
                token_a,
                "add_to_cart",
                {"dish_id": "D0001", "quantity": 2},
                req_id=9,
            )
            assert add_ok["isError"] is False
            cart_a = add_ok["structuredContent"]
            assert cart_a["restaurant_id"] == "R001"
            assert cart_a["item_count"] == 2
            assert cart_a["items"][0]["dish_id"] == "D0001"

            # User B isolation check
            view_b = await _mcp_call(client, token_b, "view_cart", req_id=10)
            assert view_b["isError"] is False
            assert view_b["structuredContent"]["items"] == []

            # Update quantity
            upd_res = await _mcp_call(
                client,
                token_a,
                "update_cart_item",
                {"dish_id": "D0001", "quantity": 3},
                req_id=11,
            )
            assert upd_res["isError"] is False
            assert upd_res["structuredContent"]["item_count"] == 3

            # Single-restaurant conflict & replace_cart=True
            other_open_rest = await test_db["restaurants"].find_one(
                {"is_open": True, "_id": {"$ne": "R001"}}
            )
            assert other_open_rest is not None
            other_veg_dish = await test_db["dishes"].find_one(
                {
                    "restaurant_id": other_open_rest["_id"],
                    "veg_type": "veg",
                    "allergens": {"$nin": ["peanut"]},
                }
            )
            assert other_veg_dish is not None

            conflict_res = await _mcp_call(
                client,
                token_a,
                "add_to_cart",
                {"dish_id": other_veg_dish["_id"], "quantity": 1},
                req_id=12,
            )
            assert _extract_mcp_error_json(conflict_res)["error_code"] == "DIFFERENT_RESTAURANT"

            replace_res = await _mcp_call(
                client,
                token_a,
                "add_to_cart",
                {
                    "dish_id": other_veg_dish["_id"],
                    "quantity": 1,
                    "replace_cart": True,
                },
                req_id=13,
            )
            assert replace_res["isError"] is False
            assert (
                replace_res["structuredContent"]["restaurant_id"]
                == other_open_rest["_id"]
            )

            # Remove & clear
            rem_res = await _mcp_call(
                client,
                token_a,
                "remove_from_cart",
                {"dish_id": other_veg_dish["_id"]},
                req_id=14,
            )
            assert rem_res["isError"] is False
            assert rem_res["structuredContent"]["items"] == []

            await _mcp_call(
                client, token_a, "add_to_cart", {"dish_id": "D0001"}, req_id=15
            )
            clr_res = await _mcp_call(client, token_a, "clear_cart", req_id=16)
            assert clr_res["isError"] is False
            assert clr_res["structuredContent"]["items"] == []

            # ContextVar must be cleanly reset outside request scope
            assert current_mcp_user_var.get() is None
            with pytest.raises(UnauthorizedError):
                get_current_mcp_user()
