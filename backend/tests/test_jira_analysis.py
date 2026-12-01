import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.jira_analysis import run_jira_analysis, extract_llm_usage
from app.agents.jira_closure import run_jira_closure
from app.agents.code_analysis_agent.code_analysis import run_code_analysis
from app.agents.jira_ingestion import cleanup_ticket_attachments


class JiraAnalysisAgentTests(unittest.TestCase):
    def test_run_jira_analysis_builds_structured_report(self):
        state = {
            "ticket_id": "PROJ-101",
            "jira_raw_data": {
                "Ticket Id": "PROJ-101",
                "Summary": "Users cannot save drafts after the last release",
                "Description": {
                    "content": [
                        {"type": "paragraph", "content": [{"type": "text", "text": "Expected: users can save drafts."}]},
                        {"type": "paragraph", "content": [{"type": "text", "text": "Actual: save button returns 500 and logs show null pointer."}]}
                    ]
                },
                "Comments": [
                    {"author_name": "Tester", "comment": "The error started after deployment\nStack trace: NullPointerException"}
                ],
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Bug"
            }
        }

        llm_response = {
            "ticket_id": "PROJ-101",
            "issue_summary": {
                "reported_problem": "Users cannot save drafts after the last release.",
                "affected_area": "Draft creation and save workflow",
                "business_impact": "Users cannot save drafts after the last release.",
                "actual_output": "The application returns a 500 error when the save action is triggered.",
                "expected_output": "Users should be able to save drafts after the last release."
            },
            "evidence_analysis": {
                "symptoms": [
                    "The application returns a 500 error when the save action is triggered."
                ],
                "errors": [],
                "observations": [],
                "missing_information": []
            },
            "root_cause_analysis": {
                "likely_root_cause": "An unhandled null value is reaching the draft save logic after deployment.",
                "supporting_evidence": [
                    "The application returns a 500 error when the save action is triggered."
                ],
                "alternative_hypotheses": [],
                "confidence": {"confidence_level": "medium", "explanation": "Evidence is consistent with a null-handling regression."}
            },
            "recommended_action": {
                "primary_recommendation": "Add null checks and validate the draft payload before persisting the record.",
                "alternative_actions": [],
                "risks": []
            },
            "verification_plan": {
                "validation_steps": [
                    "Open a draft and attempt to save with the reported user inputs.",
                    "Confirm the server returns no exception after the fix."
                ],
                "expected_results": ["The draft is saved successfully without a 500 error."],
                "regression_checks": []
            },
            "jira_decision": {
                "issue_scope": "application",
                "route": "code_analysis",
                "decision_reason": "The issue is an application defect in the draft save flow."
            },
            "llm_usage": {
                "prompt_tokens": 128,
                "completion_tokens": 64,
                "total_tokens": 192,
                "model": "gpt-4o-mini",
                "provider": "google"
            }
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        self.assertIsNone(result["error"])
        self.assertEqual(result["pending_approval"], "jira_analysis")
        self.assertEqual(result["approval_next"], "code_analysis")
        self.assertIn("analysis_report", result)

        report = result["analysis_report"]
        self.assertEqual(report["ticket_id"], "PROJ-101")
        self.assertTrue(report["issue_summary"]["reported_problem"])
        self.assertTrue(report["evidence_analysis"]["symptoms"])
        self.assertTrue(report["root_cause_analysis"]["likely_root_cause"])
        self.assertTrue(report["recommended_action"]["primary_recommendation"])
        self.assertTrue(report["verification_plan"]["validation_steps"])
        self.assertEqual(report["jira_decision"]["issue_scope"], "application")
        self.assertEqual(report["jira_decision"]["route"], "code_analysis")

    def test_run_jira_analysis_retains_llm_usage_in_report_and_step_output(self):
        state = {
            "ticket_id": "PROJ-202",
            "jira_raw_data": {
                "Ticket Id": "PROJ-202",
                "Summary": "API authentication intermittently fails",
                "Description": "Expected: users can authenticate. Actual: login fails with expired token errors.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Incident",
            }
        }

        llm_response = {
            "ticket_id": "PROJ-202",
            "issue_summary": {
                "reported_problem": "API authentication intermittently fails.",
                "affected_area": "Authentication service",
                "business_impact": "Users cannot sign in reliably.",
                "actual_output": "Login returns expired token errors.",
                "expected_output": "Users should authenticate without errors."
            },
            "evidence_analysis": {
                "symptoms": ["Login returns expired token errors."],
                "observations": ["The failure is intermittent."],
                "missing_information": []
            },
            "root_cause_analysis": {
                "likely_root_cause": "The external auth provider token expired.",
                "supporting_evidence": ["The error specifically references expired credentials."],
                "alternative_hypotheses": [],
                "confidence": {"confidence_level": "high", "explanation": "Direct evidence points to a credential issue."}
            },
            "recommended_action": {
                "primary_recommendation": "Rotate the provider token and verify service health.",
                "alternative_actions": [],
                "risks": []
            },
            "verification_plan": {
                "validation_steps": ["Retry login after rotating the token."],
                "expected_results": ["Authentication succeeds without errors."],
                "regression_checks": []
            },
            "jira_decision": {
                "issue_scope": "external",
                "route": "jira_closure",
                "decision_reason": "This is an external authentication dependency issue."
            },
            "llm_usage": {
                "prompt_tokens": 256,
                "completion_tokens": 128,
                "total_tokens": 384,
                "model": "gpt-4o-mini"
            }
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        self.assertEqual(result["analysis_report"]["llm_usage"]["total_tokens"], 384)
        self.assertEqual(result["step_outputs"]["jira_analysis"]["llm_usage"]["total_tokens"], 384)

    def test_run_jira_analysis_includes_actual_and_expected_output_in_issue_summary(self):
        state = {
            "ticket_id": "PROJ-777",
            "jira_raw_data": {
                "Ticket Id": "PROJ-777",
                "Summary": "User login fails after password reset",
                "Description": "Expected: user can log in. Actual: login returns Invalid Credentials.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Bug",
            }
        }

        llm_response = {
            "ticket_id": "PROJ-777",
            "issue_summary": {
                "reported_problem": "Users cannot sign in after password reset.",
                "affected_area": "Authentication / login flow",
                "business_impact": "Users are locked out of the product until support resets the account.",
                "actual_output": "Login request returns Invalid Credentials after reset.",
                "expected_output": "User should be able to sign in successfully after resetting their password."
            },
            "evidence_analysis": {
                "symptoms": ["Login returns Invalid Credentials after reset."],
                "observations": ["The problem appears immediately after password reset."],
                "missing_information": []
            },
            "root_cause_analysis": {
                "likely_root_cause": "The reset flow is not updating the user's credential state correctly.",
                "supporting_evidence": ["Issue reproduces immediately after password reset."],
                "alternative_hypotheses": [],
                "confidence": {"confidence_level": "medium", "explanation": "Evidence is consistent but additional diagnostics are needed."}
            },
            "recommended_action": {
                "primary_recommendation": "Validate the reset flow and update the login token handling.",
                "alternative_actions": ["Check whether a stale session or token cache is being used."],
                "risks": ["Users may remain locked out until the issue is corrected."]
            },
            "verification_plan": {
                "validation_steps": ["Reproduce the reset/login flow in test."],
                "expected_results": ["The user can log in after reset."],
                "regression_checks": ["Regression test for password reset login flow."]
            },
            "jira_decision": {
                "issue_scope": "application",
                "route": "code_analysis",
                "decision_reason": "This is an application issue in the login reset flow."
            }
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        issue_summary = result["analysis_report"]["issue_summary"]
        self.assertEqual(issue_summary["actual_output"], "Login request returns Invalid Credentials after reset.")
        self.assertEqual(issue_summary["expected_output"], "User should be able to sign in successfully after resetting their password.")

    def test_run_jira_closure_marks_ticket_ok_and_home_ready(self):
        state = {"ticket_id": "PROJ-555", "l3_approval_status": "APPROVED"}

        result = run_jira_closure(state)

        self.assertEqual(result["jira_closure_status"]["new_status"], "OK")
        self.assertIn("Workflow marked OK and ready for home return.", result["jira_closure_status"]["comment_posted"])
        self.assertNotIn("UAT", "\n".join(result["logs"]))
        self.assertEqual(result["pending_approval"], "jira_closure")

    def test_run_jira_analysis_routes_application_issue_to_code_analysis(self):
        state = {
            "ticket_id": "PROJ-111",
            "jira_raw_data": {
                "Ticket Id": "PROJ-111",
                "Summary": "Users cannot save drafts after the last release",
                "Description": "The save button returns a 500 error after submitting a draft.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Bug",
            }
        }

        llm_response = {
            "ticket_id": "PROJ-111",
            "problem_context": {
                "reported_problem": "Users cannot save drafts after the last release.",
                "affected_functionality": "Draft creation and save workflow",
            },
            "symptom_evidence": {
                "observed_symptoms": ["The application returns a 500 error when the save action is triggered."],
            },
            "root_cause": {
                "most_likely_root_cause": "An unhandled null value is reaching the draft save logic after deployment.",
            },
            "solution_recommendation": {
                "recommended_fix": "Add null checks and validate the draft payload before persisting the record.",
            },
            "validation_strategy": {
                "reproduction_steps": ["Open a draft and attempt to save with the reported user inputs."],
            },
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        self.assertEqual(result["issue_scope"], "application")
        self.assertEqual(result["route"], "code_analysis")
        self.assertEqual(result["approval_next"], "code_analysis")

    def test_run_jira_analysis_routes_external_issue_to_closure(self):
        state = {
            "ticket_id": "PROJ-222",
            "jira_raw_data": {
                "Ticket Id": "PROJ-222",
                "Summary": "Production API token expired; users cannot log in.",
                "Description": "Users are failing to authenticate because the auth service is returning expired token errors.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Incident",
            }
        }

        llm_response = {
            "ticket_id": "PROJ-222",
            "problem_context": {
                "reported_problem": "Production authentication is failing because the API token is expired.",
                "affected_functionality": "Authentication service",
            },
            "symptom_evidence": {
                "observed_symptoms": ["Authentication calls are failing with expired token errors."],
            },
            "root_cause": {
                "most_likely_root_cause": "The external authentication provider token configuration expired and requires server-side rotation.",
            },
            "solution_recommendation": {
                "recommended_fix": "Rotate the provider credentials and update the environment configuration.",
            },
            "validation_strategy": {
                "reproduction_steps": ["Retry login after rotating the token and confirming the service is healthy."],
            },
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        self.assertEqual(result["issue_scope"], "external")
        self.assertEqual(result["route"], "jira_closure")
        self.assertEqual(result["approval_next"], "jira_closure")

    def test_run_jira_analysis_uses_llm_decision_over_keyword_match(self):
        state = {
            "ticket_id": "PROJ-333",
            "jira_raw_data": {
                "Ticket Id": "PROJ-333",
                "Summary": "The profile page throws a server error when loading contacts.",
                "Description": "Customers see an internal server error after the latest release; no external service warnings are present.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Bug",
            },
        }

        llm_response = {
            "ticket_id": "PROJ-333",
            "issue_scope": "external",
            "route": "jira_closure",
            "decision_reason": "This is an external dependency outage affecting the profile service, not a product code issue.",
            "problem_context": {
                "reported_problem": "The profile page breaks because an upstream dependency is failing.",
                "affected_functionality": "Profile loading",
            },
            "symptom_evidence": {
                "observed_symptoms": ["Users see a server error when loading profile data."],
            },
            "root_cause": {
                "most_likely_root_cause": "An external profile service dependency is down.",
            },
            "solution_recommendation": {
                "recommended_fix": "Check and restore the external profile service dependency.",
            },
            "validation_strategy": {
                "reproduction_steps": ["Retry loading the profile after the dependency is restored."],
            },
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        self.assertEqual(result["issue_scope"], "external")
        self.assertEqual(result["route"], "jira_closure")
        self.assertEqual(result["approval_next"], "jira_closure")
        self.assertIn("external dependency", result["decision_reason"].lower())

    def test_extract_llm_usage_from_provider_response(self):
        class UsageMetadata:
            def __init__(self):
                self.input_tokens = 128
                self.output_tokens = 64
                self.total_tokens = 192
                self.model = "gpt-4o-mini"

        class Response:
            def __init__(self):
                self.usage_metadata = UsageMetadata()

        usage = extract_llm_usage(Response())

        self.assertEqual(usage["input_tokens"], 128)
        self.assertEqual(usage["output_tokens"], 64)
        self.assertEqual(usage["total_tokens"], 192)
        self.assertEqual(usage["prompt_tokens"], 128)
        self.assertEqual(usage["completion_tokens"], 64)
        self.assertEqual(usage["model"], "gpt-4o-mini")

    def test_run_jira_analysis_fills_missing_solution_lists(self):
        state = {
            "ticket_id": "PROJ-103",
            "jira_raw_data": {
                "Ticket Id": "PROJ-103",
                "Summary": "Password reset flow fails to authenticate the new password.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Bug",
            },
        }

        llm_response = {
            "ticket_id": "PROJ-103",
            "issue_summary": {
                "reported_problem": "Users cannot sign in after reset.",
                "affected_area": "Authentication",
                "business_impact": "Users are blocked from signing in after a password reset.",
                "actual_output": "Existing credentials still work, new ones fail.",
                "expected_output": "New password should work after reset.",
            },
            "evidence_analysis": {
                "symptoms": ["Reset succeeds but sign in fails."],
                "errors": ["Invalid Credentials"],
                "observations": ["The same user can authenticate before reset but not after."],
                "missing_information": ["Hashing implementation details"],
            },
            "root_cause_analysis": {
                "likely_root_cause": "Password reset uses a different hash strategy.",
                "supporting_evidence": ["Persistent hash mismatch is likely."],
                "alternative_hypotheses": ["Wrong database field is updated."],
                "confidence": {"confidence_level": "high", "explanation": "The evidence directly matches a reset/login hash mismatch."},
            },
            "recommended_action": {
                "primary_recommendation": "Standardize password hashing across reset and login flows.",
                "alternative_actions": ["Review any alternate hashing path used by the reset workflow."],
                "risks": ["Users may remain locked out until the issue is corrected."],
            },
            "verification_plan": {
                "validation_steps": ["Reset the password and then sign in with it."],
                "expected_results": ["The user is able to sign in with the new password."],
                "regression_checks": ["Use legacy and new credentials before and after reset."],
            },
            "jira_decision": {
                "issue_scope": "application",
                "route": "code_analysis",
                "decision_reason": "The issue is caused by an application reset/login defect.",
            },
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        solution = result["analysis_report"]["recommended_action"]
        self.assertTrue(solution["alternative_actions"])
        self.assertTrue(solution["risks"])

    def test_run_jira_analysis_passes_retrieved_docs_to_llm(self):
        state = {
            "ticket_id": "PROJ-102",
            "jira_raw_data": {
                "Ticket Id": "PROJ-102",
                "Summary": "Check In By ULD",
                "Description": "Users cannot complete inbound ULD check-in.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Bug",
            },
        }

        llm_response = {
            "ticket_id": "PROJ-102",
            "problem_context": {
                "reported_problem": "Inbound ULD check-in fails.",
                "affected_functionality": "Check In By ULD",
                "expected_behavior": "ULD should be checked in successfully.",
                "actual_behavior": "The system rejects the transaction.",
            },
            "symptom_evidence": {
                "observed_symptoms": ["Check-in fails after scan."],
                "failure_patterns": ["Inbound ULD handling issue."],
                "exception_summary": ["Validation error"],
                "evidence_correlation": "Matches documented ULD check-in flow.",
                "missing_information": [],
            },
            "root_cause": {
                "potential_causes": ["Workflow mismatch."],
                "evidence_match": "Matches the product help reference.",
                "most_likely_root_cause": "The inbound ULD workflow is not being followed.",
                "confidence": "High",
                "alternative_hypotheses": [],
            },
            "solution_recommendation": {
                "recommended_fix": "Follow the documented ULD check-in workflow.",
                "alternative_solutions": [],
                "why_it_addresses_the_cause": "It aligns with the official process.",
                "dependencies": [],
                "risks": [],
                "implementation_considerations": [],
            },
            "validation_strategy": {
                "reproduction_steps": ["Attempt the inbound ULD check-in flow."],
                "tests_to_verify": ["Verify successful check-in."],
                "logs_or_observations_that_confirm_resolution": ["The transaction succeeds."],
                "regression_tests": ["Repeat the flow after fix."],
            },
        }

        retrieved_docs = [{
            "chunk_id": "chunk-1-1",
            "title": "Check In By ULD",
            "source_url": "https://help.example.com/a.htm",
            "content": "This feature allows warehouse staff to check in inbound ULDs.",
            "score": 0.93,
        }]

        with patch.dict("os.environ", {"RAG": "1"}), patch(
            "app.agents.jira_analysis._validate_llm_configuration", return_value="google"
        ), patch(
            "app.agents.jira_analysis.retrieve_help_context", return_value=retrieved_docs
        ), patch("app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response) as mock_llm:
            result = run_jira_analysis(state)

        self.assertIsNone(result["error"])
        self.assertEqual(mock_llm.call_args.args[0], state["jira_raw_data"])
        self.assertEqual(mock_llm.call_args.args[1], retrieved_docs)

    def test_run_jira_analysis_does_not_pass_retrieved_docs_to_llm(self):
        state = {
            "ticket_id": "PROJ-102",
            "jira_raw_data": {
                "Ticket Id": "PROJ-102",
                "Summary": "Check In By ULD",
                "Description": "Users cannot complete inbound ULD check-in.",
                "Status": "In Progress",
                "Priority": "High",
                "Type": "Bug",
            },
        }

        llm_response = {
            "ticket_id": "PROJ-102",
            "issue_summary": {"reported_problem": "Inbound ULD check-in fails."},
            "evidence_analysis": {"symptoms": ["Check-in fails after scan."], "missing_information": []},
            "documentation_insights": {},
            "root_cause_analysis": {"likely_root_cause": "Workflow mismatch."},
            "recommended_action": {"primary_recommendation": "Fix the inbound ULD workflow."},
            "verification_plan": {"validation_steps": ["Verify successful check-in."]},
            "jira_decision": {
                "issue_scope": "application",
                "route": "code_analysis",
                "decision_reason": "The issue requires application code analysis.",
            },
        }

        with patch.dict("os.environ", {"RAG": "0"}), patch(
            "app.agents.jira_analysis._validate_llm_configuration", return_value="google"
        ), patch(
            "app.agents.jira_analysis.retrieve_help_context"
        ) as mock_retrieve, patch(
            "app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response
        ):
            result = run_jira_analysis(state)

        mock_retrieve.assert_not_called()
        self.assertIsNone(result["error"])
        self.assertNotIn("retrieved_docs", result)

    def test_run_jira_analysis_returns_clear_error_when_llm_fails(self):
        state = {
            "ticket_id": "PROJ-102",
            "jira_raw_data": {
                "Ticket Id": "PROJ-102",
                "Summary": "Login failed after password reset",
                "Status": "To Do",
                "Priority": "High",
                "Type": "Bug",
            }
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis.retrieve_help_context", return_value=[]
        ), patch("app.agents.jira_analysis._invoke_llm_analysis", side_effect=RuntimeError("LLM unavailable")):
            result = run_jira_analysis(state)

        self.assertIsNotNone(result["error"])
        self.assertIn("Jira analysis failed", result["error"])
        self.assertIsNone(result["analysis_report"])

    def test_run_code_analysis_defaults_to_code_change_for_application_issues(self):
        state = {
            "ticket_id": "PROJ-900",
            "issue_scope": "application",
            "jira_raw_data": {
                "Ticket Id": "PROJ-900",
                "Summary": "The report page loads but the export action is missing.",
                "Description": "The export button is not available to the user in the UI.",
            },
            "analysis_report": {
                "issue_summary": {},
                "root_cause_analysis": {},
                "recommended_action": {},
            },
        }

        with patch(
            "app.agents.code_analysis_agent.code_analysis.build_report",
            return_value={
                "ticket_id": "PROJ-900",
                "investigation_status": "confirmed",
                "code_change_required": True,
                "needs_code_change": True,
                "likely_files": [],
                "single_problem_file": {},
                "notes": [],
                "evidence": [],
                "confidence": 0.75,
                "repo_root": "C:\\demo",
                "repository_root": "C:\\demo",
                "decision_reason": "A code change is required.",
            },
        ):
            result = run_code_analysis(state)

        self.assertTrue(result["needs_code_change"])
        self.assertEqual(result["route"], "code_development")
        self.assertEqual(result["approval_next"], "code_development")

    def test_cleanup_ticket_attachments_removes_old_files(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            attachment_root = Path(tmp_dir) / "attachments"
            attachment_root.mkdir()
            stale_dir = attachment_root / "old-ticket"
            stale_dir.mkdir()
            (stale_dir / "file.txt").write_text("stale", encoding="utf-8")
            current_dir = attachment_root / "new-ticket"
            current_dir.mkdir()
            (current_dir / "keep.txt").write_text("keep", encoding="utf-8")

            removed = cleanup_ticket_attachments(attachment_root)

            self.assertEqual(removed, 2)
            self.assertFalse(stale_dir.exists())
            self.assertFalse(current_dir.exists())

    def test_run_jira_analysis_handles_none_llm_result(self):
        state = {
            "ticket_id": "PROJ-103",
            "jira_raw_data": {
                "Ticket Id": "PROJ-103",
                "Summary": "The page fails to load",
                "Description": "A 500 error occurs",
                "Type": "Bug",
            },
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis.retrieve_help_context", return_value=[]
        ), patch("app.agents.jira_analysis._invoke_llm_analysis", return_value=None):
            result = run_jira_analysis(state)

        self.assertIsNotNone(result["error"])
        self.assertIn("LLM did not return a valid Jira analysis object", result["error"])
        self.assertIsNone(result["analysis_report"])

    def test_run_jira_analysis_handles_missing_jira_decision(self):
        state = {
            "ticket_id": "PROJ-104",
            "jira_raw_data": {
                "Ticket Id": "PROJ-104",
                "Summary": "Draft save returns a server error",
                "Description": "The save action started failing after deployment",
                "Type": "Bug",
            },
        }

        llm_response = {
            "ticket_id": "PROJ-104",
            "issue_summary": {"reported_problem": "Draft save fails"},
            "evidence_analysis": {},
            "root_cause_analysis": {},
            "recommended_action": {},
            "verification_plan": {},
            "jira_decision": None,
        }

        with patch("app.agents.jira_analysis._validate_llm_configuration", return_value="google"), patch(
            "app.agents.jira_analysis.retrieve_help_context", return_value=[]
        ), patch("app.agents.jira_analysis._invoke_llm_analysis", return_value=llm_response):
            result = run_jira_analysis(state)

        self.assertIsNone(result["error"])
        self.assertEqual(result["issue_scope"], "application")
        self.assertEqual(result["route"], "code_analysis")


if __name__ == "__main__":
    unittest.main()
