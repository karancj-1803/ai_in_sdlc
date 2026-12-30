import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.agents.stp_preparation.agent import generate_stp_data, normalize_stp_action, run_stp_preparation


class STPPreparationWorkflowTests(unittest.TestCase):
    @patch("app.agents.stp_preparation.agent.generate_stp_data")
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
                    "execution_steps": [
                        {
                            "step": "Open the AWB print preview and verify UTC timestamps",
                            "data": {},
                            "expected": "The receipt shows UTC timestamps without timezone mismatch.",
                            "actions": [],
                        }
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

    @patch.dict("os.environ", {"STP_LLM_MAX_RETRIES": "3", "STP_LLM_RETRY_BACKOFF_SECONDS": "1", "LLM_FALLBACK_MODEL": ""})
    @patch("app.agents.stp_preparation.agent.time.sleep")
    @patch("app.agents.stp_preparation.agent._get_client")
    def test_generate_stp_data_retries_transient_llm_failure(self, mock_get_client, mock_sleep):
        valid_data = {
            "summary": {"title": "System Test Plan - TEST-1", "version": "1.0"},
            "metadata": {"objective": "Verify behavior", "environment": "Test", "version": "1.0"},
            "test_cases": [
                {
                    "tc_no": "TC001",
                    "precondition": "The system is available",
                    "description": "Verify the behavior",
                    "expected_result": "Behavior is verified",
                    "execution_steps": [{"step": "Open the page", "expected": "Page opens"}],
                }
            ],
        }
        response = SimpleNamespace(text=json.dumps(valid_data))

        client = SimpleNamespace()
        client.close = lambda: None
        client.models = SimpleNamespace(generate_content=Mock(side_effect=[RuntimeError("temporarily unavailable"), response]))
        mock_get_client.return_value = client

        result = generate_stp_data("Test requirement")

        self.assertEqual(result["summary"]["title"], "System Test Plan - TEST-1")
        self.assertEqual(client.models.generate_content.call_count, 2)
        mock_sleep.assert_called_once_with(1)

    @patch("app.agents.stp_preparation.agent.time.sleep")
    @patch("app.agents.stp_preparation.agent._get_client")
    def test_generate_stp_data_does_not_retry_permanent_llm_failure(self, mock_get_client, mock_sleep):
        client = SimpleNamespace()
        client.close = lambda: None
        client.models = SimpleNamespace(generate_content=Mock(side_effect=RuntimeError("invalid API request")))
        mock_get_client.return_value = client

        with self.assertRaisesRegex(RuntimeError, "invalid API request"):
            generate_stp_data("Test requirement")

        self.assertEqual(client.models.generate_content.call_count, 1)
        mock_sleep.assert_not_called()

    def test_normalizes_legacy_assert_css_action(self):
        action = normalize_stp_action({
            "action": "assertCss",
            "selector": ".due-date.overdue",
            "property": "color",
            "value": "rgb(184, 59, 59)",
        })
        self.assertEqual(action["action"], "assert_css")

    def test_rejects_assert_css_missing_property(self):
        with self.assertRaisesRegex(ValueError, "requires 'property'"):
            normalize_stp_action({
                "action": "assert_css",
                "selector": ".due-date.overdue",
                "value": "rgb(184, 59, 59)",
            })


if __name__ == "__main__":
    unittest.main()
