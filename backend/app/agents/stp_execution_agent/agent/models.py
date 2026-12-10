"""Data structures shared across loader, executor and reporter."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass
class TestStep:
    description: str
    data: dict = field(default_factory=dict)
    expected: str = ""
    actions: Optional[list] = None  # optional hand-written actions: skips the LLM for this step
    phase: str = ""  # "setup" for steps that only prepare the state the test needs, else "test"


@dataclass
class TestCase:
    id: str
    title: str
    steps: list
    preconditions: str = ""
    expected_result: str = ""
    base_url: str = ""
    tags: list = field(default_factory=list)
    priority: str = "medium"  # critical | high | medium | low
    trace: dict = field(default_factory=dict)  # requirement references (brs, use_case, vps, trs, rfc, ...)


@dataclass
class StepResult:
    index: int
    description: str
    expected: str
    # PASS | FAIL (the application did not behave as expected) |
    # ERROR (the step could not be carried out: element not found, blocked navigation, bad plan) | SKIPPED
    status: str = "PASS"
    approach: str = ""  # LLM reasoning
    fallback_used: bool = False  # explicit actions failed with ERROR and the planner re-planned on the live page
    actions_run: list = field(default_factory=list)  # human readable action log
    error: str = ""
    screenshot: str = ""
    attempts: int = 1
    duration_sec: float = 0.0
    plan_actions: list = field(default_factory=list)  # the raw actions that were finally executed (for audit)


@dataclass
class TestResult:
    testcase: TestCase
    status: str = "PASS"
    steps: list = field(default_factory=list)
    duration_sec: float = 0.0
    error: str = ""


def _resolve_base(base: str) -> str:
    """A local folder path (e.g. examples/demo_site) becomes a file:// URL."""
    if base and "://" not in base and os.path.isdir(base):
        return Path(base).resolve().as_uri() + "/"
    return base


def load_testcases(path: str):
    """Load a suite. Accepts {"suite","base_url","testcases":[...]} or a bare list of testcases."""
    with open(path, encoding="utf-8") as f:
        raw: Any = json.load(f)

    if isinstance(raw, list):
        raw = {"testcases": raw}
    suite_name = raw.get("suite", "Test Suite")
    suite_base = _resolve_base(raw.get("base_url", ""))

    cases = []
    for i, tc in enumerate(raw.get("testcases", []), 1):
        steps = []
        for s in tc.get("steps", []):
            if isinstance(s, str):
                s = {"step": s}
            steps.append(
                TestStep(
                    description=s.get("step") or s.get("description") or "",
                    data=s.get("data", {}),
                    expected=s.get("expected", ""),
                    actions=s.get("actions"),
                )
            )
        if not steps:
            raise ValueError(f"Testcase {tc.get('id', i)} has no steps")
        cases.append(
            TestCase(
                id=str(tc.get("id", f"TC{i:03d}")),
                title=tc.get("title", ""),
                steps=steps,
                preconditions=tc.get("preconditions", ""),
                expected_result=tc.get("expected_result", ""),
                base_url=_resolve_base(tc["base_url"]) if tc.get("base_url") else suite_base,
                tags=tc.get("tags", []),
            )
        )
    return suite_name, cases
