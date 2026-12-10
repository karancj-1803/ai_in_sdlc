import json
import logging
import os
import re
import time
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse, urldefrag

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

load_dotenv()


def _env_number(name, default, cast):
    try:
        return cast(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


HELP_PORTAL_BASE_URL = os.getenv("HELP_PORTAL_BASE_URL", "").strip()
DETAIL_PAGE_URL = os.getenv("DETAIL_PAGE_URL", "").strip()

OUTPUT_FILE = "urls.json"
REPORT_FILE = "urls_report.json"
HEADER_SELECTOR = "#header"
FOOTER_SELECTOR = "#footer"
MAX_PAGES = _env_number("HELP_CRAWL_MAX_PAGES", 3000, int)
TIMEOUT_MS = _env_number("HELP_CRAWL_TIMEOUT_MS", 30000, int)
RETRIES = _env_number("HELP_CRAWL_RETRIES", 2, int)
DELAY_SECONDS = _env_number("HELP_CRAWL_DELAY_SECONDS", 0.15, float)
MAX_DEPTH = _env_number("HELP_CRAWL_MAX_DEPTH", 12, int)

ASSET_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".css", ".js", ".map", ".pdf", ".zip", ".rar", ".7z",
    ".mp3", ".mp4", ".avi", ".mov", ".woff", ".woff2", ".ttf",
    ".eot", ".otf", ".xlsx", ".xls", ".doc", ".docx", ".ppt", ".pptx",
}
LOGIN_PATH_MARKERS = ("/login", "/signin", "/sign-in", "/sso", "/oauth", "/auth")


def normalize_url(raw_url, base_url=None):
    """Resolve a URL, remove its fragment, and preserve query parameters."""
    if not raw_url:
        return None

    absolute = urljoin(base_url or "", raw_url.strip())
    absolute, _fragment = urldefrag(absolute)
    parsed = urlparse(absolute)

    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return None

    scheme = parsed.scheme.lower()
    hostname = parsed.hostname.lower()
    port = parsed.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = hostname if port is None else f"{hostname}:{port}"
    return urlunparse((scheme, netloc, parsed.path or "/", parsed.params, parsed.query, ""))


def filter_help_urls(urls):
    """Keep only real help-document URLs, skipping assets and navigation noise."""
    cleaned = []
    seen = set()
    for raw in urls or []:
        candidate = normalize_url(raw)
        if not candidate:
            continue
        parsed = urlparse(candidate)
        if parsed.hostname is None:
            continue
        path = (parsed.path or "").lower()
        if any(path.endswith(ext) for ext in ASSET_EXTENSIONS):
            continue
        if any(marker in path for marker in ("/logout", "/logoff", "/signout")):
            continue
        if "/webhelp/" not in path and "/page_details/" not in path and "/help/" not in path:
            continue
        if candidate not in seen:
            seen.add(candidate)
            cleaned.append(candidate)
    return cleaned


