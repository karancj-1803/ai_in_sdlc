import unittest
from unittest.mock import patch

from app import run_process


class ActiveProcess:
    def poll(self):
        return None


class WorkflowWorkerCancellationTests(unittest.TestCase):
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
