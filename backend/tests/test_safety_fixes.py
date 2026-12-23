import contextlib
import io
import unittest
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
        graph.invoke.return_value = {}
        with patch.object(main, "graph", graph):
            response = TestClient(main.app).post(
                "/api/v1/approve",
                json={"ticket_id": "DEMO-1", "thread_id": "t", "decision": decision, "approval_text": approval_text},
            )
        self.assertEqual(response.status_code, 200)
        return graph.invoke.call_args.args[0].resume

    def test_rejected_decision_wins_over_approving_text(self):
        self.assertEqual(self._resume_value("rejected", "ok"), "rejected")

    def test_rejecting_text_wins_over_approved_decision(self):
        self.assertEqual(self._resume_value("approved", "reject"), "rejected")

    def test_confirmation_text_still_approves(self):
        self.assertEqual(self._resume_value("approved", "finished"), "approved")

    def test_unrecognized_text_keeps_the_decision(self):
        self.assertEqual(self._resume_value("approved", "looks fine"), "approved")

    def test_failed_review_accepts_rework_and_resumes_graph(self):
        graph = MagicMock()
        graph.get_state.return_value.values = {
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "FAIL"},
        }
        graph.invoke.return_value = {}
        with patch.object(main, "graph", graph):
            response = TestClient(main.app).post(
                "/api/v1/approve",
                json={"ticket_id": "DEMO-1", "thread_id": "t", "decision": "rework"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(graph.invoke.call_args.args[0].resume, "rework")

    def test_failed_review_cannot_be_approved(self):
        graph = MagicMock()
        graph.get_state.return_value.values = {
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "FAIL"},
        }
        with patch.object(main, "graph", graph):
            response = TestClient(main.app).post(
                "/api/v1/approve",
                json={"ticket_id": "DEMO-1", "thread_id": "t", "decision": "approved"},
            )
        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()

    def test_rework_is_rejected_when_review_did_not_fail(self):
        graph = MagicMock()
        graph.get_state.return_value.values = {
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "PASS"},
        }
        with patch.object(main, "graph", graph):
            response = TestClient(main.app).post(
                "/api/v1/approve",
                json={"ticket_id": "DEMO-1", "thread_id": "t", "decision": "rework"},
            )
        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()

    def test_rework_is_rejected_after_attempt_limit_and_run_stays_paused(self):
        graph = MagicMock()
        graph.get_state.return_value.values = {
            "pending_approval": "code_review",
            "review_feedback": {"overallResult": "FAIL"},
            "rework_count": main.MAX_REWORK_ATTEMPTS,
        }
        graph.invoke.return_value = {}
        with patch.object(main, "graph", graph):
            response = TestClient(main.app).post(
                "/api/v1/approve",
                json={"ticket_id": "DEMO-1", "thread_id": "t", "decision": "rework"},
            )
        self.assertEqual(response.status_code, 409)
        graph.invoke.assert_not_called()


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
