import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app import main
from app.agents.jira_ingestion import get_ticket_details


class JiraCredentialOutputTests(unittest.TestCase):
    def _run(self, auth_mode):
        response = MagicMock(status_code=401)
        output = io.StringIO()
        with patch("app.agents.jira_ingestion.requests.get", return_value=response):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                with self.assertRaises(ValueError):
                    get_ticket_details(
                        "DEMO-1", "https://jira.example.test", "user@example.test", "secret-token-value", auth_mode
                    )
        return output.getvalue()

    def test_bearer_token_is_not_printed(self):
        self.assertNotIn("secret-token-value", self._run("bearer"))

    def test_basic_auth_object_is_not_printed(self):
        self.assertNotIn("HTTPBasicAuth", self._run("basic"))


class RejectionTests(unittest.TestCase):
    def _resume_value(self, decision, approval_text):
        graph = MagicMock()
        graph.get_state.return_value.values = {}
        worker_result = {}
        with patch.object(main, "graph", graph), \
             patch.object(main, "_run_workflow_worker", return_value=worker_result) as run_worker, \
             patch.object(main, "log_agent_terminal"), \
             patch.object(main, "log_agent_file"):
            response = TestClient(main.app).post(
                "/api/v1/approve",
                json={"ticket_id": "DEMO-1", "thread_id": "t", "decision": decision, "approval_text": approval_text},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(run_worker.call_args.args[:3], ("t", "DEMO-1", "command"))
        return run_worker.call_args.kwargs["resume"]

    def test_rejected_decision_wins_over_approving_text(self):
        self.assertEqual(self._resume_value("rejected", "ok"), "rejected")

    def test_rejecting_text_wins_over_approved_decision(self):
        self.assertEqual(self._resume_value("approved", "reject"), "rejected")

    def test_confirmation_text_still_approves(self):
        self.assertEqual(self._resume_value("approved", "finished"), "approved")

    def test_unrecognized_text_keeps_the_decision(self):
        self.assertEqual(self._resume_value("approved", "looks fine"), "approved")

    def test_failed_stp_retry_cannot_be_approved(self):
        graph = MagicMock()
        graph.get_state.return_value = SimpleNamespace(
            values={
                "ticket_id": "DEMO-1",
                "pending_retry": "stp_preparation",
                "error": "STP provider is unavailable",
            },
            next=("human_approval",),
        )

        with patch.object(main, "graph", graph):
            response = TestClient(main.app).post(
                "/api/v1/approve",
                json={"ticket_id": "DEMO-1", "thread_id": "t", "decision": "approved"},
            )

        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()


class ReviewReworkApiTests(unittest.TestCase):
    def _post(self, values, decision="rework", approval_text=None):
        graph = MagicMock()
        graph.get_state.return_value = SimpleNamespace(
            values=values,
            next=("human_approval",),
        )
        graph.invoke.return_value = {}
        payload = {
            "ticket_id": "DEMO-1",
            "thread_id": "review-rework",
            "decision": decision,
            "approval_text": approval_text,
        }
        with patch.object(main, "graph", graph), \
             patch.object(main, "log_agent_terminal"), \
             patch.object(main, "log_agent_file"):
            response = TestClient(main.app).post("/api/v1/approve", json=payload)
        return response, graph

    def test_failed_review_rework_resumes_with_rework_decision(self):
        with patch.object(main, "_run_workflow_worker") as run_worker:
            response, _graph = self._post({
                "ticket_id": "DEMO-1",
                "pending_approval": "code_review",
                "review_feedback": {
                    "overallResult": "FAIL",
                    "reviewFindings": [{"severity": "HIGH", "title": "Unsafe HTML rendering"}],
                },
                "rework_count": 1,
            })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(run_worker.call_args.kwargs["resume"], "rework")

    def test_rework_is_rejected_when_review_did_not_fail(self):
        response, graph = self._post({
            "ticket_id": "DEMO-1",
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "PASS"},
        })

        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()

    def test_rework_is_rejected_after_attempt_limit(self):
        response, graph = self._post({
            "ticket_id": "DEMO-1",
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "FAIL"},
            "rework_count": main.MAX_REWORK_ATTEMPTS,
        })

        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()

    def test_rework_cannot_also_approve_review(self):
        response, graph = self._post({
            "ticket_id": "DEMO-1",
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "FAIL"},
        }, approval_text="approved")

        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()

    def test_failed_review_cannot_be_approved(self):
        response, graph = self._post({
            "ticket_id": "DEMO-1",
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "FAIL"},
        }, decision="approved")

        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()

    def test_rework_is_not_available_from_retry_gate(self):
        response, graph = self._post({
            "ticket_id": "DEMO-1",
            "pending_retry": "code_review",
            "review_feedback": {"overallResult": "FAIL"},
        })

        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()


