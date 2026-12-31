import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.agents.code_review.agent import _build_review_input, run_code_review


class CodeReviewIntegrationTests(unittest.TestCase):
    def test_git_mode_uses_state_context_and_git_changed_regions(self):
        state_payload = {
            "ticket": {
                "id": "STATE-12",
                "summary": "State ticket summary",
                "description": "State ticket description",
                "expected_output": "Expected from state",
                "actual_output": "Actual from state",
                "affected_area": "State affected area",
            },
            "root_cause": {"reason": "State root cause"},
            "evidence": [{"file": "src/main.py", "snippet": "state evidence"}],
            "recommended_fix_strategy": "State recommendation",
            "verification_plan": {"steps": ["state verification"]},
            "changedRegion": {},
            "changedRegions": [],
        }
        git_context = GitReviewContext(
            repository_path=Path("C:/repo"),
            base_branch="main",
            source_branch="feature",
            merge_base="base-sha",
            complete_diff="git diff",
            changed_files=[
                GitFileChange(
                    path="src/main.py",
                    status="M",
                    before_code="before from git",
                    after_code="after from git",
                    patch="patch from git",
                    line_start=4,
                    line_end=5,
                )
            ],
        )
        state = {
            "ticket_id": "STATE-12",
            "code_review_input_mode": "git",
            "code_review_repository_path": "C:/repo",
            "code_review_ticket_json": {
                "ticket_id": "JSON-OVERRIDE",
                "summary": "JSON summary must not replace state",
            },
        }

        with patch(
            "code_review_agent.state_input.build_multi_file_state_review_payload",
            return_value=state_payload,
        ), patch(
            "code_review_agent.git_integration.resolve_ticket_branches",
            return_value=("main", "feature"),
        ), patch(
            "code_review_agent.git_integration.collect_git_review",
            return_value=git_context,
        ):
            review_input = _build_review_input(state)

        self.assertEqual(review_input.ticket.id, "STATE-12")
        self.assertEqual(review_input.ticket.summary, "State ticket summary")
        self.assertEqual(review_input.root_cause.reason, "State root cause")
        self.assertEqual(review_input.evidence[0].snippet, "state evidence")
        self.assertEqual(review_input.recommended_fix_strategy, "State recommendation")
        self.assertEqual(review_input.verification_plan["steps"], ["state verification"])
        self.assertEqual(review_input.changed_region.before_code, "before from git")
        self.assertEqual(review_input.changed_region.after_code, "after from git")
        self.assertEqual(review_input.changed_region.patch, "patch from git")
        self.assertEqual(review_input.changed_region.line_start, 4)

    def test_disabled_github_workflow_uses_state_without_collecting_git_diff(self):
        state_payload = {
            "ticket": {
                "id": "STATE-13",
                "summary": "State ticket",
                "description": "State description",
                "expected_output": "",
                "actual_output": "",
                "affected_area": "",
            },
            "root_cause": {"reason": "State root cause"},
            "evidence": [],
            "recommended_fix_strategy": "State recommendation",
            "verification_plan": {"steps": []},
            "changedRegion": {},
            "changedRegions": [],
        }
        state = {
            "ticket_id": "STATE-13",
            "git_integration_enabled": False,
            "code_review_input_mode": "git",
        }

        with patch(
            "code_review_agent.state_input.build_multi_file_state_review_payload",
            return_value=state_payload,
        ), patch(
            "code_review_agent.git_integration.collect_git_review",
            side_effect=AssertionError("Git diff must not run when the toggle is off."),
        ) as collect_git_review:
            review_input = _build_review_input(state)

        self.assertEqual(review_input.ticket.id, "STATE-13")
        collect_git_review.assert_not_called()

    def test_legacy_run_uses_environment_toggle_to_prevent_git_diff(self):
        state_payload = {
            "ticket": {
                "id": "STATE-14",
                "summary": "State ticket",
                "description": "State description",
                "expected_output": "",
                "actual_output": "",
                "affected_area": "",
            },
            "root_cause": {"reason": "State root cause"},
            "evidence": [],
            "recommended_fix_strategy": "State recommendation",
            "verification_plan": {"steps": []},
            "changedRegion": {},
            "changedRegions": [],
        }
        with patch.dict(
            os.environ,
            {"GITHUB_INTEGRATION_ENABLED": "false", "CODE_REVIEW_INPUT_MODE": "git"},
            clear=False,
        ), patch(
            "code_review_agent.state_input.build_multi_file_state_review_payload",
            return_value=state_payload,
        ), patch(
            "code_review_agent.git_integration.collect_git_review",
            side_effect=AssertionError("Git diff must not run when the toggle is off."),
        ) as collect_git_review:
            review_input = _build_review_input({"ticket_id": "STATE-14"})

        self.assertEqual(review_input.ticket.id, "STATE-14")
        collect_git_review.assert_not_called()

    def test_adapter_converts_workflow_patch_and_analysis_context(self):
        state = {
            "ticket_id": "BUG-42",
            "jira_raw_data": {
                "Ticket Id": "BUG-42",
                "Summary": "Reject unsafe user IDs",
                "Description": "The application accepts invalid user IDs.",
            },
            "code_analysis_report": {
                "problem_summary": "Request input is concatenated into SQL",
                "root_cause": {
                    "status": "CONFIRMED",
                    "file": "pages/user.asp",
                    "function": "LoadUser",
                    "line_range": "42-48",
                    "reason": "Unvalidated input is used in SQL",
                },
                "evidence": [{
                    "file": "pages/user.asp",
                    "function": "LoadUser",
                    "line_range": "42-48",
                    "snippet": "sql = \"SELECT * FROM USERS WHERE ID=\" & Request(\"ID\")",
                    "relationship": "DIRECT_CODE",
                    "reason": "SQL concatenation",
                    "confidence": 0.95,
                }],
                "recommended_fix_strategy": "Validate and parameterize",
                "minimum_safe_change": "Use IsNumeric before executing SQL",
            },
            "code_patch": {
                "patched_files": [{"file_path": "pages/user.asp", "diff": ""}],
                "patch": {
                    "summary": "Validate user ID",
                    "risk": "Low",
                    "changes": [{
                        "operation": "replace",
                        "old_code": "sql = & Request(\"ID\")",
                        "new_code": "If IsNumeric(Request(\"ID\")) Then",
                    }],
                },
            },
        }

        review_input = _build_review_input(state)

        self.assertEqual(review_input.ticket.id, "BUG-42")
        self.assertEqual(review_input.changed_region.file, "pages/user.asp")
        self.assertEqual(review_input.changed_region.line_start, 42)
        self.assertEqual(review_input.changed_region.line_end, 48)
        self.assertIn("IsNumeric", review_input.changed_region.after_code)

    def test_adapter_returns_workflow_contract_for_missing_patch(self):
        result = run_code_review({
            "ticket_id": "BUG-43",
            "jira_raw_data": {
                "Ticket Id": "BUG-43",
                "Summary": "Validate an input",
            },
            "code_analysis_report": {
                "root_cause": {"file": "pages/user.asp", "line_range": "10-12"},
            },
            "code_patch": None,
        })

        self.assertEqual(result["current_step"], "code_review")
        self.assertEqual(result["pending_approval"], "code_review")
        self.assertEqual(result["approval_next"], "stp_preparation")
        self.assertIsNotNone(result["review_feedback"])
        self.assertEqual(result["review_feedback"]["overallResult"], "INSUFFICIENT_INPUT")
        self.assertFalse(result["review_feedback"]["readyForMerge"])

    def test_critical_static_finding_produces_fail(self):
        result = run_code_review({
            "ticket_id": "BUG-44",
            "jira_raw_data": {
                "Ticket Id": "BUG-44",
                "Summary": "Fix SQL injection",
                "Description": "The submitted ID must be parameterized.",
            },
            "code_analysis_report": {
                "root_cause": {
                    "file": "pages/user.asp",
                    "function": "LoadUser",
                    "line_range": "42-48",
                },
            },
            "code_patch": {
                "patched_files": [{"file_path": "pages/user.asp", "diff": ""}],
                "patch": {
                    "changes": [{
                        "operation": "replace",
                        "old_code": "sql = \"SELECT * FROM USERS WHERE ID=\" & Request(\"ID\")",
                        "new_code": "sql = \"SELECT * FROM USERS WHERE ID=\" & Request(\"ID\")\nSet objRS = objConn.Execute(sql)",
                    }],
                },
            },
        })

        self.assertEqual(result["review_feedback"]["overallResult"], "FAIL")
        self.assertFalse(result["review_feedback"]["readyForMerge"])

    @patch("code_review_agent.orchestrator.CodeReviewOrchestrator")
    @patch("app.agents.code_review.agent.resolve_model", return_value="test-model")
    @patch("app.agents.code_review.agent.resolve_api_key", return_value="test-key")
    @patch("app.agents.code_review.agent.get_provider", return_value="gemini")
    @patch("app.agents.code_review.agent.rerun_prompt_context", return_value="")
    @patch("app.agents.code_review.agent._build_review_input")
    def test_run_code_review_resolves_provider_and_runs_review(
        self,
        build_review_input,
        _rerun_prompt_context,
        _get_provider,
        _resolve_api_key,
        _resolve_model,
        orchestrator_class,
    ):
        region = SimpleNamespace(file="src/app.py")
        build_review_input.return_value = SimpleNamespace(
            changed_regions=[],
            changed_region=region,
        )
        report = SimpleNamespace(
            model_dump=Mock(return_value={"llmUsage": {}}),
            ready_for_merge=True,
            final_decision_reason="No blocking findings",
            overall_result="PASS",
        )
        orchestrator_class.return_value.review.return_value = report

        result = run_code_review({"ticket_id": "DUM-32"})

        self.assertIsNone(result["error"])
        self.assertTrue(result["review_feedback"]["is_passed"])
        self.assertEqual(result["llm_usage"]["provider"], "gemini")
        orchestrator_class.return_value.review.assert_called_once()

    def test_adapter_maps_dum3_analysis_and_patch_context(self):
        state = {
            "ticket_id": "DUM-3",
            "jira_raw_data": {
                "Ticket Id": "DUM-3",
                "Summary": "A valid user account cannot log in when the username is entered with uppercase letters.",
                "Description": "Mixed-case input must resolve to the same account as lowercase input.",
            },
            "analysis_report": {
                "issue_summary": {
                    "reported_problem": "A valid user account cannot log in when the username is entered with uppercase letters.",
                    "affected_area": "Login page and username lookup mechanism",
                    "actual_output": "Login fails when username contains uppercase letters due to case-sensitive lookup.",
                    "expected_output": "Mixed-case username input must resolve to the same account as lowercase input.",
                }
            },
            "code_analysis_report": {
                "problem_summary": "A valid user account cannot log in when the username is entered with uppercase letters.",
                "root_cause": {
                    "status": "probable",
                    "file": "pages/login.asp",
                    "function": "",
                    "line_range": "26-30",
                    "reason": "LCase(UserName) inside SQL is unsupported or inconsistent with the provider.",
                },
                "evidence": [{
                    "file": "pages/login.asp",
                    "function": "",
                    "line_range": "26-30",
                    "snippet": 'sqlText = "SELECT ... WHERE LCase(UserName)=..."',
                    "relationship": "DIRECT_CODE",
                    "reason": "SQL and VBScript normalization are inconsistent.",
                    "confidence": 1.0,
                }],
                "recommended_fix_strategy": "Remove LCase(UserName) from SQL.",
                "minimum_safe_change": "Use direct UserName comparison with normalized input.",
                "potential_risks": ["Stored usernames must be normalized or case-insensitive."],
            },
            "code_patch": {
                "patched_files": [{"file_path": "C:\\demo_application\\pages\\login.asp", "diff": ""}],
                "patch": {
                    "changes": [{
                        "operation": "replace",
                        "old_code": 'WHERE LCase(UserName)=SqlQuote(normalizedUsername)',
                        "new_code": 'WHERE UserName=SqlQuote(normalizedUsername)',
                    }],
                },
            },
        }

        review_input = _build_review_input(state)

        self.assertEqual(review_input.ticket.id, "DUM-3")
        self.assertEqual(review_input.ticket.expected_output, "Mixed-case username input must resolve to the same account as lowercase input.")
        self.assertEqual(review_input.ticket.actual_output, "Login fails when username contains uppercase letters due to case-sensitive lookup.")
        self.assertEqual(review_input.changed_region.file, "C:\\demo_application\\pages\\login.asp")
        self.assertEqual(review_input.changed_region.line_start, 26)
        self.assertEqual(review_input.changed_region.line_end, 30)
        self.assertIn("LCase", review_input.changed_region.before_code)
        self.assertIn("UserName", review_input.changed_region.after_code)


if __name__ == "__main__":
    unittest.main()
