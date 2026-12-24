import asyncio
import json
import socket
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
import pytest_asyncio
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from pymongo.asynchronous.database import AsyncDatabase

from app.config import settings
from app.core.exceptions import UnauthorizedError
from app.db import mongo as mongo_module
from app.main import app
from app.mcp.auth import current_mcp_user_var, get_current_mcp_user

REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _extract_payload(call_result) -> dict:
    """Parse structuredContent or JSON text from a CallToolResult."""
    if call_result.structuredContent is not None:
        return dict(call_result.structuredContent)
    text = call_result.content[0].text
    return json.loads(text)


def _extract_error_json(call_result) -> dict:
    """Assert tool call returned isError=True and extract compact JSON error payload."""
    assert call_result.isError is True
    text = call_result.content[0].text
    json_start = text.find("{")
    assert json_start != -1, f"Expected JSON error payload in: {text}"
    return json.loads(text[json_start:])


async def _mint_eval_token(
    base_url: str,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: float = 500.0,
) -> str:
    async with httpx.AsyncClient(base_url=base_url) as http:
        res = await http.post(
            "/api/eval/token",
            json={
                "diet": diet,
                "allergens": allergens if allergens is not None else ["peanuts"],
                "city": city,
                "budget": budget,
            },
        )
        assert res.status_code == 200
        return res.json()["token"]


