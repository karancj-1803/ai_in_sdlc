"""Compatibility exports for Code Analysis LLM helpers."""
from __future__ import annotations

from typing import Any

from app.llm.provider import (
    LLMConfigError,
    build_chat_model,
    get_provider,
)

__all__ = ["LLMConfigError", "build_llm", "get_provider", "response_text"]


def build_llm(temperature: float = 0.1) -> Any:
    """Build the Code Analysis model with its isolated API key."""
    return build_chat_model(
        temperature=temperature,
        credential_scope="code_analysis",
        timeout=120,
        max_retries=3,
    )


def response_text(response: Any) -> str:
    content = getattr(response, "content", response)
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return str(content or "")
