from code_review_agent.models import ChangedRegion, Finding, ReviewInput, TicketDetails, LLMReviewResult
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


def test_critical_llm_security_finding_fails():
    orchestrator = CodeReviewOrchestrator()
    llm_result = LLMReviewResult.model_validate({
        "issueAddressed": True,
        "rootCauseResolved": True,
        "changeStatus": "CORRECT",
        "confidence": 95,
        "summary": "The fix logic is correct but contains a command execution vulnerability.",
        "findings": [{
            "severity": "CRITICAL",
            "category": "security",
            "title": "Command Injection Risk",
            "description": "Untrusted input reaches a shell command and can allow unauthorized command execution.",
            "line": 7,
        }],
    })

    overall, issue_addressed, root_cause_resolved, change_status, reason = orchestrator._determine_result(
        [], llm_result, "",
    )

    assert overall == "FAIL"
    assert issue_addressed is True
    assert root_cause_resolved is True
    assert change_status == "INCORRECT"
    assert "Command Injection Risk" in reason


def test_llm_summary_can_be_preserved_as_detailed_analysis():
    llm_result = LLMReviewResult.model_validate({
        "issueAddressed": False,
        "rootCauseResolved": False,
        "changeStatus": "INCORRECT",
        "confidence": 95,
        "summary": "dangerouslySetInnerHTML renders dynamic customer HTML without sanitization.",
        "findings": [],
    })

    fallback = Finding(
        severity="MEDIUM",
        category="general",
        title="LLM correctness and security analysis",
        description=llm_result.summary,
        file="CustomerProfile.tsx",
        line=18,
        recommendation="Review the LLM summary and deterministic findings before merge.",
        source="llm",
        confidence=0.95,
    )

    assert fallback.source == "llm"
    assert fallback.confidence == 0.95
    assert "dangerouslySetInnerHTML" in fallback.description