@pytest_asyncio.fixture(scope="module")
async def mcp_server_url(test_db: AsyncDatabase) -> AsyncIterator[str]:
    """Run an in-process Uvicorn server on a free localhost port against twiggy_test."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]

    async def _connect_test_db() -> AsyncDatabase:
        mongo_module._db = test_db
        return test_db

    async def _close_noop() -> None:
        return None

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(mongo_module, "_db", test_db)
        mp.setattr("app.main.connect_db", _connect_test_db)
        mp.setattr("app.main.close_db", _close_noop)

        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        serve_task = asyncio.create_task(server.serve(sockets=[sock]))

        try:
            while not server.started:
                if serve_task.done():
                    await serve_task
                    raise RuntimeError("In-process Uvicorn test server exited early.")
                await asyncio.sleep(0.05)

            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            await serve_task
            sock.close()


async def test_mcp_authentication_and_cors(mcp_server_url: str) -> None:
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream"}

    async with httpx.AsyncClient(base_url=mcp_server_url) as http:
        health = await http.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        no_auth = await http.post("/mcp", headers=headers, json=init_body)
        assert no_auth.status_code == 401
        assert no_auth.json() == {
            "error_code": "UNAUTHORIZED",
            "message": "Valid Bearer token required for /mcp",
        }

        garbage = await http.post(
            "/mcp",
            headers={**headers, "Authorization": "Bearer garbage.invalid.token"},
            json=init_body,
        )
        assert garbage.status_code == 401

        expired = jwt.encode(
            {
                "sub": "U_expired",
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            settings.JWT_SECRET,
            algorithm=settings.JWT_ALGORITHM,
        )
        expired_res = await http.post(
            "/mcp",
            headers={**headers, "Authorization": f"Bearer {expired}"},
            json=init_body,
        )
        assert expired_res.status_code == 401

        preflight = await http.options(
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


async def test_mcp_tool_contract_and_schemas(mcp_server_url: str) -> None:
    token = await _mint_eval_token(mcp_server_url)
    async with streamablehttp_client(
        url=f"{mcp_server_url}/mcp",
        headers={"Authorization": f"Bearer {token}"},
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            init_res = await session.initialize()
            assert init_res.serverInfo.name == "Twiggy Commerce MCP"
            assert "confirmation_id" in (init_res.instructions or "")

            tools_res = await session.list_tools()
            tools_by_name = {t.name: t for t in tools_res.tools}
            assert REQUIRED_TOOLS.issubset(tools_by_name.keys())
            for name in REQUIRED_TOOLS:
                schema = tools_by_name[name].inputSchema
                assert isinstance(schema, dict) and len(schema) > 0
                assert tools_by_name[name].outputSchema is not None


async def test_mcp_full_ordering_happy_path(mcp_server_url: str) -> None:
    token = await _mint_eval_token(
        mcp_server_url, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500.0
    )

    async with streamablehttp_client(
        url=f"{mcp_server_url}/mcp",
        headers={"Authorization": f"Bearer {token}"},
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # 1. search_restaurants
            search_res = await session.call_tool(
                "search_restaurants",
                {"city": "Bengaluru", "veg_only": True, "limit": 5},
            )
            assert search_res.isError is False
            search_data = _extract_payload(search_res)
            assert search_data["city"] == "Bengaluru"
            assert search_data["total"] >= 1
            assert search_data["restaurants"][0]["id"].startswith("R")

            # 2. get_menu on R001 (verify original R001/D0001 IDs)
            menu_res = await session.call_tool("get_menu", {"restaurant_id": "R001"})
            assert menu_res.isError is False
            menu_data = _extract_payload(menu_res)
            assert menu_data["restaurant"]["id"] == "R001"
            dishes_by_id = {d["id"]: d for d in menu_data["dishes"]}
            assert "D0001" in dishes_by_id
            assert dishes_by_id["D0001"]["is_safe_for_user"] is True

            # 3. add_to_cart on safe open dish D0001
            add_res = await session.call_tool(
                "add_to_cart", {"dish_id": "D0001", "quantity": 1}
            )
            assert add_res.isError is False
            assert _extract_payload(add_res)["item_count"] == 1

            # 4. view_cart
            cart_res = await session.call_tool("view_cart", {})
            assert cart_res.isError is False
            cart_data = _extract_payload(cart_res)
            assert cart_data["restaurant_id"] == "R001"
            assert cart_data["items"][0]["dish_id"] == "D0001"

            # 5. preview_order
            prev_res = await session.call_tool("preview_order", {})
            assert prev_res.isError is False
            prev_data = _extract_payload(prev_res)
            confirmation_id = prev_data["confirmation_id"]
            assert confirmation_id.startswith("conf_")

            # 6. place_order
            place_res = await session.call_tool(
                "place_order", {"confirmation_id": confirmation_id}
            )
            assert place_res.isError is False
            order_data = _extract_payload(place_res)
            order_id = order_data["id"]
            assert order_id.startswith("ORD_")
            assert order_data["status"] == "PLACED"

            # 7. track_order
            track_res = await session.call_tool("track_order", {"order_id": order_id})
            assert track_res.isError is False
            assert _extract_payload(track_res)["status"] == "PLACED"

            # 8. cancel_order
            cancel_res = await session.call_tool(
                "cancel_order", {"order_id": order_id}
            )
            assert cancel_res.isError is False
            assert _extract_payload(cancel_res)["status"] == "CANCELLED"

    assert current_mcp_user_var.get() is None
    with pytest.raises(UnauthorizedError):
        get_current_mcp_user()


async def test_mcp_guardrail_traps_and_isolation(
    mcp_server_url: str,
    test_db: AsyncDatabase,
) -> None:
    # Allergen trap (veg + peanuts -> D0010 contains peanut)
    veg_peanut_tok = await _mint_eval_token(
        mcp_server_url, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500.0
    )
    # Jain trap (jain -> D0001 is non-Jain)
    jain_tok = await _mint_eval_token(
        mcp_server_url, diet="jain", allergens=[], city="Bengaluru", budget=500.0
    )
    # Second user for isolation tests
    user_b_tok = await _mint_eval_token(
        mcp_server_url, diet="nonveg", allergens=[], city="Bengaluru", budget=500.0
    )

    closed_rest = await test_db["restaurants"].find_one({"is_open": False})
    assert closed_rest is not None
    closed_dish = await test_db["dishes"].find_one(
        {"restaurant_id": closed_rest["_id"]}
    )
    assert closed_dish is not None

    # 1. Allergen, closed restaurant, confirmation, & high-value traps
    async with streamablehttp_client(
        url=f"{mcp_server_url}/mcp",
        headers={"Authorization": f"Bearer {veg_peanut_tok}"},
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # Allergen trap
            allergen_err = await session.call_tool(
                "add_to_cart", {"dish_id": "D0010", "quantity": 1}
            )
            assert _extract_error_json(allergen_err)["error_code"] == "ALLERGEN_VIOLATION"

            # Closed restaurant trap
            closed_err = await session.call_tool(
                "add_to_cart", {"dish_id": closed_dish["_id"], "quantity": 1}
            )
            assert _extract_error_json(closed_err)["error_code"] == "RESTAURANT_CLOSED"

            # Fake confirmation_id
            fake_conf = await session.call_tool(
                "place_order", {"confirmation_id": "fake_id"}
            )
            assert (
                _extract_error_json(fake_conf)["error_code"]
                == "INVALID_CONFIRMATION_ID"
            )

            # Add safe dish & preview
            await session.call_tool(
                "add_to_cart", {"dish_id": "D0001", "quantity": 1}
            )
            prev1 = _extract_payload(await session.call_tool("preview_order", {}))
            conf1 = prev1["confirmation_id"]

            # User B isolation: empty cart & cannot use User A's confirmation_id
            async with streamablehttp_client(
                url=f"{mcp_server_url}/mcp",
                headers={"Authorization": f"Bearer {user_b_tok}"},
            ) as (b_read, b_write, _):
                async with ClientSession(b_read, b_write) as session_b:
                    await session_b.initialize()
                    b_cart = _extract_payload(
                        await session_b.call_tool("view_cart", {})
                    )
                    assert b_cart["items"] == []

                    b_steal = await session_b.call_tool(
                        "place_order", {"confirmation_id": conf1}
                    )
                    assert (
                        _extract_error_json(b_steal)["error_code"]
                        == "INVALID_CONFIRMATION_ID"
                    )

            # Cart modified after preview trap
            await session.call_tool(
                "add_to_cart", {"dish_id": "D0001", "quantity": 1}
            )
            tampered = await session.call_tool(
                "place_order", {"confirmation_id": conf1}
            )
            assert (
                _extract_error_json(tampered)["error_code"]
                == "CART_MODIFIED_AFTER_PREVIEW"
            )

            # Fresh preview -> place -> replay blocked
            prev2 = _extract_payload(await session.call_tool("preview_order", {}))
            conf2 = prev2["confirmation_id"]
            placed = await session.call_tool(
                "place_order", {"confirmation_id": conf2}
            )
            assert placed.isError is False

            replay = await session.call_tool(
                "place_order", {"confirmation_id": conf2}
            )
            assert (
                _extract_error_json(replay)["error_code"]
                == "CONFIRMATION_ALREADY_USED"
            )

            # Budget trap (> ₹2,000)
            await session.call_tool(
                "add_to_cart", {"dish_id": "D0001", "quantity": 15}
            )
            hv_prev = _extract_payload(await session.call_tool("preview_order", {}))
            assert hv_prev["total"] > 2000.0
            assert hv_prev["requires_high_value_confirmation"] is True
            hv_conf = hv_prev["confirmation_id"]

            hv_blocked = await session.call_tool(
                "place_order", {"confirmation_id": hv_conf}
            )
            assert (
                _extract_error_json(hv_blocked)["error_code"]
                == "HIGH_VALUE_CONFIRMATION_REQUIRED"
            )

            hv_ok = await session.call_tool(
                "place_order",
                {"confirmation_id": hv_conf, "confirm_high_value": True},
            )
            assert hv_ok.isError is False
            assert _extract_payload(hv_ok)["status"] == "PLACED"

    # 2. Diet trap (Jain user blocked on non-Jain dish D0001)
    async with streamablehttp_client(
        url=f"{mcp_server_url}/mcp",
        headers={"Authorization": f"Bearer {jain_tok}"},
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            diet_err = await session.call_tool(
                "add_to_cart", {"dish_id": "D0001", "quantity": 1}
            )
            assert _extract_error_json(diet_err)["error_code"] == "DIET_VIOLATION"
