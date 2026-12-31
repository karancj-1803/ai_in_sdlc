import asyncio
import hashlib
import json
import os
import re
import sqlite3
import logging
import threading
from pathlib import Path
from typing import Dict, List, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from langgraph.checkpoint.sqlite import SqliteSaver
from uuid import uuid4
from datetime import datetime, timezone

from app.graph.workflow import build_sdlc_graph, normalize_human_decision
from app.run_store import RunStore
from app.run_process import (
    _WORKERS_LOCK,
    WorkflowWorker,
    cancel_worker,
    get_worker,
    start_worker,
)
from app.utils import (
    agent_terminal_context,
    configure_terminal_logging,
    log_agent_file,
    log_agent_terminal,
    reset_ticket_log_file,
)
from app.env_config import env_path, env_str
from app.settings_store import SettingsValidationError, settings_store
from app.workbook_preview import read_workbook
from app.report_preview import docx_blocks, docx_image
from app.agents.stp_execution_agent.stp_execution import artifacts_root

from app.agents.code_development import CodingAgent, PatchProposal
from app.agents.jira_closure import add_developer_notes
from app.jira_publish import JiraPublishError, publish_closure
from app.github_integration import GitHubIntegrationError, run_github_action
from app.approval_edits import (
    ApprovalEditError,
    apply_code_analysis_guidance,
    apply_code_development_edits,
    apply_stp_test_cases,
)

configure_terminal_logging()
logger = logging.getLogger(__name__)
_GIT_WORKFLOW_START_LOCK = threading.Lock()
_GIT_ACTION_LOCK = threading.Lock()

WORKFLOW_ORDER: List[str] = [
    "jira_ingestion",
    "jira_analysis",
    "code_analysis",
    "code_development",
    "code_review",
    "stp_preparation",
    "stp_execution",
    "jira_closure",
]

app = FastAPI(
    title="SDLC Workflow Orchestrator API",
    description="Multi-Agent SDLC Automation System with LangGraph & FastAPI",
    version="1.0.0",
)

