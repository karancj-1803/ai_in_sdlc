"""Human decisions on a paused step: approve, rework or re-run."""

from fastapi import APIRouter, HTTPException

from app.api.context import WORKFLOW_ORDER, graph, run_store
from app.api.run_lifecycle import _accepted, _persist_run_state, _run_workflow_worker
from app.api.schemas import ApproveWorkflowRequest, RerunWorkflowRequest
from app.core.terminal_logging import agent_terminal_context, log_agent_file, log_agent_terminal
from app.services.approval_actions import _approval_repo_root, apply_approved_code_patch, publish_approved_closure
from app.services.approval_edits import (
    ApprovalEditError,
    apply_code_analysis_guidance,
    apply_code_development_edits,
    apply_stp_test_cases,
)
from app.workflow.pipeline import MAX_REWORK_ATTEMPTS, normalize_human_decision

router = APIRouter()


@router.post("/api/v1/approve")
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
    if stored_run and stored_run["status"] == "running":
        raise HTTPException(status_code=409, detail="This run is already working on the last request.")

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
        if current_values.get("git_integration_enabled"):
            git_publish = current_values.get("git_publish")
            if not isinstance(git_publish, dict) or git_publish.get("merged") is not True:
                raise HTTPException(
                    status_code=409,
                    detail="Merge the approved ticket pull request before closing Jira.",
                )
        closure = publish_approved_closure(current_values, ticket_id, thread_id, req.jira_closure_comment)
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

    wait = pending == "jira_closure"
    # Read before the worker starts, so the event stream replays everything this request causes.
    event_cursor = run_store.get_event_snapshot(thread_id)[0]
    run_store.mark_running(thread_id)
    try:
        result = _run_workflow_worker(
            thread_id,
            req.ticket_id,
            "command",
            resume=normalized_decision,
            update=update_payload,
            wait=wait,
        )
    except Exception:
        _persist_run_state(config, thread_id, req.ticket_id, failed=True)
        raise
    # A dict instead of a worker means nothing was started: send the run as it stands.
    if not wait and not isinstance(result, dict):
        return _accepted(thread_id, req.ticket_id, event_cursor)
    stored_run = run_store.get_run(thread_id)
    result["thread_id"] = thread_id
    result["ticket_id"] = req.ticket_id
    result["run_paused"] = bool(stored_run and stored_run["status"] == "paused")
    result["run_status"] = stored_run["status"] if stored_run else None
    return result


@router.post("/api/v1/rerun")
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
    if stored_run and stored_run["status"] == "running":
        raise HTTPException(status_code=409, detail="This run is already working on the last request.")
    if current_values.get("ticket_id") != req.ticket_id:
        raise HTTPException(status_code=409, detail="This run belongs to a different ticket.")
    if pending not in WORKFLOW_ORDER or current_state.next != ("human_approval",):
        raise HTTPException(status_code=409, detail="Only the agent currently awaiting approval can be rerun.")

    previous_output = (current_values.get("step_outputs") or {}).get(pending)
    if previous_output is None:
        raise HTTPException(status_code=409, detail="The pending agent has no output to rerun.")

    reason = (req.rerun_reason or "").strip()
    event_cursor = run_store.get_event_snapshot(thread_id)[0]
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
            wait=False,
        )
    except Exception:
        _persist_run_state(config, thread_id, req.ticket_id, failed=True)
        raise
    return result if isinstance(result, dict) else _accepted(thread_id, req.ticket_id, event_cursor)
