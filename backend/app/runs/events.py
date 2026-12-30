"""Publish workflow events from inside a graph worker."""

import logging
from datetime import datetime

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Mapping

from app.core.terminal_logging import log_agent_message
from app.runs.store import RunStore


_EVENT_CONTEXT: ContextVar[tuple[RunStore, str] | None] = ContextVar(
    "workflow_run_event_context", default=None
)


@contextmanager
def run_event_context(store: RunStore, run_id: str) -> Iterator[None]:
    token = _EVENT_CONTEXT.set((store, run_id))
    try:
        yield
    finally:
        _EVENT_CONTEXT.reset(token)


def publish_current_run_event(
    event_type: str, payload: Mapping[str, Any]
) -> int | None:
    context = _EVENT_CONTEXT.get()
    if context is None:
        return None
    store, run_id = context
    return store.append_event(run_id, event_type, payload)


def publish_progress(label: str, message: str) -> str:
    """Put one line in the run log now, and return it stamped for the agent's own log list."""
    line = f"[{label}] {message}"
    log_agent_message(line)
    try:
        publish_current_run_event("log", {"message": line})
    except Exception:  # noqa: BLE001 - a log line is never worth failing the agent for
        logging.getLogger(__name__).warning("Could not record a progress line", exc_info=True)
    return f"[{datetime.now():%H:%M:%S}] {line}"
