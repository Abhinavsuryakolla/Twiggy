from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import settings
from app.core.exceptions import UnauthorizedError
from app.main import app
from app.mcp.auth import current_mcp_user_var, get_current_mcp_user
from app.mcp.server import mcp


def _init_payload() -> dict:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
        },
    }


async def test_mcp_auth_cors_and_initialize(
    test_db: AsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.mcp.auth.get_db", lambda: test_db)
    monkeypatch.setattr("app.main.get_db", lambda: test_db)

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

            token_res = await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru"},
            )
            assert token_res.status_code == 200
            token = token_res.json()["token"]

            init_res = await client.post(
                "/mcp",
                headers={
                    "Origin": "http://localhost:5173",
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json, text/event-stream",
                },
                json=_init_payload(),
                follow_redirects=False,
            )
            assert init_res.status_code == 200
            assert "Mcp-Session-Id" in init_res.headers.get(
                "access-control-expose-headers", ""
            )

            body = init_res.json()
            assert body["jsonrpc"] == "2.0"
            assert body["id"] == 1
            assert body["result"]["serverInfo"]["name"] == "Twiggy Commerce MCP"
            assert "confirmation_id" in body["result"]["instructions"]
            assert current_mcp_user_var.get() is None

            with pytest.raises(UnauthorizedError):
                get_current_mcp_user()
