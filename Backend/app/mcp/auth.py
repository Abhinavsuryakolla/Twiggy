from contextvars import ContextVar
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.exceptions import UnauthorizedError
from app.core.security import decode_access_token
from app.db.mongo import get_db

current_mcp_user_var: ContextVar[dict[str, Any] | None] = ContextVar(
    "current_mcp_user", default=None
)


def get_current_mcp_user() -> dict[str, Any]:
    """Return the authenticated user document bound to the current MCP request."""
    user = current_mcp_user_var.get()
    if user is None:
        raise UnauthorizedError("Valid Bearer token required for /mcp")
    return user


def _unauthorized_response() -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={
            "error_code": "UNAUTHORIZED",
            "message": "Valid Bearer token required for /mcp",
        },
    )


def _extract_bearer_token(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name.lower() == b"authorization":
            header_val = value.decode("latin-1").strip()
            scheme, sep, token = header_val.partition(" ")
            token = token.strip()
            if scheme.lower() == "bearer" and sep and token:
                return token
            return None
    return None


class MCPBearerAuthMiddleware:
    """ASGI middleware enforcing Bearer JWT auth on /mcp requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if not path.startswith("/mcp"):
            await self.app(scope, receive, send)
            return

        if scope.get("method", "").upper() == "OPTIONS":
            await self.app(scope, receive, send)
            return

        raw_token = _extract_bearer_token(scope)
        if not raw_token:
            await _unauthorized_response()(scope, receive, send)
            return

        try:
            user_id = decode_access_token(raw_token)
        except UnauthorizedError:
            await _unauthorized_response()(scope, receive, send)
            return

        user_doc = await get_db()["users"].find_one({"_id": user_id})
        if user_doc is None:
            await _unauthorized_response()(scope, receive, send)
            return

        ctx_token = current_mcp_user_var.set(user_doc)
        try:
            await self.app(scope, receive, send)
        finally:
            current_mcp_user_var.reset(ctx_token)

