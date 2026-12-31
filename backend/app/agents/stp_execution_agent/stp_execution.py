"""LangGraph node: run_stp_execution(state) -> state update."""

from __future__ import annotations

import datetime
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.llm.usage import normalize_llm_usage
from app.core.env_config import env_path

from .agent.config import Settings
from .conversions import convert_stp_plan, get_application_url
from .execution import _atomic_json, check_application_reachable, execute_stp_suite, merge_rerun

try:
    from app.workflow.state import AgentState
except Exception:
    AgentState = dict


class STPExecutionOutput(BaseModel):
    ticket_id: str
    suite_name: str = "STP Execution Suite"
    base_url: str = ""
    overall_status: str = "EXECUTION_FAILED"
    total_tests: int = 0
    passed_tests: int = 0
    failed_tests: int = 0
    errored_tests: int = 0
    skipped_tests: int = 0
    test_results: list[Dict[str, Any]] = Field(default_factory=list)
    execution_duration_ms: int = 0
    started_at: str = ""
    finished_at: str = ""
    report_path: str = ""
    execution_input_path: str = ""
    screenshots: list[str] = Field(default_factory=list)
    llm_usage: Dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    exit_criteria: Dict[str, Any] = Field(default_factory=dict)
    rerun_case_ids: list[str] = Field(default_factory=list)
    git_preview_verified: bool = False


def artifacts_root() -> Path:
    """Where each run's report and screenshots are kept: <root>/<ticket>/run_<timestamp>/."""
    return env_path("STP_ARTIFACTS_DIR", Path(__file__).resolve().parent / "artifacts")


def _safe_name(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value)).strip("._")
    return safe or "UNKNOWN"


def _failed_report(ticket_id: str, error: str) -> Dict[str, Any]:
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    report = STPExecutionOutput(
        ticket_id=ticket_id,
        overall_status="EXECUTION_FAILED",
        started_at=now,
        finished_at=now,
        llm_usage=normalize_llm_usage(),
        errors=[error],
    )
    return report.model_dump()