def save_urls_json(urls, output_path=None):
    path = Path(output_path or OUTPUT_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    unique = []
    seen = set()
    for item in urls or []:
        value = str(item).strip()
        if value and value not in seen:
            seen.add(value)
            unique.append(value)
    path.write_text(json.dumps(unique, indent=2, ensure_ascii=False), encoding="utf-8")
    return unique


def normalize_help_page_url(raw_url):
    """Normalize the help-page URL route pattern used by the portal."""
    url = normalize_url(raw_url)
    if not url:
        return None

    parsed = urlparse(url)
    if "/page_details/" not in parsed.path.lower():
        return url

    lower_path = parsed.path.lower()
    if "page_details_overview.htm" in lower_path and "/admin/" in lower_path:
        parts = [segment for segment in parsed.path.split("/") if segment]
        for idx, segment in enumerate(parts):
            if segment.lower().endswith("page_details_overview.htm"):
                if idx + 1 < len(parts):
                    new_parts = parts[:idx] + parts[idx + 1 :]
                    new_path = "/" + "/".join(new_parts)
                    return urlunparse((parsed.scheme, parsed.netloc, new_path, parsed.params, parsed.query, ""))
                break
    return url


def is_valid_crawl_url(url, allowed_hosts):
    """Keep only same-host help-document URLs and skip static assets/logout links."""
    parsed = urlparse(url)
    if parsed.hostname is None:
        return False
    if parsed.hostname.lower() not in {host.lower() for host in allowed_hosts}:
        return False
    path = parsed.path.lower()
    if any(path.endswith(ext) for ext in ASSET_EXTENSIONS):
        return False
    if any(marker in path for marker in ("/logout", "/logoff", "/signout")):
        return False
    return True


def is_login_page(page):
    """Best-effort check for login page state during crawling."""
    current_url = (page.url or "").lower()
    if any(marker in urlparse(current_url).path for marker in LOGIN_PATH_MARKERS):
        return True
    try:
        if page.locator('input[type="password"]').count() > 0:
            body_text = page.locator("body").inner_text(timeout=2000).lower()
            if any(word in body_text for word in ("sign in", "log in", "login", "password")):
                return True
    except Exception:
        pass
    return False


def wait_for_page(page, timeout=TIMEOUT_MS):
    """Wait for page navigation without failing on slow or partially loaded pages."""
    try:
        page.wait_for_load_state("domcontentloaded", timeout=timeout)
    except PlaywrightTimeoutError:
        pass
    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except PlaywrightTimeoutError:
        pass


def resolve_popup_page(context, app_page, timeout_seconds=30):
    """Wait until the popup leaves about:blank and points to the real help document."""
    deadline = time.monotonic() + timeout_seconds
    last_candidate = None

    while time.monotonic() < deadline:
        candidates = [page for page in context.pages if page != app_page]
        for page in reversed(candidates):
            url = (page.url or "").strip()
            if url and not url.startswith("about:blank"):
                return page
            last_candidate = page
        time.sleep(0.25)

    if last_candidate is not None:
        url = (last_candidate.url or "").strip()
        if url and not url.startswith("about:blank"):
            return last_candidate

    return None


def wait_for_real_popup(app_page, timeout_seconds=120):
    """Wait for a help popup that actually navigates away from about:blank."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        for page in app_page.context.pages:
            if page != app_page:
                url = (page.url or "").strip()
                if url and not url.startswith("about:blank"):
                    return page
        try:
            new_page = app_page.context.wait_for_event("page", timeout=5000)
            if new_page is not None and new_page != app_page:
                url = (new_page.url or "").strip()
                if url and not url.startswith("about:blank"):
                    return new_page
        except Exception:
            pass
        time.sleep(0.5)
    return None


def collect_content_links(page):
    """Collect links from all frames but exclude the header/footer anchors."""
    script = r"""
    ({headerSelector, footerSelector}) => {
      return Array.from(document.querySelectorAll("a[href]"))
        .filter(a => {
          try {
            return !a.closest(headerSelector) && !a.closest(footerSelector);
          } catch(_) {
            return false;
          }
        })
        .map(a => ({
          href: a.getAttribute("href"),
          text: (a.innerText || a.textContent || "").trim()
        }))
        .filter(x => x.href);
    }
    """
    links = []
    for frame in list(page.frames):
        try:
            links.extend(frame.evaluate(script, {"headerSelector": HEADER_SELECTOR, "footerSelector": FOOTER_SELECTOR}))
        except Exception as exc:
            logging.debug("Could not inspect frame %s: %s", frame.url, exc)
    return links


def _extract_main_content_html(html):
    """Return title, paragraphs, and table text while filtering out header/footer content."""
    if not html:
        return {"title": "", "paragraphs": [], "table_text": ""}

    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    title = re.sub(r"<.*?>", " ", title_match.group(1)).strip() if title_match else ""

    body_match = re.search(r"<body[^>]*>(.*?)</body>", html, re.I | re.S)
    body = body_match.group(1) if body_match else html
    body = re.sub(r"(?is)<(header|footer)\b[^>]*>.*?</\1>", " ", body)
    body = re.sub(r"(?is)<script.*?</script>", " ", body)
    body = re.sub(r"(?is)<style.*?</style>", " ", body)

    paragraphs = []
    for block in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", body):
        text = re.sub(r"<.*?>", " ", block)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            paragraphs.append(text)

    if not paragraphs:
        for block in re.findall(r"(?is)<h[1-6]\b[^>]*>(.*?)</h[1-6]>", body):
            text = re.sub(r"<.*?>", " ", block)
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                paragraphs.append(text)

    table_text = []
    for cell in re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", body):
        text = re.sub(r"<.*?>", " ", cell)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            table_text.append(text)

    return {
        "title": title or (paragraphs[0] if paragraphs else ""),
        "paragraphs": paragraphs,
        "table_text": " ".join(table_text),
    }


class HelpPortalCrawler:
    """Browser-driven crawler for the help portal with manual login and popup handling."""

    def __init__(self, base_url=None, username=None, password=None, output_path=None):
        self.base_url = (base_url or HELP_PORTAL_BASE_URL or "").strip()
        self.username = (username or "").strip()
        self.password = (password or "").strip()
        self.output_path = output_path or OUTPUT_FILE
        self.browser = None
        self.context = None
        self.app_page = None
        self.popup_page = None

    def _ensure_browser(self):
        if self.browser is not None:
            return
        self.playwright = sync_playwright()
        self.browser = self.playwright.__enter__().chromium.launch(headless=False, args=["--ignore-certificate-errors"])
        self.context = self.browser.new_context(ignore_https_errors=True)
        self.app_page = self.context.new_page()
        self.app_page.set_default_navigation_timeout(TIMEOUT_MS)
        self.context.on("page", self._on_new_page)

    def _on_new_page(self, new_page):
        if new_page != self.app_page:
            self.popup_page = new_page
            logging.info("Detected new browser page/popup: %s", new_page.url)

    def _manual_login_and_help_popup(self):
        self._ensure_browser()
        if not self.base_url:
            raise RuntimeError("HELP_PORTAL_BASE_URL is missing from the environment.")

        self.app_page.goto(self.base_url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
        wait_for_page(self.app_page)

        print("\n1. Log in to the Help Portal in the opened browser.")
        print("2. Navigate to the application home page.")
        print("3. Press F1 to open the Help Document popup.")
        input("4. Return here and press Enter after the popup appears... ")

        self.popup_page = resolve_popup_page(self.context, self.app_page, timeout_seconds=30)
        if self.popup_page is None:
            raise RuntimeError("No help popup was detected. Ensure the help document opens in the same Playwright context.")
        try:
            self.popup_page.wait_for_load_state("domcontentloaded", timeout=TIMEOUT_MS)
        except PlaywrightTimeoutError:
            pass
        wait_for_page(self.popup_page)
        return self.popup_page

    def _ensure_page_details(self, page):
        if DETAIL_PAGE_URL:
            page.goto(DETAIL_PAGE_URL, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
            wait_for_page(page)
            return normalize_url(page.url) or normalize_url(DETAIL_PAGE_URL)
        current_url = normalize_url(page.url)
        if current_url:
            return current_url
        raise RuntimeError("No valid help document URL was detected.")

    def crawl_help_pages(self, max_pages=None, output_path=None):
        """Browser flow: login -> F1 popup -> detail page -> BFS crawl of help content tree."""
        self._manual_login_and_help_popup()
        start_url = self._ensure_page_details(self.popup_page)
        if not start_url:
            raise RuntimeError("The Page Details URL could not be resolved for crawling.")

        allowed_hosts = {urlparse(start_url).hostname}
        queue = deque([start_url])
        discovered_from = {}
        visited = set()
        successful = []
        failed_urls = []
        max_pages_value = max_pages if max_pages is not None else MAX_PAGES

        while queue and len(visited) < max_pages_value:
            current_url = queue.popleft()
            if current_url in visited:
                continue
            visited.add(current_url)
            logging.info("[%d/%d] Crawling %s", len(visited), max_pages_value, current_url)

            try:
                response = self.popup_page.goto(current_url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                wait_for_page(self.popup_page)
                if response is not None and response.status >= 400:
                    raise RuntimeError(f"HTTP status {response.status}")
                if is_login_page(self.popup_page):
                    raise RuntimeError("Login page detected; the session may have expired.")
            except Exception as exc:
                failed_urls.append({"url": current_url, "error": str(exc)})
                logging.warning("Crawl failed for %s: %s", current_url, exc)
                continue

            successful.append(current_url)
            for link in collect_content_links(self.popup_page):
                candidate = normalize_url(link.get("href"), current_url)
                if not candidate or not is_valid_crawl_url(candidate, allowed_hosts):
                    continue
                if candidate in visited or candidate in queue:
                    continue
                queue.append(candidate)
                discovered_from[candidate] = current_url

            if DELAY_SECONDS > 0:
                time.sleep(DELAY_SECONDS)

        final_urls = sorted(set(successful))
        target = output_path or self.output_path
        save_urls_json(final_urls, target)

        report = {
            "start_url": start_url,
            "allowed_hosts": sorted(allowed_hosts),
            "visited_count": len(visited),
            "successful_count": len(final_urls),
            "failed_count": len(failed_urls),
            "failed_urls": failed_urls,
            "discovered_from": discovered_from,
            "remaining_queue_count": len(queue),
            "header_selector": HEADER_SELECTOR,
            "footer_selector": FOOTER_SELECTOR,
        }
        save_json(Path(str(target)).with_suffix(".report.json"), report)
        return final_urls

    def close(self):
        if self.browser is not None:
            self.browser.close()
            self.browser = None
        if hasattr(self, "playwright"):
            try:
                self.playwright.__exit__()
            except Exception:
                pass


def save_json(file_path, data):
    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def crawl_from_help_page(help_page, max_pages=None, output_path=None):
    """Breadth-first recursive crawl from a detected help popup page."""
    start_url = normalize_url(help_page.url)
    if not start_url:
        raise RuntimeError("The detected help popup has no valid HTTP(S) URL.")

    allowed_hosts = {urlparse(start_url).hostname}
    queue = deque([start_url])
    queued = {start_url}
    visited = set()
    successful_urls = []
    failed_urls = []
    discovered_from = {}
    depth = {start_url: 0}

    while queue and len(visited) < (max_pages if max_pages is not None else MAX_PAGES):
        current_url = queue.popleft()
        if current_url in visited:
            continue
        visited.add(current_url)
        logging.info("[%d/%d] Crawling %s", len(visited), MAX_PAGES, current_url)

        loaded = False
        last_error = None
        for attempt in range(RETRIES + 1):
            try:
                response = help_page.goto(current_url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                wait_for_page(help_page)
                if response is not None and response.status >= 400:
                    raise RuntimeError(f"HTTP status {response.status}")
                if is_login_page(help_page):
                    raise RuntimeError("Login page detected; the help session may have expired.")
                loaded = True
                break
            except Exception as exc:
                last_error = str(exc)
                logging.warning("Attempt %d/%d failed for %s: %s", attempt + 1, RETRIES + 1, current_url, last_error)
                if attempt < RETRIES:
                    time.sleep(0.5 * (attempt + 1))

        if not loaded:
            failed_urls.append({"url": current_url, "error": last_error})
            continue

        successful_urls.append(current_url)
        for link in collect_content_links(help_page):
            candidate = normalize_url(link.get("href"), current_url)
            if not candidate or not is_valid_crawl_url(candidate, allowed_hosts):
                continue
            if candidate in queued or candidate in visited:
                continue
            if depth.get(current_url, 0) + 1 > MAX_DEPTH:
                continue
            queue.append(candidate)
            queued.add(candidate)
            discovered_from[candidate] = current_url
            depth[candidate] = depth.get(current_url, 0) + 1

        if DELAY_SECONDS > 0:
            time.sleep(DELAY_SECONDS)

    final_urls = sorted(set(successful_urls))
    if output_path:
        save_urls_json(final_urls, output_path)
    else:
        save_urls_json(final_urls, OUTPUT_FILE)
    return final_urls


def crawl_help_portal(base_url=None, username=None, password=None, max_pages=None, output_path=None):
    """Public API used by the rest of the app."""
    crawler = HelpPortalCrawler(
        base_url=base_url or HELP_PORTAL_BASE_URL,
        username=username,
        password=password,
        output_path=output_path or OUTPUT_FILE,
    )
    return crawler.crawl_help_pages(max_pages=max_pages, output_path=output_path or OUTPUT_FILE)


def expand_main_urls_to_sub_urls(input_urls, output_path=None):
    """Open each main URL and follow nested help links under it."""
    urls = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--ignore-certificate-errors"])
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        for raw_url in input_urls or []:
            url = normalize_help_page_url(raw_url)
            if not url:
                continue
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                wait_for_page(page)
                for link in collect_content_links(page):
                    candidate = normalize_url(link.get("href"), url)
                    if candidate and is_valid_crawl_url(candidate, {urlparse(url).hostname}):
                        urls.append(candidate)
            except Exception as exc:
                logging.warning("Failed to expand %s: %s", url, exc)
        browser.close()

    final = filter_help_urls(urls)
    if output_path is not None:
        save_urls_json(final, output_path)
    return final


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    if not HELP_PORTAL_BASE_URL:
        raise SystemExit("HELP_PORTAL_BASE_URL is missing. Add it to your .env file.")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=False,
            args=["--ignore-certificate-errors", "--disable-popup-blocking"],
        )
        context = browser.new_context(ignore_https_errors=True)
        app_page = context.new_page()
        app_page.set_default_navigation_timeout(TIMEOUT_MS)

        popup_page = None

        def on_new_page(new_page):
            nonlocal popup_page
            if new_page != app_page:
                popup_page = new_page
                logging.info("Detected new browser page/popup: %s", new_page.url)

        context.on("page", on_new_page)

        try:
            logging.info("Opening Help Portal base URL from env")
            app_page.goto(HELP_PORTAL_BASE_URL, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
            wait_for_page(app_page)

            print("\n1. Log in to the Help Portal in the opened browser.")
            print("2. Wait for the app home page to load.")
            print("3. Press F1 to open the Help document popup.")
            input("4. Return here and press Enter after the popup appears... ")

            popup_page = wait_for_real_popup(app_page, timeout_seconds=60)
            if popup_page is None:
                popup_page = resolve_popup_page(context, app_page, timeout_seconds=10)

            if popup_page is None:
                if DETAIL_PAGE_URL:
                    print("\nDetected blank popup; falling back to configured DETAIL_PAGE_URL.")
                    app_page.goto(DETAIL_PAGE_URL, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                    wait_for_page(app_page)
                    popup_page = app_page
                else:
                    raise RuntimeError(
                        "No real help popup was detected and DETAIL_PAGE_URL is not configured. "
                        "The help document did not load beyond the blank about:blank tab."
                    )

            if popup_page.url and popup_page.url.startswith("about:blank"):
                if DETAIL_PAGE_URL:
                    print("\nPopup is still about:blank; forcing fallback to DETAIL_PAGE_URL.")
                    popup_page.goto(DETAIL_PAGE_URL, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
                    wait_for_page(popup_page)
                else:
                    raise RuntimeError(
                        "The Help popup remains on about:blank. This indicates the app is opening a placeholder tab instead of the actual help page."
                    )

            try:
                popup_page.wait_for_load_state("domcontentloaded", timeout=TIMEOUT_MS)
            except PlaywrightTimeoutError:
                pass
            wait_for_page(popup_page)

            print(f"\nDetected Help Document URL: {popup_page.url}")
            print("Starting BFS crawl from the Page Details URL...")
            urls = crawl_from_help_page(popup_page, output_path=OUTPUT_FILE)
            print("\nCrawling completed. Check urls.json and urls_report.json.")
            print(urls[:20])
            input("Press Enter to close the browser... ")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