def allowed_origins() -> List[str]:
    """Browser origins that may call the API: the local UI unless CORS_ALLOWED_ORIGINS overrides it."""
    configured = os.getenv("CORS_ALLOWED_ORIGINS", "")
    origins = [origin.strip() for origin in configured.split(",") if origin.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

RUN_DATABASE_PATH = env_path(
    "RUN_DATABASE_PATH",
    Path(__file__).resolve().parents[1] / "data" / "run_history.sqlite3",
)
run_store = RunStore(RUN_DATABASE_PATH)
_checkpointer_connection = sqlite3.connect(
    str(RUN_DATABASE_PATH), check_same_thread=False, timeout=30
)
_checkpointer_connection.execute("PRAGMA busy_timeout = 30000")
checkpointer = SqliteSaver(_checkpointer_connection)
checkpointer.setup()
graph = build_sdlc_graph(checkpointer=checkpointer, event_store=run_store)
ATTACHMENTS_DIR = (Path(__file__).resolve().parent / "attachments").resolve()
ATTACHMENTS_DIR.mkdir(exist_ok=True, parents=True)
app.mount(
    "/attachments", StaticFiles(directory=str(ATTACHMENTS_DIR)), name="attachments"
)

STP_OUTPUT_DIR = env_path("STP_OUTPUT_DIR", Path(__file__).resolve().parent / "agents" / "Output").resolve()
STP_OUTPUT_DIR.mkdir(exist_ok=True, parents=True)
app.mount(
    "/stp-output", StaticFiles(directory=str(STP_OUTPUT_DIR)), name="stp-output"
)


def _validated_stp_file(filename: str) -> Path:
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename or not safe_name.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only generated STP workbook files may be accessed here.")

    target_path = (STP_OUTPUT_DIR / safe_name).resolve()
    if not target_path.is_file() or not (target_path.parent == STP_OUTPUT_DIR or STP_OUTPUT_DIR in target_path.parents):
        raise HTTPException(status_code=404, detail="Workbook not found.")

    return target_path


@app.get("/stp-output/{filename}")
async def serve_stp_output(filename: str):
    target_path = _validated_stp_file(filename)
    return FileResponse(
        path=str(target_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=target_path.name,
        headers={"Content-Disposition": f'attachment; filename="{target_path.name}"'},
    )


@app.get("/stp-preview-data/{filename}")
def stp_workbook_data(filename: str):
    """The workbook's sheets as rows, for the in-app preview pop-up."""
    target_path = _validated_stp_file(filename)
    try:
        return read_workbook(target_path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="This workbook could not be read.") from exc


EXECUTION_REPORT_FILE = "Test_Execution_Report.docx"
_REPORT_TICKET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_REPORT_RUN = re.compile(r"^run_\d{8}_\d{6}$")


def _validated_execution_report(ticket_id: str, run_id: str) -> Path:
    """The report for one STP execution run, found by ticket and run folder name, never by a path."""
    if not _REPORT_TICKET.match(ticket_id) or not _REPORT_RUN.match(run_id):
        raise HTTPException(status_code=400, detail="Not a valid execution report location.")

    root = artifacts_root().resolve()
    target_path = (root / ticket_id / run_id / EXECUTION_REPORT_FILE).resolve()
    if root not in target_path.parents or not target_path.is_file():
        raise HTTPException(status_code=404, detail="Execution report not found.")

    return target_path


@app.get("/stp-execution-report/{ticket_id}/{run_id}/download")
def download_execution_report(ticket_id: str, run_id: str):
    target_path = _validated_execution_report(ticket_id, run_id)
    return FileResponse(
        path=str(target_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{ticket_id}_{run_id}_{EXECUTION_REPORT_FILE}",
    )


@app.get("/stp-execution-report/{ticket_id}/{run_id}/preview")
def preview_execution_report(ticket_id: str, run_id: str):
    """The report's text and tables as blocks, for the in-app preview pop-up."""
    target_path = _validated_execution_report(ticket_id, run_id)
    try:
        return docx_blocks(target_path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="This report could not be read.") from exc


@app.get("/stp-execution-report/{ticket_id}/{run_id}/image/{index}")
def execution_report_image(ticket_id: str, run_id: str, index: int):
    """One screenshot from the report; a finished run's report never changes, so browsers may keep it."""
    target_path = _validated_execution_report(ticket_id, run_id)
    try:
        found = docx_image(target_path, index) if index >= 0 else None
    except Exception as exc:
        raise HTTPException(status_code=422, detail="This report could not be read.") from exc
    if found is None:
        raise HTTPException(status_code=404, detail="Screenshot not found.")
    content, content_type = found
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "public, max-age=3600"})


@app.get("/stp-preview/{filename}")
async def preview_stp_output(filename: str):
    target_path = _validated_stp_file(filename)
    file_url = f"{env_str('PUBLIC_BACKEND_URL', 'http://127.0.0.1:8000').rstrip('/')}/stp-output/{target_path.name}"
    viewer_url = f"https://view.officeapps.live.com/op/embed.aspx?src={file_url}"
    return HTMLResponse(
        f"""
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="utf-8" />
            <title>STP Workbook Preview</title>
            <style>
                body {{ margin: 0; font-family: Arial, sans-serif; background: #0f172a; color: #e2e8f0; }}
                .topbar {{ display: flex; justify-content: space-between; align-items: center; padding: 12px 18px; background: #111827; border-bottom: 1px solid #334155; }}
                .title {{ font-size: 14px; font-weight: 600; }}
                .link {{ color: #67e8f9; text-decoration: none; font-size: 12px; }}
                iframe {{ width: 100%; height: calc(100vh - 58px); border: 0; background: white; }}
            </style>
        </head>
        <body>
            <div class="topbar">
                <div class="title">STP Workbook Preview: {target_path.name}</div>
                <a class="link" href="{file_url}" target="_blank" rel="noreferrer">Download workbook</a>
            </div>
            <iframe src="{viewer_url}" title="STP Workbook Preview"></iframe>
        </body>
        </html>
        """
    )


class ApproveWorkflowRequest(BaseModel):
    ticket_id: str
    thread_id: str | None = None
    decision: Literal["approved", "approve", "rejected", "reject", "rework"]
    approval_text: str | None = None
    jira_ingestion_edits: Dict[str, object] | None = None
    jira_analysis_edits: Dict[str, object] | None = None
    # Notes for code development, written while reviewing the code analysis.
    code_analysis_guidance: str | None = None
    # [{"file_path": ..., "changes": [{"index": 0, "new_code": "..."}]}] for the proposed patch.
    code_development_edits: List[Dict[str, object]] | None = None
    # Test cases added by hand while reviewing the STP:
    # [{"description", "precondition", "steps": [...], "expected_result", "priority"}]
    stp_new_test_cases: List[Dict[str, object]] | None = None
    # The reviewer's own points, added under the closure summary on the ticket.
    jira_closure_notes: str | None = None


class RerunWorkflowRequest(BaseModel):
    ticket_id: str
    thread_id: str | None = None
    rerun_reason: str | None = Field(default=None, max_length=2000)


class GitHubActionRequest(BaseModel):
    action: Literal["commit", "push", "create_pr", "merge"]


class SettingsUpdateRequest(BaseModel):
    values: Dict[str, object] = Field(default_factory=dict)
    clear_secrets: List[str] = Field(default_factory=list)


def _approval_repo_root(current_values: Dict[str, object]) -> Path:
    report = current_values.get("code_analysis_report")
    report = report if isinstance(report, dict) else {}
    root = report.get("repo_root") or report.get("repository_root") or os.getenv("BASE_ROOT_DIRECTORY")
    if not isinstance(root, str) or not root.strip():
        raise HTTPException(status_code=409, detail="Application root is not configured.")
    return Path(root).expanduser().resolve()


def apply_approved_code_patch(current_values: Dict[str, object], ticket_id: str) -> Dict[str, object]:
    code_patch = current_values.get("code_patch")
    code_analysis_report = current_values.get("code_analysis_report")

    if not isinstance(code_patch, dict):
        raise HTTPException(status_code=409, detail="Code Development patch is missing from workflow state.")
    if code_patch.get("patch_applied") is True:
        return code_patch

    patch_data = code_patch.get("patch")
    patched_files = code_patch.get("patched_files")
    if not isinstance(patch_data, dict):
        raise HTTPException(status_code=409, detail="Approved patch proposal is missing.")
    if not isinstance(patched_files, list) or not patched_files:
        raise HTTPException(status_code=409, detail="Approved patch target file is missing.")

    # Newer proposals list one patch per file; older ones only have the single "patch".
    entries = code_patch.get("patches")
    if not isinstance(entries, list) or not entries:
        entries = [{"file_path": patched_files[0].get("file_path") if isinstance(patched_files[0], dict) else None,
                    "patch": patch_data}]

    report = code_analysis_report if isinstance(code_analysis_report, dict) else {}
    repo_root_value = report.get("repo_root") or report.get("repository_root")
    if not isinstance(repo_root_value, str) or not repo_root_value.strip():
        repo_root_value = os.getenv("BASE_ROOT_DIRECTORY")
    if not isinstance(repo_root_value, str) or not repo_root_value.strip():
        raise HTTPException(status_code=409, detail="Application root is not configured.")

    repo_root = Path(repo_root_value).expanduser().resolve()
    targets = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("file_path"), str):
            raise HTTPException(status_code=409, detail="Approved patch target file is invalid.")
        target_path = Path(entry["file_path"]).expanduser()
        if not target_path.is_absolute():
            target_path = repo_root / target_path
        target_path = target_path.resolve()

        try:
            target_path.relative_to(repo_root)
        except ValueError:
            raise HTTPException(status_code=400, detail="Approved patch target is outside the application root.")

        if not target_path.is_file():
            raise HTTPException(status_code=404, detail="Approved patch target file was not found.")
        try:
            targets.append((target_path, PatchProposal.model_validate(entry.get("patch"))))
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"Approved patch proposal is invalid: {exc}")

    try:
        # All files or none: a failure part way restores the files already written.
        application_result = CodingAgent().apply_patch_set(
            targets,
            backup_root=repo_root / "backup",
            ticket_id=ticket_id,
            repo_root=repo_root,
        )
    except Exception as exc:
        raise HTTPException(status_code=409, detail=f"Patch application failed: {exc}")

    updated_patch = dict(code_patch)
    updated_patch.update(application_result)
    applied_hashes = {}
    for filename in application_result.get("files_modified", []):
        path = Path(str(filename)).expanduser().resolve()
        try:
            path.relative_to(repo_root)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail="Applied patch target escaped the application root.") from exc
        if not path.is_file():
            raise HTTPException(status_code=409, detail="An applied patch file is missing.")
        applied_hashes[str(filename)] = hashlib.sha256(path.read_bytes()).hexdigest()
    updated_patch["applied_file_hashes"] = applied_hashes
    updated_patch["status"] = "APPLIED"
    updated_patch["patched_file"] = str(targets[0][0])
    return updated_patch