def run_stp_execution(
    state: Dict[str, Any],
    executor: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    ticket_id = str(state.get("ticket_id") or "UNKNOWN")
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")

    stp_plan = state.get("stp_plan")
    try:
        suite_name, testcases = convert_stp_plan(stp_plan)
        git_enabled = bool(state.get("git_integration_enabled"))
        if git_enabled:
            base_url = (
                os.getenv("STP_PREVIEW_READY_URL", "").strip()
                or os.getenv("STP_APPLICATION_URL", "").strip()
            )
            parsed_url = urlparse(base_url)
            if (
                parsed_url.scheme != "http"
                or parsed_url.hostname not in {"localhost", "127.0.0.1", "::1"}
                or not parsed_url.port
                or parsed_url.username
                or parsed_url.password
                or parsed_url.fragment
            ):
                raise ValueError(
                    "Git-enabled STP requires STP_PREVIEW_READY_URL or STP_APPLICATION_URL "
                    "to be a local HTTP URL with an explicit port."
                )
            check_application_reachable(base_url)
        else:
            base_url = get_application_url()
        if not base_url:
            raise ValueError(
                "STP execution requires STP_APPLICATION_URL or APP_BASE_URL in the application .env."
            )

        for testcase in testcases:
            testcase.base_url = base_url

        # Retest: with state["stp_rerun_failed"] set, only the cases that did not pass last time run again.
        plan_order = [testcase.id for testcase in testcases]
        kept_results: list = []
        previous = state.get("stp_execution_report") if state.get("stp_rerun_failed") else None
        if isinstance(previous, dict) and previous.get("test_results"):
            passed_ids = {r["id"] for r in previous["test_results"] if r.get("status") == "PASS"}
            to_run = [testcase for testcase in testcases if testcase.id not in passed_ids]
            if to_run and len(to_run) < len(testcases):
                kept_results = [r for r in previous["test_results"] if r["id"] in passed_ids and r["id"] in plan_order]
                testcases = to_run
        rerun_ids = [testcase.id for testcase in testcases] if kept_results else []

        artifact_root = artifacts_root()
        run_dir = artifact_root / _safe_name(ticket_id) / datetime.datetime.now().strftime("run_%Y%m%d_%H%M%S")
        run_dir.mkdir(parents=True, exist_ok=True)

        execution_input = {
            "suite": suite_name,
            "base_url": base_url,
            "testcases": [
                {
                    "id": testcase.id,
                    "title": testcase.title,
                    "preconditions": testcase.preconditions,
                    "expected_result": testcase.expected_result,
                    "base_url": base_url,
                    "priority": testcase.priority,
                    "trace": testcase.trace,
                    "steps": [
                        {
                            "step": step.description,
                            "phase": step.phase,
                            "data": step.data,
                            "expected": step.expected,
                            "actions": step.actions,
                        }
                        for step in testcase.steps
                    ],
                }
                for testcase in testcases
            ],
        }
        execution_input_path = run_dir / "execution_input.json"
        _atomic_json(execution_input_path, execution_input)

        if executor is None:
            settings = Settings()
            settings.output_dir = str(run_dir)
            execution_result = execute_stp_suite(
                suite_name=suite_name,
                testcases=testcases,
                base_url=base_url,
                settings=settings,
                run_dir=run_dir,
                ticket_id=ticket_id,
            )
            if kept_results:
                execution_result = merge_rerun(kept_results, execution_result, plan_order, settings.min_pass_rate)
        else:
            if hasattr(executor, "execute"):
                execution_result = executor.execute(
                    suite_name=suite_name,
                    testcases=testcases,
                    base_url=base_url,
                    run_dir=run_dir,
                )
            else:
                execution_result = executor(
                    suite_name=suite_name,
                    testcases=testcases,
                    base_url=base_url,
                    run_dir=run_dir,
                    settings=Settings(),
                )

        if not isinstance(execution_result, dict):
            execution_result = getattr(execution_result, "model_dump", lambda: {})()

        report = STPExecutionOutput(
            ticket_id=ticket_id,
            suite_name=execution_result.get("suite_name", suite_name),
            base_url=execution_result.get("base_url", base_url),
            overall_status=execution_result.get("overall_status", "FAILED"),
            total_tests=int(execution_result.get("total_tests", len(testcases))),
            passed_tests=int(execution_result.get("passed_tests", 0)),
            failed_tests=int(execution_result.get("failed_tests", 0)),
            errored_tests=int(execution_result.get("errored_tests", 0)),
            skipped_tests=int(execution_result.get("skipped_tests", 0)),
            test_results=execution_result.get("test_results", []),
            execution_duration_ms=int(execution_result.get("execution_duration_ms", 0)),
            started_at=str(execution_result.get("started_at", "")),
            finished_at=str(execution_result.get("finished_at", "")),
            report_path=str(execution_result.get("report_path", "")),
            execution_input_path=str(execution_input_path),
            screenshots=list(execution_result.get("screenshots", [])),
            llm_usage=execution_result.get("llm_usage") or normalize_llm_usage(),
            errors=list(execution_result.get("errors", [])),
            exit_criteria=execution_result.get("exit_criteria") or {},
            rerun_case_ids=rerun_ids,
            git_preview_verified=git_enabled,
        ).model_dump()

        return {
            "stp_execution_report": report,
            "logs": [
                f"[{timestamp}] [STP Execution Agent] Executed '{ticket_id}' against {base_url}.",
                f"[{timestamp}] [STP Execution Agent] Overall status: {report['overall_status']} ({report['passed_tests']}/{report['total_tests']} passed, {report['failed_tests']} failed, {report['errored_tests']} errored).",
            ],
            "current_step": "stp_execution",
            "completed_steps": ["stp_execution"],
            "step_outputs": {"stp_execution": report},
            "git_stp_preview_verified": report["git_preview_verified"],
            "pending_approval": "stp_execution",
            "pending_retry": None,
            "approval_next": "jira_closure",
            "llm_usage": report["llm_usage"],
            "error": None,
        }
    except Exception as exc:
        error = f"STP execution failed: {exc}"
        report = _failed_report(ticket_id, error)
        return {
            "stp_execution_report": report,
            "logs": [f"[{timestamp}] [STP Execution Agent] Error: {error}"],
            "current_step": "stp_execution",
            "completed_steps": [],
            "step_outputs": {"stp_execution": report},
            "git_stp_preview_verified": False,
            "pending_approval": None,
            "pending_retry": "stp_execution",
            "approval_next": None,
            "llm_usage": report["llm_usage"],
            "error": error,
        }
