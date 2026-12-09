"""Reusable workflow Playwright execution service."""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable

from .agent.config import Settings
from .agent.executor import TestExecutor
from .agent.llm import create_llm
from .agent.planner import Planner
from .agent.reporter import build_report


def _atomic_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def execute_stp_suite(
    suite_name: str,
    testcases: Iterable,
    base_url: str,
    settings: Settings,
    run_dir: Path,
) -> Dict[str, Any]:
    testcases = list(testcases)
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
    llm = create_llm(settings.provider, settings.model, settings.min_interval_sec) if needs_llm else None

    if llm:
        llm.generate_json(
            "Reply with the JSON object {\"ok\": true}",
            "ping",
            context="STP execution connection check",
        )

    executor = TestExecutor(Planner(llm), settings, str(run_dir))
    results = executor.run_all(testcases)

    report_path = run_dir / "Test_Execution_Report.docx"
    build_report(
        results,
        str(report_path),
        suite_name,
        settings.provider,
        settings.model,
        started.replace(tzinfo=None),
        datetime.datetime.now(),
    )

    finished = datetime.datetime.now(datetime.timezone.utc)
    passed = sum(result.status == "PASS" for result in results)
    failed = sum(result.status == "FAIL" for result in results)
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
                    "actions_run": step.actions_run,
                    "error": step.error,
                    "screenshot": step.screenshot,
                    "attempts": step.attempts,
                    "duration_sec": step.duration_sec,
                }
            )
        test_results.append(
            {
                "id": result.testcase.id,
                "title": result.testcase.title,
                "status": result.status,
                "duration_sec": result.duration_sec,
                "error": result.error,
                "steps": steps,
            }
        )

    usage = llm.usage_totals if llm else {
        "calls": 0,
        "reported_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
    }

    overall_status = "PASSED" if failed == 0 and passed == len(results) else "FAILED"
    report = {
        "suite_name": suite_name,
        "base_url": base_url,
        "overall_status": overall_status,
        "total_tests": len(results),
        "passed_tests": passed,
        "failed_tests": failed,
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
