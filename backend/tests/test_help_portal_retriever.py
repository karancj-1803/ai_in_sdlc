import unittest
from unittest.mock import MagicMock, patch

from app.help_portal.retriever import (
    DEFAULT_RETRIEVAL_LIMIT,
    build_retrieval_query,
    retrieve_help_context,
)


class HelpPortalRetrieverTests(unittest.TestCase):
    def test_build_retrieval_query_extracts_ticket_text(self):
        jira_data = {
            "Summary": "Check In By ULD",
            "Description": {
                "type": "doc",
                "content": [
                    {"type": "paragraph", "content": [{"type": "text", "text": "Users cannot complete ULD inbound check-in."}]}
                ],
            },
        }

        query = build_retrieval_query(jira_data)

        self.assertIn("Check In By ULD", query)
        self.assertIn("ULD", query)
        self.assertIn("check-in", query.lower())

    @patch("app.help_portal.retriever.search_chunks")
    @patch("app.help_portal.retriever.load_embedding_model")
    def test_retrieve_help_context_returns_top_matches(self, mock_model, mock_search):
        model = MagicMock()
        model.encode.return_value = [0.1, 0.2, 0.3]
        mock_model.return_value = model
        mock_search.return_value = [
            {
                "id": "chunk-1-1",
                "score": 0.96,
                "payload": {
                    "chunk_id": "chunk-1-1",
                    "title": "Check In By ULD",
                    "source_url": "https://help.example.com/a.htm",
                    "content": "Process inbound ULD check-in flow.",
                },
            }
        ]

        results = retrieve_help_context(
            {
                "Summary": "Check In By ULD",
                "Description": "Issue with ULD check-in when receiving inbound cargo.",
            },
            limit=3,
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["chunk_id"], "chunk-1-1")
        self.assertEqual(results[0]["title"], "Check In By ULD")
        self.assertEqual(results[0]["score"], 0.96)
        self.assertEqual(mock_search.call_args.kwargs["limit"], 3)
        self.assertEqual(DEFAULT_RETRIEVAL_LIMIT, 5)


if __name__ == "__main__":
    unittest.main()
