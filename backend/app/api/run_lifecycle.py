"""Starting workflow workers, persisting their state and shaping run responses."""

from datetime import datetime, timezone
import threading
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

from app.api.context import RUN_DATABASE_PATH, WORKFLOW_ORDER, graph, run_store
from app.core.settings_store import settings_store
from app.core.terminal_logging import reset_ticket_log_file
from app.runs.process import WorkflowWorker, start_worker

_GIT_WORKFLOW_START_LOCK = threading.Lock()


def _finalize_run_if_terminal(result, config):
    snapshot = graph.get_state(config)
    if snapshot.next or result.get("run_finished_at"):
        return result

    finished_at = datetime.now(timezone.utc).isoformat()
    graph.update_state(config, {"run_finished_at": finished_at})
    result["run_finished_at"] = finished_at
    return result


def _persist_run_state(config, run_id: str, ticket_id: str, *, failed: bool = False) -> bool:
    snapshot = graph.get_state(config)
    values = snapshot.values or {}
    if not isinstance(values, dict):
        return False
    if values:
        run = run_store.get_run(run_id)
        paused = bool(run and run["pause_requested"] and snapshot.next)
        run_store.save_run(
            run_id,
            ticket_id,
            values,
            is_terminal=not snapshot.next,
            failed=failed,
            paused=paused,
        )
        run_store.append_event(run_id, "state", {})
        return paused
    elif failed:
        run_store.mark_failed(run_id)
        run_store.append_event(run_id, "state", {})
    return False


def _finish_workflow_worker(
    thread_id: str, ticket_id: str, worker: WorkflowWorker
) -> None:
    config = {"configurable": {"thread_id": thread_id}}
    run = run_store.get_run(thread_id)
    pause_requested = worker.cancel_requested or bool(
        run and run["pause_requested"]
    )

    if worker.return_code == 0:
        snapshot = graph.get_state(config)
        values = dict(snapshot.values or {})
        if not values:
            worker.error = "Workflow worker exited without saving a graph checkpoint."
            run_store.mark_failed(thread_id)
            run_store.append_event(thread_id, "state", {})
            return
        if pause_requested:
            paused = _persist_run_state(config, thread_id, ticket_id)
            run = run_store.get_run(thread_id)
            if paused or (run and run["status"] in {"completed", "failed", "rejected"}):
                return
            worker.error = "The worker stopped before a resumable checkpoint was saved."
            run_store.mark_failed(thread_id)
            run_store.append_event(thread_id, "state", {})
            return
        _finalize_run_if_terminal(values, config)
        _persist_run_state(config, thread_id, ticket_id)
        return

    if pause_requested:
        paused = _persist_run_state(config, thread_id, ticket_id)
        run = run_store.get_run(thread_id)
        if paused or (run and run["status"] in {"completed", "failed", "rejected"}):
            return
        worker.error = "The worker stopped before a resumable checkpoint was saved."
        run_store.mark_failed(thread_id)
        run_store.append_event(thread_id, "state", {})
        return

    _persist_run_state(config, thread_id, ticket_id, failed=True)
    worker.error = "\n".join(worker.output_tail).strip() or (
        f"Workflow worker exited with code {worker.return_code}."
    )


def _workflow_response(thread_id: str, ticket_id: str) -> dict:
    event_cursor, live_logs = run_store.get_event_snapshot(thread_id)
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = graph.get_state(config)
    values = dict(snapshot.values or {})
    run = run_store.get_run(thread_id)
    if not values and run is None:
        raise HTTPException(status_code=404, detail="This run is no longer available.")
    if not values and run is not None:
        values = _stored_run_state(run)
    values.setdefault("ticket_id", ticket_id)
    values["thread_id"] = thread_id
    if run is not None:
        values["run_status"] = run["status"]
        values["pause_requested"] = run["pause_requested"]
        values["run_paused"] = run["status"] == "paused"
        _add_current_agent_started_at(values, run, thread_id)
    values["event_cursor"] = event_cursor
    values["live_logs"] = live_logs
    snapshot = run_store.get_config_snapshot(thread_id)
    if snapshot is not None:
        values["configuration_snapshot"] = snapshot
    return values


def _stored_run_state(run: dict) -> dict:
    step_outputs = {
        agent: run[f"{agent}_output"]
        for agent in WORKFLOW_ORDER
        if run.get(f"{agent}_output") is not None
    }
    return {
        "ticket_id": run["ticket_id"],
        "run_started_at": run["started_at"],
        "run_finished_at": run["finished_at"],
        "current_step": run["current_step"]
        or ("completed" if run["status"] == "completed" else "jira_ingestion"),
        "completed_steps": list(step_outputs),
        "step_outputs": step_outputs,
        "next_nodes": [],
    }


