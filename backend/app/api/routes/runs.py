"""Saved runs: list, read, delete, stream events, pause and resume."""

import asyncio
import json
import threading

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.context import WORKFLOW_ORDER, checkpointer, graph, run_store
from app.api.run_lifecycle import (
    _add_current_agent_started_at,
    _pause_response,
    _persist_run_state,
    _run_workflow_worker,
    _stored_run_state,
    _workflow_response,
)
from app.api.schemas import GitHubActionRequest
from app.github_integration import (
    GitHubIntegrationError,
    GitHubMergeConflictError,
    run_github_action,
)
from app.runs.process import _WORKERS_LOCK, cancel_worker, get_worker

router = APIRouter()
_GITHUB_ACTION_LOCK = threading.Lock()


@router.get("/api/v1/runs")
def list_workflow_runs(all_runs: bool = False):
    limit = None if all_runs else 3
    runs = run_store.list_incomplete_runs(limit)
    total = run_store.count_incomplete_runs()
    return {"runs": runs, "total": total, "has_more": len(runs) < total}


@router.get("/api/v1/runs/history")
def list_workflow_run_history():
    runs = run_store.list_runs()
    return {"runs": runs, "total": len(runs)}


@router.get("/api/v1/runs/{thread_id}")
def get_workflow_run(thread_id: str):
    """Read-only: the current state of a run, so a reloaded page can resume it."""
    event_cursor, live_logs = run_store.get_event_snapshot(thread_id)
    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    values = dict(snapshot.values or {})
    run = run_store.get_run(thread_id)
    if not values:
        if run is None:
            raise HTTPException(status_code=404, detail="This run is no longer available.")
        values = _stored_run_state(run)
    values["thread_id"] = thread_id
    if run is not None:
        values["run_status"] = run["status"]
        values["pause_requested"] = run["pause_requested"]
        values["run_paused"] = run["status"] == "paused"
        _add_current_agent_started_at(values, run, thread_id)
    values["event_cursor"] = event_cursor
    values["live_logs"] = live_logs
    config_snapshot = run_store.get_config_snapshot(thread_id)
    if config_snapshot is not None:
        values["configuration_snapshot"] = config_snapshot
    return values


@router.delete("/api/v1/runs/{thread_id}")
def delete_workflow_run(thread_id: str):
    if run_store.get_run(thread_id) is None:
        raise HTTPException(status_code=404, detail="This run is no longer available.")

    worker = get_worker(thread_id)
    if worker and not worker.done.is_set():
        cancel_worker(thread_id)
        worker.done.wait()

    checkpointer.delete_thread(thread_id)
    if not run_store.delete_run(thread_id):
        raise HTTPException(status_code=404, detail="This run is no longer available.")
    return {"deleted": True, "run_id": thread_id}


def _sse_frame(event_id: int, event_type: str, payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)
    return f"id: {event_id}\nevent: {event_type}\ndata: {data}\n\n"


@router.get("/api/v1/runs/{thread_id}/events")
async def stream_workflow_run_events(
    thread_id: str,
    request: Request,
    after_id: int = 0,
):
    """Stream run-state and user-facing log events, replaying from the last event ID."""
    run = run_store.get_run(thread_id)
    if run is None:
        raise HTTPException(status_code=404, detail="This run is no longer available.")

    last_event_id = request.headers.get("last-event-id")
    if last_event_id is not None:
        try:
            after_id = int(last_event_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid event cursor.") from exc
    if after_id < 0:
        raise HTTPException(status_code=400, detail="Invalid event cursor.")

    async def event_stream():
        cursor = after_id
        while not await request.is_disconnected():
            events = run_store.get_events_after(thread_id, cursor)
            if events:
                for event in events:
                    cursor = event["event_id"]
                    payload = event["payload"]
                    event_type = event["event_type"]
                    if event_type == "state":
                        payload = _workflow_response(thread_id, run["ticket_id"])
                    elif event_type == "agent_started":
                        state = _workflow_response(thread_id, run["ticket_id"])
                        state["current_step"] = payload["agent"]
                        state["current_agent_started_at"] = payload.get("started_at")
                        state["pending_approval"] = None
                        state["pending_retry"] = None
                        state["run_status"] = "running"
                        payload = {**payload, "state": state}

                    if event_type in {"log", "agent_started"}:
                        payload = {**payload, "created_at": event["created_at"]}

                    yield _sse_frame(cursor, event_type, payload)

                    if event_type == "state" and payload.get("run_status") not in {
                        "running",
                        "pause_requested",
                    }:
                        return
                continue

            current_run = run_store.get_run(thread_id)
            if current_run and current_run["status"] not in {
                "running",
                "pause_requested",
            }:
                yield _sse_frame(
                    cursor,
                    "state",
                    _workflow_response(thread_id, current_run["ticket_id"]),
                )
                return

            yield ": keep-alive\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/api/v1/runs/{thread_id}/github-action")
