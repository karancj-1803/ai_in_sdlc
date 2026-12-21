import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from langgraph.checkpoint.sqlite import SqliteSaver

from app.graph import workflow
from app.run_store import RunStore
from app import main


class RunStoreTests(unittest.TestCase):
    def test_saves_run_metadata_and_each_agent_output_separately(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")

            store.save_run(
                "run-1",
                "DEMO-1",
                {
                    "run_started_at": "2026-12-21T10:00:00+00:00",
                    "current_step": "jira_analysis",
                    "pending_approval": "jira_analysis",
                    "step_outputs": {
                        "jira_ingestion": {"summary": "Ticket details"},
                        "jira_analysis": {"summary": "Analysis result"},
                    },
                },
            )

            run = store.get_run("run-1")
            self.assertIsNotNone(run)
            self.assertEqual(run["ticket_id"], "DEMO-1")
            self.assertEqual(run["status"], "awaiting_approval")
            self.assertEqual(run["current_step"], "jira_analysis")
            self.assertEqual(
                run["jira_ingestion_output"], {"summary": "Ticket details"}
            )
            self.assertEqual(
                run["jira_analysis_output"], {"summary": "Analysis result"}
            )
            self.assertIsNone(run["code_analysis_output"])

    def test_updating_run_preserves_completed_agent_outputs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "run-2",
                "DEMO-2",
                {
                    "run_started_at": "2026-12-21T10:00:00+00:00",
                    "step_outputs": {
                        "jira_ingestion": {"summary": "Ticket details"}
                    },
                },
            )
            store.save_run(
                "run-2",
                "DEMO-2",
                {
                    "run_started_at": "2026-12-21T10:00:00+00:00",
                    "current_step": "jira_analysis",
                    "pending_approval": "jira_analysis",
                    "step_outputs": {
                        "jira_ingestion": {"summary": "Ticket details"},
                        "jira_analysis": {"summary": "Analysis result"},
                    },
                },
            )

            run = store.get_run("run-2")
            self.assertEqual(run["started_at"], "2026-12-21T10:00:00+00:00")
            self.assertEqual(run["jira_ingestion_output"], {"summary": "Ticket details"})
            self.assertEqual(run["jira_analysis_output"], {"summary": "Analysis result"})

    def test_terminal_error_is_saved_as_failed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "run-failed",
                "DEMO-5",
                {"error": "Agent failed"},
                is_terminal=True,
            )

            run = store.get_run("run-failed")
            self.assertEqual(run["status"], "failed")
            self.assertIsNotNone(run["finished_at"])

    def test_run_endpoint_persists_initial_metadata_and_checkpoint_state(self):
        state = {
            "ticket_id": "DEMO-4",
            "run_started_at": "2026-12-21T10:00:00+00:00",
            "current_step": "jira_ingestion",
            "pending_approval": "jira_ingestion",
            "step_outputs": {"jira_ingestion": {"summary": "Fetched"}},
        }
        graph = MagicMock()
        graph.invoke.return_value = state
        graph.get_state.return_value = Mock(values=state, next=("human_approval",))
        store = MagicMock()

        with patch.object(main, "graph", graph), \
             patch.object(main, "run_store", store), \
             patch.object(main, "reset_ticket_log_file"):
            result = main.run_agentic_workflow("DEMO-4")

        self.assertEqual(result["ticket_id"], "DEMO-4")
        self.assertEqual(graph.invoke.call_args.kwargs["config"]["configurable"]["thread_id"],
                         result["thread_id"])
        self.assertEqual(store.save_run.call_count, 2)
        self.assertEqual(store.save_run.call_args.args[0], result["thread_id"])
        self.assertEqual(store.save_run.call_args.args[2], state)


class SqliteCheckpointerTests(unittest.TestCase):
    def test_checkpoint_can_be_loaded_after_reopening_database(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "runs.sqlite3"
            config = {"configurable": {"thread_id": "durable-run"}}
            store = RunStore(database_path)
            store.save_run(
                "durable-run",
                "DEMO-3",
                {"run_started_at": "2026-12-21T10:00:00+00:00"},
            )

            connection = sqlite3.connect(
                str(database_path), check_same_thread=False
            )
            first_checkpointer = SqliteSaver(connection)
            first_checkpointer.setup()

            paused_output = {
                "pending_approval": "jira_ingestion",
                "approval_next": "jira_analysis",
                "current_step": "jira_ingestion",
                "step_outputs": {"jira_ingestion": {"summary": "Stored checkpoint"}},
            }
            with patch.object(workflow, "run_jira_ingestion", return_value=paused_output), \
                 patch.object(workflow, "log_agent_file"), \
                 patch.object(workflow, "log_agent_terminal"):
                first_graph = workflow.build_sdlc_graph(checkpointer=first_checkpointer)
                first_graph.invoke({"ticket_id": "DEMO-3"}, config=config)
            connection.close()

            reopened_connection = sqlite3.connect(
                str(database_path), check_same_thread=False
            )
            reopened_checkpointer = SqliteSaver(reopened_connection)
            reopened_checkpointer.setup()
            reopened_graph = workflow.build_sdlc_graph(
                checkpointer=reopened_checkpointer
            )

            restored = reopened_graph.get_state(config)
            self.assertEqual(restored.values["ticket_id"], "DEMO-3")
            self.assertEqual(
                restored.values["step_outputs"]["jira_ingestion"],
                {"summary": "Stored checkpoint"},
            )
            self.assertEqual(store.get_run("durable-run")["ticket_id"], "DEMO-3")
            reopened_connection.close()


if __name__ == "__main__":
    unittest.main()
