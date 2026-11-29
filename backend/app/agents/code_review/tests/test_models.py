import pytest
from pydantic import ValidationError

from code_review_agent.models import ReviewInput


def test_valid_input_without_acceptance_criteria():
    payload = {
        "ticket": {"id": "BUG-1", "summary": "Fix an issue", "description": "The value must be validated."},
        "changedRegion": {
            "file": "page.asp",
            "lineStart": 1,
            "lineEnd": 2,
            "beforeCode": "Request('id')",
            "afterCode": "If IsNumeric(Request('id')) Then",
        },
    }

    review_input = ReviewInput.model_validate(payload)

    assert review_input.ticket.id == "BUG-1"
    assert review_input.changed_region.after_code


def test_invalid_line_range_is_rejected():
    payload = {
        "ticket": {"id": "BUG-1", "summary": "Fix an issue"},
        "changedRegion": {
            "file": "page.asp",
            "lineStart": 10,
            "lineEnd": 2,
            "beforeCode": "old",
            "afterCode": "new",
        },
    }

    with pytest.raises(ValidationError):
        ReviewInput.model_validate(payload)


def test_development_report_flat_input_is_normalized():
    payload = {
        "ticket_id": "LMSC-132311",
        "summary": "Fix user lookup",
        "description": "The lookup must validate the submitted ID.",
        "expected_output": "Safe user record",
        "actual_output": "SQL injection",
        "affected_area": "ASP user lookup",
        "root_cause": {
            "status": "CONFIRMED",
            "file": "pages/user.asp",
            "function": "LoadUser",
            "line_range": "42-48",
            "reason": "Request value concatenated into SQL",
            "alternative_causes": [],
        },
        "evidence": [{
            "file": "pages/user.asp",
            "function": "LoadUser",
            "line_range": "42-48",
            "snippet": "sql = & Request(\"ID\")",
            "relationship": "DIRECT_CODE",
            "reason": "Unsafe SQL construction",
            "confidence": 0.95,
        }],
        "recommended_fix_strategy": "Use parameterized SQL",
        "minimum_safe_change": "Validate input and parameterize the query",
        "alternative_fix_strategies": ["Use an allowlisted numeric parser"],
        "potential_risks": ["Breaking legacy ID formats"],
        "Before_code": "sql = \"SELECT * FROM USERS WHERE ID=\" & Request(\"ID\")",
        "Developed_code": "Dim userId\nIf IsNumeric(Request(\"ID\")) Then",
    }

    review_input = ReviewInput.model_validate(payload)

    assert review_input.ticket.id == "LMSC-132311"
    assert review_input.ticket.expected_output == "Safe user record"
    assert review_input.changed_region.file == "pages/user.asp"
    assert review_input.changed_region.line_start == 42
    assert review_input.changed_region.line_end == 48
    assert review_input.changed_region.before_code.startswith("sql =")
    assert review_input.changed_region.after_code.startswith("Dim userId")
    assert review_input.evidence[0].confidence == 0.95


def test_nested_development_report_with_developed_code_only():
    payload = {
        "ticket_context": {
            "ticket_id": "LMSC-95167",
            "reported_problem": "IATAAWBservice returns 500 when C$EHTS is H",
            "affected_area": "IATAAWBservice",
            "actual_output": "500 internal error",
            "expected_output": "Successful processing",
            "observations": ["The issue occurs when C$EHTS is H."],
        },
        "localized_defect": {
            "file": "iataawbservice.asp",
            "artifact_name": "MainBlock_3422",
            "start_line": 3422,
            "end_line": 3427,
            "defective_line": 3424,
            "defective_code": 'Replace(sXMLTemp,"&amp;","&")',
            "explanation": "Entity references may be corrupted.",
        },
        "Developed_code": 'MSXMLObj.loadXML(sXMLTemp)',
    }

    review_input = ReviewInput.model_validate(payload)

    assert review_input.ticket.id == "LMSC-95167"
    assert "500" in review_input.ticket.actual_output
    assert review_input.changed_region.file == "iataawbservice.asp"
    assert review_input.changed_region.function == "MainBlock_3422"
    assert review_input.changed_region.line_start == 3422
    assert review_input.changed_region.line_end == 3427
    assert review_input.changed_region.before_code == ""
    assert review_input.changed_region.after_code == "MSXMLObj.loadXML(sXMLTemp)"