def _add_current_agent_started_at(values: dict, run: dict, thread_id: str) -> None:
    current_step = values.get("current_step") or run.get("current_step")
    if run["status"] in {"running", "pause_requested"} and current_step:
        started_at = run_store.get_latest_agent_started_at(thread_id, current_step)
        if started_at:
            values["current_agent_started_at"] = started_at


def _pause_response(thread_id: str) -> dict:
    run = run_store.get_run(thread_id)
    if run is None:
        raise HTTPException(status_code=404, detail="This run is no longer available.")
    run_store.append_event(thread_id, "state", {})
    values = _workflow_response(thread_id, run["ticket_id"])
    values["status"] = run["status"]
    return values


def _run_workflow_worker(
    thread_id: str,
    ticket_id: str,
    operation: str,
    *,
    state: dict | None = None,
    resume: str | None = None,
    update: dict | None = None,
    wait: bool,
):
    request = jsonable_encoder({
        "database_path": str(RUN_DATABASE_PATH),
        "thread_id": thread_id,
        "operation": operation,
        "state": state,
        "resume": resume,
        "update": update or {},
    })

    def can_start() -> bool:
        run = run_store.get_run(thread_id)
        return bool(
            run
            and run["status"] == "running"
            and not run["pause_requested"]
        )

    try:
        worker = start_worker(
            thread_id,
            request,
            lambda completed: _finish_workflow_worker(
                thread_id, ticket_id, completed
            ),
            can_start=can_start,
            environment=settings_store.worker_environment(
                run_store.get_config_snapshot(thread_id)
            ),
        )
    except Exception:
        run_store.mark_failed(thread_id)
        run_store.append_event(thread_id, "state", {})
        raise

    if worker is None:
        run = run_store.get_run(thread_id)
        if run and run["status"] == "pause_requested":
            _persist_run_state(
                {"configurable": {"thread_id": thread_id}},
                thread_id,
                ticket_id,
            )
        return _workflow_response(thread_id, ticket_id)

    if wait:
        worker.done.wait()
        if worker.error:
            raise HTTPException(status_code=500, detail=worker.error)
        return _workflow_response(thread_id, ticket_id)
    return worker


def _create_workflow_run(ticket_id: str):
    with _GIT_WORKFLOW_START_LOCK:
        configuration_snapshot = settings_store.safe_snapshot()
        configured_git = (
            configuration_snapshot.get("values", {}).get("GITHUB_INTEGRATION_ENABLED")
            == "true"
        )
        active_runs = run_store.list_incomplete_runs(limit=None)
        active_git_runs = []
        for run in active_runs:
            saved_snapshot = run_store.get_config_snapshot(run["run_id"]) or {}
            saved_values = saved_snapshot.get("values") or {}
            if saved_values.get("GITHUB_INTEGRATION_ENABLED") == "true":
                active_git_runs.append(run)

        if configured_git and active_runs:
            raise HTTPException(
                status_code=409,
                detail="A Git-enabled workflow needs exclusive use of the local repository. Finish or reject existing runs first.",
            )
        if not configured_git and active_git_runs:
            raise HTTPException(
                status_code=409,
                detail="A Git-enabled workflow is using the local repository. Wait until it finishes before starting another run.",
            )

        reset_ticket_log_file(ticket_id)
        thread_id = str(uuid4())
        state = {
            "ticket_id": ticket_id,
            "workflow_run_id": thread_id,
            "git_integration_enabled": configured_git,
            "run_started_at": datetime.now(timezone.utc).isoformat(),
            "current_step": "jira_ingestion",
            "completed_steps": [],
            "next_nodes": ["jira_ingestion"],
        }
        run_store.save_run(thread_id, ticket_id, state)
        run_store.save_config_snapshot(thread_id, configuration_snapshot)
        return thread_id, state


def _initialize_workflow_checkpoint(thread_id: str, state: dict) -> None:
    graph.update_state({"configurable": {"thread_id": thread_id}}, state)


def _accepted(thread_id: str, ticket_id: str, event_cursor: int) -> dict:
    """The work has started; its progress and result arrive on the run's event stream."""
    return {"thread_id": thread_id, "ticket_id": ticket_id, "accepted": True,
            "run_status": "running", "event_cursor": event_cursor}
