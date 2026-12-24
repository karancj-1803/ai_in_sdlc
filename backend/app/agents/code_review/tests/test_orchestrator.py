import os
from unittest.mock import patch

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


def test_orchestrator_uses_shared_model_by_default():
    with patch.dict(
        os.environ,
        {
            "API_PROVIDER": "gemini",
            "LLM_MODEL": "shared-model",
            "GEMINI_MODEL": "provider-model",
        },
        clear=False,
    ), patch("code_review_agent.orchestrator.GeminiProvider") as provider:
        CodeReviewOrchestrator(api_key="shared-key")

    provider.assert_called_once()
    assert provider.call_args.args[:2] == ("shared-key", "shared-model")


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


def test_high_llm_security_finding_fails_and_is_reported():
    review_input = ReviewInput(
        ticket=TicketDetails(id="BUG-XSS-1", summary="Render task details safely", description="Check the updated task component."),
        changedRegion=ChangedRegion(
            file="src/components/TaskForm.jsx",
            function="TaskForm",
            beforeCode="old();",
            afterCode="const updated = true;",
        ),
    )

    class HighFindingProvider:
        model = "mock-gemini"

        def generate(self, system_prompt, prompt):
            return ({
                "issueAddressed": True,
                "rootCauseResolved": True,
                "changeStatus": "CORRECT",
                "confidence": 95,
                "summary": "The requested change is present, but unsafe HTML rendering remains.",
                "findings": [{
                    "severity": "HIGH",
                    "category": "security",
                    "title": "Unsafe React HTML sink",
                    "description": "Untrusted task content is rendered as HTML and may execute script.",
                    "file": "src/components/TaskForm.jsx",
                    "line": 12,
                    "recommendation": "Render the title as text or sanitize it with a trusted sanitizer.",
                }],
            }, {"promptTokens": 300, "completionTokens": 100, "totalTokens": 400}, "")

    orchestrator = CodeReviewOrchestrator()
    orchestrator.provider = HighFindingProvider()
    report = orchestrator.review(review_input)

    assert report.overall_result == "FAIL"
    assert report.ready_for_merge is False
    assert report.review_findings[0].severity == "HIGH"
    assert report.review_findings[0].title == "Unsafe React HTML sink"
    assert "high LLM finding" in report.final_decision_reason


def test_high_static_xss_finding_fails_without_gemini():
    review_input = ReviewInput(
        ticket=TicketDetails(id="BUG-XSS-2", summary="Render task details safely", description="Review the complete updated task component."),
        changedRegion=ChangedRegion(
            file="src/components/TaskForm.jsx",
            function="TaskForm",
            afterCode='<div dangerouslySetInnerHTML={{ __html: title }} />',
        ),
    )

    orchestrator = CodeReviewOrchestrator()
    orchestrator.provider = None
    report = orchestrator.review(review_input)

    assert report.overall_result == "FAIL"
    assert report.ready_for_merge is False
    assert report.standards_analysis.blocking_findings == 1
    assert report.standards_analysis.findings[0].severity == "HIGH"
    assert report.standards_analysis.findings[0].title == "Unsafe React or DOM HTML sink"
    assert "high deterministic finding" in report.final_decision_reason


def test_high_static_xss_finding_fails_multi_file_review():
    review_input = ReviewInput(
        ticket=TicketDetails(id="BUG-XSS-3", summary="Render task details safely", description="Review all changed task files."),
        changedRegions=[
            ChangedRegion(
                file="src/components/TaskForm.jsx",
                function="TaskForm",
                afterCode='<div dangerouslySetInnerHTML={{ __html: title }} />',
            ),
            ChangedRegion(
                file="src/components/TaskList.jsx",
                function="TaskList",
                afterCode="export default function TaskList() { return null }",
            ),
        ],
    )

    orchestrator = CodeReviewOrchestrator()
    orchestrator.provider = None
    report = orchestrator.review(review_input)

    assert report.overall_result == "FAIL"
    assert report.ready_for_merge is False
    assert report.changed_regions[0].overall_result == "FAIL"
    assert report.changed_regions[0].blocking_findings == 1
    assert report.changed_regions[0].findings[0].severity == "HIGH"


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


def test_multi_file_llm_verdicts_are_normalized():
    llm_result = LLMReviewResult.model_validate({
        "issueAddressed": True,
        "rootCauseResolved": True,
        "changeStatus": "CORRECT",
        "confidence": 98,
        "summary": "All file fixes are consistent.",
        "fileVerdicts": [
            {
                "file": "api/bookings.php",
                "issueAddressed": True,
                "rootCauseResolved": True,
                "changeStatus": "CORRECT",
                "confidence": 99,
                "summary": "Prepared statements fix the PHP SQL issue.",
            },
            {
                "file": "database/booking_export.sql",
                "issueAddressed": True,
                "rootCauseResolved": True,
                "changeStatus": "PARTIAL",
                "confidence": 85,
                "summary": "Query is parameterized but tenant enforcement needs review.",
            },
        ],
        "findings": [],
    })

    assert len(llm_result.file_verdicts) == 2
    assert llm_result.file_verdicts[0].file == "api/bookings.php"
    assert llm_result.file_verdicts[0].change_status == "CORRECT"
    assert llm_result.file_verdicts[1].change_status == "PARTIAL"


