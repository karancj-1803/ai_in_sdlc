import os
import re
from pathlib import Path
from typing import Dict, List, Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from langgraph.types import Command
from uuid import uuid4
from datetime import datetime, timezone

from app.graph.state import AgentState
from app.graph.workflow import MAX_REWORK_ATTEMPTS, build_sdlc_graph, normalize_human_decision
from app.utils import configure_terminal_logging, log_agent_file, log_agent_terminal, reset_ticket_log_file
from app.env_config import env_path, env_str
from app.workbook_preview import read_workbook
from app.report_preview import docx_blocks, docx_image
from app.agents.stp_execution_agent.stp_execution import artifacts_root

from app.agents.jira_analysis import run_jira_analysis
from app.agents.code_development import CodingAgent, PatchProposal
from app.agents.jira_closure import add_developer_notes
from app.jira_publish import JiraPublishError, publish_closure
from app.approval_edits import (
    ApprovalEditError,
    apply_code_analysis_guidance,
    apply_code_development_edits,
    apply_stp_test_cases,
)

configure_terminal_logging()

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

graph = build_sdlc_graph()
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


@app.get("/api/v1/{ticket_id}")
def run_agentic_workflow(ticket_id: str):
    reset_ticket_log_file(ticket_id)
    state = {
        "ticket_id": ticket_id,
        "run_started_at": datetime.now(timezone.utc).isoformat(),
    }
    thread_id = str(uuid4())
    config = {
        "configurable": {
            "thread_id": thread_id,
        }
    }
    result = graph.invoke(state, config=config)
    result = _finalize_run_if_terminal(result, config)
    result["thread_id"] = thread_id
    result["ticket_id"] = ticket_id
    return result


@app.get("/api/v1/runs/{thread_id}")
def get_workflow_run(thread_id: str):
    """Read-only: the current state of a run, so a reloaded page can resume it."""
    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    values = dict(snapshot.values or {})
    if not values:
        raise HTTPException(
            status_code=404,
            detail="This run is no longer available. The backend may have restarted.",
        )
    values["thread_id"] = thread_id
    return values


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

    command = Command(resume=normalized_decision, update=update_payload) if update_payload else Command(resume=normalized_decision)
    result = graph.invoke(command, config=config)
    result = _finalize_run_if_terminal(result, config)
    result["thread_id"] = thread_id
    result["ticket_id"] = req.ticket_id
    return result


@app.post("/api/v1/rerun")
def rerun_workflow_step(req: RerunWorkflowRequest):
    thread_id = req.thread_id or req.ticket_id
    config = {"configurable": {"thread_id": thread_id}}
    current_state = graph.get_state(config)
    current_values = current_state.values or {}
    pending = current_values.get("pending_retry") or current_values.get("pending_approval")

    if not current_values:
        raise HTTPException(status_code=404, detail="This run is no longer available.")
    if current_values.get("ticket_id") != req.ticket_id:
        raise HTTPException(status_code=409, detail="This run belongs to a different ticket.")
    if pending not in WORKFLOW_ORDER or current_state.next != ("human_approval",):
        raise HTTPException(status_code=409, detail="Only the agent currently awaiting approval can be rerun.")

    previous_output = (current_values.get("step_outputs") or {}).get(pending)
    if previous_output is None:
        raise HTTPException(status_code=409, detail="The pending agent has no output to rerun.")

    reason = (req.rerun_reason or "").strip()
    log_agent_terminal(pending, "rerun", req.ticket_id)
    log_agent_file(pending, "rerun_requested", req.ticket_id, input_data={"reason": reason})

    result = graph.invoke(
        Command(
            resume="rerun",
            update={
                "rerun_agent": pending,
                "rerun_feedback": reason,
                "rerun_previous_output": previous_output,
            },
        ),
        config=config,
    )
    result = _finalize_run_if_terminal(result, config)
    result["thread_id"] = thread_id
    result["ticket_id"] = req.ticket_id
    return result


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", reload=True)
