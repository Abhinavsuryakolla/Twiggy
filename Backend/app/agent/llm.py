from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from app.config import settings

# Pricing per 1M tokens in USD: (input_usd_per_1m, output_usd_per_1m)
MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1": (2.00, 8.00),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
    "mixtral-8x7b-32768": (0.24, 0.24),
    "deepseek-chat": (0.27, 1.10),
    "claude-3.5-sonnet": (3.00, 15.00),
}


def _lookup_model_pricing(model_name: str) -> tuple[float, float]:
    normalized = (model_name or "").strip().lower()
    if normalized.startswith("models/"):
        normalized = normalized[len("models/") :]

    if normalized in MODEL_PRICING_PER_1M_USD:
        return MODEL_PRICING_PER_1M_USD[normalized]

    # Handle OpenRouter-style "provider/model" identifiers
    short_name = normalized.split("/", 1)[-1]
    if short_name in MODEL_PRICING_PER_1M_USD:
        return MODEL_PRICING_PER_1M_USD[short_name]

    # Longest prefix/substring match (e.g., "gemini-2.5-flash-preview-05-20")
    for key in sorted(MODEL_PRICING_PER_1M_USD, key=len, reverse=True):
        if key in short_name or short_name in key:
            return MODEL_PRICING_PER_1M_USD[key]

    return (0.0, 0.0)


def estimate_cost_usd(
    model_name: str, input_tokens: int, output_tokens: int
) -> float:
    """Estimate request cost in USD from token counts and per-1M token pricing."""
    in_rate, out_rate = _lookup_model_pricing(model_name)
    safe_in = max(0, int(input_tokens))
    safe_out = max(0, int(output_tokens))
    cost = (safe_in * in_rate + safe_out * out_rate) / 1_000_000.0
    return round(cost, 8)


def get_chat_model(temperature: float = 0.2) -> BaseChatModel:
    """Build a streaming, tool-calling chat model based on settings.LLM_PROVIDER."""
    provider = settings.LLM_PROVIDER.strip().lower()
    model = settings.LLM_MODEL.strip()
    api_key = settings.LLM_API_KEY.strip()
    base_url = settings.LLM_BASE_URL.strip()

    if not api_key:
        raise ValueError(
            f"LLM_API_KEY must be set in .env for LLM_PROVIDER='{provider}'."
        )

    if provider == "gemini":
        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=api_key,
            temperature=temperature,
            streaming=True,
        )

    if provider == "openai":
        kwargs: dict[str, object] = {
            "model": model,
            "api_key": api_key,
            "temperature": temperature,
            "streaming": True,
            "stream_usage": True,
        }
        if base_url:
            kwargs["base_url"] = base_url
        return ChatOpenAI(**kwargs)

    if provider == "groq":
        return ChatOpenAI(
            model=model,
            api_key=api_key,
            base_url=base_url or "https://api.groq.com/openai/v1",
            temperature=temperature,
            streaming=True,
            stream_usage=True,
        )

    if provider == "openrouter":
        return ChatOpenAI(
            model=model,
            api_key=api_key,
            base_url=base_url or "https://openrouter.ai/api/v1",
            temperature=temperature,
            streaming=True,
            stream_usage=True,
        )

    raise ValueError(
        f"Unsupported LLM_PROVIDER '{provider}'. "
        "Expected one of: gemini, openai, groq, openrouter."
    )
