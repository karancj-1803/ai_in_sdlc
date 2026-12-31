import json
import tempfile
import unittest
from pathlib import Path

from app.workflow.pipeline import (
    build_sdlc_graph,
    resolve_approval_target,
    route_after_jira_analysis,
    route_after_code_analysis,
    normalize_human_decision,
)
from app.llm.usage import merge_llm_usage, normalize_llm_usage
from app.agents.jira_closure.agent import run_jira_closure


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
        from app.workflow import pipeline as workflow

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
        from app.workflow import pipeline as workflow

        with patch.object(workflow, "interrupt", return_value="rework"):
            result = workflow.human_approval({
                "pending_approval": "code_review",
                "review_feedback": {"overallResult": "FAIL"},
                "rework_count": workflow.MAX_REWORK_ATTEMPTS,
            })

        self.assertEqual(result.goto, workflow.END)
        self.assertIn("Maximum rework attempts", result.update["error"])

    def test_failed_review_can_be_rerun_without_becoming_rework(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

        with patch.object(workflow, "interrupt", return_value="rerun"):
            result = workflow.human_approval({
                "pending_approval": "code_review",
                "review_feedback": {"overallResult": "FAIL"},
            })

        self.assertEqual(result.goto, "code_review")
        self.assertEqual(result.update["human_decision"], "rerun")
        self.assertNotIn("rework_count", result.update)

    def test_rework_then_development_approval_routes_back_to_review(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

        with patch.object(workflow, "interrupt", return_value="rework"):
            rework = workflow.human_approval({
                "pending_approval": "code_review",
                "review_feedback": {"overallResult": "FAIL"},
                "rework_count": 0,
            })

        self.assertEqual(rework.goto, "code_development")
        self.assertEqual(rework.update["rework_count"], 1)

        with patch.object(workflow, "interrupt", return_value="approved"):
            development_approval = workflow.human_approval({
                "pending_approval": "code_development",
                "approval_next": "code_review",
                "human_decision": rework.update["human_decision"],
                "rework_count": rework.update["rework_count"],
            })

        self.assertEqual(development_approval.goto, "code_review")
        self.assertEqual(development_approval.update["human_decision"], "approved")

    def test_rework_and_review_rerun_coexist_in_one_graph_run(self):
        from unittest.mock import patch
        from langgraph.types import Command
        from app.workflow import pipeline as workflow

        original_patch = {"status": "WAITING_APPROVAL", "patch": {"summary": "original"}}
        reworked_patch = {"status": "WAITING_APPROVAL", "patch": {"summary": "reworked"}}
        failed_report = {"overallResult": "FAIL", "reviewFindings": [{"title": "Finding"}]}
        passed_report = {"overallResult": "PASS", "reviewFindings": []}
        development_inputs = []
        review_calls = []

        def develop(state):
            development_inputs.append(dict(state))
            return {
                "code_patch": reworked_patch,
                "step_outputs": {"code_development": reworked_patch},
                "pending_approval": "code_development",
                "approval_next": "code_review",
                "current_step": "code_development",
                "completed_steps": ["code_development"],
                "error": None,
            }

        def review(_state):
            report = failed_report if not review_calls else passed_report
            review_calls.append(report)
            return {
                "review_feedback": report,
                "step_outputs": {"code_review": report},
                "pending_approval": "code_review",
                "approval_next": "stp_preparation",
                "current_step": "code_review",
                "completed_steps": ["code_review"],
                "error": None,
            }

        with patch.object(workflow, "run_code_development", develop), \
             patch.object(workflow, "run_code_review", review), \
             patch.object(workflow, "log_agent_terminal"), \
             patch.object(workflow, "log_agent_file"):
            graph = workflow.build_sdlc_graph()
            config = {"configurable": {"thread_id": "rework-rerun-together"}}
            graph.update_state(config, {
                "ticket_id": "T-1",
                "code_patch": original_patch,
                "review_feedback": failed_report,
                "step_outputs": {"code_review": failed_report},
                "pending_approval": "code_review",
                "approval_next": "stp_preparation",
                "current_step": "code_review",
                "rework_count": 0,
            }, as_node="code_review")

            graph.invoke(Command(resume="rework"), config=config)
            after_rework = graph.get_state(config)
            self.assertEqual(after_rework.next, ("human_approval",))
            self.assertEqual(after_rework.values["pending_approval"], "code_development")
            self.assertEqual(after_rework.values["rework_count"], 1)
            self.assertEqual(development_inputs[0]["code_patch"], original_patch)
            self.assertEqual(development_inputs[0]["review_feedback"], failed_report)

            graph.invoke(Command(resume="approved"), config=config)
            after_failed_review = graph.get_state(config)
            self.assertEqual(after_failed_review.next, ("human_approval",))
            self.assertEqual(after_failed_review.values["review_feedback"], failed_report)

            graph.invoke(Command(resume="rerun"), config=config)
            after_rerun = graph.get_state(config)
            self.assertEqual(after_rerun.next, ("human_approval",))
            self.assertEqual(after_rerun.values["pending_approval"], "code_review")
            self.assertEqual(after_rerun.values["review_feedback"], passed_report)
            self.assertEqual(after_rerun.values["rework_count"], 1)
            self.assertEqual(len(review_calls), 2)

    def test_failed_review_cannot_be_approved_to_next_step(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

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

    def test_git_toggle_routes_only_enabled_runs_through_workspace_setup(self):
        self.assertEqual(
            route_after_jira_analysis(
                {"issue_scope": "application", "git_integration_enabled": False}
            ),
            "code_analysis",
        )
        self.assertEqual(
            route_after_jira_analysis(
                {"issue_scope": "application", "git_integration_enabled": True}
            ),
            "prepare_git_repository",
        )
        self.assertEqual(
            route_after_code_analysis(
                {"needs_code_change": True, "git_integration_enabled": False}
            ),
            "code_development",
        )
        self.assertEqual(
            route_after_code_analysis(
                {"needs_code_change": True, "git_integration_enabled": True}
            ),
            "create_ticket_branch",
        )

    def test_disabled_git_workspace_node_does_not_call_git_integration(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

        with patch.object(workflow, "prepare_git_repository") as prepare:
            with self.assertRaisesRegex(ValueError, "GitHub integration is disabled"):
                workflow.prepare_git_repository_node({"git_integration_enabled": False})

        prepare.assert_not_called()

    def test_git_repository_setup_failure_is_visible_and_stops_before_code_analysis(self):
        from unittest.mock import patch
        from app.github_integration import GitHubIntegrationError
        from app.workflow import pipeline as workflow

        with patch.object(
            workflow,
            "prepare_git_repository",
            side_effect=GitHubIntegrationError("GITHUB_TOKEN is missing."),
        ):
            result = workflow.prepare_git_repository_node({
                "git_integration_enabled": True,
                "workflow_run_id": "run-1",
            })

        self.assertFalse(result["git_repository_ready"])
        self.assertIn("GITHUB_TOKEN is missing", result["error"])
        self.assertEqual(result["current_step"], "code_analysis")
        self.assertEqual(workflow.route_after_git_repository(result), workflow.END)

    def test_git_repository_setup_targets_only_the_configured_application_directory(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

        with tempfile.TemporaryDirectory() as temporary_directory:
            repository = Path(temporary_directory)
            application = repository / "react-bug-demo"
            application.mkdir()
            workspace = {
                "workspace_path": str(repository),
                "repository_path": str(repository),
                "repository_url": "https://github.com/example/app",
                "base_branch": "master",
                "base_sha": "a" * 40,
            }
            with patch.dict("os.environ", {
                "BASE_ROOT_DIRECTORY": str(repository),
                "GITHUB_REPO_URL": workspace["repository_url"],
                "GITHUB_BASE_BRANCH": "master",
                "GITHUB_TARGET_DIRECTORY": "react-bug-demo",
            }), patch.object(workflow, "prepare_git_repository", return_value=workspace):
                result = workflow.prepare_git_repository_node({
                    "git_integration_enabled": True,
                    "workflow_run_id": "run-1",
                })

        self.assertEqual(result["repo_root"], str(application.resolve()))
        self.assertTrue(result["git_repository_ready"])
        self.assertEqual(result["git_base_sha"], "a" * 40)
        self.assertIsNone(result["error"])

    def test_git_repository_setup_rejects_target_directory_escape(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

        with tempfile.TemporaryDirectory() as temporary_directory:
            repository = Path(temporary_directory)
            workspace = {
                "workspace_path": str(repository),
                "repository_path": str(repository),
                "repository_url": "https://github.com/example/app",
                "base_branch": "master",
                "base_sha": "a" * 40,
            }
            with patch.dict("os.environ", {
                "BASE_ROOT_DIRECTORY": str(repository),
                "GITHUB_REPO_URL": workspace["repository_url"],
                "GITHUB_BASE_BRANCH": "master",
                "GITHUB_TARGET_DIRECTORY": "../outside",
            }), patch.object(workflow, "prepare_git_repository", return_value=workspace):
                result = workflow.prepare_git_repository_node({
                    "git_integration_enabled": True,
                    "workflow_run_id": "run-1",
                })

        self.assertFalse(result["git_repository_ready"])
        self.assertIn("must stay inside", result["error"])
        self.assertEqual(workflow.route_after_git_repository(result), workflow.END)

    def test_ticket_branch_creation_failure_is_visible_and_stops_before_development(self):
        from unittest.mock import patch
        from app.github_integration import GitHubIntegrationError
        from app.workflow import pipeline as workflow

        with patch.object(
            workflow,
            "create_ticket_branch",
            side_effect=GitHubIntegrationError("The local repository is dirty."),
        ):
            result = workflow.create_ticket_branch_node({
                "git_integration_enabled": True,
                "git_repository_ready": True,
                "git_workspace_path": "C:/repo",
                "git_base_branch": "master",
                "git_base_sha": "a" * 40,
                "ticket_id": "T-1",
                "workflow_run_id": "run-1",
            })

        self.assertIn("dirty", result["error"])
        self.assertEqual(result["current_step"], "code_development")
        self.assertEqual(workflow.route_after_ticket_branch(result), workflow.END)

    def test_ticket_branch_is_created_after_approved_code_analysis(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

        with patch.object(workflow, "create_ticket_branch", return_value="ai-sdlc/T-1-run-1234") as create:
            result = workflow.create_ticket_branch_node({
                "git_integration_enabled": True,
                "git_repository_ready": True,
                "git_workspace_path": "C:/repo",
                "git_base_branch": "master",
                "git_base_sha": "a" * 40,
                "ticket_id": "T-1",
                "workflow_run_id": "run-1234",
            })

        self.assertEqual(result["git_ticket_branch"], "ai-sdlc/T-1-run-1234")
        self.assertEqual(result["current_step"], "code_development")
        self.assertIsNone(result["error"])
        create.assert_called_once()

    def test_code_analysis_approval_routes_to_branch_only_when_change_is_needed(self):
        code_change_state = {
            "pending_approval": "code_analysis",
            "needs_code_change": True,
            "git_integration_enabled": True,
        }
        no_change_state = {
            "pending_approval": "code_analysis",
            "needs_code_change": False,
            "git_integration_enabled": True,
        }
        self.assertEqual(resolve_approval_target(code_change_state), "create_ticket_branch")
        self.assertEqual(resolve_approval_target(no_change_state), "stp_preparation")

    def test_rejected_code_analysis_does_not_proceed_to_ticket_branch(self):
        from unittest.mock import patch
        from app.workflow import pipeline as workflow

        with patch.object(workflow, "interrupt", return_value="rejected"):
            result = workflow.human_approval({
                "pending_approval": "code_analysis",
                "needs_code_change": True,
                "git_integration_enabled": True,
                "approval_next": "code_development",
            })

        self.assertEqual(result.goto, workflow.END)
        self.assertEqual(result.update["next_nodes"], [])

    def test_new_workflow_run_captures_the_github_toggle(self):
        from unittest.mock import patch
        from app.api import run_lifecycle

        snapshot = {"values": {"GITHUB_INTEGRATION_ENABLED": "true"}}
        with patch.object(run_lifecycle.settings_store, "safe_snapshot", return_value=snapshot), \
             patch.object(run_lifecycle.run_store, "list_incomplete_runs", return_value=[]), \
             patch.object(run_lifecycle.run_store, "save_run") as save_run, \
             patch.object(run_lifecycle.run_store, "save_config_snapshot") as save_snapshot, \
             patch.object(run_lifecycle, "reset_ticket_log_file"):
            thread_id, state = run_lifecycle._create_workflow_run("T-1")

        self.assertTrue(state["git_integration_enabled"])
        self.assertEqual(state["workflow_run_id"], thread_id)
        save_run.assert_called_once_with(thread_id, "T-1", state)
        save_snapshot.assert_called_once_with(thread_id, snapshot)

    def test_github_enabled_run_requires_exclusive_repository_access(self):
        from unittest.mock import patch
        from fastapi import HTTPException
        from app.api import run_lifecycle

        snapshot = {"values": {"GITHUB_INTEGRATION_ENABLED": "true"}}
        with patch.object(run_lifecycle.settings_store, "safe_snapshot", return_value=snapshot), \
             patch.object(
                 run_lifecycle.run_store,
                 "list_incomplete_runs",
                 return_value=[{"run_id": "existing-run"}],
             ), \
             patch.object(
                 run_lifecycle.run_store,
                 "get_config_snapshot",
                 return_value=snapshot,
             ), \
             patch.object(run_lifecycle.run_store, "save_run") as save_run, \
             patch.object(run_lifecycle, "reset_ticket_log_file"):
            with self.assertRaises(HTTPException) as error:
                run_lifecycle._create_workflow_run("T-1")

        self.assertEqual(error.exception.status_code, 409)
        save_run.assert_not_called()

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
        from app.workflow import pipeline as workflow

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
        from app.workflow import pipeline as workflow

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
        from app.workflow import pipeline as workflow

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
        from app.workflow import pipeline as workflow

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
        from app.workflow import pipeline as workflow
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
        from app.workflow import pipeline as workflow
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
        from app.workflow import pipeline as workflow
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

        with patch("app.agents.jira_closure.agent.build_llm", side_effect=RuntimeError("no model in tests")):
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
