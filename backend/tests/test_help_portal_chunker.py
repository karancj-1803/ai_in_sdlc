import json
import tempfile
import unittest
from pathlib import Path

from app.help_portal.chunker import (
    chunk_knowledge_base,
    save_chunks_json,
)


class HelpPortalChunkerTests(unittest.TestCase):
    def test_chunk_knowledge_base_splits_text_with_overlap(self):
        records = [
            {
                "url": "https://help.example.com/page1.htm",
                "title": "Check In By ULD",
                "content": ("A " * 2000),
            }
        ]

        chunks = chunk_knowledge_base(records, chunk_size=1000, chunk_overlap=100)

        self.assertTrue(len(chunks) > 1)
        self.assertEqual(chunks[0]["title"], "Check In By ULD")
        self.assertEqual(chunks[0]["source_url"], "https://help.example.com/page1.htm")
        self.assertIn("chunk_id", chunks[0])
        self.assertTrue(len(chunks[0]["content"]) <= 1000)
        self.assertTrue(chunks[1]["content"].startswith(chunks[0]["content"][-100:]))

    def test_save_chunks_json_writes_expected_schema(self):
        chunks = [
            {
                "chunk_id": "chunk-1",
                "title": "Page A",
                "source_url": "https://help.example.com/a.htm",
                "content": "Alpha beta gamma",
            },
            {
                "chunk_id": "chunk-2",
                "title": "Page B",
                "source_url": "https://help.example.com/b.htm",
                "content": "Delta epsilon zeta",
            },
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "chunks.json"
            save_chunks_json(chunks, output_path)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(payload[0]["chunk_id"], "chunk-1")
        self.assertEqual(payload[1]["source_url"], "https://help.example.com/b.htm")


if __name__ == "__main__":
    unittest.main()
