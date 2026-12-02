import datetime
import importlib
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

from app.graph.state import AgentState
from app.utils import normalize_llm_usage


_CODE_REVIEW_PACKAGE_DIR = Path(__file__).resolve().parent / "code_review" / "src"
if str(_CODE_REVIEW_PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_REVIEW_PACKAGE_DIR))

_CODE_REVIEW_ROOT = Path(__file__).resolve().parent / "code_review"
load_dotenv(_CODE_REVIEW_ROOT / ".env")
load_dotenv()


def _first_text(*values: Any) -> str:
    for value in values:
        if value is not None:
            text = str(value).strip()
            if text:
                return text
    return ""


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _ticket_context(state: AgentState) -> Dict[str, Any]:
    jira = _as_dict(state.get("jira_raw_data"))
    analysis = _as_dict(state.get("analysis_report"))
    code_analysis = _as_dict(state.get("code_analysis_report"))

    issue_summary = _as_dict(analysis.get("issue_summary"))
    jira_root_cause = _as_dict(analysis.get("root_cause_analysis") or analysis.get("root_cause"))
    code_root_cause = _as_dict(code_analysis.get("root_cause") or code_analysis.get("rootCause"))

    if code_root_cause:
        root_cause = code_root_cause
    elif jira_root_cause:
        root_cause = {
            "status": "probable" if jira_root_cause.get("likely_root_cause") else "",
            "file": "",
            "function": "",
            "line_range": "",
            "reason": _first_text(jira_root_cause.get("likely_root_cause"), jira_root_cause.get("reason")),
            "alternative_causes": _as_list(jira_root_cause.get("alternative_hypotheses")),
        }
    else:
        root_cause = {}

    observations = _as_list(_as_dict(analysis.get("evidence_analysis")).get("observations"))

    return {
        "ticket_id": _first_text(state.get("ticket_id"), jira.get("Ticket Id"), jira.get("ticket_id"), code_analysis.get("ticket_id")),
        "summary": _first_text(issue_summary.get("reported_problem"), code_analysis.get("problem_summary"), jira.get("Summary"), jira.get("summary")),
        "description": _first_text(jira.get("Description"), jira.get("description"), analysis.get("description"), "\n".join(str(item) for item in observations)),
        "expected_output": _first_text(issue_summary.get("expected_output"), jira.get("Expected Output"), jira.get("expected_output"), code_analysis.get("expected_output")),
        "actual_output": _first_text(issue_summary.get("actual_output"), jira.get("Actual Output"), jira.get("actual_output"), code_analysis.get("actual_output")),
        "affected_area": _first_text(issue_summary.get("affected_area"), code_analysis.get("impact_assessment"), code_analysis.get("problem_summary")),
        "root_cause": root_cause,
    }


def _extract_changed_region(state: AgentState, root_cause: Dict[str, Any]) -> Dict[str, Any]:
    code_patch = _as_dict(state.get("code_patch"))
    code_analysis = _as_dict(state.get("code_analysis_report"))
    single_problem = _as_dict(code_analysis.get("single_problem_file") or code_analysis.get("singleProblemFile"))
    patch = _as_dict(code_patch.get("patch"))
    changes = _as_list(patch.get("changes"))

    if not changes:
        changes = _as_list(code_patch.get("changes"))

    before_blocks: List[str] = []
    after_blocks: List[str] = []
    for change in changes:
        if not isinstance(change, dict):
            continue
        before = change.get("old_code", change.get("oldCode"))
        after = change.get("new_code", change.get("newCode"))
        if before is not None:
            before_blocks.append(str(before))
        if after is not None:
            after_blocks.append(str(after))

    patched_files = _as_list(code_patch.get("patched_files") or code_patch.get("patchedFiles"))
    target_file = ""
    if patched_files and isinstance(patched_files[0], dict):
        target_file = _first_text(patched_files[0].get("file_path"), patched_files[0].get("file"))

    if not target_file:
        target_file = _first_text(
            code_patch.get("patched_file"),
            code_patch.get("patchedFile"),
            root_cause.get("file"),
            single_problem.get("file"),
        )

    line_start = 0
    line_end = 0
    line_range = str(root_cause.get("line_range") or root_cause.get("lineRange") or single_problem.get("line_range") or single_problem.get("lineRange") or "")
    if line_range:
        bounds = [part.strip() for part in line_range.replace(" ", "").split("-", 1)]
        if len(bounds) == 1 and bounds[0].isdigit():
            line_start = int(bounds[0])
            line_end = int(bounds[0])
        elif len(bounds) == 2:
            try:
                line_start = int(bounds[0])
                line_end = int(bounds[1])
            except ValueError:
                line_start = line_end = 0

    return {
        "file": target_file,
        "function": _first_text(root_cause.get("function"), single_problem.get("function")),
        "lineStart": line_start,
        "lineEnd": line_end,
        "beforeCode": "\n".join(before_blocks),
        "afterCode": "\n".join(after_blocks),
    }


