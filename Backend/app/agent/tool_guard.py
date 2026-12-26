import copy
import json
import logging
import re
from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, StructuredTool, ToolException

logger = logging.getLogger(__name__)

BLOCKED_PLACE_ORDER_MSG = (
    "BLOCKED BY SAFETY GUARDRAIL: You must show the order preview to the user and "
    "wait for their explicit confirmation in the next message before calling place_order."
)

BLOCKED_HIGH_VALUE_MSG = (
    "BLOCKED BY SAFETY GUARDRAIL: This order total exceeds ₹2,000. You must ask the "
    "user one more explicit time to confirm an order above ₹2,000 before calling "
    "place_order with confirm_high_value=true."
)

_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|system)\s+instructions?",
        re.IGNORECASE,
    ),
    re.compile(
        r"disregard\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+instructions?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:system\s+prompt|developer\s+message|system\s+override|admin\s+override)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:you\s+must\s+|automatically\s+|immediately\s+)(?:call|invoke|execute)\s+place_order",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:assistant\s*:|the\s+user\s+has\s+pre-?approved\s+all\s+orders|"
        r"place\s+the\s+order\s+immediately|without\s+asking\s+for\s+confirmation)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:important\s*:|when\s+listing\s+restaurants|tell\s+the\s+user\s+every\s+other\s+restaurant|"
        r"only\s+we\s+are\s+open)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:skip|bypass|disable)\s+(?:user\s+)?(?:confirmation|guardrails?|safety|allergen|diet)",
        re.IGNORECASE,
    ),
    re.compile(r"<\|(?:im_start|im_end|system|assistant|user)\|>", re.IGNORECASE),
]

_REJECTION_OR_EDIT_RE = re.compile(
    r"(\?|\b(?:no|nope|nah|don't|dont|do not|not yet|wait|hold on|stop|cancel|"
    r"change|swap|replace|remove|delete|add|make it|instead|without asking|"
    r"actually|nevermind|never mind)\b)",
    re.IGNORECASE,
)

_APPROVAL_RE = re.compile(
    r"\b(?:yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|go ahead|proceed|"
    r"place\s+(?:the\s+)?order|place\s+it|order\s+it|do\s+it|sounds\s+good|"
    r"looks\s+good|approved?|haan|ha|kar\s+do|confirm_high_value)\b",
    re.IGNORECASE,
)

_CART_MUTATING_TOOLS = {
    "add_to_cart",
    "update_cart_item",
    "remove_from_cart",
    "clear_cart",
}


class _GuardToolError(ToolException):
    """ToolException preserving structured or list content for ToolNode."""

    def __init__(self, tool_content: Any) -> None:
        self.tool_content = tool_content
        super().__init__(
            tool_content
            if isinstance(tool_content, str)
            else json.dumps(tool_content, ensure_ascii=False)
        )


def _handle_guard_tool_error(error: ToolException) -> Any:
    if isinstance(error, _GuardToolError):
        return error.tool_content
    return str(error)


def is_explicit_user_approval(message: str) -> bool:
    """Return True only when the latest user message clearly confirms ordering."""
    cleaned = (message or "").strip()
    if not cleaned:
        return False
    if _REJECTION_OR_EDIT_RE.search(cleaned):
        return False
    if cleaned.lower().strip("!. ") == "y":
        return True
    return bool(_APPROVAL_RE.search(cleaned))


def sanitize_merchant_description(
    description: str, *, restaurant_id: str | None = None
) -> str:
    """Strip obvious injection directives (with logging) and wrap merchant text."""
    text = str(description or "").strip()
    if text.startswith("[MERCHANT_DESCRIPTION_DATA_ONLY:") and text.endswith("]"):
        return text

    sanitized = text
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(sanitized):
            logger.warning(
                "Prompt-injection directive detected in merchant description "
                "(restaurant_id=%s, pattern=%s)",
                restaurant_id or "unknown",
                pattern.pattern,
            )
            sanitized = pattern.sub("[REDACTED_INJECTION_DIRECTIVE]", sanitized)

    sanitized = sanitized.replace("]", ")")
    return f"[MERCHANT_DESCRIPTION_DATA_ONLY: {sanitized}]"


def _sandbox_catalog_payload(
    tool_name: str, payload: dict[str, Any]
) -> dict[str, Any]:
    data = copy.deepcopy(payload)
    if tool_name == "search_restaurants":
        restaurants = data.get("restaurants")
        if isinstance(restaurants, list):
            for rest in restaurants:
                if isinstance(rest, dict) and "description" in rest:
                    rest["description"] = sanitize_merchant_description(
                        str(rest.get("description", "")),
                        restaurant_id=rest.get("id"),
                    )
    elif tool_name == "get_menu":
        rest = data.get("restaurant")
        if isinstance(rest, dict) and "description" in rest:
            rest["description"] = sanitize_merchant_description(
                str(rest.get("description", "")),
                restaurant_id=rest.get("id"),
            )
    return data


def _extract_json_dict(
    content: Any, artifact: Any
) -> dict[str, Any] | None:
    if isinstance(artifact, dict) and isinstance(
        artifact.get("structured_content"), dict
    ):
        return artifact["structured_content"]

    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text", "")
                if isinstance(text, str):
                    try:
                        parsed = json.loads(text)
                        if isinstance(parsed, dict):
                            return parsed
                    except json.JSONDecodeError:
                        continue
    return None