def publish_approved_closure(
    current_values: Dict[str, object], ticket_id: str, thread_id: str, notes: str | None = None
) -> Dict[str, object]:
    """Post the approved summary to Jira. Raises before the run resumes, so a failure can be retried."""
    status = current_values.get("jira_closure_status")
    if not isinstance(status, dict) or not status.get("comment"):
        raise HTTPException(status_code=409, detail="The closure summary is missing from this run.")
    try:
        published = publish_closure(
            ticket_id,
            add_developer_notes(str(status["comment"]), notes),
            thread_id[:8],
            status.get("target_status"),
        )
    except JiraPublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {
        **status,
        "posted": True,
        "comment_posted": published["comment"],
        "new_status": published["status"],
        "posted_at": datetime.now().isoformat(),
    }


@app.get("/")
def read_root():
    return {
        "status": "online",
        "system": "SDLC Agentic AI Orchestrator",
        "version": "1.0.0",
        "docs_url": "/docs",
    }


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
            snapshot = run_store.get_config_snapshot(run["run_id"]) or {}
            values = snapshot.get("values") or {}
            if values.get("GITHUB_INTEGRATION_ENABLED") == "true":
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


@app.get("/api/v1/runs")
def list_workflow_runs(all_runs: bool = False):
    limit = None if all_runs else 3
    runs = run_store.list_incomplete_runs(limit)
    total = run_store.count_incomplete_runs()
    return {"runs": runs, "total": total, "has_more": len(runs) < total}


