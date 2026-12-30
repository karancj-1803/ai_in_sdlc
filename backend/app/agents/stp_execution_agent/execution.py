"""Reusable workflow Playwright execution service."""

from __future__ import annotations

from functools import partial
import datetime
import json
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.agents.stp_preparation.placeholders import expand_run_id

from app.runs.events import publish_progress
from .agent.config import Settings
from .agent.executor import TestExecutor
from .agent.llm import create_llm
from .agent.planner import Planner
from .agent.models import TestStep
from .agent.reporter import build_report


def _atomic_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


EMPTY_USAGE = {"calls": 0, "reported_calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0}


class LazyLLM:
    """Creates the LLM client on first use, so a run whose steps all work as written never calls it."""

    def __init__(self, provider: str, model: str, min_interval_sec: float):
        self._args = (provider, model, min_interval_sec)
        self._client = None
        self._error = ""

    def get(self):
        if self._client is None:
            if self._error:
                raise RuntimeError(self._error)
            try:
                self._client = create_llm(*self._args)
            except Exception as exc:  # noqa: BLE001
                self._error = f"LLM_UNAVAILABLE: {exc}"
                raise RuntimeError(self._error) from exc
        return self._client

    def generate_json(self, system: str, prompt: str, context: str = "LLM request") -> dict:
        return self.get().generate_json(system, prompt, context=context)

    @property
    def usage_totals(self) -> Dict[str, Any]:
        return self._client.usage_totals if self._client else dict(EMPTY_USAGE)


def _prepare_testcases(testcases: list, base_url: str, run_id: str) -> None:
    """Make each case self-contained: unique ${RUN_ID}, and a deterministic first step that opens the application."""
    for test in testcases:
        for step in test.steps:
            step.description = expand_run_id(step.description, run_id)
            step.expected = expand_run_id(step.expected, run_id)
            step.data = expand_run_id(step.data, run_id)
            step.actions = expand_run_id(step.actions, run_id)
        test.title = expand_run_id(test.title, run_id)
        test.expected_result = expand_run_id(test.expected_result, run_id)
        has_goto = any(
            action.get("action") == "goto"
            for step in test.steps
            for action in (step.actions or [])
        )
        if not has_goto:
            test.steps.insert(
                0,
                TestStep(
                    description="Open the application under test",
                    phase="setup",
                    actions=[{"action": "goto", "url": base_url}],
                ),
            )


def exit_criteria(results: list, min_pass_rate: float) -> Dict[str, Any]:
    """Release gate: every critical/high case passed and the overall pass rate reaches the threshold."""
    total = len(results)
    passed = sum(r.status == "PASS" for r in results)
    rate = round(100.0 * passed / total, 1) if total else 0.0
    blocking = [
        r.testcase.id
        for r in results
        if getattr(r.testcase, "priority", "medium") in ("critical", "high") and r.status != "PASS"
    ]
    return {
        "pass_rate": rate,
        "required_pass_rate": min_pass_rate,
        "blocking_cases": blocking,
        "met": bool(total) and not blocking and rate >= min_pass_rate,
    }


def merge_rerun(kept: list, rerun_report: Dict[str, Any], order: list, min_pass_rate: float) -> Dict[str, Any]:
    """Combine earlier PASS results with a re-run of only the cases that did not pass."""
    by_id = {item["id"]: item for item in kept}
    by_id.update({item["id"]: item for item in rerun_report.get("test_results", [])})
    merged = [by_id[tc_id] for tc_id in order if tc_id in by_id]
    count = lambda status: sum(item["status"] == status for item in merged)  # noqa: E731
    total, passed = len(merged), count("PASS")
    rate = round(100.0 * passed / total, 1) if total else 0.0
    blocking = [
        item["id"] for item in merged
        if item.get("priority", "medium") in ("critical", "high") and item["status"] != "PASS"
    ]
    rerun_report.update(
        test_results=merged,
        total_tests=total,
        passed_tests=passed,
        failed_tests=count("FAIL"),
        errored_tests=count("ERROR"),
        skipped_tests=count("SKIPPED"),
        overall_status="PASSED" if passed == total and total else "FAILED",
        exit_criteria={
            "pass_rate": rate,
            "required_pass_rate": min_pass_rate,
            "blocking_cases": blocking,
            "met": bool(total) and not blocking and rate >= min_pass_rate,
        },
        errors=[item["error"] for item in merged if item.get("error")],
    )
    return rerun_report


def check_application_reachable(base_url: str, timeout_sec: float = 8.0) -> None:
    """Fail early with a clear message when the application under test cannot be reached."""
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https"):
        return
    try:
        urlopen(Request(base_url, method="GET"), timeout=timeout_sec).close()
    except HTTPError:
        return  # the server answered; the application is reachable
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Application under test is not reachable at {base_url}: {exc}") from exc


def execute_stp_suite(
    suite_name: str,
    testcases: Iterable,
    base_url: str,
    settings: Settings,
    run_dir: Path,
    ticket_id: str = "",
) -> Dict[str, Any]:
    testcases = list(testcases)
    _prepare_testcases(testcases, base_url, uuid.uuid4().hex[:6])
    run_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.datetime.now(datetime.timezone.utc)

    needs_llm = any(
        step.actions is None
        or (
            bool(str(step.expected or "").strip())
            and not any(
                str(action.get("action") or "").startswith("assert_")
                for action in (step.actions or [])
            )
        )
        for test in testcases
        for step in test.steps
    )
    note = partial(publish_progress, "STP Execution Agent")
    note(f"Checking that {base_url} is reachable.")
    check_application_reachable(base_url)
    llm = LazyLLM(settings.provider, settings.model, settings.min_interval_sec)

    if needs_llm:
        note("Checking the model connection.")
        llm.generate_json(
            "Reply with the JSON object {\"ok\": true}",
            "ping",
            context="STP execution connection check",
        )

    executor = TestExecutor(Planner(llm), settings, str(run_dir))
    note(f"Running {len(testcases)} test case(s) in the browser.")
    results = executor.run_all(testcases)
    note("Writing the execution report.")

    report_path = run_dir / "Test_Execution_Report.docx"
    gate = exit_criteria(results, getattr(settings, "min_pass_rate", 100.0))
    build_report(
        results,
        str(report_path),
        suite_name,
        settings.provider,
        settings.model,
        started.astimezone().replace(tzinfo=None),  # local time, like the finish time below
        datetime.datetime.now(),
        gate=gate,
        ticket_id=ticket_id,
    )

    finished = datetime.datetime.now(datetime.timezone.utc)
    passed = sum(result.status == "PASS" for result in results)
    failed = sum(result.status == "FAIL" for result in results)
    errored = sum(result.status == "ERROR" for result in results)
    skipped = sum(result.status == "SKIPPED" for result in results)

    test_results = []
    screenshots = []
    for result in results:
        steps = []
        for step in result.steps:
            if step.screenshot:
                screenshots.append(step.screenshot)
            steps.append(
                {
                    "index": step.index,
                    "description": step.description,
                    "expected": step.expected,
                    "status": step.status,
                    "approach": step.approach,
                    "fallback_used": step.fallback_used,
                    "actions_run": step.actions_run,
                    "error": step.error,
                    "screenshot": step.screenshot,
                    "attempts": step.attempts,
                    "duration_sec": step.duration_sec,
                    "plan_actions": step.plan_actions,
                }
            )
        test_results.append(
            {
                "id": result.testcase.id,
                "title": result.testcase.title,
                "priority": result.testcase.priority,
                "trace": result.testcase.trace,
                "expected_result": result.testcase.expected_result,
                "status": result.status,
                "duration_sec": result.duration_sec,
                "error": result.error,
                "steps": steps,
            }
        )

    usage = llm.usage_totals

    overall_status = "PASSED" if failed == 0 and errored == 0 and passed == len(results) else "FAILED"
    report = {
        "ticket_id": ticket_id,
        "exit_criteria": gate,
        "suite_name": suite_name,
        "base_url": base_url,
        "overall_status": overall_status,
        "total_tests": len(results),
        "passed_tests": passed,
        "failed_tests": failed,
        "errored_tests": errored,
        "skipped_tests": skipped,
        "test_results": test_results,
        "execution_duration_ms": int((finished - started).total_seconds() * 1000),
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "report_path": str(report_path),
        "screenshots": screenshots,
        "llm_usage": usage,
        "errors": [result.error for result in results if result.error],
    }

    _atomic_json(run_dir / "execution_report.json", report)
    return report
