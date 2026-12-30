import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver

from app.graph import workflow
from app.run_store import RunStore
from app.run_events import publish_current_run_event, run_event_context
from app import main


class RunStoreTests(unittest.TestCase):
    def test_run_configuration_snapshot_is_persisted_and_loaded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            snapshot = {
                "captured_at": "2026-12-22T00:00:00+00:00",
                "values": {
                    "JIRA_AUTH_MODE": "bearer",
                    "JIRA_TOKEN": {"configured": True},
                },
            }

            store.save_config_snapshot("run-snapshot", snapshot)

            self.assertEqual(store.get_config_snapshot("run-snapshot"), snapshot)

    def test_worker_context_publishes_to_the_run_event_store(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "events.sqlite3")
            store.save_run("event-run", "DEMO-1", {})

            with run_event_context(store, "event-run"):
                event_id = publish_current_run_event(
                    "log", {"message": "Retrying model request"}
                )

            self.assertIsNotNone(event_id)
            self.assertEqual(
                store.get_events_after("event-run", 0)[0]["payload"]["message"],
                "Retrying model request",
            )

    def test_run_events_are_ordered_and_replayed_from_cursor(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "events.sqlite3")
            store.save_run("event-run", "DEMO-1", {})
            first_id = store.append_event(
                "event-run", "log", {"message": "Agent started"}
            )
            second_id = store.append_event("event-run", "state", {})

            events = store.get_events_after("event-run", first_id)
            cursor, logs = store.get_event_snapshot("event-run")

            self.assertEqual([event["event_id"] for event in events], [second_id])
            self.assertEqual(events[0]["event_type"], "state")
            self.assertEqual(cursor, second_id)
            self.assertEqual(logs[0]["message"], "Agent started")

    def test_run_event_stream_sends_logs_and_state_snapshots(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "events.sqlite3")
            store.save_run(
                "event-run",
                "DEMO-2",
                {
                    "current_step": "completed",
                    "run_finished_at": "2026-12-21T10:00:00+00:00",
                },
                is_terminal=True,
            )
            store.append_event("event-run", "log", {"message": "Agent completed"})
            store.append_event("event-run", "state", {})
            graph = SimpleNamespace(
                get_state=lambda _config: SimpleNamespace(
                    values={
                        "ticket_id": "DEMO-2",
                        "current_step": "completed",
                        "run_finished_at": "2026-12-21T10:00:00+00:00",
                    },
                    next=(),
                )
            )

            with patch.object(main, "run_store", store), patch.object(
                main, "graph", graph
            ):
                response = TestClient(main.app).get(
                    "/api/v1/runs/event-run/events?after_id=0"
                )

            self.assertEqual(response.status_code, 200)
            self.assertIn("event: log", response.text)
            self.assertIn("Agent completed", response.text)
            self.assertIn("event: state", response.text)
            self.assertIn('"run_status":"completed"', response.text)

    def test_run_event_stream_replays_after_last_event_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "events.sqlite3")
            store.save_run("event-run", "DEMO-3", {}, is_terminal=True)
            first_id = store.append_event(
                "event-run", "log", {"message": "Earlier log"}
            )
            store.append_event(
                "event-run", "log", {"message": "Latest log"}
            )
            graph = SimpleNamespace(
                get_state=lambda _config: SimpleNamespace(values={}, next=())
            )

            with patch.object(main, "run_store", store), patch.object(
                main, "graph", graph
            ):
                response = TestClient(main.app).get(
                    "/api/v1/runs/event-run/events",
                    headers={"Last-Event-ID": str(first_id)},
                )

            self.assertEqual(response.status_code, 200)
            self.assertNotIn(
                'event: log\ndata: {"message":"Earlier log"}', response.text
            )
            self.assertIn('event: log\ndata: {"message":"Latest log"}', response.text)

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

    def test_pause_request_is_persisted_until_a_checkpoint_is_saved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("run-pause", "DEMO-6", {"current_step": "jira_analysis"})

            self.assertTrue(store.request_pause("run-pause"))
            requested = store.get_run("run-pause")
            self.assertEqual(requested["status"], "pause_requested")
            self.assertTrue(requested["pause_requested"])

            store.save_run(
                "run-pause",
                "DEMO-6",
                {"current_step": "jira_analysis", "pending_approval": "jira_analysis"},
                paused=False,
            )
            paused = store.get_run("run-pause")
            self.assertEqual(paused["status"], "paused")
            self.assertTrue(paused["pause_requested"])

    def test_pause_at_approval_checkpoint_is_immediate_and_resumable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "approval-run",
                "DEMO-12",
                {"pending_approval": "jira_analysis", "current_step": "jira_analysis"},
            )

            self.assertEqual(
                store.pause_run("approval-run", at_checkpoint=True), "paused"
            )
            paused = store.get_run("approval-run")
            self.assertEqual(paused["status"], "paused")
            self.assertTrue(paused["pause_requested"])

            self.assertTrue(store.resume_run("approval-run", "awaiting_approval"))
            resumed = store.get_run("approval-run")
            self.assertEqual(resumed["status"], "awaiting_approval")
            self.assertFalse(resumed["pause_requested"])

    def test_terminal_run_cannot_be_paused_even_with_a_stale_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("completed-run", "DEMO-17", {}, is_terminal=True)

            self.assertIsNone(store.pause_run("completed-run", at_checkpoint=True))
            self.assertEqual(store.get_run("completed-run")["status"], "completed")

    def test_incomplete_run_listing_includes_paused_and_approval_runs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "paused-run",
                "DEMO-13",
                {"pending_approval": "jira_analysis"},
                paused=True,
            )
            store.save_run(
                "approval-run",
                "DEMO-14",
                {"pending_approval": "jira_ingestion"},
            )
            store.save_run("completed-run", "DEMO-15", {}, is_terminal=True)
            store.save_run("failed-run", "DEMO-16", {"error": "Agent failed"}, failed=True)

            recent = store.list_incomplete_runs()
            all_runs = store.list_incomplete_runs(None)
            self.assertEqual(len(recent), 3)
            self.assertEqual(
                {run["run_id"] for run in all_runs},
                {"paused-run", "approval-run", "failed-run"},
            )
            self.assertEqual(store.count_incomplete_runs(), 3)

    def test_incomplete_run_endpoint_returns_recent_and_all_runs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            for index in range(4):
                store.save_run(
                    f"run-{index}",
                    f"DEMO-{index}",
                    {"current_step": "jira_ingestion"},
                )

            with patch.object(main, "run_store", store):
                client = TestClient(main.app)
                recent = client.get("/api/v1/runs")
                all_runs = client.get("/api/v1/runs?all_runs=true")

            self.assertEqual(recent.status_code, 200)
            self.assertEqual(len(recent.json()["runs"]), 3)
            self.assertTrue(recent.json()["has_more"])
            self.assertEqual(len(all_runs.json()["runs"]), 4)

    def test_run_history_endpoint_returns_all_statuses_newest_first(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "older-run",
                "DEMO-20",
                {"run_started_at": "2026-12-20T10:00:00+00:00"},
                is_terminal=True,
            )
            store.save_run(
                "newer-run",
                "DEMO-21",
                {"run_started_at": "2026-12-21T10:00:00+00:00"},
            )
            store.save_run(
                "failed-run",
                "DEMO-23",
                {
                    "run_started_at": "2026-12-20T15:00:00+00:00",
                    "error": "Agent failed",
                },
                failed=True,
            )
            store.save_run(
                "rejected-run",
                "DEMO-24",
                {
                    "run_started_at": "2026-12-20T12:00:00+00:00",
                    "human_decision": "rejected",
                },
                is_terminal=True,
            )

            with patch.object(main, "run_store", store):
                response = TestClient(main.app).get("/api/v1/runs/history")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                [run["run_id"] for run in response.json()["runs"]],
                ["newer-run", "failed-run", "rejected-run", "older-run"],
            )
            self.assertEqual(
                {run["status"] for run in response.json()["runs"]},
                {"running", "failed", "rejected", "completed"},
            )

    def test_run_state_falls_back_to_persisted_agent_outputs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "stored-run",
                "DEMO-22",
                {
                    "run_started_at": "2026-12-21T10:00:00+00:00",
                    "step_outputs": {
                        "jira_ingestion": {"summary": "Ticket details"},
                        "jira_analysis": {"summary": "Analysis result"},
                    },
                },
                is_terminal=True,
            )
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(values={}, next=())

            with patch.object(main, "run_store", store), patch.object(main, "graph", graph):
                response = TestClient(main.app).get("/api/v1/runs/stored-run")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json()["step_outputs"]["jira_analysis"],
                {"summary": "Analysis result"},
            )
            self.assertEqual(response.json()["run_status"], "completed")

    def test_running_run_response_includes_active_agent_start_time(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "active-run",
                "DEMO-25",
                {"current_step": "jira_analysis"},
            )
            started_at = "2026-12-22T10:00:00+00:00"
            store.append_event(
                "active-run",
                "agent_started",
                {"agent": "jira_analysis", "started_at": started_at},
            )
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={"ticket_id": "DEMO-25", "current_step": "jira_analysis"},
                next=("jira_analysis",),
            )

            with patch.object(main, "run_store", store), patch.object(main, "graph", graph):
                response = TestClient(main.app).get("/api/v1/runs/active-run")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["current_agent_started_at"], started_at)

    def test_delete_run_removes_history_and_cancels_active_worker(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("delete-run", "DEMO-26", {"current_step": "jira_analysis"})
            store.save_config_snapshot("delete-run", {"model": "test"})
            store.append_event("delete-run", "log", {"message": "Agent started"})
            worker = MagicMock()
            worker.done.is_set.return_value = False

            with patch.object(main, "run_store", store), \
                 patch.object(main, "get_worker", return_value=worker), \
                 patch.object(main, "cancel_worker") as cancel, \
                 patch.object(main, "checkpointer") as checkpointer:
                response = TestClient(main.app).delete("/api/v1/runs/delete-run")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"deleted": True, "run_id": "delete-run"})
            cancel.assert_called_once_with("delete-run")
            worker.done.wait.assert_called_once_with()
            checkpointer.delete_thread.assert_called_once_with("delete-run")
            self.assertIsNone(store.get_run("delete-run"))
            self.assertEqual(store.get_events_after("delete-run", 0), [])
            self.assertIsNone(store.get_config_snapshot("delete-run"))

    def test_delete_run_returns_not_found_for_unknown_run(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")

            with patch.object(main, "run_store", store):
                response = TestClient(main.app).delete("/api/v1/runs/missing-run")

            self.assertEqual(response.status_code, 404)

    def test_graph_state_is_marked_paused_at_approval_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("run-boundary", "DEMO-9", {"current_step": "jira_analysis"})
            store.request_pause("run-boundary")
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={
                    "ticket_id": "DEMO-9",
                    "current_step": "jira_analysis",
                    "pending_approval": "jira_analysis",
                },
                next=("human_approval",),
            )
            config = {"configurable": {"thread_id": "run-boundary"}}

            with patch.object(main, "graph", graph), patch.object(main, "run_store", store):
                paused = main._persist_run_state(config, "run-boundary", "DEMO-9")

            self.assertTrue(paused)
            self.assertEqual(store.get_run("run-boundary")["status"], "paused")

    def test_existing_phase_one_database_gains_pause_column(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "runs.sqlite3"
            connection = sqlite3.connect(database_path)
            connection.execute(
                """
                CREATE TABLE workflow_runs (
                    run_id TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_step TEXT,
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    finished_at TEXT,
                    jira_ingestion_output TEXT,
                    jira_analysis_output TEXT,
                    code_analysis_output TEXT,
                    code_development_output TEXT,
                    code_review_output TEXT,
                    stp_preparation_output TEXT,
                    stp_execution_output TEXT,
                    jira_closure_output TEXT
                )
                """
            )
            connection.close()

            RunStore(database_path)

            connection = sqlite3.connect(database_path)
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(workflow_runs)")
            }
            connection.close()
            self.assertIn("pause_requested", columns)

    def test_pause_endpoint_pauses_run_waiting_for_approval(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("waiting-run", "DEMO-7", {"pending_approval": "jira_analysis"})
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={"pending_approval": "jira_analysis"},
                next=("human_approval",),
            )

            with patch.object(main, "run_store", store), patch.object(main, "graph", graph):
                response = TestClient(main.app).post("/api/v1/runs/waiting-run/pause")

            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json()["status"], "paused")
            self.assertEqual(store.get_run("waiting-run")["status"], "paused")

    def test_pause_endpoint_records_request_for_active_run(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("active-run", "DEMO-8", {"current_step": "jira_ingestion"})
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={"current_step": "jira_ingestion"},
                next=("jira_ingestion",),
            )

            with patch.object(main, "run_store", store), patch.object(main, "graph", graph):
                client = TestClient(main.app)
                response = client.post("/api/v1/runs/active-run/pause")
                duplicate_response = client.post("/api/v1/runs/active-run/pause")

            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json()["status"], "paused")
            self.assertEqual(duplicate_response.status_code, 202)
            self.assertEqual(store.get_run("active-run")["status"], "paused")

    def test_pause_endpoint_cancels_the_active_worker_and_persists_pause(self):
        import threading

        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("active-run", "DEMO-18", {"current_step": "jira_analysis"})
            worker = SimpleNamespace(done=threading.Event())

            def cancel_active_worker(thread_id):
                worker.done.set()
                return worker

            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={
                    "ticket_id": "DEMO-18",
                    "current_step": "jira_analysis",
                },
                next=("jira_analysis",),
            )
            with patch.object(main, "run_store", store), \
                 patch.object(main, "graph", graph), \
                 patch.object(main, "get_worker", return_value=worker), \
                 patch.object(main, "cancel_worker", side_effect=cancel_active_worker) as cancel:
                response = TestClient(main.app).post("/api/v1/runs/active-run/pause")

            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json()["status"], "paused")
            self.assertEqual(response.json()["run_status"], "paused")
            self.assertEqual(response.json()["current_step"], "jira_analysis")
            self.assertEqual(store.get_run("active-run")["status"], "paused")
            cancel.assert_called_once_with("active-run")

    def test_worker_exit_race_honors_the_persisted_pause_request(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run("racing-run", "DEMO-20", {"current_step": "jira_analysis"})
            self.assertEqual(store.pause_run("racing-run"), "pause_requested")

            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={
                    "ticket_id": "DEMO-20",
                    "current_step": "jira_analysis",
                    "completed_steps": ["jira_ingestion"],
                },
                next=("jira_analysis",),
            )
            worker = SimpleNamespace(
                return_code=1,
                cancel_requested=False,
                stderr="",
                error=None,
            )

            with patch.object(main, "run_store", store), patch.object(main, "graph", graph):
                main._finish_workflow_worker("racing-run", "DEMO-20", worker)

            self.assertEqual(store.get_run("racing-run")["status"], "paused")
            self.assertIsNone(worker.error)

    def test_resume_endpoint_restores_paused_approval_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "paused-run",
                "DEMO-11",
                {"pending_approval": "jira_analysis"},
                paused=True,
            )
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={
                    "ticket_id": "DEMO-11",
                    "pending_approval": "jira_analysis",
                    "current_step": "jira_analysis",
                    "completed_steps": ["jira_ingestion"],
                },
                next=("human_approval",),
            )

            with patch.object(main, "run_store", store), patch.object(main, "graph", graph):
                response = TestClient(main.app).post(
                    "/api/v1/runs/paused-run/resume",
                )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["run_status"], "awaiting_approval")
            self.assertEqual(response.json()["pending_approval"], "jira_analysis")
            self.assertEqual(store.get_run("paused-run")["status"], "awaiting_approval")
            graph.invoke.assert_not_called()

    def test_resume_endpoint_restarts_the_agent_at_its_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "paused-agent-run",
                "DEMO-19",
                {"current_step": "jira_analysis"},
                paused=True,
            )
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={
                    "ticket_id": "DEMO-19",
                    "current_step": "jira_analysis",
                    "completed_steps": ["jira_ingestion"],
                },
                next=("jira_analysis",),
            )
            with patch.object(main, "run_store", store), \
                 patch.object(main, "graph", graph), \
                 patch.object(main, "_run_workflow_worker", return_value=object()) as start_worker:
                response = TestClient(main.app).post(
                    "/api/v1/runs/paused-agent-run/resume"
                )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["run_status"], "running")
            self.assertEqual(response.json()["current_step"], "jira_analysis")
            self.assertEqual(store.get_run("paused-agent-run")["status"], "running")
            start_worker.assert_called_once_with(
                "paused-agent-run", "DEMO-19", "continue", wait=False
            )

    def test_paused_run_cannot_advance_until_it_is_resumed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            store.save_run(
                "paused-run",
                "DEMO-11",
                {"pending_approval": "jira_analysis"},
                paused=True,
            )
            graph = MagicMock()
            graph.get_state.return_value = SimpleNamespace(
                values={
                    "ticket_id": "DEMO-11",
                    "pending_approval": "jira_analysis",
                },
                next=("human_approval",),
            )

            with patch.object(main, "run_store", store), patch.object(main, "graph", graph):
                response = TestClient(main.app).post(
                    "/api/v1/approve",
                    json={
                        "ticket_id": "DEMO-11",
                        "thread_id": "paused-run",
                        "decision": "approved",
                    },
                )

            self.assertEqual(response.status_code, 409)
            graph.invoke.assert_not_called()

    def test_run_endpoint_persists_initial_metadata_and_checkpoint_state(self):
        graph = MagicMock()
        store = MagicMock()
        store.get_run.return_value = {"status": "running"}
        store.get_event_snapshot.return_value = (0, [])
        configuration_snapshot = {
            "captured_at": "2026-12-22T00:00:00+00:00",
            "values": {"JIRA_AUTH_MODE": "bearer"},
        }
        settings = MagicMock()
        settings.safe_snapshot.return_value = configuration_snapshot
        store.get_config_snapshot.return_value = configuration_snapshot

        with patch.object(main, "graph", graph), \
             patch.object(main, "run_store", store), \
             patch.object(main, "settings_store", settings), \
             patch.object(main, "_run_workflow_worker") as run_worker, \
             patch.object(main, "reset_ticket_log_file"):
            result = main.start_workflow_run("DEMO-4")

        self.assertEqual(result["ticket_id"], "DEMO-4")
        self.assertEqual(result["run_status"], "running")
        self.assertEqual(result["configuration_snapshot"], configuration_snapshot)
        self.assertTrue(result["thread_id"])
        store.save_run.assert_called_once()
        store.save_config_snapshot.assert_called_once_with(
            result["thread_id"], configuration_snapshot
        )
        state = store.save_run.call_args.args[2]
        self.assertEqual(state["ticket_id"], "DEMO-4")
        self.assertEqual(state["current_step"], "jira_ingestion")
        self.assertIn("run_started_at", state)
        graph.update_state.assert_called_once_with(
            {"configurable": {"thread_id": result["thread_id"]}}, state
        )
        run_worker.assert_called_once_with(
            result["thread_id"], "DEMO-4", "continue", wait=False
        )
        graph.invoke.assert_not_called()

    def test_post_start_endpoint_returns_run_id_before_worker_finishes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = RunStore(Path(temp_dir) / "runs.sqlite3")
            with patch.object(main, "run_store", store), \
                 patch.object(main, "_run_workflow_worker") as run_worker, \
                 patch.object(main, "reset_ticket_log_file"):
                response = TestClient(main.app).post("/api/v1/start/DEMO-10")

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["run_status"], "running")
            self.assertTrue(response.json()["thread_id"])
            run_worker.assert_called_once_with(
                response.json()["thread_id"], "DEMO-10", "continue", wait=False
            )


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
