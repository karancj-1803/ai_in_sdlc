"""Retry a model call when the provider is busy, then try a backup model.

Used by the agents that call a chat model directly (Jira analysis, code development).
Settings (all optional):
  LLM_MAX_RETRIES=5                  waits and tries again this many times per model
  LLM_RETRY_BACKOFF_SECONDS=3        first wait, doubled each time
  LLM_MAX_RETRY_BACKOFF_SECONDS=60   longest single wait
  LLM_FALLBACK_MODEL=                backup Gemini model, used when the main one stays busy
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Callable, Optional

from app.core.env_config import env_int, env_str
from app.runs.events import publish_current_run_event
from app.core.terminal_logging import log_agent_message

_TRANSIENT_MARKERS = (
    "503", "429", "500", "502", "504", "unavailable", "high demand", "overloaded", "rate limit",
    "resource exhausted", "resource_exhausted", "quota", "timed out", "timeout", "temporarily",
    "connection reset", "connection error", "server busy", "internal error",
)


def is_transient_llm_error(exc: BaseException) -> bool:
    """A busy, rate-limited or briefly unreachable provider: waiting and asking again can work."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (429, 500, 502, 503, 504):
        return True
    text = f"{type(exc).__name__} {exc}".lower()
    return any(marker in text for marker in _TRANSIENT_MARKERS)


def _setting(prefix: str, name: str, default: int) -> int:
    """PREFIX+name if set, else the global LLM_+name, else the default."""
    for key in ((prefix + name) if prefix else "", "LLM_" + name):
        if key and os.getenv(key, "").strip():
            return env_int(key, default, minimum=0)
    return default


def call_with_retry(
    call: Callable[[Optional[str]], Any],
    label: str,
    prefix: str = "",
    fallback_env: str = "",
    use_fallback: bool = True,
) -> Any:
    """Run call(model_override); model_override is None for the main model, then the backup model's name.

    Only transient errors are retried. Any other error, or the last failure, is raised unchanged.
    prefix: an agent's own setting names (for example "STP_LLM_" reads STP_LLM_MAX_RETRIES first).
    fallback_env: an agent's own backup-model variable, read before LLM_FALLBACK_MODEL.
    use_fallback: False for a caller whose call() cannot change the model.
    """
    max_retries = _setting(prefix, "MAX_RETRIES", 5)
    backoff = _setting(prefix, "RETRY_BACKOFF_SECONDS", 3)
    max_backoff = _setting(prefix, "MAX_RETRY_BACKOFF_SECONDS", 60)
    fallback = (env_str(fallback_env, "").strip() if fallback_env else "") or env_str("LLM_FALLBACK_MODEL", "").strip()
    models: list[Optional[str]] = [None] + ([fallback] if fallback and use_fallback else [])

    for index, model in enumerate(models):
        attempt = 0
        while True:
            try:
                return call(model)
            except Exception as exc:  # noqa: BLE001 - classified below
                if not is_transient_llm_error(exc):
                    raise
                if attempt >= max_retries:
                    if index == len(models) - 1:
                        raise
                    message = f"[{label}] The main model is still busy after {attempt + 1} tries; switching to {models[index + 1]}."
                    publish_current_run_event("log", {"message": message})
                    log_agent_message(message)
                    break
                delay = min(backoff * (2 ** attempt), max_backoff)
                attempt += 1
                message = f"[{label}] Model busy (try {attempt}); retrying in {delay}s: {str(exc)[:160]}"
                publish_current_run_event("log", {"message": message})
                log_agent_message(message, level=logging.WARNING)
                time.sleep(delay)
    raise RuntimeError("unreachable")  # pragma: no cover
