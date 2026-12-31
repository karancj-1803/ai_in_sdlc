import json
from functools import partial
import time  # noqa: F401  (tests patch time.sleep through this module)
import logging
import os
import re
from copy import copy
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from google import genai
from openpyxl import Workbook, load_workbook

from app.runs.events import publish_progress
from app.workflow.state import AgentState
from app.agents.rerun_context import rerun_prompt_context
from app.core.terminal_logging import log_agent_file, log_agent_message
from app.llm.usage import normalize_llm_usage
from app.llm.retry import call_with_retry, is_transient_llm_error
from app.agents.stp_preparation.placeholders import unknown_placeholders
from app.agents.stp_preparation.live_outline import fix_title_checks, live_outline
from app.core.env_config import env_int, env_path
from app.llm.provider import build_provider_client, resolve_model


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_TEMPLATE = BASE_DIR / "Template" / "STP_Template.xlsx"
DEFAULT_OUTPUT_DIR = env_path("STP_OUTPUT_DIR", BASE_DIR.parent / "Output")

REQUIRED_TEST_CASE_FIELDS = (
    "tc_no",
    "precondition",
    "description",
    "expected_result",
)

TESTCASE_START_ROW = 16

COLUMNS = {
    "tc_no": 1,
    "precondition": 2,
    "description": 3,
    "expected_result": 4,
    "brs": 5,
    "use_case": 6,
    "vps": 7,
    "xqt": 8,
    "passed": 9,
    "failed": 10,
    "regression": 11,
    "regression_tested": 12,
    "notes": 13,
    "trs": 14,
    "rfc": 15,
}


@dataclass
class TestCase:
    tc_no: str
    precondition: str
    description: str
    expected_result: str
    execution_steps: list[Dict[str, Any]] = field(default_factory=list)
    brs: str = ""
    use_case: str = ""
    vps: str = ""
    xqt: str = ""
    passed: str = ""
    failed: str = ""
    regression: str = ""
    regression_tested: str = ""
    notes: str = ""
    trs: str = ""
    rfc: str = ""


@dataclass
class Scenario:
    name: str
    test_cases: list[TestCase] = field(default_factory=list)


load_dotenv()

MAX_EVIDENCE_ITEMS = env_int("STP_MAX_EVIDENCE_ITEMS", 4, 0)
MAX_SNIPPET_CHARS = env_int("STP_MAX_SNIPPET_CHARS", 600, 50)
MAX_DIFF_CHARS = env_int("STP_MAX_DIFF_CHARS", 3000, 100)


def _stp_model() -> str:
    return resolve_model("gemini")


def _truncate(text: Any, limit: int) -> str:
    value = _coerce_text(text)
    return value if len(value) <= limit else value[:limit] + " ..."


def _extract_code_context(state: AgentState) -> dict[str, Any]:
    """Facts from code analysis, development and review that help the plan name real UI elements."""
    report = state.get("code_analysis_report") or {}
    impact = report.get("impact_analysis") or {}
    patch = state.get("code_patch") or {}
    review = state.get("review_feedback") or {}

    evidence = []
    for item in (report.get("evidence") or [])[:MAX_EVIDENCE_ITEMS]:
        if isinstance(item, dict) and item.get("snippet"):
            evidence.append(
                {
                    "file": _coerce_text(item.get("file")),
                    "function": _coerce_text(item.get("function")),
                    "snippet": _truncate(item.get("snippet"), MAX_SNIPPET_CHARS),
                }
            )

    diffs = [
        _coerce_text(entry.get("diff"))
        for entry in (patch.get("patched_files") or [])
        if isinstance(entry, dict) and entry.get("diff")
    ]
    review_passed = review.get("is_passed")

    return {
        "affected_screens": [str(v) for v in impact.get("affected_screens") or []],
        "affected_files": [str(v) for v in impact.get("affected_files") or []],
        "affected_functions": [str(v) for v in impact.get("affected_functions") or []],
        "evidence": evidence,
        "patch_summary": _coerce_text(patch.get("summary")),
        "patch_diff": _truncate("\n".join(diffs), MAX_DIFF_CHARS),
        "review_passed": review_passed if isinstance(review_passed, bool) else None,
    }


def _coerce_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    return str(value).strip()


def _first_present(*values: Any) -> str:
    for value in values:
        text = _coerce_text(value)
        if text:
            return text
    return ""


