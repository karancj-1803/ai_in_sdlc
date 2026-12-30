import unittest

from app.agents.code_review.agent import _build_review_input, run_code_review


class CodeReviewIntegrationTests(unittest.TestCase):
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
