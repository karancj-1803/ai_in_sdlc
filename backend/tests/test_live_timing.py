"""Approve and Rerun reply at once, so the screen can follow each agent's real start and finish."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app import main
from app.graph import workflow
from app.run_store import RunStore


class ReplyAtOnceTests(unittest.TestCase):
    def _post(self, url, values, status="awaiting_approval", **body):
        graph, store = MagicMock(), MagicMock()
        graph.get_state.return_value = SimpleNamespace(values=values, next=("human_approval",))
        store.get_run.return_value = {"status": status, "pause_requested": False}
        store.get_event_snapshot.return_value = (41, [])
        with patch.object(main, "graph", graph), patch.object(main, "run_store", store), \
             patch.object(main, "_run_workflow_worker") as worker, \
             patch.object(main, "log_agent_terminal"), patch.object(main, "log_agent_file"):
            response = TestClient(main.app).post(url, json={"ticket_id": "T-1", "thread_id": "r", **body})
        return response, worker

    WAITING = {"ticket_id": "T-1", "pending_approval": "jira_analysis",
               "step_outputs": {"jira_analysis": {"summary": "x"}}}

    def test_approve_and_rerun_do_not_wait_for_the_agent(self):
        for url, body in (("/api/v1/approve", {"decision": "approved"}), ("/api/v1/rerun", {})):
            response, worker = self._post(url, self.WAITING, **body)

            self.assertEqual(response.status_code, 200, url)
            self.assertFalse(worker.call_args.kwargs["wait"], url)
            self.assertEqual(response.json(), {"thread_id": "r", "ticket_id": "T-1", "accepted": True,
                                               "run_status": "running", "event_cursor": 41})

    def test_a_run_that_is_already_running_cannot_be_advanced_again(self):
        for url, body in (("/api/v1/approve", {"decision": "approved"}), ("/api/v1/rerun", {})):
            response, worker = self._post(url, self.WAITING, status="running", **body)

            self.assertEqual(response.status_code, 409, url)
            worker.assert_not_called()


class NothingStartedTests(ReplyAtOnceTests.__bases__[0]):
    def test_the_reply_does_not_claim_a_start_when_no_worker_started(self):
        graph, store = MagicMock(), MagicMock()
        graph.get_state.return_value = SimpleNamespace(values=ReplyAtOnceTests.WAITING, next=("human_approval",))
        store.get_run.return_value = {"status": "failed", "pause_requested": False}
        store.get_event_snapshot.return_value = (41, [])
        for url, body in (("/api/v1/approve", {"decision": "approved"}), ("/api/v1/rerun", {})):
            with patch.object(main, "graph", graph), patch.object(main, "run_store", store), \
                 patch.object(main, "_run_workflow_worker", return_value={"run_status": "failed"}), \
                 patch.object(main, "log_agent_terminal"), patch.object(main, "log_agent_file"):
                response = TestClient(main.app).post(url, json={"ticket_id": "T-1", "thread_id": "r", **body})

            self.assertNotIn("accepted", response.json(), url)
            self.assertEqual(response.json()["run_status"], "failed", url)


class AgentFinishedTests(unittest.TestCase):
    def test_each_agent_reports_the_time_of_this_attempt_when_it_finishes(self):
        events = []
        with patch.object(workflow, "publish_current_run_event", lambda kind, payload: events.append((kind, payload))):
            result = workflow.wrap_agent_node("code_review", lambda state: {})(
                {"ticket_id": "T-1", "agent_durations": {"code_review": 15000}})

        finished = [payload for kind, payload in events if kind == "agent_finished"]
        self.assertEqual([p["agent"] for p in finished], ["code_review"])
        self.assertEqual(finished[0]["duration_ms"], result["agent_durations"]["code_review"] - 15000)
        # The total lets the screen show the saved time without adding this attempt twice.
        self.assertEqual(finished[0]["total_ms"], result["agent_durations"]["code_review"])


class StartTimeTests(unittest.TestCase):
    def test_a_finished_attempt_is_not_offered_as_the_start_of_the_next(self):
        with tempfile.TemporaryDirectory() as folder:
            store = RunStore(Path(folder) / "runs.sqlite3")
            store.save_run("r", "T-1", {})
            start = {"agent": "jira_analysis", "started_at": "2026-12-28T10:00:00+00:00"}
            store.append_event("r", "agent_started", start)
            self.assertEqual(store.get_latest_agent_started_at("r", "jira_analysis"), start["started_at"])

            store.append_event("r", "agent_finished", {"agent": "jira_analysis", "duration_ms": 9})
            self.assertIsNone(store.get_latest_agent_started_at("r", "jira_analysis"))


if __name__ == "__main__":
    unittest.main()