def _extract_live_stp_input(state: AgentState) -> dict[str, Any]:
    jira_raw_data = state.get("jira_raw_data") or {}
    analysis_report = state.get("analysis_report") or {}
    code_analysis_report = state.get("code_analysis_report") or {}
    review_feedback = state.get("review_feedback") or {}

    ticket_id = _first_present(
        state.get("ticket_id"),
        jira_raw_data.get("Ticket Id"),
        jira_raw_data.get("ticket_id"),
    )
    if not ticket_id:
        raise ValueError("STP preparation requires a live ticket_id from Jira or workflow state.")

    summary = _first_present(
        jira_raw_data.get("Summary"),
        jira_raw_data.get("summary"),
        (analysis_report.get("issue_summary") or {}).get("reported_problem"),
    )
    if not summary:
        raise ValueError("STP preparation requires a live Jira summary or issue description.")

    issue_summary = analysis_report.get("issue_summary") or {}
    root_cause = analysis_report.get("root_cause_analysis") or {}
    recommended = analysis_report.get("recommended_action") or {}
    verification_plan = analysis_report.get("verification_plan") or {}
    code_impact = code_analysis_report.get("impact_assessment") or ""

    reported_problem = _first_present(issue_summary.get("reported_problem"))
    likely_root_cause = _first_present(root_cause.get("likely_root_cause"))
    primary_recommendation = _first_present(recommended.get("primary_recommendation"))
    verification_steps = verification_plan.get("validation_steps") or []
    expected_results = verification_plan.get("expected_results") or []
    regression_checks = verification_plan.get("regression_checks") or []
    review_summary = _first_present(
        review_feedback.get("summary"),
        review_feedback.get("recommendation"),
    )

    if not reported_problem:
        raise ValueError("STP preparation requires a live issue_summary.reported_problem from Jira analysis.")
    if not likely_root_cause:
        raise ValueError("STP preparation requires a live root_cause_analysis.likely_root_cause.")
    if not primary_recommendation:
        raise ValueError("STP preparation requires a live recommended_action.primary_recommendation.")

    return {
        "ticket_id": ticket_id,
        "summary": summary,
        "reported_problem": reported_problem,
        "likely_root_cause": likely_root_cause,
        "primary_recommendation": primary_recommendation,
        "code_impact": code_impact,
        "verification_steps": verification_steps,
        "expected_results": expected_results,
        "regression_checks": regression_checks,
        "review_summary": review_summary,
        "issue_scope": _first_present(state.get("issue_scope"), "application"),
        "decision_reason": _first_present(state.get("decision_reason")),
        "code_context": _extract_code_context(state),
    }


def _build_requirement_from_state(state: AgentState) -> str:
    live_input = _extract_live_stp_input(state)
    ticket_id = live_input["ticket_id"]
    summary = live_input["summary"]
    issue_scope = live_input["issue_scope"]
    reported_problem = live_input["reported_problem"]
    likely_root_cause = live_input["likely_root_cause"]
    primary_recommendation = live_input["primary_recommendation"]
    review_summary = live_input["review_summary"]
    code_impact = live_input["code_impact"]
    validation_steps = "; ".join(str(item).strip() for item in live_input["verification_steps"] if str(item).strip())
    expected_results = "; ".join(str(item).strip() for item in live_input["expected_results"] if str(item).strip())
    regression_checks = "; ".join(str(item).strip() for item in live_input["regression_checks"] if str(item).strip())

    requirement_lines = [
        f"Issue: {summary}",
        "",
        f"Problem statement: {reported_problem}",
        f"Likely root cause: {likely_root_cause}",
        f"Recommended action: {primary_recommendation}",
        f"Code impact assessment: {code_impact or 'Not provided'}",
        f"Issue scope: {issue_scope}",
        f"Ticket ID: {ticket_id}",
        "",
        "Test requirements:",
    ]

    if validation_steps:
        requirement_lines.append(f"- Validation steps: {validation_steps}")
    if expected_results:
        requirement_lines.append(f"- Expected results: {expected_results}")
    if regression_checks:
        requirement_lines.append(f"- Regression checks: {regression_checks}")
    if review_summary:
        requirement_lines.append(f"- Review feedback: {review_summary}")
    if live_input["decision_reason"]:
        requirement_lines.append(f"- Decision reason: {live_input['decision_reason']}")

    context = live_input["code_context"]
    code_lines = []
    if context["affected_screens"]:
        code_lines.append(f"- Affected screens: {', '.join(context['affected_screens'])}")
    if context["affected_files"]:
        code_lines.append(f"- Affected files: {', '.join(context['affected_files'])}")
    if context["affected_functions"]:
        code_lines.append(f"- Affected functions: {', '.join(context['affected_functions'])}")
    if context["patch_summary"]:
        code_lines.append(f"- Code change applied: {context['patch_summary']}")
    if context["review_passed"] is not None:
        code_lines.append(f"- Code review passed: {'yes' if context['review_passed'] else 'no'}")
    for item in context["evidence"]:
        label = f"{item['file']} {item['function']}".strip()
        code_lines.append(f"- Source of {label}:\n{item['snippet']}")
    if context["patch_diff"]:
        code_lines.append(f"- Patch diff:\n{context['patch_diff']}")
    if code_lines:
        requirement_lines += [
            "",
            "Code context (use ONLY element ids, classes, data-testid values and text found here "
            "when you write selectors; never invent selectors):",
            *code_lines,
        ]

    return "\n".join(requirement_lines)