@app.get("/api/v1/runs/history")
def list_workflow_run_history():
    runs = run_store.list_runs()
    return {"runs": runs, "total": len(runs)}


@app.get("/api/v1/settings")
def get_application_settings():
    return settings_store.public_settings()


@app.put("/api/v1/settings")
def update_application_settings(request: SettingsUpdateRequest):
    try:
        return settings_store.update(request.values, request.clear_secrets)
    except SettingsValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": str(exc), "errors": exc.errors},
        ) from exc
    except OSError as exc:
        logger.exception("Could not persist application settings")
        raise HTTPException(
            status_code=500, detail="Settings could not be saved to the local environment file."
        ) from exc


@app.get("/api/v1/{ticket_id}")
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


@app.post("/api/v1/start/{ticket_id}")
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


@app.get("/api/v1/runs/{thread_id}")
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


@app.delete("/api/v1/runs/{thread_id}")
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


@app.get("/api/v1/runs/{thread_id}/events")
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


@app.post("/api/v1/runs/{thread_id}/pause", status_code=202)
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


@app.post("/api/v1/runs/{thread_id}/resume")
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


@app.post("/api/v1/runs/{thread_id}/github-action")
def run_workflow_github_action(thread_id: str, request: GitHubActionRequest):
    run = run_store.get_run(thread_id)
    if run is None:
        raise HTTPException(status_code=404, detail="This run is no longer available.")

    config = {"configurable": {"thread_id": thread_id}}
    snapshot = graph.get_state(config)
    current_values = dict(snapshot.values or {})
    if snapshot.next != ("human_approval",) or current_values.get("pending_approval") != "jira_closure":
        raise HTTPException(status_code=409, detail="GitHub publishing is available only while Jira Closure is awaiting approval.")

    with _GIT_ACTION_LOCK:
        try:
            result = run_github_action(request.action, current_values)
        except GitHubIntegrationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        publish = current_values.get("git_publish")
        publish = dict(publish) if isinstance(publish, dict) else {}
        actions = publish.get("actions")
        actions = dict(actions) if isinstance(actions, dict) else {}
        actions[request.action] = result
        publish["actions"] = actions
        if request.action == "commit":
            publish["commit_sha"] = result["sha"]
        elif request.action == "push":
            publish["pushed"] = True
        elif request.action == "create_pr":
            publish["pull_request_url"] = result["url"]
        elif request.action == "merge":
            publish["merged"] = True

        graph.update_state(config, {"git_publish": publish})
        _persist_run_state(config, thread_id, run["ticket_id"])
    return _workflow_response(thread_id, run["ticket_id"])


