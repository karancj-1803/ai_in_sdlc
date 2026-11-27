import os

from dotenv import load_dotenv

from app.help_portal.crawler import crawl_help_portal

load_dotenv()

HELP_PORTAL_BASE_URL = os.getenv("HELP_PORTAL_BASE_URL")
HELP_PORTAL_USERNAME = os.getenv("HELP_PORTAL_USERNAME")
HELP_PORTAL_PASSWORD = os.getenv("HELP_PORTAL_PASSWORD")

urls_file = os.path.join(os.path.dirname(__file__), "..", "..", "urls.json")

print("[INFO] Starting Help Portal URL discovery after login and F1")

urls = crawl_help_portal(
    base_url=HELP_PORTAL_BASE_URL,
    username=HELP_PORTAL_USERNAME,
    password=HELP_PORTAL_PASSWORD,
    max_pages=None,
    output_path=urls_file,
)

print("[INFO] Final URL list written to urls.json")
print(urls)

# from playwright.sync_api import sync_playwright

# with sync_playwright() as p:
#     browser = p.chromium.launch(headless=True)
#     context = browser.new_context(ignore_https_errors=True)
#     page = context.new_page()
#     page.goto("https://ustr-mvm-03021-esuwdev.na.uis.unisys.com/WebHelp/Page_Details/WebHelp/Page_Details/Page_Details_Overview.htm", timeout=60000)
#     print(page.url)
#     print(page.title())
#     print(page.content()[:500])
#     with open('home.htm', 'w') as f:
#         f.writelines(page.content())
        