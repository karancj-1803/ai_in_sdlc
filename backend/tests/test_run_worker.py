import unittest
from unittest.mock import Mock

from app.runs.worker import _stream_invocation


class StreamingWorkerTests(unittest.TestCase):
    def test_persists_a_state_event_for_each_graph_update(self):
        graph = Mock()
        graph.stream.return_value = iter([{"current_step": "jira_ingestion"}, {}])
        store = Mock()

        _stream_invocation(
            graph,
            {"ticket_id": "DEMO-1"},
            {"configurable": {"thread_id": "run-1"}},
            store,
            "run-1",
        )

        self.assertEqual(store.append_event.call_count, 2)
        store.append_event.assert_any_call("run-1", "state", {})
        graph.stream.assert_called_once_with(
            {"ticket_id": "DEMO-1"},
            config={"configurable": {"thread_id": "run-1"}},
            stream_mode="values",
        )


if __name__ == "__main__":
    unittest.main()
