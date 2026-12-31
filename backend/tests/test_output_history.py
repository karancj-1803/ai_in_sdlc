import tempfile
import unittest
from pathlib import Path

from app.workflow.pipeline import wrap_agent_node


def run(agent, state, new_output):
    node = wrap_agent_node(agent, lambda _state: {"step_outputs": {agent: new_output}, "pending_approval": agent})
    return node({"ticket_id": "T-1", **state})


class OutputHistoryTests(unittest.TestCase):
    def test_first_run_records_nothing(self):
        self.assertNotIn("output_history", run("code_development", {}, {"v": 1}))

    def test_rerun_keeps_the_replaced_output_and_reason(self):
        state = {"step_outputs": {"jira_analysis": {"v": 1}}, "rerun_agent": "jira_analysis",
                 "rerun_feedback": "be shorter"}
        history = run("jira_analysis", state, {"v": 2})["output_history"]["jira_analysis"]
        self.assertEqual([(e["output"], e["kind"], e["reason"]) for e in history], [({"v": 1}, "rerun", "be shorter")])
        self.assertTrue(history[0]["replaced_at"])

    def test_every_rework_is_added_after_the_earlier_ones(self):
        earlier = {"code_development": [{"output": {"v": 1}, "kind": "rework"}]}
        state = {"step_outputs": {"code_development": {"v": 2}}, "output_history": earlier, "rework_count": 2}
        history = run("code_development", state, {"v": 3})["output_history"]["code_development"]
        self.assertEqual([e["output"] for e in history], [{"v": 1}, {"v": 2}])
        self.assertEqual(history[-1]["kind"], "rework")
        self.assertEqual(len(earlier["code_development"]), 1, "the state passed in must not be mutated")

    def test_the_replaced_workbook_is_copied_before_it_is_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            workbook = Path(folder) / "T-1_STP.xlsx"
            workbook.write_bytes(b"first")

            def rebuild(_state):
                workbook.write_bytes(b"second")
                return {"step_outputs": {"stp_preparation": {"output_path": str(workbook)}}}

            old = {"output_path": str(workbook), "artifact_path": str(workbook)}
            result = wrap_agent_node("stp_preparation", rebuild)(
                {"ticket_id": "T-1", "step_outputs": {"stp_preparation": old}, "rerun_agent": "stp_preparation"})
            kept = Path(result["output_history"]["stp_preparation"][0]["output"]["output_path"])
            self.assertEqual(kept.name, "T-1_STP_v1.xlsx")
            self.assertEqual(kept.read_bytes(), b"first")

    def test_the_graph_state_holds_the_history(self):
        from app.workflow.state import AgentState

        self.assertIn("output_history", AgentState.__annotations__)


if __name__ == "__main__":
    unittest.main()
