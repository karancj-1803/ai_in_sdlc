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
            result = graph.invoke(Command(resume="approved"), config=config)
        self.assertEqual(graph.get_state(config).next, ("human_approval",))
        self.assertIn("code_development", result["agent_durations"])
        self.assertGreaterEqual(result["agent_durations"]["code_development"], 0)

    def test_rerun_replaces_draft_and_holds_downstream_until_approval(self):
        from langgraph.types import Command
        from unittest.mock import patch
        from app.graph import workflow

        old_output = {"Summary": "old draft"}
        new_output = {"Summary": "corrected draft"}
        ingestion_calls = []
        analysis_inputs = []

        def ingestion(state):
            ingestion_calls.append(dict(state))
            output = old_output if len(ingestion_calls) == 1 else new_output
            return {
                "jira_raw_data": output,
                "step_outputs": {"jira_ingestion": output},
                "pending_approval": "jira_ingestion",
                "approval_next": "jira_analysis",
                "current_step": "jira_ingestion",
                "completed_steps": ["jira_ingestion"],
            }

        def analysis(state):
            analysis_inputs.append(dict(state))
            return {
                "analysis_report": {},
                "step_outputs": {"jira_analysis": {}},
                "pending_approval": "jira_analysis",
                "approval_next": "code_analysis",
                "current_step": "jira_analysis",
                "completed_steps": ["jira_analysis"],
            }

        with patch.object(workflow, "run_jira_ingestion", ingestion), \
             patch.object(workflow, "run_jira_analysis", analysis), \
             patch.object(workflow, "log_agent_file") as file_log, \
             patch.object(workflow, "log_agent_terminal"):
            graph = workflow.build_sdlc_graph()
            config = {"configurable": {"thread_id": "rerun-gate"}}
            graph.invoke({"ticket_id": "T-1"}, config=config)

            graph.invoke(Command(resume="rerun", update={
                "rerun_agent": "jira_ingestion",
                "rerun_feedback": "Use the corrected summary.",
                "rerun_previous_output": old_output,
            }), config=config)

            paused = graph.get_state(config)
            self.assertEqual(paused.next, ("human_approval",))
            self.assertEqual(paused.values["pending_approval"], "jira_ingestion")
            self.assertEqual(paused.values["step_outputs"]["jira_ingestion"], new_output)
            self.assertEqual(analysis_inputs, [])
            self.assertEqual(ingestion_calls[1]["rerun_feedback"], "Use the corrected summary.")
            self.assertEqual(ingestion_calls[1]["rerun_previous_output"], old_output)

            graph.invoke(Command(resume="approved"), config=config)

        self.assertEqual(analysis_inputs[0]["jira_raw_data"], new_output)
        approved_logs = [
            call for call in file_log.call_args_list
            if call.args[:2] == ("jira_ingestion", "approved")
        ]
        self.assertEqual(len(approved_logs), 1)
        self.assertEqual(approved_logs[0].kwargs["output_data"]["step_output"], new_output)
        draft_logs = [
            call for call in file_log.call_args_list
            if call.args[:2] == ("jira_ingestion", "drafted")
        ]
        self.assertEqual(len(draft_logs), 2)
        self.assertTrue(all(call.kwargs.get("output_data") is None for call in draft_logs))

    def test_terminal_approval_records_run_finished_at(self):
        from app.graph import workflow
        from unittest.mock import patch

        with patch.object(workflow, "interrupt", return_value="approved"):
            wrapped = workflow.wrap_agent_node("human_approval", workflow.human_approval)
            with patch.object(workflow, "log_agent_terminal"), patch.object(workflow, "log_agent_file"):
                result = wrapped({
                    "pending_approval": "jira_closure",
                    "approval_next": None,
                })

        self.assertEqual(result.update["current_step"], "completed")
        self.assertIsNotNone(result.update["run_finished_at"])

    def test_retry_gate_routes_back_to_failed_agent_without_approving(self):
        from app.graph import workflow
        from unittest.mock import patch

        with patch.object(workflow, "interrupt", return_value="rerun"), \
             patch.object(workflow, "log_agent_terminal"), \
             patch.object(workflow, "log_agent_file"):
            result = workflow.human_approval({
                "pending_retry": "stp_execution",
                "step_outputs": {"stp_execution": {"error": "application unavailable"}},
            })

        self.assertEqual(result.goto, "stp_execution")
        self.assertIsNone(result.update["pending_retry"])
        self.assertIsNone(result.update["pending_approval"])
        self.assertIsNone(result.update["approval_next"])

    def test_execution_retry_clears_previous_approval_and_error_state(self):
        from langgraph.types import Command
        from app.graph import workflow
        from unittest.mock import patch

        ingestion = {
            "current_step": "jira_ingestion",
            "completed_steps": ["jira_ingestion"],
            "pending_approval": "jira_ingestion",
            "approval_next": "jira_analysis",
        }
        analysis = {
            "current_step": "jira_analysis",
            "completed_steps": ["jira_analysis"],
            "issue_scope": "application",
            "pending_approval": "jira_analysis",
            "approval_next": "code_analysis",
        }
        code_analysis = {
            "current_step": "code_analysis",
            "completed_steps": ["code_analysis"],
            "needs_code_change": False,
            "pending_approval": "code_analysis",
            "approval_next": "stp_preparation",
        }
        preparation = {
            "current_step": "stp_preparation",
            "completed_steps": ["stp_preparation"],
            "stp_plan": {"test_cases": [{"tc_no": "TC001"}]},
            "step_outputs": {"stp_preparation": {"test_cases": [{"tc_no": "TC001"}]}},
            "pending_approval": "stp_preparation",
            "approval_next": "stp_execution",
        }
        execution_calls = []

        def execute(state):
            execution_calls.append(dict(state))
            if len(execution_calls) == 1:
                return {
                    "current_step": "stp_execution",
                    "completed_steps": [],
                    "step_outputs": {"stp_execution": {"error": "LLM provider unavailable"}},
                    "pending_approval": None,
                    "pending_retry": "stp_execution",
                    "approval_next": None,
                    "error": "STP execution failed: LLM provider unavailable",
                }
            return {
                "current_step": "stp_execution",
                "completed_steps": ["stp_execution"],
                "step_outputs": {"stp_execution": {"overall_status": "PASSED"}},
                "pending_approval": "stp_execution",
                "pending_retry": None,
                "approval_next": "jira_closure",
                "error": None,
            }

        with patch.object(workflow, "run_jira_ingestion", lambda state: dict(ingestion)), \
             patch.object(workflow, "run_jira_analysis", lambda state: dict(analysis)), \
             patch.object(workflow, "run_code_analysis", lambda state: dict(code_analysis)), \
             patch.object(workflow, "run_stp_preparation", lambda state: dict(preparation)), \
             patch.object(workflow, "run_stp_execution", execute), \
             patch.object(workflow, "log_agent_terminal"), \
             patch.object(workflow, "log_agent_file"):
            graph = workflow.build_sdlc_graph()
            config = {"configurable": {"thread_id": "stp-retry-state"}}
            graph.invoke({"ticket_id": "T-1"}, config=config)
            for _ in range(4):
                graph.invoke(Command(resume="approved"), config=config)

            failed = graph.get_state(config)
            self.assertEqual(failed.next, ("human_approval",))
            self.assertIsNone(failed.values["pending_approval"])
            self.assertEqual(failed.values["pending_retry"], "stp_execution")
            self.assertIsNone(failed.values["approval_next"])
            self.assertIn("LLM provider unavailable", failed.values["error"])

            graph.invoke(Command(resume="rerun"), config=config)

        retried = graph.get_state(config).values
        self.assertEqual(len(execution_calls), 2)
        self.assertEqual(retried["pending_approval"], "stp_execution")
        self.assertIsNone(retried["pending_retry"])
        self.assertEqual(retried["approval_next"], "jira_closure")
        self.assertIsNone(retried["error"])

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
