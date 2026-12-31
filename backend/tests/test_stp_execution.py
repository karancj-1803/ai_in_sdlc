import os
import unittest
from unittest.mock import patch

from app.agents.stp_execution_agent.conversions import convert_stp_plan, normalize_stp_actions, resolve_application_url
from app.agents.stp_execution_agent.stp_execution import run_stp_execution


class STPExecutionTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "ticket_id": "T-100",
            "stp_plan": {
                "summary": {"title": "Login regression"},
                "test_cases": [
                    {
                        "tc_no": "TC001",
                        "precondition": "Valid account exists",
                        "description": "Open login and verify the form",
                        "expected_result": "Login form is visible",
                        "execution_steps": [
                            {
                                "step": "Open the login page",
                                "data": {"url": "/login"},
                                "expected": "Login form is visible",
                                "actions": [],
                            }
                        ],
                    }
                ],
            },
        }

    def test_converts_stp_preparation_execution_steps(self):
        suite_name, testcases = convert_stp_plan(self.state["stp_plan"])
        self.assertEqual(suite_name, "Login regression")
        self.assertEqual(testcases[0].id, "TC001")
        self.assertEqual(testcases[0].steps[0].description, "Open the login page")
        self.assertEqual(testcases[0].steps[0].data, {"url": "/login"})

    @patch.dict(os.environ, {"STP_APPLICATION_URL": "https://example.test"}, clear=False)
    def test_resolves_application_url_from_environment(self):
        self.assertEqual(resolve_application_url(), "https://example.test")

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_environment_url_ends_with_infrastructure_error(self):
        result = run_stp_execution(dict(self.state))
        self.assertEqual(result["stp_execution_report"]["overall_status"], "EXECUTION_FAILED")
        self.assertIsNone(result["pending_approval"])
        self.assertEqual(result["pending_retry"], "stp_execution")
        self.assertIsNone(result["approval_next"])
        self.assertTrue(result["error"])
        self.assertEqual(result["completed_steps"], [])

    @patch.dict(os.environ, {"STP_APPLICATION_URL": "https://example.test"}, clear=False)
    def test_fake_executor_updates_workflow_contract(self):
        def fake_executor(suite_name, testcases, base_url, run_dir, settings):
            return {
                "suite_name": suite_name,
                "base_url": base_url,
                "overall_status": "PASSED",
                "total_tests": len(testcases),
                "passed_tests": len(testcases),
                "failed_tests": 0,
                "skipped_tests": 0,
                "test_results": [],
                "execution_duration_ms": 25,
                "started_at": "2026-12-09T00:00:00+00:00",
                "finished_at": "2026-12-09T00:00:01+00:00",
                "report_path": "",
                "screenshots": [],
                "llm_usage": {"calls": 0, "reported_calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                "errors": [],
            }

        result = run_stp_execution(self.state, executor=fake_executor)
        report = result["stp_execution_report"]
        self.assertEqual(report["overall_status"], "PASSED")
        self.assertEqual(report["passed_tests"], 1)
        self.assertEqual(result["completed_steps"], ["stp_execution"])
        self.assertEqual(result["pending_approval"], "stp_execution")
        self.assertEqual(result["approval_next"], "jira_closure")

    @patch.dict(
        os.environ,
        {"STP_PREVIEW_READY_URL": "http://localhost:5174/"},
        clear=False,
    )
    def test_git_enabled_stp_requires_and_verifies_the_local_branch_preview(self):
        def fake_executor(suite_name, testcases, base_url, run_dir, settings):
            return {
                "suite_name": suite_name,
                "base_url": base_url,
                "overall_status": "PASSED",
                "total_tests": len(testcases),
                "passed_tests": len(testcases),
                "failed_tests": 0,
                "skipped_tests": 0,
                "test_results": [],
                "execution_duration_ms": 25,
                "started_at": "2026-12-09T00:00:00+00:00",
                "finished_at": "2026-12-09T00:00:01+00:00",
                "report_path": "",
                "screenshots": [],
                "llm_usage": {},
                "errors": [],
            }

        with patch(
            "app.agents.stp_execution_agent.stp_execution.check_application_reachable"
        ) as check_ready:
            result = run_stp_execution(
                {**self.state, "git_integration_enabled": True},
                executor=fake_executor,
            )

        check_ready.assert_called_once_with("http://localhost:5174/")
        self.assertTrue(result["stp_execution_report"]["git_preview_verified"])
        self.assertTrue(result["git_stp_preview_verified"])
        self.assertEqual(result["stp_execution_report"]["base_url"], "http://localhost:5174/")

    @patch.dict(
        os.environ,
        {
            "STP_PREVIEW_READY_URL": "",
            "STP_APPLICATION_URL": "http://localhost:5174/",
        },
        clear=False,
    )
    def test_git_enabled_stp_falls_back_to_local_application_url(self):
        with patch(
            "app.agents.stp_execution_agent.stp_execution.check_application_reachable"
        ) as check_ready:
            result = run_stp_execution(
                {**self.state, "git_integration_enabled": True},
                executor=lambda **_: {"overall_status": "PASSED", "test_results": []},
            )

        check_ready.assert_called_once_with("http://localhost:5174/")
        self.assertTrue(result["stp_execution_report"]["git_preview_verified"])
        self.assertEqual(result["stp_execution_report"]["base_url"], "http://localhost:5174/")

    def test_normalizes_legacy_actions(self):
        actions = normalize_stp_actions([
            {"action": "assertVisible", "selector": "form"},
            {"action": "assertCss", "selector": ".due-date.overdue", "property": "color", "value": "rgb(184, 59, 59)"},
        ])
        self.assertEqual(actions[0]["action"], "assert_element_visible")
        self.assertEqual(actions[1]["action"], "assert_css")

    def test_rejects_unknown_action_during_conversion(self):
        plan = {
            "summary": {"title": "Unknown action"},
            "test_cases": [{
                "tc_no": "TC001",
                "description": "Unsupported",
                "execution_steps": [{
                    "step": "Do unsupported work",
                    "expected": "Work is done",
                    "actions": [{"action": "assertBlink", "selector": "body"}],
                }],
            }],
        }
        with self.assertRaisesRegex(ValueError, "Unsupported STP execution action"):
            convert_stp_plan(plan)


if __name__ == "__main__":
    unittest.main()
