"""Every line in the run log is published when it happens, not when the agent returns."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langgraph.types import Command

from app.runs.events import publish_progress, run_event_context
from app.runs.store import RunStore
from app.workflow import pipeline as workflow


class LiveLogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = RunStore(Path(folder.name) / "runs.sqlite3")

    def messages(self):
        return [entry["message"] for entry in self.store.get_event_snapshot("r")[1]]

    def test_a_line_is_readable_while_the_agent_is_still_running(self):
        seen = []

        def node(state):
            line = publish_progress("Jira Ingestion Agent", "Calling Jira")
            seen.extend(self.messages())
            return {"logs": [line]}

        result = workflow.wrap_agent_node("jira_ingestion", node, self.store)(
            {"ticket_id": "T-1"}, {"configurable": {"thread_id": "r"}})

        self.assertIn("[Jira Ingestion Agent] Calling Jira", seen)
        self.assertRegex(result["logs"][0], r"^\[\d\d:\d\d:\d\d\] \[Jira Ingestion Agent\] Calling Jira$")

    def test_outside_a_run_it_still_returns_the_line(self):
        self.assertTrue(publish_progress("X", "y").endswith("[X] y"))

    def test_a_failed_write_never_fails_the_agent(self):
        with patch.object(self.store, "append_event", side_effect=OSError("locked")), \
                run_event_context(self.store, "r"):
            publish_progress("X", "y")

    def test_started_lines_survive_a_refresh(self):
        workflow.wrap_agent_node("code_review", lambda state: {}, self.store)(
            {"ticket_id": "T-1"}, {"configurable": {"thread_id": "r"}})

        self.assertEqual(self.messages()[0], "[Code Review] started")
        self.assertTrue(self.store.get_event_snapshot("r")[1][0]["created_at"])

    def test_resuming_an_approval_does_not_repeat_the_waiting_line(self):
        step = {"pending_approval": "jira_ingestion", "approval_next": "jira_closure"}
        with patch.object(workflow, "run_jira_ingestion", lambda state: dict(step)), \
                patch.object(workflow, "run_jira_closure", lambda state: {"pending_approval": "jira_closure"}):
            graph = workflow.build_sdlc_graph(event_store=self.store)
        config = {"configurable": {"thread_id": "r"}}
        graph.invoke({"ticket_id": "T-1"}, config=config)
        graph.invoke(Command(resume="rerun"), config=config)
        graph.invoke(Command(resume="approved"), config=config)

        lines = self.messages()
        self.assertEqual([line for line in lines if "Waiting for approval" in line], [])
        self.assertEqual(len([line for line in lines if "awaiting approval" in line]), 3)
        self.assertIn("[Human Approval] Rerun requested for Jira Ingestion", lines)
        self.assertIn("[Human Approval] Approved Jira Ingestion", lines)


class AgentProgressTests(unittest.TestCase):
    """Each agent reports its work as it goes."""

    def test_jira_ingestion_says_it_is_calling_jira_before_the_call_returns(self):
        from app.agents.jira_ingestion import agent

        with tempfile.TemporaryDirectory() as folder:
            store = RunStore(Path(folder) / "runs.sqlite3")
            during = []

            def fetch(*_args):
                during.extend(e["message"] for e in store.get_event_snapshot("r")[1])
                return {"Summary": "s"}

            with run_event_context(store, "r"), patch.object(agent, "get_ticket_details", fetch), \
                    patch.object(agent, "cleanup_ticket_attachments", return_value=0):
                agent.run_jira_ingestion({"ticket_id": "T-1"})

        self.assertTrue(any("Calling Jira REST API" in line for line in during), during)

    def test_jira_closure_reports_the_draft(self):
        from app.agents.jira_closure.agent import run_jira_closure
        from tests.test_jira_closure import FakeLLM, fixed_state

        with tempfile.TemporaryDirectory() as folder:
            store = RunStore(Path(folder) / "runs.sqlite3")
            with run_event_context(store, "r"):
                run_jira_closure(fixed_state(), llm=FakeLLM())
            text = "\n".join(e["message"] for e in store.get_event_snapshot("r")[1])

        self.assertIn("[Jira Closure Agent] Writing the closure summary", text)
        self.assertIn("[Jira Closure Agent] Drafted the closure summary", text)

    def test_code_analysis_names_each_tool_it_uses(self):
        from app.agents.code_analysis_agent.agent import describe_tool_call

        self.assertEqual(describe_tool_call("read_file", {"path": "src/App.jsx", "start": 1, "end": 40}),
                         "Reading src/App.jsx lines 1-40")
        self.assertEqual(describe_tool_call("read_file", {"path": "src/App.jsx"}), "Reading src/App.jsx")
        self.assertEqual(describe_tool_call("search_index", {"query": "due date"}), "Searching the code for 'due date'")
        self.assertEqual(describe_tool_call("find_callers", {"function": "addTask"}), "Looking for callers of addTask")
        self.assertEqual(describe_tool_call("list_files", {}), "Running list_files")


if __name__ == "__main__":
    unittest.main()
