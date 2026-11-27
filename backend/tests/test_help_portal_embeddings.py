import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.help_portal.embeddings import DEFAULT_EMBEDDING_MODEL, embed_chunks, save_embeddings_json


class HelpPortalEmbeddingsTests(unittest.TestCase):
    @patch("app.help_portal.embeddings.SentenceTransformer")
    def test_embed_chunks_generates_embedding_vectors(self, mock_sentence_transformer):
        model = MagicMock()
        model.encode.return_value = [
            [0.1, 0.2, 0.3],
            [0.4, 0.5, 0.6],
        ]
        mock_sentence_transformer.return_value = model

        chunks = [
            {
                "chunk_id": "chunk-1-1",
                "title": "Check In By ULD",
                "source_url": "https://help.example.com/a.htm",
                "content": "Process inbound ULD check-in flow.",
            },
            {
                "chunk_id": "chunk-2-1",
                "title": "Inbound Flight Inventory",
                "source_url": "https://help.example.com/b.htm",
                "content": "Manage inbound flight inventory details.",
            },
        ]

        records = embed_chunks(chunks)

        self.assertEqual(records[0]["chunk_id"], "chunk-1-1")
        self.assertEqual(records[0]["embedding"], [0.1, 0.2, 0.3])
        self.assertEqual(records[1]["embedding"], [0.4, 0.5, 0.6])
        mock_sentence_transformer.assert_called_once_with(DEFAULT_EMBEDDING_MODEL)

    def test_save_embeddings_json_writes_expected_payload(self):
        rows = [
            {"chunk_id": "c1", "title": "A", "source_url": "https://example.com/a", "content": "Alpha", "embedding": [0.1, 0.2]},
            {"chunk_id": "c2", "title": "B", "source_url": "https://example.com/b", "content": "Beta", "embedding": [0.3, 0.4]},
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "embeddings.json"
            save_embeddings_json(rows, output_path)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(payload[0]["chunk_id"], "c1")
        self.assertEqual(payload[1]["embedding"], [0.3, 0.4])


if __name__ == "__main__":
    unittest.main()
