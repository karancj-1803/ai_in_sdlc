"""Starting a workflow for a ticket."""

from fastapi import APIRouter

from app.api.context import run_store
from app.api.run_lifecycle import (
    _create_workflow_run,
    _initialize_workflow_checkpoint,
    _persist_run_state,
    _run_workflow_worker,
)

router = APIRouter()


@router.get("/api/v1/{ticket_id}")
def run_agentic_workflow(ticket_id: str):
    thread_id, state = _create_workflow_run(ticket_id)
    try:
        _initialize_workflow_checkpoint(thread_id, state)
        result = _run_workflow_worker(
            thread_id, ticket_id, "continue", wait=True
        )
    except Exception:
        _persist_run_state(
            {"configurable": {"thread_id": thread_id}},
            thread_id,
            ticket_id,
            failed=True,
        )
        raise
    return result


@router.post("/api/v1/start/{ticket_id}")
def start_workflow_run(ticket_id: str):
    thread_id, state = _create_workflow_run(ticket_id)
    try:
        _initialize_workflow_checkpoint(thread_id, state)
        _run_workflow_worker(thread_id, ticket_id, "continue", wait=False)
    except Exception:
        _persist_run_state(
            {"configurable": {"thread_id": thread_id}},
            thread_id,
            ticket_id,
            failed=True,
        )
        raise
    run = run_store.get_run(thread_id)
    event_cursor, live_logs = run_store.get_event_snapshot(thread_id)
    return {
        **state,
        "thread_id": thread_id,
        "run_status": run["status"] if run else "running",
        "event_cursor": event_cursor,
        "live_logs": live_logs,
        "configuration_snapshot": run_store.get_config_snapshot(thread_id),
    }
