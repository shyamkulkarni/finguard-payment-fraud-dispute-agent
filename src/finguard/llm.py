"""LLM / embedding factories, token accounting and provider-error mapping."""

from __future__ import annotations

from typing import Any, Optional

from .config import Settings, get_api_key


def get_chat_model(settings: Settings, temperature: Optional[float] = None):
    from langchain_openai import ChatOpenAI
    timeout, retries = settings.llm_timeout_s, settings.max_retries
    if settings.fault == "llm_timeout":
        timeout, retries = 0.001, 0
    if settings.fault == "invalid_api_key":
        retries = 0
    return ChatOpenAI(model=settings.model, temperature=settings.temperature if temperature is None else temperature,
                      timeout=timeout, max_retries=retries, seed=settings.seed, api_key=get_api_key(settings))


def get_embeddings(settings: Settings):
    from langchain_openai import OpenAIEmbeddings
    return OpenAIEmbeddings(model=settings.embed_model, max_retries=settings.max_retries,
                            request_timeout=settings.llm_timeout_s, api_key=get_api_key(settings))


def classify_llm_error(exc: BaseException) -> str:
    """Map provider/network exceptions to a small, loggable vocabulary."""
    try:
        import openai
    except ImportError:  # pragma: no cover
        openai = None  # type: ignore
    from .errors import ConfigError, VectorStoreUnavailable
    if isinstance(exc, ConfigError):
        return "config_error"
    if isinstance(exc, VectorStoreUnavailable):
        return "vector_store_unavailable"
    if openai is not None:
        if isinstance(exc, openai.AuthenticationError):
            return "auth_error"
        if isinstance(exc, openai.APITimeoutError):
            return "timeout"
        if isinstance(exc, openai.RateLimitError):
            return "rate_limited"
        if isinstance(exc, openai.APIConnectionError):
            return "connection_error"
    name = type(exc).__name__.lower()
    if "timeout" in name:
        return "timeout"
    if "auth" in name:
        return "auth_error"
    return "unknown"


def usage_of(msg: Any) -> dict:
    um = getattr(msg, "usage_metadata", None) or {}
    return {"input_tokens": int(um.get("input_tokens", 0) or 0), "output_tokens": int(um.get("output_tokens", 0) or 0),
            "total_tokens": int(um.get("total_tokens", 0) or 0)}


def add_usage(total: dict, msg: Any) -> dict:
    u = usage_of(msg)
    for k, v in u.items():
        total[k] = total.get(k, 0) + v
    return total
