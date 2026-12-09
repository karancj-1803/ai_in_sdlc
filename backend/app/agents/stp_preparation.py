import argparse
import json
import os
import re
import time
from copy import copy
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from dotenv import load_dotenv
from google import genai
from openpyxl import Workbook, load_workbook

from app.graph.state import AgentState
from app.utils import log_agent_file, log_agent_terminal, normalize_llm_usage


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_TEMPLATE = BASE_DIR / "Template" / "STP_Template.xlsx"
DEFAULT_OUTPUT_DIR = BASE_DIR / "Output"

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


def load_input_data(file_path):
    with open(file_path, "r", encoding="utf-8") as file:
        data = json.load(file)

    scenario = Scenario(name="S001")
    for tc in data["test_cases"]:
        scenario.test_cases.append(
            TestCase(
                tc_no=tc["tc_no"],
                precondition=tc["precondition"],
                description=tc["description"],
                expected_result=tc["expected_result"],
                execution_steps=tc.get("execution_steps", []),
            )
        )

    return data, scenario


load_dotenv()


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

    return "\n".join(requirement_lines)


def _generate_stp_plan(requirement: str, ticket_id: str) -> dict[str, Any]:
    generated = generate_stp_data(requirement, with_usage=True)
    if isinstance(generated, tuple):
        data, usage = generated
    else:
        data = generated
        usage = normalize_llm_usage()
    data["llm_usage"] = usage
    return data


def _get_client() -> genai.Client:
    api_key = os.getenv("STP_PREPARATION_AGENT_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GOOGLE_API_KEY is not configured. Add it to .env or the environment."
        )
    return genai.Client(api_key=api_key)


