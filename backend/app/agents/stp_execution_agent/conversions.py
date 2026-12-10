"""Convert STP preparation plans into browser testcase inputs."""

from typing import Any, Dict, List, Optional
import os

from .agent.models import TestCase, TestStep


ACTION_ALIASES = {
    "assertVisible": "assert_element_visible",
    "assertCss": "assert_css",
    "assertTextVisible": "assert_text_visible",
    "assertTextAbsent": "assert_text_absent",
    "assertUrlContains": "assert_url_contains",
    "assertTitleContains": "assert_title_contains",
    "assertValue": "assert_value",
}

SUPPORTED_ACTIONS = {
    "goto", "click", "dblclick", "hover", "fill", "select_option", "check", "uncheck",
    "press", "wait_for_text", "wait", "assert_text_visible", "assert_text_absent",
    "assert_url_contains", "assert_title_contains", "assert_element_visible",
    "assert_value", "assert_css", "assert_dialog_shown",
}


PRIORITIES = ("critical", "high", "medium", "low")
TRACE_FIELDS = ("brs", "use_case", "vps", "trs", "rfc")


def normalize_stp_actions(actions: Any) -> Optional[List[Dict[str, Any]]]:
    if actions is None:
        return None
    if not isinstance(actions, list):
        raise ValueError("STP execution step 'actions' must be a list.")

    normalized = []
    for action in actions:
        if not isinstance(action, dict):
            raise ValueError("STP execution action must be an object.")
        item = dict(action)
        name = str(item.get("action") or "").strip()
        name = ACTION_ALIASES.get(name, name)
        item["action"] = name
        if name not in SUPPORTED_ACTIONS:
            raise ValueError(f"Unsupported STP execution action '{name}'.")
        normalized.append(item)
    return normalized


def convert_stp_plan(stp_plan: Optional[Dict[str, Any]]) -> tuple[str, List[TestCase]]:
    if not isinstance(stp_plan, dict):
        raise ValueError("STP execution requires state['stp_plan'] from STP preparation.")

    summary = stp_plan.get("summary")
    suite_name = "STP Execution Suite"
    if isinstance(summary, dict):
        title = str(summary.get("title") or "").strip()
        if title:
            suite_name = title

    raw_cases = stp_plan.get("test_cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ValueError("STP execution requires a non-empty stp_plan.test_cases list.")

    testcases: List[TestCase] = []
    for index, raw in enumerate(raw_cases, 1):
        if not isinstance(raw, dict):
            raise ValueError(f"STP test case {index} must be an object.")

        tc_id = str(raw.get("tc_no") or f"TC{index:03d}").strip()
        description = str(raw.get("description") or raw.get("title") or "").strip()
        precondition = str(raw.get("precondition") or raw.get("preconditions") or "").strip()
        expected = str(raw.get("expected_result") or raw.get("expected") or "").strip()

        if not description:
            raise ValueError(f"STP test case {tc_id} has no description for execution.")

        raw_steps = raw.get("execution_steps")
        steps: List[TestStep] = []
        if isinstance(raw_steps, list):
            for step_index, raw_step in enumerate(raw_steps, 1):
                if isinstance(raw_step, str):
                    raw_step = {"step": raw_step}
                if not isinstance(raw_step, dict):
                    raise ValueError(f"STP test case {tc_id} step {step_index} must be an object or string.")
                step_description = str(raw_step.get("step") or raw_step.get("description") or "").strip()
                if not step_description:
                    raise ValueError(f"STP test case {tc_id} step {step_index} has no step description.")
                actions = normalize_stp_actions(
                    raw_step.get("actions") if isinstance(raw_step.get("actions"), list) else None
                )
                steps.append(
                    TestStep(
                        description=step_description,
                        data=raw_step.get("data") if isinstance(raw_step.get("data"), dict) else {},
                        expected=str(raw_step.get("expected") or raw_step.get("expected_result") or "").strip(),
                        actions=actions,
                        phase=str(raw_step.get("phase") or "").strip().lower(),
                    )
                )

        if not steps:
            steps = [TestStep(description=description, expected=expected)]

        priority = str(raw.get("priority") or "medium").strip().lower()
        if priority not in PRIORITIES:
            priority = "medium"
        trace = {
            key: str(raw.get(key)).strip()
            for key in TRACE_FIELDS
            if str(raw.get(key) or "").strip()
        }

        testcases.append(
            TestCase(
                id=tc_id,
                title=description,
                preconditions=precondition,
                expected_result=expected,
                steps=steps,
                priority=priority,
                trace=trace,
            )
        )

    return suite_name, testcases


def resolve_application_url() -> str:
    candidate = os.getenv('STP_APPLICATION_URL')
    if isinstance(candidate, str) and candidate.strip():
        return candidate.strip()
    return ""


def get_application_url() -> str:
    return resolve_application_url()
