"""LangGraph node: run_stp_execution(state) -> state update."""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from pydantic import BaseModel, Field

from app.utils import normalize_llm_usage

from .agent.config import Settings
from .conversions import convert_stp_plan, get_application_url
from .execution import _atomic_json, execute_stp_suite

try:
    from app.graph.state import AgentState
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
        base_url = get_application_url()
        if not base_url:
            raise ValueError(
                "STP execution requires STP_APPLICATION_URL or APP_BASE_URL in the application .env."
            )

        for testcase in testcases:
            testcase.base_url = base_url

        artifact_root = Path(__file__).resolve().parent / "artifacts"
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
                    "steps": [
                        {
                            "step": step.description,
                            "data": step.data,
                            "expected": step.expected,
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
            )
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
        ).model_dump()

        return {
            "stp_execution_report": report,
            "logs": [
                f"[{timestamp}] [STP Execution Agent] Executed '{ticket_id}' against {base_url}.",
                f"[{timestamp}] [STP Execution Agent] Overall status: {report['overall_status']} ({report['passed_tests']}/{report['total_tests']} passed).",
            ],
            "current_step": "stp_execution",
            "completed_steps": ["stp_execution"],
            "step_outputs": {"stp_execution": report},
            "pending_approval": "stp_execution",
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
            "pending_approval": None,
            "approval_next": None,
            "llm_usage": report["llm_usage"],
            "error": error,
        }

if __name__ == '__main__':
    ticket_id = 'DUM-32'
    stp_plan = {
    "summary": {
      "title": "System Test Plan for Task Due Date Persistence and Overdue Highlighting",
      "version": "1.0"
    },
    "metadata": {
      "written_by": "Expert Software Test Engineer",
      "written_date": "2023-10-25",
      "objective": "Verify the fix for task due date persistence and overdue task highlighting based on ticket DUM-32",
      "environment": "Staging",
      "version": "1.0"
    },
    "test_cases": [
      {
        "tc_no": "TC001",
        "precondition": "User is on the task creation form and a valid future due date is selected.",
        "description": "Create a new task with a specific due date and verify it persists and displays correctly in the task list.",
        "expected_result": "The new task is successfully created and displays the chosen due date in the task list.",
        "brs": "",
        "use_case": "",
        "vps": "",
        "xqt": "",
        "passed": "",
        "failed": "",
        "regression": "",
        "regression_tested": "",
        "notes": "Positive scenario for task creation persistence",
        "trs": "",
        "rfc": ""
      },
      {
        "tc_no": "TC002",
        "precondition": "User is on the task creation form and a past due date is selected.",
        "description": "Create an unfinished task with a past due date and verify it displays in red (overdue highlight).",
        "expected_result": "The task is created, marked as incomplete, and its due date is highlighted in red.",
        "brs": "",
        "use_case": "",
        "vps": "",
        "xqt": "",
        "passed": "",
        "failed": "",
        "regression": "",
        "regression_tested": "",
        "notes": "Validation scenario for overdue unfinished tasks",
        "trs": "",
        "rfc": ""
      },
      {
        "tc_no": "TC003",
        "precondition": "An existing task has a past due date.",
        "description": "Verify that completed tasks past their due date are not highlighted in red.",
        "expected_result": "Completed tasks with past due dates do not show red highlighting.",
        "brs": "",
        "use_case": "",
        "vps": "",
        "xqt": "",
        "passed": "",
        "failed": "",
        "regression": "",
        "regression_tested": "",
        "notes": "Edge case / Validation scenario for completed overdue tasks",
        "trs": "",
        "rfc": ""
      },
      {
        "tc_no": "TC004",
        "precondition": "User is on the task creation form.",
        "description": "Verify that tasks due today or in the future are not highlighted in red.",
        "expected_result": "Tasks with today's date or future due dates render with normal styling (no red highlight).",
        "brs": "",
        "use_case": "",
        "vps": "",
        "xqt": "",
        "passed": "",
        "failed": "",
        "regression": "",
        "regression_tested": "",
        "notes": "Negative scenario for current and future due dates",
        "trs": "",
        "rfc": ""
      },
      {
        "tc_no": "TC005",
        "precondition": "Existing tasks are present in the system.",
        "description": "Check existing task list rendering to ensure no regressions occur with the UI updates.",
        "expected_result": "Existing tasks render correctly with proper properties and styling.",
        "brs": "",
        "use_case": "",
        "vps": "",
        "xqt": "",
        "passed": "",
        "failed": "",
        "regression": "Yes",
        "regression_tested": "",
        "notes": "Regression check for task list rendering",
        "trs": "",
        "rfc": ""
      },
      {
        "tc_no": "TC006",
        "precondition": "An existing task is available to be edited.",
        "description": "Check task editing functionality to ensure due dates and properties can be modified successfully.",
        "expected_result": "Task edits are saved and reflected accurately in the UI.",
        "brs": "",
        "use_case": "",
        "vps": "",
        "xqt": "",
        "passed": "",
        "failed": "",
        "regression": "Yes",
        "regression_tested": "",
        "notes": "Regression check for task editing functionality",
        "trs": "",
        "rfc": ""
      }
    ],
    "llm_usage": {
      "provider": "google",
      "model": "gemini-3.5-flash-lite",
      "input_tokens": 774,
      "output_tokens": 1123,
      "total_tokens": 1897,
      "usage_available": True,
      "source": "provider",
      "call_count": 1
    },
    "ticket_id": "DUM-32",
    "output_path": "C:\\Users\\2000207829\\Downloads\\jira-agent-main\\jira-agent-main\\backend\\app\\agents\\Output\\System Test Plan for Task Due Date Persistence and Overdue Highlighting.xlsx",
    "artifact_path": "C:\\Users\\2000207829\\Downloads\\jira-agent-main\\jira-agent-main\\backend\\app\\agents\\Output\\System Test Plan for Task Due Date Persistence and Overdue Highlighting.xlsx",
    "source": "gemini"
    }