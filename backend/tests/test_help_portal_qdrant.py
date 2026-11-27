import unittest
from unittest.mock import MagicMock, patch

from app.help_portal.qdrant import (
    DEFAULT_COLLECTION_NAME,
    DEFAULT_QDRANT_URL,
    ensure_collection,
    index_chunks,
    search_chunks,
)


class HelpPortalQdrantTests(unittest.TestCase):
    @patch("app.help_portal.qdrant.QdrantClient")
    def test_ensure_collection_creates_collection_when_missing(self, mock_client_cls):
        client = MagicMock()
        client.collection_exists.return_value = False
        mock_client_cls.return_value = client

        ensure_collection(
            collection_name="help_portal_docs",
            vector_size=768,
            distance="Cosine",
            url=DEFAULT_QDRANT_URL,
            api_key=None,
        )

        client.create_collection.assert_called_once()

    @patch("app.help_portal.qdrant.QdrantClient")
    def test_index_chunks_upserts_points(self, mock_client_cls):
        client = MagicMock()
        client.collection_exists.return_value = True
        mock_client_cls.return_value = client

        chunks = [
            {
                "chunk_id": "chunk-1-1",
                "title": "Check In By ULD",
                "source_url": "https://help.example.com/a.htm",
                "content": "Check in ULDs in the inbound workflow.",
                "embedding": [0.1, 0.2, 0.3],
            },
            {
                "chunk_id": "chunk-2-1",
                "title": "Inbound Flight Inventory",
                "source_url": "https://help.example.com/b.htm",
                "content": "Manage inventory details.",
                "embedding": [0.4, 0.5, 0.6],
            },
        ]

        ids = index_chunks(chunks, collection_name="help_portal_docs")

        self.assertEqual(ids, ["chunk-1-1", "chunk-2-1"])
        client.upsert.assert_called_once()

    @patch("app.help_portal.qdrant.QdrantClient")
    def test_search_chunks_returns_relevant_points(self, mock_client_cls):
        client = MagicMock()
        client.collection_exists.return_value = True
        client.search.return_value = [
            {"id": "chunk-1-1", "score": 0.92, "payload": {"title": "Check In By ULD"}},
            {"id": "chunk-2-1", "score": 0.71, "payload": {"title": "Inbound Flight Inventory"}},
        ]
        mock_client_cls.return_value = client

        results = search_chunks(
            query_embedding=[0.1, 0.2, 0.3],
            collection_name="help_portal_docs",
            limit=2,
        )

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["id"], "chunk-1-1")
        self.assertEqual(results[0]["score"], 0.92)


if __name__ == "__main__":
    unittest.main()
