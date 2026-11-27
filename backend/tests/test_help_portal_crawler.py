import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.help_portal.crawler import (
    HelpPortalCrawler,
    crawl_help_portal,
    expand_main_urls_to_sub_urls,
    filter_help_urls,
    normalize_help_page_url,
    resolve_popup_page,
    save_urls_json,
)


class HelpPortalCrawlerTests(unittest.TestCase):
    def test_filter_help_urls_keeps_only_help_pages(self):
        urls = [
            "https://help.example.com/WebHelp/Page_Details/Inbound/Inbound_Flight_Inventory/Inbound_Flight_Inventory_Introduction.htm",
            "https://help.example.com/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm",
            "https://help.example.com/assets/logo.png",
            "https://help.example.com/outside",
            "https://help.example.com/WebHelp/Page_Details/Inbound/",
        ]

        filtered = filter_help_urls(urls)

        self.assertEqual(
            filtered,
            [
                "https://help.example.com/WebHelp/Page_Details/Inbound/Inbound_Flight_Inventory/Inbound_Flight_Inventory_Introduction.htm",
                "https://help.example.com/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm",
            ],
        )

    def test_save_urls_json_writes_expected_payload(self):
        urls = [
            "https://help.example.com/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm",
            "https://help.example.com/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm",
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "urls.json"
            save_urls_json(urls, output_path)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(payload[0], urls[0])
        self.assertEqual(len(payload), 1)

    def test_normalize_help_page_url_handles_overview_category_route(self):
        raw_url = "https://ustr-mvm-03021-esuwdev.na.uis.unisys.com/WebHelp/Page_Details/Page_Details_Overview.htm/Admin/Admin_Detail_Submenus.htm"

        normalized = normalize_help_page_url(raw_url)

        self.assertTrue(normalized.startswith("https://ustr-mvm-03021-esuwdev.na.uis.unisys.com/WebHelp/Page_Details/Admin/"))
        self.assertTrue(normalized.endswith(".htm"))

    @patch("builtins.input", return_value="")
    @patch("app.help_portal.crawler.sync_playwright")
    def test_crawl_help_portal_collects_urls_from_login_flow(self, mock_sync_playwright, _mock_input):
        page = MagicMock()
        browser = MagicMock()
        context = MagicMock()
        browser.new_context.return_value = context
        context.new_page.return_value = page
        page.content.side_effect = [
            "<html><body><a href='https://help.example.com/WebHelp/Page_Details/Inbound/Check_In_By_ULD/Check_In_By_ULD_Introduction.htm'>doc</a></body></html>",
            "<html><body><a href='https://help.example.com/WebHelp/Page_Details/Inbound/Inbound_Flight_Inventory/Inbound_Flight_Inventory_Introduction.htm'>doc2</a></body></html>",
        ]
        page.locator.return_value.count.return_value = 1
        page.locator.return_value.all_inner_texts.return_value = ["User Name"]
        page.locator.return_value.is_visible.return_value = True

        mock_sync_playwright.return_value.__enter__.return_value = MagicMock()
        mock_sync_playwright.return_value.__enter__.return_value.chromium.launch.return_value = browser

        crawler = HelpPortalCrawler(base_url="https://help.example.com", username="user", password="pass")
        result = crawler.crawl_help_pages(max_pages=2)

        self.assertIsInstance(result, list)
        self.assertTrue(any("Check_In_By_ULD" in url for url in result))
        self.assertTrue(any("Inbound_Flight_Inventory" in url for url in result))

    def test_extract_main_content_skips_header_footer_and_keeps_relevant_tags(self):
        crawler = HelpPortalCrawler(base_url="https://help.example.com")

        html = """
        <html>
          <header id="header">Header text</header>
          <footer id="footer">Footer text</footer>
          <main>
            <h1>Overview</h1>
            <p>First description</p>
            <div class="content-box"><table><tr><td>Cell 1</td></tr></table></div>
            <a href="https://help.example.com/WebHelp/Page_Details/Thing/Thing_Overview.htm">Doc link</a>
          </main>
        </html>
        """

        result = crawler._extract_main_content_html(html)

        self.assertIn("Overview", result["title"])
        self.assertIn("First description", result["paragraphs"][0])
        self.assertIn("Cell 1", result["table_text"]) 
        self.assertNotIn("Header text", " ".join(result["paragraphs"]))
        self.assertNotIn("Footer text", " ".join(result["paragraphs"]))

    def test_resolve_popup_page_ignores_blank_about_blank_url(self):
        app_page = MagicMock()
        app_page.url = "https://help.example.com/login"

        blank_page = MagicMock()
        blank_page.url = "about:blank"

        real_page = MagicMock()
        real_page.url = "https://help.example.com/WebHelp/Page_Details/Admin/Admin_Overview.htm"

        context = MagicMock()
        context.pages = [app_page, blank_page, real_page]

        selected = resolve_popup_page(context, app_page, timeout_seconds=0.1)

        self.assertIs(selected, real_page)

    @patch("app.help_portal.crawler.sync_playwright")
    def test_expand_main_urls_to_sub_urls_replaces_list_with_flattened_sub_urls(self, mock_sync_playwright):
        page = MagicMock()
        browser = MagicMock()
        context = MagicMock()
        browser.new_context.return_value = context
        context.new_page.return_value = page
        page.content.return_value = """
        <html>
          <body>
            <header>Header</header>
            <nav>Menu</nav>
            <main>
              <a href="https://help.example.com/WebHelp/Page_Details/Admin/Admin_Sub_One.htm">Admin One</a>
              <a href="https://help.example.com/WebHelp/Page_Details/Admin/Admin_Sub_Two.htm">Admin Two</a>
            </main>
          </body>
        </html>
        """

        mock_sync_playwright.return_value.__enter__.return_value = MagicMock()
        mock_sync_playwright.return_value.__enter__.return_value.chromium.launch.return_value = browser

        input_urls = ["https://help.example.com/WebHelp/Page_Details/Admin/Admin_Detail_Submenus.htm"]
        output_path = Path(tempfile.mkdtemp()) / "urls.json"

        result = expand_main_urls_to_sub_urls(input_urls, output_path=output_path)

        self.assertEqual(len(result), 2)
        self.assertTrue(any("Admin_Sub_One" in url for url in result))
        self.assertTrue(any("Admin_Sub_Two" in url for url in result))
        payload = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual(result, payload)


if __name__ == "__main__":
    unittest.main()