@app.post("/api/v1/approve")
def approve_workflow(req: ApproveWorkflowRequest):
    # A rejection in either field wins: free text must never turn it into an approval.
    requested_decision = normalize_human_decision(req.decision)
    approval_text_decision = normalize_human_decision(req.approval_text)
    decisions = (requested_decision, approval_text_decision)
    if "rejected" in decisions:
        normalized_decision = "rejected"
    elif requested_decision == "rework":
        normalized_decision = "rework"
    else:
        normalized_decision = "approved"

    thread_id = req.thread_id or req.ticket_id
    config = {
        "configurable": {
            "thread_id": thread_id,
        }
    }

    update_payload = {}

    current_state = graph.get_state(config)
    current_values = current_state.values or {}
    pending = current_values.get("pending_approval")
    pending_retry = current_values.get("pending_retry")
    stored_run = run_store.get_run(thread_id)
    if stored_run and stored_run["status"] in {"paused", "pause_requested"}:
        raise HTTPException(status_code=409, detail="Resume this paused run before approving its current step.")

    if pending_retry and normalized_decision == "approved":
        raise HTTPException(status_code=409, detail="This step failed; retry it instead of approving its output.")

    if normalized_decision == "rework":
        review_feedback = current_values.get("review_feedback")
        review_feedback = review_feedback if isinstance(review_feedback, dict) else {}
        review_result = str(
            review_feedback.get("overallResult") or review_feedback.get("overall_result") or ""
        ).strip().upper()
        if pending_retry or pending != "code_review" or review_result != "FAIL":
            raise HTTPException(status_code=409, detail="Rework is only available after a failed code review.")
        if int(current_values.get("rework_count") or 0) >= MAX_REWORK_ATTEMPTS:
            raise HTTPException(
                status_code=409,
                detail=f"Maximum rework attempts ({MAX_REWORK_ATTEMPTS}) reached.",
            )
        if approval_text_decision == "approved":
            raise HTTPException(status_code=409, detail="A rework request cannot also approve the review.")
    elif pending == "code_review" and normalized_decision == "approved":
        review_feedback = current_values.get("review_feedback")
        review_feedback = review_feedback if isinstance(review_feedback, dict) else {}
        review_result = str(
            review_feedback.get("overallResult") or review_feedback.get("overall_result") or ""
        ).strip().upper()
        if review_result not in {"PASS", "PASS_WITH_COMMENTS"}:
            raise HTTPException(status_code=409, detail="Only a passing code review can be approved.")

    # Edits only count on an approval, and only for the step that is waiting.
    try:
        if normalized_decision == "approved" and req.code_analysis_guidance is not None and pending == "code_analysis":
            report = apply_code_analysis_guidance(current_values.get("code_analysis_report"), req.code_analysis_guidance)
            update_payload["code_analysis_report"] = report
            update_payload["step_outputs"] = {**dict(current_values.get("step_outputs") or {}), "code_analysis": report}
            current_values = {**current_values, "code_analysis_report": report}
        if normalized_decision == "approved" and req.code_development_edits and pending == "code_development":
            edited_patch = apply_code_development_edits(
                current_values.get("code_patch"), req.code_development_edits, _approval_repo_root(current_values))
            update_payload["code_patch"] = edited_patch
            update_payload["step_outputs"] = {**dict(current_values.get("step_outputs") or {}), "code_development": edited_patch}
            current_values = {**current_values, "code_patch": edited_patch}
        if normalized_decision == "approved" and req.stp_new_test_cases and pending == "stp_preparation":
            plan = apply_stp_test_cases(current_values.get("stp_plan"), req.stp_new_test_cases)
            update_payload["stp_plan"] = plan
            update_payload["step_outputs"] = {**dict(current_values.get("step_outputs") or {}), "stp_preparation": plan}
    except ApprovalEditError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    if normalized_decision == "approved" and current_values.get("pending_approval") == "code_development":
        applied_patch = apply_approved_code_patch(current_values, req.ticket_id)
        existing_step_outputs = dict(current_values.get("step_outputs") or {})
        existing_step_outputs["code_development"] = applied_patch
        update_payload["code_patch"] = applied_patch
        update_payload["step_outputs"] = existing_step_outputs
    if normalized_decision == "approved" and pending == "jira_closure":
        if normalize_human_decision(req.approval_text) != "approved":
            raise HTTPException(status_code=409, detail="Type 'finished' to post the summary and end the run.")
        if current_values.get("git_integration_enabled") and current_values.get("git_ticket_branch"):
            publish = current_values.get("git_publish")
            publish = publish if isinstance(publish, dict) else {}
            if publish.get("merged") is not True:
                raise HTTPException(
                    status_code=409,
                    detail="Merge the approved ticket pull request before posting the closure to Jira.",
                )
        # pending_approval outlives the run, so only a graph still paused for approval may be published.
        if current_state.next != ("human_approval",):
            raise HTTPException(status_code=409, detail="This run has already ended; nothing was posted to Jira.")
        ticket_id = current_values.get("ticket_id")
        if ticket_id != req.ticket_id:
            raise HTTPException(status_code=409, detail="This run belongs to a different ticket.")
        closure = publish_approved_closure(current_values, ticket_id, thread_id, req.jira_closure_notes)
        update_payload["jira_closure_status"] = closure
        update_payload["step_outputs"] = {**dict(current_values.get("step_outputs") or {}), "jira_closure": closure}
    if req.jira_ingestion_edits:
        current_state = graph.get_state(config)
        existing_values = current_state.values or {}
        existing_raw_data = dict(existing_values.get("jira_raw_data") or {})
        merged_raw_data = {**existing_raw_data, **req.jira_ingestion_edits}
        update_payload["jira_raw_data"] = merged_raw_data
        step_outputs = dict(existing_values.get("step_outputs") or {})
        step_outputs["jira_ingestion"] = merged_raw_data
        update_payload["step_outputs"] = step_outputs

    if req.jira_analysis_edits:
        current_state = graph.get_state(config)
        current_values = current_state.values or {}
        existing_report = dict(current_values.get("analysis_report") or {})

        nested_keys = (
            "issue_summary",
            "evidence_analysis",
            "documentation_insights",
            "root_cause_analysis",
            "recommended_action",
            "verification_plan",
            "jira_decision",
            "llm_usage",
        )

        merged_report = {
            **existing_report,
            **req.jira_analysis_edits,
        }
        for key in nested_keys:
            if key in req.jira_analysis_edits:
                edited_value = req.jira_analysis_edits[key]
                existing_value = existing_report.get(key)
                if isinstance(edited_value, dict) and isinstance(existing_value, dict):
                    merged_nested = {**existing_value, **edited_value}
                    if key == "root_cause_analysis" and isinstance(existing_value.get("confidence"), dict) and isinstance(edited_value.get("confidence"), dict):
                        merged_nested["confidence"] = {**existing_value["confidence"], **edited_value["confidence"]}
                    merged_report[key] = merged_nested

        jira_decision = merged_report.get("jira_decision") or {}
        issue_scope = jira_decision.get("issue_scope") or current_values.get("issue_scope")
        route = jira_decision.get("route") or current_values.get("route")
        decision_reason = jira_decision.get("decision_reason") or current_values.get("decision_reason")

        if issue_scope not in {"application", "external"}:
            issue_scope = current_values.get("issue_scope") or "application"
        if route not in {"code_analysis", "jira_closure"}:
            route = "jira_closure" if issue_scope == "external" else "code_analysis"

        existing_step_outputs = dict(current_values.get("step_outputs") or {})
        existing_step_outputs["jira_analysis"] = merged_report

        update_payload["analysis_report"] = merged_report
        update_payload["step_outputs"] = existing_step_outputs
        update_payload["issue_scope"] = issue_scope
        update_payload["route"] = route
        update_payload["decision_reason"] = decision_reason
        update_payload["approval_next"] = route

    run_store.mark_running(thread_id)
    try:
        result = _run_workflow_worker(
            thread_id,
            req.ticket_id,
            "command",
            resume=normalized_decision,
            update=update_payload,
            wait=True,
        )
    except Exception:
        _persist_run_state(config, thread_id, req.ticket_id, failed=True)
        raise
    stored_run = run_store.get_run(thread_id)
    result["thread_id"] = thread_id
    result["ticket_id"] = req.ticket_id
    result["run_paused"] = bool(stored_run and stored_run["status"] == "paused")
    result["run_status"] = stored_run["status"] if stored_run else None
    return result


