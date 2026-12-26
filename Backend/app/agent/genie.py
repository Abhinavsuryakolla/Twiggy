import json
import logging
import time
from collections.abc import AsyncIterator, Sequence
from typing import Annotated, Any, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.agent.llm import estimate_cost_usd, get_chat_model
from app.agent.prompts import build_system_prompt
from app.agent.tool_guard import (
    export_session_state,
    init_guard_state,
    wrap_mcp_tools,
)
from app.config import settings

logger = logging.getLogger(__name__)

DEFAULT_RECURSION_LIMIT = 15


class GenieGraphState(TypedDict):
    """LangGraph conversation state for a single Genie turn."""

    messages: Annotated[list[AnyMessage], add_messages]


def _get_user_id(user: Any) -> str | None:
    if isinstance(user, dict):
        uid = user.get("_id") or user.get("id")
        return str(uid) if uid else None
    uid = getattr(user, "id", None)
    return str(uid) if uid else None


def _normalize_messages(
    messages: Sequence[BaseMessage | dict[str, Any]],
) -> tuple[list[AnyMessage], str]:
    """Convert raw dict/BaseMessage history to LangChain messages and extract latest user text."""
    normalized: list[AnyMessage] = []
    latest_user_message = ""

    for msg in messages:
        if isinstance(msg, BaseMessage):
            normalized.append(msg)
            if isinstance(msg, HumanMessage):
                latest_user_message = _extract_text_from_content(msg.content)
            continue

        if isinstance(msg, dict):
            role = str(msg.get("role", "user")).strip().lower()
            content = msg.get("content", "")
            text_content = _extract_text_from_content(content)
            if role in ("user", "human"):
                normalized.append(HumanMessage(content=text_content))
                latest_user_message = text_content
            elif role in ("assistant", "ai"):
                normalized.append(AIMessage(content=text_content))
            elif role == "system":
                normalized.append(SystemMessage(content=text_content))
            else:
                normalized.append(HumanMessage(content=text_content))
                latest_user_message = text_content

    return normalized, latest_user_message


def _extract_text_from_content(content: Any) -> str:
    """Extract plain assistant/user text from string or LangChain content blocks."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                block_type = block.get("type")
                if block_type == "text" and isinstance(block.get("text"), str):
                    parts.append(block["text"])
        return "".join(parts)
    return str(content)


def _normalize_tool_output(output_obj: Any) -> Any:
    """Convert a ToolMessage or raw tool output into a JSON-friendly Python value."""
    if isinstance(output_obj, ToolMessage):
        is_err = output_obj.status == "error"
        artifact = output_obj.artifact
        if (
            not is_err
            and isinstance(artifact, dict)
            and artifact.get("structured_content") is not None
        ):
            return artifact["structured_content"]
        raw_content = output_obj.content
    else:
        raw_content = output_obj

    text = _extract_text_from_content(raw_content)
    if text:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    return raw_content


def _extract_token_usage(ai_message: Any) -> tuple[int, int]:
    """Extract (input_tokens, output_tokens) across Gemini and OpenAI-compatible adapters."""
    usage = getattr(ai_message, "usage_metadata", None)
    if isinstance(usage, dict):
        in_tok = usage.get("input_tokens") or usage.get("prompt_tokens") or 0
        out_tok = usage.get("output_tokens") or usage.get("completion_tokens") or 0
        return int(in_tok), int(out_tok)

    resp_meta = getattr(ai_message, "response_metadata", None) or {}
    token_usage = resp_meta.get("token_usage") or resp_meta.get("usage") or {}
    if isinstance(token_usage, dict):
        in_tok = token_usage.get("prompt_tokens") or token_usage.get("input_tokens") or 0
        out_tok = (
            token_usage.get("completion_tokens") or token_usage.get("output_tokens") or 0
        )
        return int(in_tok), int(out_tok)

    return 0, 0


async def _load_past_orders(
    db: AsyncDatabase | None, user: Any, limit: int = 5
) -> list[dict[str, Any]]:
    """Load the user's most recent orders for G2 preference memory."""
    if db is None:
        return []
    user_id = _get_user_id(user)
    if not user_id:
        return []

    try:
        return (
            await db["orders"]
            .find({"user_id": user_id})
            .sort("placed_at", DESCENDING)
            .limit(limit)
            .to_list(length=limit)
        )
    except Exception as exc:
        logger.warning("Failed to load past orders for user %s: %s", user_id, exc)
        return []