def _generate_stp_plan(requirement: str, rerun_context: str = "") -> dict[str, Any]:
    generated = (
        generate_stp_data(requirement, with_usage=True, rerun_context=rerun_context)
        if rerun_context
        else generate_stp_data(requirement, with_usage=True)
    )
    if isinstance(generated, tuple):
        data, usage = generated
    else:
        data = generated
        usage = normalize_llm_usage()
    data["llm_usage"] = usage
    return data


def _get_client() -> genai.Client:
    return build_provider_client("gemini")


class STPValidationError(ValueError):
    """The model's plan broke a rule. Retrying right away with this message usually fixes it."""


def validate_stp_data(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise STPValidationError(
            f"Gemini returned {type(data).__name__} instead of a JSON object."
        )

    for section in ("summary", "metadata", "test_cases"):
        if section not in data:
            raise STPValidationError(f"Gemini response does not contain '{section}'.")

    if not isinstance(data["summary"], dict):
        raise STPValidationError("'summary' must be an object.")
    if not isinstance(data["metadata"], dict):
        raise STPValidationError("'metadata' must be an object.")
    if not isinstance(data["test_cases"], list) or not data["test_cases"]:
        raise STPValidationError("'test_cases' must be a non-empty list.")
    minimum = env_int("STP_MIN_TEST_CASES", 5, minimum=1)
    if len(data["test_cases"]) < minimum:
        raise STPValidationError(
            f"Only {len(data['test_cases'])} test cases were returned; at least {minimum} are required "
            "(positive, negative, boundary, validation and edge cases)."
        )

    for field in ("title",):
        if not isinstance(data["summary"].get(field), str) or not data["summary"][field].strip():
            raise STPValidationError(f"'summary.{field}' must be a non-empty string.")

    seen_tc_numbers: set[str] = set()
    for index, test_case in enumerate(data["test_cases"], start=1):
        if not isinstance(test_case, dict):
            raise STPValidationError(f"Test case {index} must be an object.")
        missing = [
            field for field in REQUIRED_TEST_CASE_FIELDS
            if not isinstance(test_case.get(field), str) or not test_case[field].strip()
        ]
        if missing:
            raise STPValidationError(
                f"Test case {index} is missing required string fields: {', '.join(missing)}."
            )

        tc_no = test_case["tc_no"].strip()
        if tc_no in seen_tc_numbers:
            raise STPValidationError(f"Test case number {tc_no} is used more than once; every tc_no must be unique.")
        seen_tc_numbers.add(tc_no)

        execution_steps = test_case.get("execution_steps")
        if not isinstance(execution_steps, list) or not execution_steps:
            raise STPValidationError(f"Test case {index} must include a non-empty 'execution_steps' list.")

        test_case["passed"] = ""
        test_case["failed"] = ""

        if test_case.get("requires_setup") is True and not any(
            isinstance(step, dict) and str(step.get("phase") or "").strip().lower() == "setup"
            for step in execution_steps
        ):
            raise STPValidationError(
                f"Test case {index} needs setup for its precondition but has no execution step with phase 'setup'."
            )

        for step_index, step in enumerate(execution_steps, start=1):
            if not isinstance(step, dict):
                raise STPValidationError(f"Test case {index} execution step {step_index} must be an object.")
            if not str(step.get("step") or "").strip():
                raise STPValidationError(f"Test case {index} execution step {step_index} is missing 'step'.")

            raw_actions = step.get("actions")
            if raw_actions is None:
                continue
            if not isinstance(raw_actions, list):
                raise STPValidationError(f"Test case {index} execution step {step_index} 'actions' must be a list.")

            try:
                normalized_actions = [normalize_stp_action(action) for action in raw_actions]
                if str(step.get("expected") or "").strip() and not any(
                    action["action"].startswith("assert_") for action in normalized_actions
                ):
                    raise ValueError("it has an expected outcome but no assertion action")
            except ValueError as exc:
                # One step the model could not express as exact actions is not worth rejecting the whole
                # plan: leave it intent-only and the executor plans it on the live page.
                log_agent_message(
                    f"[STP Preparation Agent] Test case {index} step {step_index}: dropping its actions "
                    f"({exc}); the execution agent will plan this step on the live page.",
                    level=logging.WARNING,
                )
                step["actions"] = None
                continue
            step["actions"] = normalized_actions

        unresolved = unknown_placeholders(execution_steps)
        if unresolved:
            raise STPValidationError(
                f"Test case {index} uses placeholders nothing can resolve: "
                + ", ".join("${" + name + "}" for name in unresolved)
                + ". Use ${TODAY}, ${YESTERDAY}, ${TOMORROW}, ${TODAY_PLUS_7} or ${TODAY_MINUS_5} style dates "
                "(a real number, never the letter N), or ${APP_USERNAME} and ${APP_PASSWORD}."
            )

    return data


def generate_stp_data(requirement: str, with_usage: bool = False, rerun_context: str = ""):
    model = _stp_model()
    outline = live_outline()
    prompt = f"""
You are an expert software test engineer.

Generate a System Test Plan from the requirement below.

Create comprehensive functional test cases covering:
- Positive scenarios
- Negative scenarios
- Boundary conditions where applicable
- Validation scenarios
- Error handling
- Relevant edge cases

Do not invent BRs, Use Cases, VPs, TRs or RFCs.
If they are not provided in the requirement, leave them blank.

Each test case must have a unique TC number.
For every test case, generate an `execution_steps` list containing concrete browser instructions.
Each execution step must include `step` and `expected`; include `data` for values/placeholders and `actions` when a deterministic Playwright action is known.
Use only these action names: goto, click, dblclick, hover, fill, select_option, check, uncheck, press, wait_for_text, wait, assert_text_visible, assert_text_absent, assert_url_contains, assert_title_contains, assert_element_visible, assert_value, assert_css, assert_dialog_shown.
A native browser dialog (alert, confirm, prompt) is accepted automatically; verify it with `assert_dialog_shown` and its `text`. Put that
assertion in the step that triggers the dialog.
Use `assert_text_visible` and `wait_for_text` only for text shown inside the page, never for the browser tab title; check the
title with `assert_title_contains`.
Every step with a non-empty `expected` must contain at least one assertion action. Navigation steps must include an assertion action for a visible application element.
For CSS assertions, use `assert_css` with `selector`, `property`, and `value`.

SELECTORS:
Write `actions` for a step ONLY when the requirement's code context shows the real element id, data-testid, aria-label,
role, class or visible text. Never invent or guess selectors. When you do not know the selector, omit `actions` for that
step and describe the intent in `step` and `data`; the execution agent will resolve the element on the live page.
Prefer, in this order: data-testid, aria-label or role, visible text, then structure (tag or class).

SHARED DATA AND SELECTORS:
The application may already contain records (seed data). Never state that it is empty. Create every record your test
needs with a unique value (for example a unique title or name) and scope every selector and assertion to the record or
row that contains that value, so it can never match another record. A selector must match exactly one element; never
rely on a bare class, tag or text that several records share.
Use the placeholders ${{TODAY}}, ${{YESTERDAY}}, ${{TOMORROW}}, ${{TODAY_PLUS_7}} / ${{TODAY_MINUS_5}} style offsets (always a real number of days, never the letter N) for dates; they are
replaced with YYYY-MM-DD at run time. Never hard-code a calendar date.
A step that changes the page and has a non-empty `expected` must assert the resulting state (a mark, message or text).
Put the placeholder ${{RUN_ID}} inside every title, name or text that a test creates (for example "Overdue ${{RUN_ID}}"). It is
replaced with a short unique id per run, so a record can never collide with seed data or with a repeated run.
The first step of every test case that needs the application open must be a plain navigation step; the execution agent already
opens the application, so do not repeat it with an empty or guessed assertion.

PRIORITY:
Set `priority` for each test case: "critical" for the main behaviour the requirement changes, "high" for its direct
negative/boundary cases, "medium" for regression of related behaviour, "low" for cosmetic checks.

PRECONDITIONS:
Every test case runs alone in a fresh browser session. Nothing created by another test case exists, and no user is logged in.
If a precondition needs application state (an existing record, a specific date, a logged-in user), set `requires_setup` to true
and start `execution_steps` with explicit steps that create that state through the UI. Mark each of those steps with
`"phase": "setup"` and every other step with `"phase": "test"`. For login use ${{APP_USERNAME}} and ${{APP_PASSWORD}} placeholders;
never write real credentials. If the precondition needs nothing beyond opening the application, set `requires_setup` to false.

IMPORTANT:
Return exactly ONE JSON OBJECT.
Do NOT return a JSON array.
Do NOT include markdown.
Do NOT include ```json.
Do NOT include explanations outside the JSON.

The JSON must have exactly this structure:

{{
    "summary": {{
        "title": "string",
        "version": "string"
    }},

    "metadata": {{
        "written_by": "string",
        "written_date": "string",
        "objective": "string",
        "environment": "string",
        "version": "string"
    }},

    "test_cases": [
        {{
            "tc_no": "TC001",
            "precondition": "string",
            "description": "string",
            "expected_result": "string",
            "requires_setup": false,
            "priority": "critical, high, medium or low",
            "execution_steps": [
                {{
                    "phase": "setup or test",
                    "step": "string",
                    "data": {{
                    }},
                    "expected": "string",
                    "actions": [
                        {{
                            "action": "goto",
                            "url": "relative-or-absolute-url"
                        }}
                    ]
                }}
            ],
            "brs": "",
            "use_case": "",
            "vps": "",
            "xqt": "",
            "passed": "",
            "failed": "",
            "regression": "",
            "regression_tested": "",
            "notes": "",
            "trs": "",
            "rfc": ""
        }}
    ]
}}

{outline.section}
REQUIREMENT:
{requirement}
{rerun_context}
"""

    max_validation_retries = _get_retry_setting("STP_LLM_MAX_VALIDATION_RETRIES", 3)
    client = _get_client()

    def attempt(model_override):
        """One model, until it returns a valid plan. A busy provider raises to call_with_retry."""
        use_model = model_override or model
        validation_failures = 0
        feedback = ""
        while True:
            try:
                reply = client.models.generate_content(
                    model=use_model,
                    contents=prompt + feedback,
                    config={"response_mime_type": "application/json"},
                )
                return reply, validate_stp_data(json.loads(reply.text)), use_model
            except (STPValidationError, ValueError) as exc:
                # The model answered, but wrongly. Show it the problem and ask again straight away;
                # waiting only helps when the service is busy.
                validation_failures += 1
                if validation_failures > max_validation_retries:
                    raise
                publish_progress(
                    "STP Preparation Agent",
                    f"Plan rejected ({exc}); asking again ({validation_failures}/{max_validation_retries}).",
                )
                feedback = (
                    f"\n\nYOUR PREVIOUS ANSWER WAS REJECTED: {exc}\n"
                    "Return the complete corrected JSON object and fix exactly this problem.\n"
                )

    try:
        # Waits and retries while Gemini is busy, then uses the shared fallback model if configured.
        response, validated, model = call_with_retry(
            attempt,
            "STP Preparation Agent",
            prefix="STP_LLM_",
            fallback_env="STP_FALLBACK_MODEL",
        )
    finally:
        client.close()

    corrected = fix_title_checks(validated, outline.hidden_title)
    if corrected:
        log_agent_message(
            f"[STP Preparation Agent] {corrected} check(s) looked for the browser tab title on the page; "
            "changed to a title check."
        )

    if with_usage:
        usage = normalize_llm_usage(response, provider="gemini", model=model)
        return validated, usage
    return validated


class STPGenerator:
    def __init__(self, template_path):
        self.template_path = template_path
        if template_path.exists():
            self.workbook = load_workbook(template_path)
        else:
            self.workbook = Workbook()
            self.workbook.active.title = "Summary"
            self.workbook.create_sheet("S001")

        self.summary = self.workbook["Summary"]
        self.scenario = self.workbook["S001"]
        self._remove_cells_outside_test_area()

    def _remove_cells_outside_test_area(self):
        """Remove stale template cells that can expand the worksheet to a huge range."""
        for coordinate in list(self.scenario._cells):
            row, _ = coordinate
            if row > TESTCASE_START_ROW:
                del self.scenario._cells[coordinate]

    def update_summary(self, title, version):
        self.summary["A1"] = title
        self.summary["A2"] = f"STP Version : {version}"

    def update_metadata(self, written_by, written_date, objective, environment, version):
        self.scenario["C2"] = written_by
        self.scenario["C3"] = written_date
        self.scenario["C4"] = objective
        self.scenario["C6"] = environment
        self.scenario["C7"] = version

    def clear_summary_scenario(self):
        for col in range(1, 10):
            self.summary.cell(4, col).value = None

        for col in range(1, 10):
            self.summary.cell(5, col).value = None

        self.summary["B5"] = "Total"

    def update_summary_scenario(self, scenario, description):
        self.summary["A4"] = scenario.name
        self.summary["B4"] = description

        total_brs = sum(1 for tc in scenario.test_cases if tc.brs and str(tc.brs).strip())
        total_vps = sum(1 for tc in scenario.test_cases if tc.vps and str(tc.vps).strip())
        total_regressions = sum(
            1 for tc in scenario.test_cases if str(tc.regression).strip().lower() == "yes"
        )
        total_xqt = sum(1 for tc in scenario.test_cases if tc.xqt and str(tc.xqt).strip())

        self.summary["C4"] = total_brs
        self.summary["D4"] = total_vps
        self.summary["E4"] = total_regressions
        self.summary["F4"] = total_xqt

        self.summary["G4"] = 0
        self.summary["H4"] = 0
        self.summary["I4"] = 0

        self.summary["B5"] = "Total"
        for col in range(3, 10):
            cell = self.summary.cell(5, col)
            source_cell = self.summary.cell(4, col)
            cell.value = f"=SUM({source_cell.coordinate})"

    def update_execution_summary(self, scenario):
        test_cases = scenario.test_cases
        total_test_cases = len(test_cases)
        total_vps = sum(1 for tc in test_cases if tc.vps and str(tc.vps).strip())

        passed = 0
        failed = 0

        regressions = sum(1 for tc in test_cases if str(tc.regression).strip().lower() == "yes")
        regression_tested = sum(
            1 for tc in test_cases if str(tc.regression_tested).strip().lower() == "yes"
        )

        self.scenario["C9"] = total_test_cases
        self.scenario["C10"] = total_vps
        self.scenario["C11"] = passed
        self.scenario["C12"] = failed
        self.scenario["C13"] = regressions
        self.scenario["C14"] = regression_tested

    def copy_row_style(self, source_row, target_row):
        for col in range(1, len(COLUMNS) + 1):
            source = self.scenario.cell(source_row, col)
            target = self.scenario.cell(target_row, col)

            target.font = copy(source.font)
            target.fill = copy(source.fill)
            target.border = copy(source.border)
            target.alignment = copy(source.alignment)
            target.number_format = copy(source.number_format)
            target.protection = copy(source.protection)

        self.scenario.row_dimensions[target_row].height = self.scenario.row_dimensions[source_row].height

    def clear_existing_test_cases(self):
        row = TESTCASE_START_ROW
        while self.scenario.cell(row, 1).value is not None:
            for col in range(1, len(COLUMNS) + 1):
                self.scenario.cell(row, col).value = None
            row += 1

    def write_test_cases(self, scenario):
        start = TESTCASE_START_ROW
        required_rows = len(scenario.test_cases)
        if required_rows > 1:
            self.scenario.insert_rows(start + 1, len(scenario.test_cases) - 1)
            for row in range(start + 1, start + len(scenario.test_cases)):
                self.copy_row_style(start, row)

        for index, tc in enumerate(scenario.test_cases):
            row = start + index
            self.scenario.cell(row, 1).value = tc.tc_no
            self.scenario.cell(row, 2).value = tc.precondition
            self.scenario.cell(row, 3).value = tc.description
            self.scenario.cell(row, 4).value = tc.expected_result
            self.scenario.cell(row, 5).value = tc.brs
            self.scenario.cell(row, 6).value = tc.use_case
            self.scenario.cell(row, 7).value = tc.vps
            self.scenario.cell(row, 8).value = tc.xqt
            self.scenario.cell(row, 9).value = tc.passed
            self.scenario.cell(row, 10).value = tc.failed
            self.scenario.cell(row, 11).value = tc.regression
            self.scenario.cell(row, 12).value = tc.regression_tested
            self.scenario.cell(row, 13).value = tc.notes
            self.scenario.cell(row, 14).value = tc.trs
            self.scenario.cell(row, 15).value = tc.rfc

    def save(self, output_path):
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self.workbook.save(output_path)


def build_scenario(data: dict) -> Scenario:
    scenario = Scenario(name="S001")
    for test_case in data["test_cases"]:
        scenario.test_cases.append(
            TestCase(
                **{
                    field: test_case.get(field, "")
                    for field in TestCase.__dataclass_fields__
                }
            )
        )
    return scenario


def _safe_output_stem(title: str) -> str:
    stem = re.sub(r"^system test plan\s*-\s*", "", title.strip(), flags=re.IGNORECASE)
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    return (stem or "STP")[:120]


def _ticket_output_path(ticket_id: str) -> Path:
    """One workbook per ticket, so two tickets with similar titles never overwrite each other."""
    safe_ticket = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', "_", ticket_id.strip()).strip("._") or "STP"
    return DEFAULT_OUTPUT_DIR / f"{safe_ticket}_STP.xlsx"


def _overwrite_output_path(output_path: Path) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        try:
            output_path.unlink()
        except OSError as exc:
            # Usually the workbook is open in Excel. Do not lose a generated plan over it: write a new file.
            alternative = output_path.with_name(f"{output_path.stem}_{datetime.now():%Y%m%d_%H%M%S}{output_path.suffix}")
            log_agent_message(
                f"[STP Preparation Agent] {output_path.name} is in use ({exc}); "
                f"saving to {alternative.name} instead.",
                level=logging.WARNING,
            )
            return alternative
    return output_path


def generate_workbook(
    requirement: str,
    template_path: Path = DEFAULT_TEMPLATE,
    output_path: Optional[Path] = None,
    written_by: str = "System",
    environment: str = "Test",
    version: str = "1.0",
    data: Optional[dict[str, Any]] = None,
) -> Path:
    data = data or generate_stp_data(requirement)
    output_path = output_path or (DEFAULT_OUTPUT_DIR / f"{_safe_output_stem(data['summary']['title'])}.xlsx")
    output_path = _overwrite_output_path(Path(output_path))
    scenario = build_scenario(data)
    generator = STPGenerator(template_path)

    generator.update_summary(data["summary"]["title"], version)
    generator.update_metadata(
        written_by=written_by,
        written_date=date.today().strftime("%d-%b-%Y"),
        objective=data["metadata"].get("objective", data["summary"]["title"]),
        environment=environment,
        version=version,
    )
    generator.clear_summary_scenario()
    generator.update_summary_scenario(
        scenario,
        data["summary"]["title"].replace("System Test Plan - ", ""),
    )
    generator.clear_existing_test_cases()
    generator.write_test_cases(scenario)
    generator.update_execution_summary(scenario)
    generator.save(output_path)

    load_workbook(output_path).close()
    return output_path


def run_stp_preparation(state: AgentState) -> dict[str, Any]:
    live_input = _extract_live_stp_input(state)
    ticket_id = live_input["ticket_id"]
    requirement = _build_requirement_from_state(state)
    summary = live_input["summary"]
    issue_scope = live_input["issue_scope"]

    note = partial(publish_progress, "STP Preparation Agent")
    new_logs = [
        note(f"Starting STP preparation for ticket '{ticket_id}': {summary}"),
        note(f"Issue scope {issue_scope}; {len(live_input['verification_steps'])} validation step(s) and "
             f"{len(live_input['expected_results'])} expected result(s) captured."),
    ]

    log_agent_file(
        "stp_preparation",
        "input",
        ticket_id,
        input_data={
            "ticket_id": ticket_id,
            "summary": summary,
            "issue_scope": issue_scope,
            "issue_summary": live_input["reported_problem"],
            "root_cause": live_input["likely_root_cause"],
            "recommendation": live_input["primary_recommendation"],
            "validation_steps": live_input["verification_steps"],
            "expected_results": live_input["expected_results"],
            "regression_checks": live_input["regression_checks"],
        },
    )

    try:
        new_logs.append(note("Asking the model for a test plan."))
        stp_plan = _generate_stp_plan(requirement, rerun_prompt_context(state, "stp_preparation"))
        new_logs.append(note("Test plan accepted. Writing the workbook."))
        output_path = generate_workbook(
            requirement=requirement,
            output_path=_ticket_output_path(ticket_id),
            written_by="System",
            environment="Test",
            version="1.0",
            data=stp_plan,
        )
        stp_plan["ticket_id"] = ticket_id
        stp_plan["output_path"] = str(output_path)
        stp_plan["artifact_path"] = str(output_path)
        stp_plan["source"] = "gemini"

        new_logs.append(note(f"STP workbook generated successfully at {output_path}."))
        log_agent_file(
            "stp_preparation",
            "final_result",
            ticket_id,
        )

        return {
            "stp_plan": stp_plan,
            "logs": new_logs,
            "current_step": "stp_preparation",
            "completed_steps": ["stp_preparation"],
            "step_outputs": {"stp_preparation": stp_plan},
            "pending_approval": "stp_preparation",
            "pending_retry": None,
            "approval_next": "stp_execution",
            "llm_usage": stp_plan.get("llm_usage") or normalize_llm_usage(provider="gemini", model=_stp_model()),
            "error": None,
        }
    except Exception as exc:
        error_message = f"STP preparation failed: {exc}"
        new_logs.extend([
            note(f"Error: {error_message}"),
            note("Retry STP preparation after resolving the reported issue."),
        ])

        # Keep the graph at its retry gate, but never treat a failed result as approvable output.
        failed_output = {"ticket_id": ticket_id, "error": error_message, "test_cases": []}
        return {
            "stp_plan": None,
            "logs": new_logs,
            "current_step": "stp_preparation",
            "completed_steps": [],
            "step_outputs": {"stp_preparation": failed_output},
            "pending_approval": None,
            "pending_retry": "stp_preparation",
            "approval_next": None,
            "error": error_message,
        }


def _get_retry_setting(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _is_retryable_stp_error(error: Exception) -> bool:
    return is_transient_llm_error(error)


STP_ACTION_ALIASES = {
    "assertVisible": "assert_element_visible",
    "assertCss": "assert_css",
    "assertTextVisible": "assert_text_visible",
    "assertTextAbsent": "assert_text_absent",
    "assertUrlContains": "assert_url_contains",
    "assertTitleContains": "assert_title_contains",
    "assertValue": "assert_value",
}

STP_ACTION_NAMES = {
    "goto",
    "click",
    "dblclick",
    "hover",
    "fill",
    "select_option",
    "check",
    "uncheck",
    "press",
    "wait_for_text",
    "wait",
    "assert_text_visible",
    "assert_text_absent",
    "assert_url_contains",
    "assert_title_contains",
    "assert_element_visible",
    "assert_value",
    "assert_css",
    "assert_dialog_shown",
}


def normalize_stp_action(action: Any) -> dict[str, Any]:
    if not isinstance(action, dict):
        raise ValueError("STP execution action must be an object.")

    normalized = dict(action)
    action_name = str(normalized.get("action") or "").strip()
    action_name = STP_ACTION_ALIASES.get(action_name, action_name)
    normalized["action"] = action_name

    if action_name not in STP_ACTION_NAMES:
        raise ValueError(f"Unsupported STP execution action '{action_name}'.")

    # Models often swap `text` and `value`; accept either spelling.
    if action_name in {"assert_text_visible", "assert_text_absent", "wait_for_text", "assert_dialog_shown"}:
        if not str(normalized.get("text") or "").strip() and str(normalized.get("value") or "").strip():
            normalized["text"] = normalized["value"]
    elif action_name in {"assert_url_contains", "assert_title_contains", "assert_value"}:
        if "value" not in normalized and str(normalized.get("text") or "").strip():
            normalized["value"] = normalized["text"]

    if action_name in {"fill", "select_option"}:
        if "value" not in normalized:
            raise ValueError(f"STP action '{action_name}' requires 'value'.")
    elif action_name in {"assert_text_visible", "assert_text_absent", "wait_for_text", "assert_dialog_shown"}:
        if not str(normalized.get("text") or "").strip():
            raise ValueError(f"STP action '{action_name}' requires 'text'.")
    elif action_name in {"assert_url_contains", "assert_title_contains", "assert_value"}:
        if "value" not in normalized:
            raise ValueError(f"STP action '{action_name}' requires 'value'.")
        if action_name != "assert_value" and not str(normalized.get("value") or "").strip():
            raise ValueError(f"STP action '{action_name}' requires a non-empty 'value'.")
    elif action_name in {"assert_element_visible", "click", "dblclick", "hover", "check", "uncheck"}:
        if not normalized.get("element_id") and not normalized.get("selector"):
            raise ValueError(f"STP action '{action_name}' requires 'element_id' or 'selector'.")
    elif action_name == "assert_css":
        if not normalized.get("element_id") and not normalized.get("selector"):
            raise ValueError("STP action 'assert_css' requires 'element_id' or 'selector'.")
        if not str(normalized.get("property") or "").strip():
            raise ValueError("STP action 'assert_css' requires 'property'.")
        if "value" not in normalized:
            raise ValueError("STP action 'assert_css' requires 'value'.")

    return normalized