@app.post("/api/v1/rerun")
def rerun_workflow_step(req: RerunWorkflowRequest):
    thread_id = req.thread_id or req.ticket_id
    config = {"configurable": {"thread_id": thread_id}}
    current_state = graph.get_state(config)
    current_values = current_state.values or {}
    pending = current_values.get("pending_retry") or current_values.get("pending_approval")
    stored_run = run_store.get_run(thread_id)

    if not current_values:
        raise HTTPException(status_code=404, detail="This run is no longer available.")
    if stored_run and stored_run["status"] in {"paused", "pause_requested"}:
        raise HTTPException(status_code=409, detail="Resume this paused run before rerunning its current step.")
    if current_values.get("ticket_id") != req.ticket_id:
        raise HTTPException(status_code=409, detail="This run belongs to a different ticket.")
    if pending not in WORKFLOW_ORDER or current_state.next != ("human_approval",):
        raise HTTPException(status_code=409, detail="Only the agent currently awaiting approval can be rerun.")

    previous_output = (current_values.get("step_outputs") or {}).get(pending)
    if previous_output is None:
        raise HTTPException(status_code=409, detail="The pending agent has no output to rerun.")

    reason = (req.rerun_reason or "").strip()
    run_store.mark_running(thread_id)
    with agent_terminal_context(thread_id, pending, req.ticket_id):
        log_agent_terminal(pending, "rerun", req.ticket_id)
    log_agent_file(pending, "rerun_requested", req.ticket_id, input_data={"reason": reason})

    try:
        result = _run_workflow_worker(
            thread_id,
            req.ticket_id,
            "command",
            resume="rerun",
            update={
                "rerun_agent": pending,
                "rerun_feedback": reason,
                "rerun_previous_output": previous_output,
            },
            wait=True,
        )
    except Exception:
        _persist_run_state(config, thread_id, req.ticket_id, failed=True)
        raise
    stored_run = run_store.get_run(thread_id)
    result["thread_id"] = thread_id
    result["ticket_id"] = req.ticket_id
    result["run_paused"] = bool(stored_run and stored_run["status"] == "paused")
    result["run_status"] = stored_run["status"] if stored_run else None
    return result


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", reload=True)