class RerunWorkflowTests(unittest.TestCase):
    def test_rerun_resumes_pending_agent_with_reason_and_previous_output(self):
        previous_output = {"summary": "old"}
        graph = MagicMock()
        graph.get_state.return_value = SimpleNamespace(
            values={
                "ticket_id": "DEMO-1",
                "pending_approval": "jira_analysis",
                "step_outputs": {"jira_analysis": previous_output},
            },
            next=("human_approval",),
        )
        worker_result = {"current_step": "jira_analysis"}

        with patch.object(main, "graph", graph), \
             patch.object(main, "_run_workflow_worker", return_value=worker_result) as run_worker, \
             patch.object(main, "log_agent_terminal"), \
             patch.object(main, "log_agent_file"):
            response = TestClient(main.app).post(
                "/api/v1/rerun",
                json={
                    "ticket_id": "DEMO-1",
                    "thread_id": "run-1",
                    "rerun_reason": "Check the root cause again.",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(run_worker.call_args.args[:3], ("run-1", "DEMO-1", "command"))
        self.assertEqual(run_worker.call_args.kwargs["resume"], "rerun")
        self.assertEqual(
            run_worker.call_args.kwargs["update"]["rerun_agent"], "jira_analysis"
        )
        self.assertEqual(
            run_worker.call_args.kwargs["update"]["rerun_feedback"],
            "Check the root cause again.",
        )
        self.assertEqual(
            run_worker.call_args.kwargs["update"]["rerun_previous_output"],
            previous_output,
        )

    def test_rerun_resumes_failed_stp_from_retry_gate(self):
        previous_output = {"error": "application is unreachable"}
        graph = MagicMock()
        graph.get_state.return_value = SimpleNamespace(
            values={
                "ticket_id": "DEMO-1",
                "pending_retry": "stp_execution",
                "step_outputs": {"stp_execution": previous_output},
            },
            next=("human_approval",),
        )
        worker_result = {"current_step": "stp_execution"}

        with patch.object(main, "graph", graph), \
             patch.object(main, "_run_workflow_worker", return_value=worker_result) as run_worker, \
             patch.object(main, "log_agent_terminal"), \
             patch.object(main, "log_agent_file"):
            response = TestClient(main.app).post(
                "/api/v1/rerun",
                json={"ticket_id": "DEMO-1", "thread_id": "run-1"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            run_worker.call_args.kwargs["update"]["rerun_agent"], "stp_execution"
        )
        self.assertEqual(
            run_worker.call_args.kwargs["update"]["rerun_previous_output"],
            previous_output,
        )

    def test_rerun_rejects_when_no_agent_is_waiting_for_approval(self):
        graph = MagicMock()
        graph.get_state.return_value = SimpleNamespace(
            values={"ticket_id": "DEMO-1", "pending_approval": None},
            next=(),
        )

        with patch.object(main, "graph", graph):
            response = TestClient(main.app).post(
                "/api/v1/rerun",
                json={"ticket_id": "DEMO-1", "thread_id": "run-1"},
            )

        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()

    def test_rerun_reason_is_length_limited(self):
        response = TestClient(main.app).post(
            "/api/v1/rerun",
            json={"ticket_id": "DEMO-1", "rerun_reason": "x" * 2001},
        )
        self.assertEqual(response.status_code, 422)


class AllowedOriginTests(unittest.TestCase):
    def _allowed_origin(self, origin):
        response = TestClient(main.app).options(
            "/api/v1/approve",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )
        return response.headers.get("access-control-allow-origin")

    def test_local_ui_origins_are_allowed(self):
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            self.assertEqual(self._allowed_origin(origin), origin)

    def test_other_origins_are_refused(self):
        self.assertIsNone(self._allowed_origin("http://evil.example"))

    def test_origins_can_be_configured(self):
        with patch.dict("os.environ", {"CORS_ALLOWED_ORIGINS": " http://ui.example.test , http://b.test "}):
            self.assertEqual(main.allowed_origins(), ["http://ui.example.test", "http://b.test"])


if __name__ == "__main__":
    unittest.main()
