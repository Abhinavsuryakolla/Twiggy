from functools import wraps
from typing import Any, Callable, Coroutine, Literal, NoReturn, ParamSpec, TypeVar

from pydantic import BaseModel

from app.core.exceptions import TwiggyError

P = ParamSpec("P")
R = TypeVar("R")


class MCPErrorPayload(BaseModel):
    """Structured error payload serialized into MCP tool error responses."""

    ok: Literal[False] = False
    error_code: str
    message: str
    details: dict[str, Any] | None = None


def raise_mcp_tool_error(exc: TwiggyError) -> NoReturn:
    """Convert a domain TwiggyError into a compact JSON ValueError for FastMCP."""
    payload = MCPErrorPayload(
        error_code=exc.error_code,
        message=exc.message,
        details=exc.details,
    )
    raise ValueError(payload.model_dump_json()) from exc


def mcp_tool_errors(
    fn: Callable[P, Coroutine[Any, Any, R]],
) -> Callable[P, Coroutine[Any, Any, R]]:
    """Wrap an async MCP tool so domain and unexpected errors serialize safely."""

    @wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await fn(*args, **kwargs)
        except TwiggyError as exc:
            raise_mcp_tool_error(exc)
        except ValueError:
            raise
        except Exception as exc:
            payload = MCPErrorPayload(
                error_code="INTERNAL_ERROR",
                message="An unexpected error occurred while executing the tool.",
            )
            raise ValueError(payload.model_dump_json()) from exc

    return wrapper