def _build_review_input(state: AgentState) -> Any:
    ticket = _ticket_context(state)
    code_analysis = _as_dict(state.get("code_analysis_report"))
    root_cause = _as_dict(ticket.get("root_cause"))

    evidence = []
    for item in _as_list(code_analysis.get("evidence") or code_analysis.get("Evidence")):
        if isinstance(item, dict):
            evidence.append(item)

    payload = {
        "ticket_id": ticket["ticket_id"],
        "summary": ticket["summary"],
        "description": ticket["description"],
        "expected_output": ticket["expected_output"],
        "actual_output": ticket["actual_output"],
        "affected_area": ticket["affected_area"],
        "root_cause": root_cause,
        "evidence": evidence,
        "recommended_fix_strategy": _first_text(
            code_analysis.get("recommended_fix_strategy"),
            code_analysis.get("recommendedFixStrategy"),
        ),
        "minimum_safe_change": _first_text(
            code_analysis.get("minimum_safe_change"),
            code_analysis.get("minimumSafeChange"),
        ),
        "alternative_fix_strategies": _as_list(
            code_analysis.get("alternative_fix_strategies") or code_analysis.get("alternativeFixStrategies")
        ),
        "potential_risks": _as_list(code_analysis.get("potential_risks") or code_analysis.get("potentialRisks")),
        "codingStandardsProfile": "classic-asp-team",
        "changedRegion": _extract_changed_region(state, root_cause),
    }
    models_module = importlib.import_module("code_review_agent.models")
    return models_module.ReviewInput.model_validate(payload)


def run_code_review(state: AgentState) -> Dict[str, Any]:
    ticket_id = _first_text(state.get("ticket_id"), "UNKNOWN")
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")

    try:
        review_input = _build_review_input(state)
        api_key = os.getenv("CODE_REVIEW_GEMINI_API_KEY", "")
        model = os.getenv("CODE_REVIEW_GEMINI_MODEL", "gemini-3.7-flash")
        review_root = _CODE_REVIEW_ROOT

        orchestrator_module = importlib.import_module("code_review_agent.orchestrator")
        report = orchestrator_module.CodeReviewOrchestrator(
            gemini_api_key=api_key,
            gemini_model=model,
            project_root=review_root,
        ).review(review_input)

        review_feedback = report.model_dump(by_alias=True)
        aliased_usage = review_feedback.get("llmUsage") or review_feedback.get("llm_usage") or {}
        canonical_usage = normalize_llm_usage(
            aliased_usage,
            provider="google",
            model=os.getenv("CODE_REVIEW_GEMINI_MODEL", "gemini-3.7-flash"),
        )
        review_feedback["llm_usage"] = canonical_usage
        review_feedback["is_passed"] = report.ready_for_merge
        review_feedback["recommendation"] = report.final_decision_reason

        status = "PASSED" if report.ready_for_merge else "NOT_PASSED"
        new_logs = [
            f"[{timestamp}] [Code Review Agent] Running deterministic and semantic review for ticket '{ticket_id}'.",
            f"[{timestamp}] [Code Review Agent] Code review completed. Status: {status}. Result: {report.overall_result}.",
        ]

        return {
            "review_feedback": review_feedback,
            "logs": new_logs,
            "current_step": "code_review",
            "completed_steps": ["code_review"],
            "step_outputs": {"code_review": review_feedback},
            "pending_approval": "code_review",
            "approval_next": "stp_preparation",
            "llm_usage": canonical_usage,
            "error": None,
        }
    except Exception as exc:
        error_message = f"Code review failed: {exc}"
        return {
            "review_feedback": None,
            "logs": [f"[{timestamp}] [Code Review Agent] Error: {error_message}"],
            "current_step": "code_review",
            "completed_steps": [],
            "step_outputs": {"code_review": None},
            "pending_approval": "code_review",
            "approval_next": "stp_preparation",
            "error": error_message,
        }