def test_multi_file_gemini_verdicts_create_one_result_per_file():
    review_input = ReviewInput.model_validate({
        "ticket": {"id": "BUG-FLTR-303", "summary": "Fix booking export security", "description": "Review five changed export files."},
        "changedRegions": [
            {"file": "src/pages/Booking.jsx", "lineStart": 1, "lineEnd": 5, "beforeCode": "old react", "afterCode": "secure react"},
            {"file": "src/services/booking.js", "lineStart": 1, "lineEnd": 5, "beforeCode": "old js", "afterCode": "secure js"},
            {"file": "api/bookings.php", "lineStart": 1, "lineEnd": 5, "beforeCode": "old php", "afterCode": "prepared php"},
            {"file": "Admin/ExportController.cs", "lineStart": 1, "lineEnd": 5, "beforeCode": "old csharp", "afterCode": "safe csharp"},
            {"file": "database/export.sql", "lineStart": 1, "lineEnd": 5, "beforeCode": "old sql", "afterCode": "parameterized sql"},
        ],
    })

    class FakeGeminiProvider:
        model = "mock-gemini"

        def generate(self, system_prompt, prompt):
            return ({
                "issueAddressed": True,
                "rootCauseResolved": True,
                "changeStatus": "CORRECT",
                "confidence": 97,
                "summary": "All five file fixes are consistent.",
                "fileVerdicts": [
                    {"file": "src/pages/Booking.jsx", "issueAddressed": True, "rootCauseResolved": True, "changeStatus": "CORRECT", "confidence": 97, "summary": "React fix is correct."},
                    {"file": "src/services/booking.js", "issueAddressed": True, "rootCauseResolved": True, "changeStatus": "CORRECT", "confidence": 96, "summary": "API client fix is correct."},
                    {"file": "api/bookings.php", "issueAddressed": True, "rootCauseResolved": True, "changeStatus": "PARTIAL", "confidence": 88, "summary": "Prepared SQL is correct but add stronger tenant validation."},
                    {"file": "Admin/ExportController.cs", "issueAddressed": True, "rootCauseResolved": True, "changeStatus": "CORRECT", "confidence": 98, "summary": "Path containment is correct."},
                    {"file": "database/export.sql", "issueAddressed": True, "rootCauseResolved": True, "changeStatus": "CORRECT", "confidence": 99, "summary": "Parameterized SQL is correct."},
                ],
                "findings": [],
            }, {"promptTokens": 500, "completionTokens": 150, "totalTokens": 650}, "")

    orchestrator = CodeReviewOrchestrator()
    orchestrator.provider = FakeGeminiProvider()
    report = orchestrator.review(review_input)

    assert report.overall_result == "PASS_WITH_COMMENTS"
    assert len(report.changed_regions) == 5
    assert [item.file for item in report.changed_regions] == [
        "src/pages/Booking.jsx",
        "src/services/booking.js",
        "api/bookings.php",
        "Admin/ExportController.cs",
        "database/export.sql",
    ]
    assert report.changed_regions[2].overall_result == "PASS_WITH_COMMENTS"
    assert report.changed_regions[2].change_status == "PARTIAL"
    assert report.changed_regions[0].overall_result == "PASS"
    assert all(item.overall_result == "PASS" for item in report.changed_regions if item.file not in {"api/bookings.php", "src/pages/Booking.jsx"})


def test_partial_multi_file_gemini_response_is_normalized_with_exact_paths():
    review_input = ReviewInput.model_validate({
        "ticket": {"id": "DUM-32", "summary": "Fix due dates", "description": "Fix task due-date handling."},
        "changedRegions": [
            {"file": "src/components/TaskForm.jsx", "lineStart": 8, "lineEnd": 13, "beforeCode": "onAdd(title, null)", "afterCode": "onAdd(title, dueDate)"},
            {"file": "src/components/TaskList.jsx", "lineStart": 7, "lineEnd": 9, "beforeCode": "dueDate > today", "afterCode": "dueDate < today"},
        ],
    })

    class PartialGeminiProvider:
        model = "mock-gemini"

        def generate(self, system_prompt, prompt):
            return ({
                "summary": "The submitted changed files are assessed.",
                "fileVerdicts": [
                    {"issueAddressed": True, "rootCauseResolved": True, "changeStatus": "CORRECT", "confidence": 95, "summary": "Form fix is correct."},
                    {"issueAddressed": True, "rootCauseResolved": True, "changeStatus": "CORRECT", "confidence": 94, "summary": "Overdue fix is correct."},
                ],
                "findings": [],
            }, {"promptTokens": 300, "completionTokens": 100, "totalTokens": 400}, "")

    orchestrator = CodeReviewOrchestrator()
    orchestrator.provider = PartialGeminiProvider()
    report = orchestrator.review(review_input)

    assert report.overall_result == "PASS_WITH_COMMENTS"
    assert [item.file for item in report.changed_regions] == [
        "src/components/TaskForm.jsx",
        "src/components/TaskList.jsx",
    ]
    assert all(item.change_status == "CORRECT" for item in report.changed_regions)
def test_summary_only_regression():
    review_input = ReviewInput.model_validate({
        "ticket": {"id": "REG-1", "summary": "Ensure summary-only regression test", "description": "Validate summary-only behavior."},
        "changedRegion": {"file": "src/app.js", "lineStart": 1, "lineEnd": 1, "beforeCode": "old", "afterCode": "fixed"},
    })

    class SummaryOnlyProvider:
        model = "mock-gemini"

        def generate(self, system_prompt, prompt):
            return ({
                "issueAddressed": True,
                "rootCauseResolved": True,
                "changeStatus": "CORRECT",
                "confidence": 95,
                "summary": "The fix is correct.",
                "findings": [],
                "fileVerdicts": [],
            }, {"promptTokens": 100, "completionTokens": 20, "totalTokens": 120}, "")

    orchestrator = CodeReviewOrchestrator()
    orchestrator.provider = SummaryOnlyProvider()
    report = orchestrator.review(review_input)

    assert report.overall_result == "PASS"
    assert report.review_findings == []
    assert report.changed_region.file == "src/app.js"
