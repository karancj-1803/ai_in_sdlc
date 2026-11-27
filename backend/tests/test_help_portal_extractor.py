import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.help_portal.extractor import (
    extract_page_content,
    build_knowledge_base,
    save_knowledge_base_json,
)


class HelpPortalExtractorTests(unittest.TestCase):
    def test_extract_page_content_returns_title_and_clean_text(self):
        html = """
        <html>
          <head><title>Check In By ULD</title></head>
          <body>
            <div id="header">Header text</div>
            <main>
              <h1>Check In By ULD</h1>
              <p>This feature allows warehouse staff to check in inbound ULDs.</p>
              <p>It validates the ULD barcode before confirming the inventory update.</p>
            </main>
            <div id="footer">Footer text</div>
          </body>
        </html>
        """

        result = extract_page_content("https://help.example.com/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm", html)

        self.assertEqual(result["title"], "Check In By ULD")
        self.assertEqual(result["page_name"], "Check_In_By_ULD_Introduction")
        self.assertIn("warehouse staff", result["content"])
        self.assertIn("barcode", result["content"])
        self.assertNotIn("Header text", result["content"])
        self.assertNotIn("Footer text", result["content"])

    @patch("app.help_portal.extractor.fetch_help_url")
    def test_build_knowledge_base_writes_page_name_payload(self, mock_fetch):
        mock_fetch.side_effect = [
            "<html><head><title>Check In By ULD</title></head><body><div id='header'>Header</div><main><h1>Check In By ULD</h1><p>Process ULD check-in.</p></main><div id='footer'>Footer</div></body></html>",
            "<html><head><title>Inbound Flight Inventory</title></head><body><div id='header'>Header</div><main><h1>Inbound Flight Inventory</h1><p>Manage inbound inventory details.</p></main><div id='footer'>Footer</div></body></html>",
        ]

        urls = [
            "https://help.example.com/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm",
            "https://help.example.com/WebHelp/Page_Details/Inbound/Inbound_Flight_Inventory/Inbound_Flight_Inventory_Introduction.htm",
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "knowledge_base.json"
            records = build_knowledge_base(urls, output_path)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(set(records.keys()), {"Check_In_By_ULD_Introduction", "Inbound_Flight_Inventory_Introduction"})
        self.assertEqual(payload["Check_In_By_ULD_Introduction"]["url"], urls[0])
        self.assertEqual(payload["Check_In_By_ULD_Introduction"]["page_name"], "Check_In_By_ULD_Introduction")
        self.assertIn("ULD", payload["Check_In_By_ULD_Introduction"]["content"])

    def test_save_knowledge_base_json_formats_expected_schema(self):
        rows = {
            "A": {"content": "Alpha", "url": "https://help.example.com/a.htm", "page_name": "A"},
            "B": {"content": "Beta", "url": "https://help.example.com/b.htm", "page_name": "B"},
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "knowledge_base.json"
            save_knowledge_base_json(rows, output_path)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(payload["A"]["url"], rows["A"]["url"])
        self.assertEqual(payload["B"]["page_name"], "B")


if __name__ == "__main__":
    unittest.main()