async def _load_guarded_mcp_tools(
    bearer_token: str,
    guard_state: dict[str, Any],
    latest_user_message: str,
) -> list[BaseTool]:
    """Connect to /mcp via Streamable HTTP and wrap loaded MCP tools with guardrails."""
    token = bearer_token.strip()
    auth_header = token if token.lower().startswith("bearer ") else f"Bearer {token}"

    client = MultiServerMCPClient(
        {
            "twiggy": {
                "transport": "streamable_http",
                "url": settings.resolved_mcp_url,
                "headers": {"Authorization": auth_header},
            }
        }
    )
    raw_tools = await client.get_tools()
    return wrap_mcp_tools(raw_tools, guard_state, latest_user_message)


def build_genie_graph(
    chat_model: Any,
    tools: list[BaseTool],
    system_prompt: str,
):
    """Compile the LangGraph agent <-> ToolNode loop for Genie."""
    model_with_tools = chat_model.bind_tools(tools)

    async def agent_node(state: GenieGraphState) -> dict[str, list[AnyMessage]]:
        prompt_messages: list[AnyMessage] = [
            SystemMessage(content=system_prompt),
            *state["messages"],
        ]
        response = await model_with_tools.ainvoke(prompt_messages)
        return {"messages": [response]}

    def route_after_agent(state: GenieGraphState) -> str:
        last_msg = state["messages"][-1]
        if getattr(last_msg, "tool_calls", None):
            return "tools"
        return END

    graph = StateGraph(GenieGraphState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", END: END},
    )
    graph.add_edge("tools", "agent")
    return graph.compile()


