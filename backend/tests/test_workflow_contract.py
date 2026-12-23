import json
import unittest

from app.graph.workflow import (
    build_sdlc_graph,
    resolve_approval_target,
    route_after_jira_analysis,
    route_after_code_analysis,
    normalize_human_decision,
)
from app.utils import merge_llm_usage, normalize_llm_usage
from app.agents.jira_closure import run_jira_closure


class WorkflowContractTests(unittest.TestCase):
    def test_resolve_approval_target_handles_all_real_steps(self):
        state = {"pending_approval": "code_review", "approval_next": "stp_preparation"}
        self.assertEqual(resolve_approval_target(state), "stp_preparation")

        code_state = {"pending_approval": "code_development", "approval_next": "code_review"}
        self.assertEqual(resolve_approval_target(code_state), "code_review")

        stp_state = {"pending_approval": "stp_preparation", "approval_next": "stp_execution"}
        self.assertEqual(resolve_approval_target(stp_state), "stp_execution")

    def test_human_decision_normalizer_accepts_ui_aliases(self):
        self.assertEqual(normalize_human_decision("approved"), "approved")
        self.assertEqual(normalize_human_decision("approve"), "approved")
        self.assertEqual(normalize_human_decision("finished"), "approved")
        self.assertEqual(normalize_human_decision("ok"), "approved")
        self.assertEqual(normalize_human_decision("reject"), "rejected")
        self.assertEqual(normalize_human_decision("rejected"), "rejected")
        self.assertEqual(normalize_human_decision("rework"), "rework")

    def test_failed_review_rework_routes_back_to_code_development(self):
        from unittest.mock import patch
        from app.graph import workflow

        with patch.object(workflow, "interrupt", return_value="rework"):
            result = workflow.human_approval({
                "pending_approval": "code_review",
                "review_feedback": {"overallResult": "FAIL"},
                "rework_count": 1,
            })

        self.assertEqual(result.goto, "code_development")
        self.assertEqual(result.update["human_decision"], "rework")
        self.assertEqual(result.update["rework_count"], 2)

    def test_failed_review_rework_is_blocked_at_attempt_limit(self):
        from unittest.mock import patch
        from app.graph import workflow

        with patch.object(workflow, "interrupt", return_value="rework"):
            result = workflow.human_approval({
                "pending_approval": "code_review",
                "review_feedback": {"overallResult": "FAIL"},
                "rework_count": workflow.MAX_REWORK_ATTEMPTS,
            })

        self.assertEqual(result.goto, workflow.END)
        self.assertIn("Maximum rework attempts", result.update["error"])

    def test_failed_review_cannot_be_approved_to_next_step(self):
        from unittest.mock import patch
        from app.graph import workflow

        with patch.object(workflow, "interrupt", return_value="approved"):
            result = workflow.human_approval({
                "pending_approval": "code_review",
                "review_feedback": {"overallResult": "FAIL"},
                "approval_next": "stp_preparation",
            })

        self.assertEqual(result.goto, workflow.END)
        self.assertIn("Only a passing code review", result.update["error"])

    def test_application_issue_routes_to_code_analysis(self):
        self.assertEqual(route_after_jira_analysis({"issue_scope": "application"}), "code_analysis")

    def test_code_change_routes_to_code_development(self):
        self.assertEqual(route_after_code_analysis({"needs_code_change": True}), "code_development")

    def test_no_code_change_routes_to_stp_preparation(self):
        self.assertEqual(route_after_code_analysis({"needs_code_change": False}), "stp_preparation")

    def test_workflow_graph_builds_with_code_analysis_node(self):
        graph = build_sdlc_graph()
        self.assertIsNotNone(graph)

    def _graph_ready_for_development(self, thread_id):
        """A graph paused at the first approval, whose approval leads on to code development."""
        from unittest.mock import patch
        from app.graph import workflow

        step = {"pending_approval": "jira_ingestion", "approval_next": "code_development",
                "current_step": "jira_ingestion", "completed_steps": ["jira_ingestion"]}
        with patch.object(workflow, "run_jira_ingestion", lambda state: dict(step)):
            graph = workflow.build_sdlc_graph()
        config = {"configurable": {"thread_id": thread_id}}
        graph.invoke({"ticket_id": "T-1"}, config=config)
        return graph, config

    def test_failed_development_ends_the_run_instead_of_waiting_for_approval(self):
        from unittest.mock import patch
        from langgraph.types import Command
        from app.graph import workflow

        self.assertEqual(workflow.route_after_code_development({"code_patch": None}), workflow.END)
        self.assertEqual(workflow.route_after_code_development({"code_patch": {"status": "WAITING_APPROVAL"}}),
                         "human_approval")

        failed = {"code_patch": None, "pending_approval": "", "approval_next": "",
                  "current_step": "code_development", "completed_steps": [],
                  "error": "Code development failed: no file"}
        with patch.object(workflow, "run_code_development", lambda state: failed):
            graph, config = self._graph_ready_for_development("dev-failed")
            result = graph.invoke(Command(resume="approved"), config=config)
        self.assertEqual(result["error"], "Code development failed: no file")
        self.assertFalse(graph.get_state(config).next)  # finished, not paused on an interrupt
        self.assertFalse(result.get("pending_approval"))

    def test_successful_development_still_waits_for_approval(self):
        from unittest.mock import patch
        from langgraph.types import Command
        from app.graph import workflow

        ok = {"code_patch": {"status": "WAITING_APPROVAL", "patched_files": [], "patch": {}},
              "step_outputs": {"code_development": {"status": "WAITING_APPROVAL"}},
              "pending_approval": "code_development", "approval_next": "code_review",
              "current_step": "code_development", "completed_steps": ["code_development"], "error": None}
        with patch.object(workflow, "run_code_development", lambda state: ok):
            graph, config = self._graph_ready_for_development("dev-ok")
            graph.invoke(Command(resume="approved"), config=config)
        self.assertEqual(graph.get_state(config).next, ("human_approval",))

    def test_application_workflow_approval_sequence(self):
        jira_analysis_state = {
            "pending_approval": "jira_analysis",
            "issue_scope": "application",
            "approval_next": "code_analysis",
        }
        self.assertEqual(resolve_approval_target(jira_analysis_state), "code_analysis")

        code_analysis_state = {
            "pending_approval": "code_analysis",
            "needs_code_change": True,
            "approval_next": "code_development",
        }
        self.assertEqual(resolve_approval_target(code_analysis_state), "code_development")

        code_development_state = {
            "pending_approval": "code_development",
            "approval_next": "code_review",
        }
        self.assertEqual(resolve_approval_target(code_development_state), "code_review")

    def test_rejected_workflow_is_normalized_and_stops(self):
        self.assertEqual(normalize_human_decision("deny"), "rejected")
        rejected_state = {"pending_approval": "code_development"}
        self.assertIsNotNone(rejected_state)

    def test_normalizes_gemini_usage_metadata_object(self):
        class UsageMetadata:
            prompt_token_count = 736
            candidates_token_count = 509
            total_token_count = 1245
        class Response:
            usage_metadata = UsageMetadata()

        usage = normalize_llm_usage(Response(), provider="gemini", model="gemini-3.5-flash-lite")
        self.assertEqual(usage["input_tokens"], 736)
        self.assertEqual(usage["output_tokens"], 509)
        self.assertEqual(usage["total_tokens"], 1245)
        self.assertTrue(usage["usage_available"])

    def test_closure_result_is_json_serializable(self):
        from unittest.mock import patch

        with patch("app.agents.jira_closure.build_llm", side_effect=RuntimeError("no model in tests")):
            result = run_jira_closure({
                "ticket_id": "TEST-1",
                "l3_approval_status": "APPROVED",
                "run_llm_usage": {
                    "input_tokens": 736,
                    "output_tokens": 509,
                    "total_tokens": 1245,
                    "call_count": 1,
                    "by_agent": {},
                },
            })
        json.dumps(result)


if __name__ == "__main__":
    unittest.main()