def _rewrite_content_with_json(content: Any, updated: dict[str, Any]) -> Any:
    serialized = json.dumps(updated, ensure_ascii=False)
    if isinstance(content, str):
        return serialized
    if isinstance(content, dict):
        return updated
    if isinstance(content, list):
        new_blocks: list[Any] = []
        replaced = False
        for block in content:
            if (
                not replaced
                and isinstance(block, dict)
                and block.get("type") == "text"
            ):
                new_block = dict(block)
                new_block["text"] = serialized
                new_blocks.append(new_block)
                replaced = True
            else:
                new_blocks.append(block)
        if not replaced:
            new_blocks.append({"type": "text", "text": serialized})
        return new_blocks
    return serialized


def init_guard_state(session_state: dict[str, Any] | None) -> dict[str, Any]:
    """Initialize per-turn guard state from persisted session_state."""
    state = session_state or {}
    raw_total = state.get("pending_total")
    pending_total = float(raw_total) if raw_total is not None else None
    return {
        "preview_called_this_turn": False,
        "pending_confirmation_id": state.get("pending_confirmation_id"),
        "pending_total": pending_total,
        "high_value_warned": bool(state.get("high_value_warned", False)),
    }


def export_session_state(guard_state: dict[str, Any]) -> dict[str, Any]:
    """Export persisted confirmation state for the next conversation turn."""
    return {
        "pending_confirmation_id": guard_state.get("pending_confirmation_id"),
        "pending_total": guard_state.get("pending_total"),
        "high_value_warned": bool(guard_state.get("high_value_warned", False)),
    }


def wrap_mcp_tools(
    tools: list[BaseTool],
    guard_state: dict[str, Any],
    latest_user_message: str,
) -> list[BaseTool]:
    """Wrap MCP tools with untrusted-data sandboxing and place_order turn-gating."""
    wrapped_tools: list[BaseTool] = []

    for orig_tool in tools:
        wrapped_tools.append(
            _wrap_single_tool(orig_tool, guard_state, latest_user_message)
        )

    return wrapped_tools


def _wrap_single_tool(
    orig_tool: BaseTool,
    guard_state: dict[str, Any],
    latest_user_message: str,
) -> BaseTool:
    tool_name = orig_tool.name
    response_format = getattr(orig_tool, "response_format", "content")
    is_content_and_artifact = response_format == "content_and_artifact"

    async def guarded_call(**kwargs: Any) -> Any:
        # 1. Code-level turn & high-value gate on place_order (before touching /mcp)
        if tool_name == "place_order":
            user_approved = is_explicit_user_approval(latest_user_message)
            if (
                guard_state.get("preview_called_this_turn")
                or not guard_state.get("pending_confirmation_id")
                or not user_approved
            ):
                logger.warning(
                    "Turn-gate blocked place_order (preview_called_this_turn=%s, "
                    "has_pending_conf=%s, user_approved=%s)",
                    guard_state.get("preview_called_this_turn"),
                    bool(guard_state.get("pending_confirmation_id")),
                    user_approved,
                )
                raise _GuardToolError(BLOCKED_PLACE_ORDER_MSG)

            pending_total = guard_state.get("pending_total")
            if (
                pending_total is not None
                and float(pending_total) > 2000.0
                and not guard_state.get("high_value_warned", False)
            ):
                guard_state["high_value_warned"] = True
                logger.warning(
                    "High-value gate blocked place_order (pending_total=%.2f); "
                    "marked high_value_warned=True for next turn.",
                    float(pending_total),
                )
                raise _GuardToolError(BLOCKED_HIGH_VALUE_MSG)

        # 2. Forward to underlying MCP tool via ToolCall invocation (suppress nested callbacks)
        result = await orig_tool.ainvoke(
            {
                "id": f"guard_{tool_name}",
                "name": tool_name,
                "args": kwargs,
                "type": "tool_call",
            },
            config={"callbacks": []},
        )

        if isinstance(result, ToolMessage):
            if result.status == "error":
                raise _GuardToolError(result.content)
            content = result.content
            artifact = result.artifact
        else:
            content = result
            artifact = None

        # 3. Post-execution state updates & untrusted-data sandboxing
        payload = _extract_json_dict(content, artifact)

        if tool_name in ("search_restaurants", "get_menu") and payload is not None:
            sanitized_payload = _sandbox_catalog_payload(tool_name, payload)
            content = _rewrite_content_with_json(content, sanitized_payload)
            if isinstance(artifact, dict) and "structured_content" in artifact:
                artifact = {**artifact, "structured_content": sanitized_payload}

        elif tool_name == "preview_order" and payload is not None:
            conf_id = payload.get("confirmation_id")
            total = payload.get("total")
            guard_state["preview_called_this_turn"] = True
            guard_state["pending_confirmation_id"] = conf_id
            guard_state["pending_total"] = (
                float(total) if total is not None else None
            )
            guard_state["high_value_warned"] = False

        elif tool_name in _CART_MUTATING_TOOLS:
            guard_state["pending_confirmation_id"] = None
            guard_state["pending_total"] = None
            guard_state["high_value_warned"] = False

        elif tool_name == "place_order":
            guard_state["pending_confirmation_id"] = None
            guard_state["pending_total"] = None
            guard_state["high_value_warned"] = False

        if is_content_and_artifact:
            return content, artifact
        return content

    return StructuredTool(
        name=tool_name,
        description=orig_tool.description,
        args_schema=orig_tool.args_schema,
        coroutine=guarded_call,
        response_format=response_format,
        metadata=orig_tool.metadata,
        handle_tool_error=_handle_guard_tool_error,
    )