def run_workflow_github_action(thread_id: str, req: GitHubActionRequest):
    if not _GITHUB_ACTION_LOCK.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail="Another GitHub publishing action is already in progress.",
        )
    try:
        run = run_store.get_run(thread_id)
        if run is None:
            raise HTTPException(status_code=404, detail="This run is no longer available.")
        if run.get("status") not in {"awaiting_approval", "paused"}:
            raise HTTPException(
                status_code=409,
                detail="GitHub publishing actions are only available while the run awaits closure approval.",
            )

        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        state = dict(snapshot.values or {})
        if (
            snapshot.next != ("human_approval",)
            or state.get("pending_approval") != "jira_closure"
        ):
            raise HTTPException(
                status_code=409,
                detail="GitHub publishing actions are only available at Jira Closure approval.",
            )
        if state.get("ticket_id") != run.get("ticket_id"):
            raise HTTPException(status_code=409, detail="This run belongs to a different ticket.")

        try:
            result = run_github_action(req.action, state)
        except GitHubMergeConflictError as exc:
            git_publish = dict(state.get("git_publish") or {})
            git_publish["merge_conflicts"] = exc.conflicts
            git_publish["merge_error"] = str(exc)
            graph.update_state(config, {"git_publish": git_publish})
            _persist_run_state(config, thread_id, run["ticket_id"])
            raise HTTPException(
                status_code=409,
                detail={"message": str(exc), "conflicts": exc.conflicts},
            ) from exc
        except GitHubIntegrationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        git_publish = dict(state.get("git_publish") or {})
        git_publish.pop("merge_conflicts", None)
        git_publish.pop("merge_error", None)
        actions = dict(git_publish.get("actions") or {})
        actions[req.action] = result
        git_publish["actions"] = actions
        if req.action == "commit":
            git_publish["commit_sha"] = result["sha"]
        elif req.action == "push":
            git_publish["pushed"] = True
        elif req.action == "create_pr":
            git_publish["pull_request_url"] = result["url"]
            git_publish["pull_request_number"] = result["number"]
        elif req.action == "merge":
            git_publish["merged"] = True

        graph.update_state(config, {"git_publish": git_publish})
        _persist_run_state(config, thread_id, run["ticket_id"])
        return _workflow_response(thread_id, run["ticket_id"])
    finally:
        _GITHUB_ACTION_LOCK.release()


@router.post("/api/v1/runs/{thread_id}/pause", status_code=202)
def pause_workflow_run(thread_id: str):
    run = run_store.get_run(thread_id)
    if run is None:
        raise HTTPException(status_code=404, detail="This run is no longer available.")
    if run["status"] == "paused":
        return _pause_response(thread_id)

    with _WORKERS_LOCK:
        worker = get_worker(thread_id)
        if worker and not worker.done.is_set():
            status = run_store.pause_run(thread_id)
            if status is None:
                raise HTTPException(
                    status_code=409, detail="The workflow is no longer running."
                )
            cancel_worker(thread_id)
        else:
            worker = None
            snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
            values = snapshot.values or {}
            at_approval_checkpoint = (
                snapshot.next == ("human_approval",)
                and bool(values.get("pending_approval") or values.get("pending_retry"))
            )
            status = run_store.pause_run(
                thread_id, at_checkpoint=at_approval_checkpoint
            )

    if status is None:
        run = run_store.get_run(thread_id)
        if run is None:
            raise HTTPException(status_code=404, detail="This run is no longer available.")
        raise HTTPException(status_code=409, detail="The workflow is no longer running.")

    if worker:
        worker.done.wait()
        run = run_store.get_run(thread_id)
        if run and run["status"] in {"running", "pause_requested"}:
            _persist_run_state(
                {"configurable": {"thread_id": thread_id}},
                thread_id,
                run["ticket_id"],
            )
            run = run_store.get_run(thread_id)
        if run and run["status"] in {"paused", "completed", "failed", "rejected"}:
                return _pause_response(thread_id)
        raise HTTPException(
            status_code=500,
            detail="The agent stopped, but its checkpoint could not be saved.",
        )

    if status == "pause_requested":
        _persist_run_state(
            {"configurable": {"thread_id": thread_id}}, thread_id, run["ticket_id"]
        )
    return _pause_response(thread_id)


@router.post("/api/v1/runs/{thread_id}/resume")
def resume_workflow_run(thread_id: str):
    run = run_store.get_run(thread_id)
    if run is None:
        raise HTTPException(status_code=404, detail="This run is no longer available.")
    if run["status"] != "paused":
        raise HTTPException(status_code=409, detail="Only a paused workflow can be resumed.")

    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    values = dict(snapshot.values or {})
    if not values:
        raise HTTPException(status_code=409, detail="The saved workflow checkpoint is unavailable.")
    if snapshot.next == ("human_approval",) and values.get("pending_retry"):
        resumed_status = "paused_for_retry"
    elif snapshot.next == ("human_approval",) and values.get("pending_approval"):
        resumed_status = "awaiting_approval"
    elif len(snapshot.next) == 1 and snapshot.next[0] in WORKFLOW_ORDER:
        resumed_status = "running"
    else:
        raise HTTPException(
            status_code=409, detail="The saved workflow checkpoint is unavailable."
        )

    if not run_store.resume_run(thread_id, resumed_status):
        raise HTTPException(status_code=409, detail="This workflow is no longer paused.")
    run_store.append_event(thread_id, "state", {})
    if resumed_status == "running":
        _run_workflow_worker(thread_id, run["ticket_id"], "continue", wait=False)
    return _workflow_response(thread_id, run["ticket_id"])