async def stream_genie_turn(
    db: AsyncDatabase | None,
    user: dict[str, Any],
    bearer_token: str,
    messages: Sequence[BaseMessage | dict[str, Any]],
    session_state: dict[str, Any] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run one conversational turn of Genie and yield structured streaming events."""
    start_time = time.perf_counter()
    guard_state = init_guard_state(session_state)
    lc_messages, latest_user_message = _normalize_messages(messages)

    past_orders = await _load_past_orders(db, user, limit=5)
    system_prompt = build_system_prompt(user, past_orders, guard_state)
    tools = await _load_guarded_mcp_tools(
        bearer_token, guard_state, latest_user_message
    )
    chat_model = get_chat_model()
    compiled_graph = build_genie_graph(chat_model, tools, system_prompt)

    assistant_chunks: list[str] = []
    tool_calls_log: list[dict[str, Any]] = []
    pending_tool_inputs: dict[str, Any] = {}
    seen_ai_msg_ids: set[str] = set()
    total_input_tokens = 0
    total_output_tokens = 0

    try:
        async for event in compiled_graph.astream_events(
            {"messages": lc_messages},
            config={"recursion_limit": DEFAULT_RECURSION_LIMIT},
            version="v2",
        ):
            kind = event.get("event")

            if kind == "on_chat_model_stream":
                chunk = event.get("data", {}).get("chunk")
                if chunk is not None:
                    delta = _extract_text_from_content(getattr(chunk, "content", None))
                    if delta:
                        assistant_chunks.append(delta)
                        yield {"type": "token", "content": delta}

            elif kind == "on_chat_model_end":
                output = event.get("data", {}).get("output")
                if output is not None:
                    msg_id = getattr(output, "id", None)
                    if msg_id:
                        seen_ai_msg_ids.add(str(msg_id))
                    in_tok, out_tok = _extract_token_usage(output)
                    total_input_tokens += in_tok
                    total_output_tokens += out_tok

                    # Fallback if a non-streaming model returned final text without stream chunks
                    if not assistant_chunks and not getattr(output, "tool_calls", None):
                        final_text = _extract_text_from_content(
                            getattr(output, "content", None)
                        )
                        if final_text:
                            assistant_chunks.append(final_text)
                            yield {"type": "token", "content": final_text}

            elif kind == "on_chain_end" and event.get("name") == "agent":
                # Fallback for custom/mock non-BaseChatModel runnables that bypass on_chat_model_end
                output = event.get("data", {}).get("output")
                if isinstance(output, dict):
                    for msg in output.get("messages", []):
                        msg_id = getattr(msg, "id", None)
                        if msg_id and str(msg_id) in seen_ai_msg_ids:
                            continue
                        if msg_id:
                            seen_ai_msg_ids.add(str(msg_id))
                        in_tok, out_tok = _extract_token_usage(msg)
                        total_input_tokens += in_tok
                        total_output_tokens += out_tok
                        if not assistant_chunks and not getattr(msg, "tool_calls", None):
                            final_text = _extract_text_from_content(
                                getattr(msg, "content", None)
                            )
                            if final_text:
                                assistant_chunks.append(final_text)
                                yield {"type": "token", "content": final_text}

            elif kind == "on_tool_start":
                run_id = str(event.get("run_id", ""))
                tool_name = str(event.get("name", ""))
                tool_args = event.get("data", {}).get("input")
                if not isinstance(tool_args, dict):
                    tool_args = {}
                pending_tool_inputs[run_id] = tool_args
                yield {"type": "tool_start", "tool": tool_name, "args": tool_args}

            elif kind == "on_tool_end":
                run_id = str(event.get("run_id", ""))
                tool_name = str(event.get("name", ""))
                tool_args = pending_tool_inputs.pop(run_id, {})
                output_obj = event.get("data", {}).get("output")
                is_error = getattr(output_obj, "status", "success") == "error"
                parsed_output = _normalize_tool_output(output_obj)

                tool_calls_log.append(
                    {
                        "tool": tool_name,
                        "args": tool_args,
                        "output": parsed_output,
                        "is_error": is_error,
                    }
                )
                yield {
                    "type": "tool_end",
                    "tool": tool_name,
                    "output": parsed_output,
                    "is_error": is_error,
                }

    except GraphRecursionError:
        logger.warning(
            "Genie hit recursion_limit=%d; returning fallback response.",
            DEFAULT_RECURSION_LIMIT,
        )
        fallback = (
            "I reached the maximum number of steps while processing this request. "
            "Could you clarify or narrow down what you'd like to order?"
        )
        if not assistant_chunks:
            assistant_chunks.append(fallback)
            yield {"type": "token", "content": fallback}

    latency_ms = int(round((time.perf_counter() - start_time) * 1000))
    assistant_text = "".join(assistant_chunks).strip()

    yield {
        "type": "turn_complete",
        "assistant_text": assistant_text,
        "tool_calls": tool_calls_log,
        "updated_session_state": export_session_state(guard_state),
        "metrics": {
            "input_tokens": total_input_tokens,
            "output_tokens": total_output_tokens,
            "latency_ms": latency_ms,
            "estimated_cost_usd": estimate_cost_usd(
                settings.LLM_MODEL, total_input_tokens, total_output_tokens
            ),
            "tool_call_count": len(tool_calls_log),
        },
    }


async def run_genie_turn(
    db: AsyncDatabase | None,
    user: dict[str, Any],
    bearer_token: str,
    messages: Sequence[BaseMessage | dict[str, Any]],
    session_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute one Genie turn and return the final turn_complete summary dict."""
    final_event: dict[str, Any] | None = None
    async for event in stream_genie_turn(
        db=db,
        user=user,
        bearer_token=bearer_token,
        messages=messages,
        session_state=session_state,
    ):
        if event.get("type") == "turn_complete":
            final_event = event

    if final_event is None:
        raise RuntimeError("stream_genie_turn finished without emitting turn_complete.")
    return final_event
