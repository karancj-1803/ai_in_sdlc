"""Publish workflow events from inside a graph worker."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Mapping

from app.run_store import RunStore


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
