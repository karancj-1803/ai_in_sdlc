import datetime
from functools import partial
import importlib
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

from app.runs.events import publish_progress
from app.workflow.state import AgentState
from app.agents.rerun_context import rerun_prompt_context
from app.llm.provider import get_provider, resolve_api_key, resolve_model
from app.llm.usage import normalize_llm_usage


_CODE_REVIEW_PACKAGE_DIR = Path(__file__).resolve().parent / "src"
if str(_CODE_REVIEW_PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_REVIEW_PACKAGE_DIR))

_CODE_REVIEW_ROOT = Path(__file__).resolve().parent
_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
load_dotenv(_REPOSITORY_ROOT / ".env")
load_dotenv(_CODE_REVIEW_ROOT / ".env")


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

    full_after_code = "\n".join(after_blocks)
    review_file = target_file
    if target_file:
        target_path = Path(target_file).expanduser()
        repo_root_text = _first_text(os.getenv("BASE_ROOT_DIRECTORY"), state.get("repo_root"), state.get("repository_root"), code_analysis.get("repo_root"), code_analysis.get("repository_root"))
        repo_root = Path(repo_root_text).expanduser().resolve() if repo_root_text else None
        if not target_path.is_absolute() and repo_root:
            target_path = repo_root / target_path
        try:
            if target_path.is_file():
                full_after_code = target_path.read_text(encoding="utf-8")
                resolved_target = target_path.resolve()
                if repo_root:
                    try:
                        review_file = resolved_target.relative_to(repo_root).as_posix()
                    except (ValueError, OSError):
                        review_file = resolved_target.name
                else:
                    review_file = str(resolved_target)
        except (OSError, UnicodeDecodeError):
            pass

    return {
        "file": review_file,
        "function": _first_text(root_cause.get("function"), single_problem.get("function")),
        "lineStart": line_start,
        "lineEnd": line_end,
        "beforeCode": "\n".join(before_blocks),
        "afterCode": full_after_code,
    }


def _build_review_input(state: AgentState) -> Any:
    direct_report = state.get("code_review_json_report")
    if isinstance(direct_report, dict):
        models_module = importlib.import_module("code_review_agent.models")
        return models_module.ReviewInput.model_validate(direct_report)

    if isinstance(direct_report, str):
        direct_path = Path(direct_report)
        if direct_path.exists():
            payload = __import__("json").loads(direct_path.read_text(encoding="utf-8"))
            models_module = importlib.import_module("code_review_agent.models")
            return models_module.ReviewInput.model_validate(payload)

    if "git_integration_enabled" in state:
        git_integration_enabled = bool(state.get("git_integration_enabled"))
    else:
        configured_git_toggle = os.getenv("GITHUB_INTEGRATION_ENABLED")
        git_integration_enabled = (
            configured_git_toggle is None
            or configured_git_toggle.strip().lower() in {"1", "true", "yes", "on"}
        )
    mode = (
        _first_text(state.get("code_review_input_mode"), os.getenv("CODE_REVIEW_INPUT_MODE"), "state").lower()
        if git_integration_enabled
        else "state"
    )
    if mode == "git":
        repository_path = _first_text(state.get("code_review_repository_path"), os.getenv("CODE_REVIEW_REPOSITORY_PATH"))
        codebase_folder = _first_text(state.get("code_review_codebase_folder"), os.getenv("CODE_REVIEW_CODEBASE_FOLDER"))
        base_branch = _first_text(state.get("code_review_base_branch"), os.getenv("CODE_REVIEW_BASE_BRANCH"), "feat_code_review_enhancement")
        source_branch = _first_text(state.get("code_review_source_branch"), os.getenv("CODE_REVIEW_SOURCE_BRANCH"), "BUG-FLTR-101")

        if not repository_path:
            raise ValueError("Repository path is required in Git review mode")

        git_module = importlib.import_module("code_review_agent.git_integration")
        ticket_metadata = state.get("code_review_ticket_json")
        if isinstance(ticket_metadata, str):
            ticket_metadata = git_module.load_ticket_metadata(ticket_metadata)
        elif not isinstance(ticket_metadata, dict):
            ticket_metadata = {}

        base_branch, source_branch = git_module.resolve_ticket_branches(
            ticket_metadata,
            base_branch,
            source_branch,
        )

        context = git_module.collect_git_review(git_module.GitReviewConfig(
            repository_path=Path(repository_path).expanduser().resolve(),
            codebase_folder=codebase_folder,
            base_branch=base_branch,
            source_branch=source_branch,
        ))

        state_module = importlib.import_module("code_review_agent.state_input")
        payload = state_module.build_multi_file_state_review_payload(dict(state))
        git_payload = git_module.build_git_review_payload(context)
        payload["changedRegion"] = git_payload["changedRegion"]
        payload["changedRegions"] = git_payload["changedRegions"]
        payload["gitContext"] = git_payload["gitContext"]
        models_module = importlib.import_module("code_review_agent.models")
        return models_module.ReviewInput.model_validate(payload)

    if mode == "state":
        state_module = importlib.import_module("code_review_agent.state_input")
        payload = state_module.build_multi_file_state_review_payload(dict(state))
        models_module = importlib.import_module("code_review_agent.models")
        return models_module.ReviewInput.model_validate(payload)

    if mode == "json":
        raise ValueError("JSON mode requires code_review_json_report in LangGraph state")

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
    note = partial(publish_progress, "Code Review Agent")
    logs = [note(f"Loading the patch and ticket context for '{ticket_id}'.")]

    try:
        review_input = _build_review_input(state)
        rerun_context = rerun_prompt_context(state, "code_review")
        if rerun_context:
            ticket = review_input.ticket.model_copy(update={
                "description": "\n\n".join(
                    part for part in (review_input.ticket.description, rerun_context) if part
                )
            })
            review_input = review_input.model_copy(update={"ticket": ticket})
        provider = get_provider()
        api_key = resolve_api_key(provider)
        model = resolve_model(provider)
        review_root = _CODE_REVIEW_ROOT

        regions = review_input.changed_regions or [review_input.changed_region]
        files = ", ".join(dict.fromkeys(str(region.file) for region in regions if region))
        logs.append(note(f"Running static checks and model review on {files or 'the patch'}."))
        orchestrator_module = importlib.import_module("code_review_agent.orchestrator")
        report = orchestrator_module.CodeReviewOrchestrator(
            gemini_api_key=api_key,
            gemini_model=model,
            project_root=review_root,
            provider=provider,
            model=model,
        ).review(review_input)

        review_feedback = report.model_dump(by_alias=True)
        aliased_usage = review_feedback.get("llmUsage") or review_feedback.get("llm_usage") or {}
        canonical_usage = normalize_llm_usage(
            aliased_usage,
            provider=provider,
            model=model,
        )
        review_feedback["llm_usage"] = canonical_usage
        review_feedback["is_passed"] = report.ready_for_merge
        review_feedback["recommendation"] = report.final_decision_reason

        status = "PASSED" if report.ready_for_merge else "NOT_PASSED"
        new_logs = [*logs, note(f"Code review completed. Status: {status}. Result: {report.overall_result}.")]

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
            "logs": [*logs, note(f"Error: {error_message}")],
            "current_step": "code_review",
            "completed_steps": [],
            "step_outputs": {"code_review": None},
            "pending_approval": "code_review",
            "approval_next": "stp_preparation",
            "error": error_message,
        }
