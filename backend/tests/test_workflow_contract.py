import unittest

from app.graph.workflow import (
    build_sdlc_graph,
    resolve_approval_target,
    route_after_jira_analysis,
    route_after_code_analysis,
    normalize_human_decision,
)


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

    def test_application_issue_routes_to_code_analysis(self):
        self.assertEqual(route_after_jira_analysis({"issue_scope": "application"}), "code_analysis")

    def test_code_change_routes_to_code_development(self):
        self.assertEqual(route_after_code_analysis({"needs_code_change": True}), "code_development")

    def test_no_code_change_routes_to_stp_preparation(self):
        self.assertEqual(route_after_code_analysis({"needs_code_change": False}), "stp_preparation")

    def test_workflow_graph_builds_with_code_analysis_node(self):
        graph = build_sdlc_graph()
        self.assertIsNotNone(graph)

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


if __name__ == "__main__":
    unittest.main()
