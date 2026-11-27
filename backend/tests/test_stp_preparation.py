import unittest
from unittest.mock import patch

from app.agents.stp_preparation import run_stp_preparation


class STPPreparationWorkflowTests(unittest.TestCase):
    @patch("app.agents.stp_preparation.generate_stp_data")
    def test_run_stp_preparation_uses_agent_state_and_returns_workflow_contract(self, mock_generate_stp_data):
        mock_generate_stp_data.return_value = {
            "summary": {"title": "System Test Plan - LMSC-100724", "version": "1.0"},
            "metadata": {
                "written_by": "System",
                "written_date": "10-Nov-2026",
                "objective": "Verify UTC timestamp printing for AWB receipts.",
                "environment": "Test",
                "version": "1.0",
            },
            "test_cases": [
                {
                    "tc_no": "TC001",
                    "precondition": "AWB is available and the user can access print origin.",
                    "description": "Open the AWB page and verify the printout displays UTC timestamps.",
                    "expected_result": "The receipt shows UTC timestamps without timezone mismatch.",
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
                    "rfc": "",
                }
            ],
        }

        state = {
            "ticket_id": "LMSC-100724",
            "issue_scope": "application",
            "jira_raw_data": {
                "Summary": "AWB Receipt Printing Inconsistencies",
                "Description": {
                    "summary": "The same scenarios should be tested in booking information page and AWB information page."
                },
            },
            "analysis_report": {
                "issue_summary": {
                    "reported_problem": "Receipt printout timestamps are inconsistent between UTC and local time."
                },
                "root_cause_analysis": {
                    "likely_root_cause": "Timezone conversion logic is inconsistent for printed receipts."
                },
                "recommended_action": {
                    "primary_recommendation": "Verify print timestamps in UTC across all pages."
                },
                "verification_plan": {
                    "validation_steps": ["Open AWB pages and print origin."],
                    "expected_results": ["UTC timestamps appear on all printouts."],
                    "regression_checks": ["Ensure multiple copy print mode remains valid."]
                },
            },
            "review_feedback": {
                "summary": "No code changes are required; test plan should verify prints in UTC format."
            },
        }

        result = run_stp_preparation(state)

        self.assertIn("stp_plan", result)
        self.assertEqual(result["current_step"], "stp_preparation")
        self.assertEqual(result["pending_approval"], "stp_preparation")
        self.assertEqual(result["approval_next"], "stp_execution")
        self.assertIn("test_cases", result["stp_plan"])
        self.assertGreaterEqual(len(result["stp_plan"]["test_cases"]), 1)

    def test_run_stp_preparation_rejects_missing_real_data(self):
        state = {
            "ticket_id": "LMSC-00000",
            "issue_scope": "application",
        }

        with self.assertRaises(ValueError):
            run_stp_preparation(state)


if __name__ == "__main__":
    unittest.main()