def validate_stp_data(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError(
            f"Gemini returned {type(data).__name__} instead of a JSON object."
        )

    for section in ("summary", "metadata", "test_cases"):
        if section not in data:
            raise ValueError(f"Gemini response does not contain '{section}'.")

    if not isinstance(data["summary"], dict):
        raise ValueError("'summary' must be an object.")
    if not isinstance(data["metadata"], dict):
        raise ValueError("'metadata' must be an object.")
    if not isinstance(data["test_cases"], list) or not data["test_cases"]:
        raise ValueError("'test_cases' must be a non-empty list.")

    for field in ("title",):
        if not isinstance(data["summary"].get(field), str) or not data["summary"][field].strip():
            raise ValueError(f"'summary.{field}' must be a non-empty string.")

    for index, test_case in enumerate(data["test_cases"], start=1):
        if not isinstance(test_case, dict):
            raise ValueError(f"Test case {index} must be an object.")
        missing = [
            field for field in REQUIRED_TEST_CASE_FIELDS
            if not isinstance(test_case.get(field), str) or not test_case[field].strip()
        ]
        if missing:
            raise ValueError(
                f"Test case {index} is missing required string fields: {', '.join(missing)}."
            )

        execution_steps = test_case.get("execution_steps")
        if not isinstance(execution_steps, list) or not execution_steps:
            raise ValueError(f"Test case {index} must include a non-empty 'execution_steps' list.")

        test_case["passed"] = ""
        test_case["failed"] = ""
        for step_index, step in enumerate(execution_steps, start=1):
            if not isinstance(step, dict):
                raise ValueError(f"Test case {index} execution step {step_index} must be an object.")
            if not str(step.get("step") or "").strip():
                raise ValueError(f"Test case {index} execution step {step_index} is missing 'step'.")

            raw_actions = step.get("actions")
            if raw_actions is None:
                continue
            if not isinstance(raw_actions, list):
                raise ValueError(f"Test case {index} execution step {step_index} 'actions' must be a list.")

            normalized_actions = [normalize_stp_action(action) for action in raw_actions]
            step["actions"] = normalized_actions

            expected = str(step.get("expected") or "").strip()
            if expected:
                has_assertion = any(action["action"].startswith("assert_") for action in normalized_actions)
                if not has_assertion:
                    raise ValueError(
                        f"Test case {index} execution step {step_index} has an expected outcome "
                        "but no assertion action."
                    )

    return data


def generate_stp_data(requirement: str, with_usage: bool = False):    
    model = os.getenv("GOOGLE_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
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
Use only these action names: goto, click, dblclick, hover, fill, select_option, check, uncheck, press, wait_for_text, wait, assert_text_visible, assert_text_absent, assert_url_contains, assert_title_contains, assert_element_visible, assert_value, assert_css.
Every step with a non-empty `expected` must contain at least one assertion action. Navigation steps must include an assertion action for a visible application element.
For CSS assertions, use `assert_css` with `selector`, `property`, and `value`.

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
            "execution_steps": [
                {{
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

REQUIREMENT:
{requirement}
"""

    max_retries = _get_retry_setting("STP_LLM_MAX_RETRIES", 3)
    backoff_seconds = _get_retry_setting("STP_LLM_RETRY_BACKOFF_SECONDS", 1)
    max_backoff_seconds = _get_retry_setting("STP_LLM_MAX_RETRY_BACKOFF_SECONDS", 30)

    client = _get_client()
    response = None
    validated = None
    try:
        for attempt in range(max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config={"response_mime_type": "application/json"},
                )
                data = json.loads(response.text)
                validated = validate_stp_data(data)
                break
            except Exception as exc:
                if attempt >= max_retries or not _is_retryable_stp_error(exc):
                    raise

                delay = min(backoff_seconds * (2 ** attempt), max_backoff_seconds)
                print(
                    f"[STP Preparation Agent] Gemini attempt {attempt + 1} failed; "
                    f"retrying in {delay}s: {exc}"
                )
                time.sleep(delay)
    finally:
        client.close()

    if with_usage:
        usage = normalize_llm_usage(response, provider="google", model=model)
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
        total_xqt = sum(1 for tc in scenario.test_cases if tc.xqt and str(tc.xqt).strip)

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


def confirm_gemini_submission(requirement: str) -> bool:
    print("\nThe following requirement will be sent to Google Gemini:\n")
    print("-" * 50)
    print(requirement)
    print("-" * 50)
    print("\nThis content will leave the local machine.")

    try:
        response = input("Do you approve sending it to Gemini? [y/N]: ")
    except EOFError:
        return False

    return response.strip().lower() in {"y", "yes"}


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


def _overwrite_output_path(output_path: Path) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    return output_path


def generate_workbook(
    requirement: str,
    template_path: Path = DEFAULT_TEMPLATE,
    output_path: Optional[Path] = None,
    written_by: str = "Utkarsh Mandilwar",
    environment: str = "Test",
    version: str = "1.0",
    approval_callback: Callable[[str], bool] = confirm_gemini_submission,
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
    timestamp = datetime.now().strftime("%H:%M:%S")
    live_input = _extract_live_stp_input(state)
    ticket_id = live_input["ticket_id"]
    requirement = _build_requirement_from_state(state)
    summary = live_input["summary"]
    issue_scope = live_input["issue_scope"]

    new_logs = [
        f"[{timestamp}] [STP Preparation Agent] Starting STP preparation for ticket '{ticket_id}'.",
        f"[{timestamp}] [STP Preparation Agent] Summary: {summary}",
        f"[{timestamp}] [STP Preparation Agent] Issue scope: {issue_scope}",
        f"[{timestamp}] [STP Preparation Agent] Validation steps captured: {len(live_input['verification_steps'])}",
        f"[{timestamp}] [STP Preparation Agent] Expected results captured: {len(live_input['expected_results'])}",
    ]

    log_agent_terminal("stp_preparation", "start", ticket_id)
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
        stp_plan = _generate_stp_plan(requirement, ticket_id)
        output_path = generate_workbook(
            requirement=requirement,
            output_path=DEFAULT_OUTPUT_DIR / f"{_safe_output_stem(stp_plan['summary']['title'])}.xlsx",
            written_by="System",
            environment="Test",
            version="1.0",
            approval_callback=lambda _requirement: True,
            data=stp_plan,
        )
        stp_plan["ticket_id"] = ticket_id
        stp_plan["output_path"] = str(output_path)
        stp_plan["artifact_path"] = str(output_path)
        stp_plan["source"] = "gemini"

        new_logs.extend(
            [
                f"[{timestamp}] [STP Preparation Agent] STP data generated successfully for ticket '{ticket_id}'.",
                f"[{timestamp}] [STP Preparation Agent] STP workbook generated successfully at {output_path}.",
            ]
        )
        log_agent_terminal("stp_preparation", "complete", ticket_id)
        log_agent_file(
            "stp_preparation",
            "final_result",
            ticket_id,
            output_data={
                "stp_plan": stp_plan,
                "output_path": str(output_path),
            },
        )

        return {
            "stp_plan": stp_plan,
            "logs": new_logs,
            "current_step": "stp_preparation",
            "completed_steps": ["stp_preparation"],
            "step_outputs": {"stp_preparation": stp_plan},
            "pending_approval": "stp_preparation",
            "approval_next": "stp_execution",
            "llm_usage": stp_plan.get("llm_usage") or normalize_llm_usage(provider="google", model=os.getenv("GOOGLE_MODEL", "gemini-3.6-flash")),
            "error": None,
        }
    except Exception as exc:
        error_message = (
            f"STP preparation requires valid live ticket and analysis data; generation failed: {exc}"
        )
        new_logs.extend(
            [
                f"[{timestamp}] [STP Preparation Agent] Error: {error_message}",
            ]
        )
        log_agent_terminal("stp_preparation", "error", ticket_id, error=error_message)
        log_agent_file("stp_preparation", "error", ticket_id, error=error_message)
        raise ValueError(error_message) from exc


def _get_retry_setting(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _is_retryable_stp_error(error: Exception) -> bool:
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        status_code = getattr(getattr(error, "response", None), "status_code", None)

    if status_code is not None:
        try:
            code = int(status_code)
            if code == 429 or 500 <= code <= 599:
                return True
        except (TypeError, ValueError):
            pass

    if isinstance(error, (json.JSONDecodeError, ValueError)):
        return True

    transient_names = (
        "deadline",
        "timeout",
        "timed out",
        "too many requests",
        "rate limit",
        "resource exhausted",
        "service unavailable",
        "gateway timeout",
        "internal server error",
        "bad gateway",
        "connection",
        "temporar",
    )
    message = str(error).lower()
    error_name = type(error).__name__.lower()
    return any(marker in message or marker in error_name for marker in transient_names)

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

    if action_name in {"fill", "select_option"}:
        if "value" not in normalized:
            raise ValueError(f"STP action '{action_name}' requires 'value'.")
    elif action_name in {"assert_text_visible", "assert_text_absent", "wait_for_text"}:
        if not str(normalized.get("text") or "").strip():
            raise ValueError(f"STP action '{action_name}' requires 'text'.")
    elif action_name in {"assert_url_contains", "assert_title_contains", "assert_value"}:
        if "value" not in normalized:
            raise ValueError(f"STP action '{action_name}' requires 'value'.")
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
