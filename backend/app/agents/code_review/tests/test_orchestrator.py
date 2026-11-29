from code_review_agent.models import ChangedRegion, ReviewInput, TicketDetails
from code_review_agent.orchestrator import CodeReviewOrchestrator


def test_critical_static_finding_skips_gemini():
    review_input = ReviewInput(
        ticket=TicketDetails(id="BUG-2", summary="Fix SQL", description="The ID must be handled safely."),
        changedRegion=ChangedRegion(
            file="pages/user.asp",
            function="LoadUser",
            beforeCode='sql = "SELECT * FROM USERS WHERE ID=" & Request("ID")',
            afterCode='sql = "SELECT * FROM USERS WHERE ID=" & Request("ID")\nSet objRS = objConn.Execute(sql)',
        ),
    )

    report = CodeReviewOrchestrator(api_key="configured-but-not-called").review(review_input)

    assert report.overall_result == "FAIL"
    assert report.ready_for_merge is False
    assert "LLM skipped" in report.llm_provider_error


def test_missing_developed_code_returns_insufficient_input():
    review_input = ReviewInput.model_validate({
        "ticket_id": "BUG-3",
        "summary": "Fix validation",
        "description": "Reject invalid IDs.",
        "root_cause": {"file": "page.asp", "function": "Validate", "line_range": "10-12"},
        "Before_code": "If userId = \"\" Then",
        "Developed_code": "",
    })

    report = CodeReviewOrchestrator().review(review_input)

    assert report.overall_result == "INSUFFICIENT_INPUT"
    assert report.ready_for_merge is False
    assert "Developed_code" in report.llm_provider_error
