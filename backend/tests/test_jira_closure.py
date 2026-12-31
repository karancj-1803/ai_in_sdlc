import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.agents.jira_closure.agent import run_jira_closure

REPLY = '{"problem":"P","root_cause":"R","fix":"F"}'


class FakeLLM:
    def __init__(self, reply=REPLY):
        self.reply = reply

    def invoke(self, prompt):
        if isinstance(self.reply, Exception):
            raise self.reply
        return SimpleNamespace(content=self.reply)


def fixed_state(**overrides):
    state = {
        "ticket_id": "T-1",
        "issue_scope": "application",
        "jira_raw_data": {"Summary": "Jira title", "Status": "In Progress"},
        "analysis_report": {"issue_summary": {"reported_problem": "List value overflows for large numbers"}},
        "code_analysis_report": {"repo_root": "C:/repo", "root_cause": {"reason": "CInt overflows above 32767"}},
        "code_patch": {
            "patch_applied": True,
            "files_modified": ["C:/repo/orders/Calc.asp"],
            "patch": {"summary": "Replaced CInt with CLng"},
        },
        "review_feedback": {"is_passed": True},
        "stp_execution_report": {"overall_status": "PASSED", "total_tests": 3, "passed_tests": 3},
    }
    state.update(overrides)
    return state


def draft(state=None, llm=None):
    return run_jira_closure(state or fixed_state(), llm=llm or FakeLLM())["jira_closure_status"]


class JiraClosureDraftTests(unittest.TestCase):
    def test_all_passed_drafts_a_fixed_summary(self):
        out = run_jira_closure(fixed_state(), llm=FakeLLM())
        status = out["jira_closure_status"]
        self.assertEqual((status["outcome"], status["target_status"], status["posted"]), ("fixed", "Fixed", False))
        self.assertEqual(
            status["comment"],
            "Problem: P\nRoot cause: R\nFix: F\nTested: 3 of 3 passed\nResult: Fixed",
        )
        self.assertEqual(status["current_status"], "In Progress")
        self.assertEqual(out["pending_approval"], "jira_closure")
        json.dumps(out)

    def test_failed_tests_leave_status_unchanged(self):
        status = draft(fixed_state(stp_execution_report={"overall_status": "FAILED", "total_tests": 3, "passed_tests": 2}))
        self.assertIsNone(status["target_status"])
        self.assertEqual(status["tested"], "2 of 3 passed")
        self.assertEqual(status["result"], "Not fixed: tests failed. Status left unchanged.")

    def test_git_enabled_run_requires_stp_to_verify_the_branch_preview(self):
        report = {
            "overall_status": "PASSED",
            "total_tests": 3,
            "passed_tests": 3,
            "git_preview_verified": False,
        }
        status = draft(
            fixed_state(
                git_integration_enabled=True,
                stp_execution_report=report,
            )
        )
        self.assertEqual(status["outcome"], "open")
        self.assertIn("ticket branch was not verified by STP", status["result"])

    def test_external_issue_has_no_fix(self):
        status = draft(fixed_state(issue_scope="external", code_patch=None, review_feedback=None,
                                   stp_execution_report=None, code_analysis_report=None))
        self.assertEqual((status["fix"], status["tested"]), ("None", "Not run"))
        self.assertEqual(status["result"], "Not fixed: external issue. Status left unchanged.")

    def test_review_that_did_not_run_is_not_fixed(self):
        status = draft(fixed_state(review_feedback=None))
        self.assertEqual(status["outcome"], "open")
        self.assertIn("code review did not pass", status["result"])

    def test_unapplied_patch_is_no_code_change(self):
        status = draft(fixed_state(code_patch={"patch_applied": False, "patch": {"summary": "x"}}))
        self.assertEqual(status["fix"], "None")
        self.assertIn("no code change", status["result"])

    def test_long_multiline_text_is_one_short_line(self):
        status = draft(llm=FakeLLM(json.dumps({"problem": "word\n" * 100, "root_cause": "R", "fix": "F"})))
        self.assertNotIn("\n", status["problem"])
        self.assertLessEqual(len(status["problem"]), 120)

    def test_the_comment_stays_short_after_reworks(self):
        long = "word " * 100
        patch_data = {"patch_applied": True, "patch": {"summary": long}}
        state = fixed_state(code_patch={**patch_data, "earlier_patches": [patch_data, patch_data]})
        status = draft(state, llm=FakeLLM(json.dumps({"problem": long, "root_cause": long, "fix": long})))
        for key in ("problem", "root_cause", "fix"):
            self.assertLessEqual(len(status[key]), 120)

    def test_model_failure_falls_back_to_report_text(self):
        for llm in (FakeLLM(RuntimeError("down")), FakeLLM("not json")):
            status = draft(llm=llm)
            self.assertEqual(status["problem"], "List value overflows for large numbers")
            self.assertEqual(status["fix"], "Replaced CInt with CLng")

    def test_the_model_is_told_to_leave_file_names_out(self):
        llm = FakeLLM()
        llm.invoke = lambda prompt: (setattr(llm, "prompt", prompt), SimpleNamespace(content=REPLY))[1]

        draft(llm=llm)

        self.assertIn("Never mention file names or file paths", llm.prompt)

    def test_missing_model_configuration_still_drafts(self):
        with patch("app.agents.jira_closure.agent.build_chat_model", side_effect=RuntimeError("no key")):
            status = run_jira_closure(fixed_state())["jira_closure_status"]
        self.assertEqual(status["root_cause"], "CInt overflows above 32767")

    def test_node_wrapper_counts_the_model_call(self):
        from app.workflow.pipeline import wrap_agent_node

        def node(state):
            return {"jira_closure_status": {}, "llm_usage": {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7,
                                                             "call_count": 1}}

        result = wrap_agent_node("jira_closure", node)({"ticket_id": "T-1", "run_llm_usage": None})
        self.assertIn("jira_closure", result["run_llm_usage"]["by_agent"])
        self.assertEqual(result["run_llm_usage"]["total_tokens"], 7)


if __name__ == "__main__":
    unittest.main()
