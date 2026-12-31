import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from app.runs import process as run_process


class ActiveProcess:
    def poll(self):
        return None


class WorkflowWorkerCancellationTests(unittest.TestCase):
    def test_worker_output_is_forwarded_to_backend_terminal(self):
        class FinishedProcess:
            stdout = io.StringIO(
                "2026-12-21 | INFO | run=run-1 ticket=ABC-1 "
                "agent=JIRA_INGESTION | started\n"
            )
            returncode = 0

            def wait(self):
                return self.returncode

        worker = run_process.WorkflowWorker(
            process=FinishedProcess(),
            on_finish=lambda _worker: None,
        )
        terminal = io.StringIO()

        with redirect_stdout(terminal):
            run_process._watch_worker("run-1", worker)

        self.assertIn("agent=JIRA_INGESTION | started", terminal.getvalue())
        self.assertEqual(len(worker.output_tail), 1)
        self.assertTrue(worker.done.is_set())

    def test_cancel_marks_worker_and_terminates_its_process_tree(self):
        run_id = "cancel-test-run"
        worker = run_process.WorkflowWorker(
            process=ActiveProcess(),
            on_finish=lambda _worker: None,
        )

        with patch.dict(run_process._WORKERS, {run_id: worker}), \
             patch.object(run_process, "_terminate_process_tree") as terminate:
            cancelled = run_process.cancel_worker(run_id)

        self.assertIs(cancelled, worker)
        self.assertTrue(worker.cancel_requested)
        terminate.assert_called_once_with(worker)
