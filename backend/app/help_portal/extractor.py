from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Optional, Sequence
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from app.help_portal.crawler import (
    wait_for_page,
    wait_for_real_popup,
    resolve_popup_page,
)

DEFAULT_TIMEOUT_SECONDS = 30
HELP_PORTAL_BASE_URL = os.getenv("HELP_PORTAL_BASE_URL", "").strip()
ALLOWED_HELP_PATH_MARKERS = (
    "/WebHelp/Page_Details/",
    "/WebHelp/Processing/",
    "/WebHelp/Common_Pages/",
)

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s"
)


def normalize_text(value: str) -> str:
    return " ".join(str(value).split()) if value else ""


def _page_name_from_url(url: str) -> str:
    parsed = urlparse(str(url).strip())
    name = parsed.path.rstrip("/").split("/")[-1]
    if not name:
        return "page"
    return Path(name).stem


def _extract_title(soup: BeautifulSoup) -> str:
    title_tag = soup.title
    if title_tag and title_tag.get_text(strip=True):
        return normalize_text(title_tag.get_text(" ", strip=True))

    heading = soup.find("h1")
    if heading and heading.get_text(strip=True):
        return normalize_text(heading.get_text(" ", strip=True))

    return ""


def _find_body_content(soup: BeautifulSoup) -> BeautifulSoup:
    if soup.body is not None:
        return soup.body
    return soup

def _table_to_markdown(table) -> str:
    rows = []
    for tr in table.find_all("tr"):
        cols = tr.find_all(["th", "td"])
        if not cols:
            continue
        row = [normalize_text(col.get_text(" ", strip=True)) for col in cols]
        rows.append(row)

    if not rows:
        return ""

    markdown = []
    header = rows[0]
    markdown.append("| " + " | ".join(header) + " |")
    markdown.append("|" + "|".join(["---"] * len(header)) + "|")
    for row in rows[1:]:
        markdown.append("| " + " | ".join(row) + " |")

    return "\n".join(markdown)

# def _extract_clean_content(soup: BeautifulSoup) -> str:
#     body = _find_body_content(soup)
#     for selector in ("#header", "#footer"):
#         for tag in body.select(selector):
#             tag.decompose()
#     for tag_name in ("script", "style", "noscript", "svg", "iframe"):
#         for tag in body.find_all(tag_name):
#             tag.decompose()

#     text_blocks: list[str] = []
#     for selector in (
#         "main",
#         "article",
#         "section",
#         "div",
#         "p",
#         "li",
#         "td",
#         "th",
#         "h1",
#         "h2",
#         "h3",
#         "h4",
#         "h5",
#         "h6",
#     ):
#         for tag in body.select(selector):
#             text = " ".join(part.strip() for part in tag.stripped_strings)
#             if text:
#                 text_blocks.append(text)

#     normalized = normalize_text(" ".join(text_blocks))
#     if normalized:
#         return normalized
#     return normalize_text(body.get_text(" ", strip=True))

def _extract_clean_content(soup: BeautifulSoup) -> str:
    body = _find_body_content(soup)

    for selector in ("#header", "#footer"):
        for tag in body.select(selector):
            tag.decompose()

    for tag_name in (
        "script",
        "style",
        "noscript",
        "svg",
        "iframe",
    ):
        for tag in body.find_all(tag_name):
            tag.decompose()

    content_parts: list[str] = []
    for element in body.find_all(
        [
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "p",
            "ul",
            "ol",
            "table",
        ]
    ):
        if element.name == "h1":
            text = normalize_text(element.get_text(" ", strip=True))
            if text:
                content_parts.append(f"# {text}")

        elif element.name == "h2":
            text = normalize_text(element.get_text(" ", strip=True))
            if text:
                content_parts.append(f"## {text}")

        elif element.name == "h3":
            text = normalize_text(element.get_text(" ", strip=True))
            if text:
                content_parts.append(f"### {text}")

        elif element.name in ["h4", "h5", "h6"]:
            text = normalize_text(element.get_text(" ", strip=True))
            if text:
                content_parts.append(text)

        elif element.name == "p":
            text = normalize_text(element.get_text(" ", strip=True))
            if text:
                content_parts.append(text)

        elif element.name in ["ul", "ol"]:
            items = []

            for li in element.find_all("li", recursive=False):
                item_text = normalize_text(
                    li.get_text(" ", strip=True)
                )

                if item_text:
                    items.append(f"- {item_text}")

            if items:
                content_parts.append("\n".join(items))

        elif element.name == "table":
            markdown_table = _table_to_markdown(element)

            if markdown_table:
                content_parts.append(markdown_table)

    content = "\n\n".join(content_parts)

    return content.strip()


def fetch_help_url(
    url: str,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    session: Optional[requests.Session] = None,
) -> str:
    client = session or requests.Session()
    response = client.get(url, timeout=timeout)
    response.raise_for_status()
    return response.text


def extract_page_content(url: str, html: Optional[str] = None) -> dict[str, str]:
    page_html = html if html is not None else ""
    if not page_html:
        page_html = fetch_help_url(url)

    soup = BeautifulSoup(page_html, "html.parser")
    title = _extract_title(soup)
    content = _extract_clean_content(soup)
    page_name = _page_name_from_url(url)

    return {
        "url": url,
        "title": title,
        "content": content,
        "page_name": page_name,
    }


def should_extract_url(url: str) -> bool:
    if url is None:
        return False
    candidate = str(url).strip()
    if not candidate:
        return False
    lowered = candidate.lower()
    return any(marker.lower() in lowered for marker in ALLOWED_HELP_PATH_MARKERS)


def load_urls_from_file(file_path: str | Path | None = None) -> list[str]:
    target = (
        Path(file_path)
        if file_path is not None
        else Path(__file__).resolve().parents[2] / "urls.json"
    )
    if not target.exists():
        return []
    data = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        urls = list(data.values())
    elif isinstance(data, list):
        urls = data
    else:
        urls = []
    return [str(item).strip() for item in urls if str(item).strip()]


def save_knowledge_base_json(records: Any, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if isinstance(records, dict):
        payload = records
    elif isinstance(records, Sequence):
        payload = {}
        for item in records:
            if not isinstance(item, Mapping):
                continue
            page_name = str(
                item.get("page_name")
                or item.get("title")
                or _page_name_from_url(item.get("url", ""))
            )
            payload[page_name] = {
                "content": str(item.get("content") or ""),
                "url": str(item.get("url") or ""),
                "page_name": page_name,
            }
    else:
        payload = {}

    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_knowledge_base(
    urls: Iterable[str],
    output_path: Optional[str | Path] = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    session: Optional[requests.Session] = None,
) -> dict[str, dict[str, str]]:
    records: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    processed = 0
    skipped = 0

    for url in urls:
        if url is None:
            continue
        candidate = str(url).strip()
        if not candidate or candidate in seen:
            continue
        if not should_extract_url(candidate):
            skipped += 1
            continue
        seen.add(candidate)

        try:
            logging.info("Fetching help page: %s", candidate)
            html = fetch_help_url(candidate, timeout=timeout, session=session)
            record = extract_page_content(candidate, html)
        except Exception as exc:
            logging.warning("Failed to fetch/extract %s: %s", candidate, exc)
            continue

        page_name = str(record.get("page_name") or _page_name_from_url(candidate))
        content = str(record.get("content") or "")
        if not content:
            logging.warning("No content extracted for %s", candidate)
            continue

        records[page_name] = {
            "content": content,
            "url": candidate,
            "page_name": page_name,
        }
        processed += 1
        logging.info("Stored page: %s (%s)", page_name, candidate)

    if output_path is not None:
        save_knowledge_base_json(records, output_path)
        logging.info("Saved %s extracted pages to %s", len(records), output_path)

    logging.info(
        "Extraction summary: processed=%s skipped=%s stored=%s",
        processed,
        skipped,
        len(records),
    )
    return records


def extract_help_pages_from_urls(
    urls: Iterable[str], output_path: str | Path | None = None
) -> dict[str, dict[str, str]]:
    filtered_urls = [item for item in urls if should_extract_url(item)]
    return build_knowledge_base(filtered_urls, output_path=output_path)


def open_help_document_and_extract(
    base_url: Optional[str] = None,
    urls_file: str | Path | None = None,
    output_path: str | Path | None = None,
) -> dict[str, dict[str, str]]:
    target_base_url = (base_url or HELP_PORTAL_BASE_URL or "").strip()
    if not target_base_url:
        raise RuntimeError("HELP_PORTAL_BASE_URL is missing from the environment.")

    url_list = load_urls_from_file(urls_file)
    final_output = (
        output_path or Path(__file__).resolve().parents[2] / "knowledge_base.json"
    )
    records: dict[str, dict[str, str]] = {}

    logging.info(
        "Loading URLs from %s", url_list if isinstance(url_list, list) else "file"
    )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=False,
            args=["--ignore-certificate-errors", "--disable-popup-blocking"],
        )
        context = browser.new_context(ignore_https_errors=True)
        app_page = context.new_page()
        app_page.set_default_navigation_timeout(DEFAULT_TIMEOUT_SECONDS * 1000)

        try:
            app_page.goto(
                target_base_url,
                wait_until="domcontentloaded",
                timeout=DEFAULT_TIMEOUT_SECONDS * 1000,
            )
            wait_for_page(app_page)
            print("\n1. Log in to the Help Portal in the opened browser.")
            print("2. Wait for the app home page to load.")
            print("3. Press F1 to open the Help document popup.")
            input("4. Return here and press Enter after the popup appears... ")

            popup_page = wait_for_real_popup(
                app_page, timeout_seconds=60
            ) or resolve_popup_page(context, app_page, timeout_seconds=10)
            if popup_page is None:
                raise RuntimeError("No real help popup was detected after pressing F1.")
            if popup_page.url and popup_page.url.startswith("about:blank"):
                raise RuntimeError(
                    "The help document popup is still blank. Please open the actual help page before extracting content."
                )

            wait_for_page(popup_page)
            logging.info("Help popup detected: %s", popup_page.url)
            print(f"\nDetected Help Document URL: {popup_page.url}")

            for candidate in url_list:
                if not should_extract_url(candidate):
                    logging.info("Skipping non-help URL: %s", candidate)
                    continue
                try:
                    logging.info("Extracting page: %s", candidate)
                    popup_page.goto(
                        candidate,
                        wait_until="domcontentloaded",
                        timeout=DEFAULT_TIMEOUT_SECONDS * 1000,
                    )
                    wait_for_page(popup_page)
                    html = popup_page.content()
                    record = extract_page_content(candidate, html)
                except Exception as exc:
                    logging.warning("Unable to extract %s: %s", candidate, exc)
                    continue

                page_name = str(
                    record.get("page_name") or _page_name_from_url(candidate)
                )
                content = str(record.get("content") or "")
                if not content:
                    logging.warning("Empty content for %s", candidate)
                    continue
                records[page_name] = {
                    "content": content,
                    "page_name": page_name,
                }
                logging.info("Saved page record: %s", page_name)
        finally:
            browser.close()

    save_knowledge_base_json(records, final_output)
    logging.info(
        "Knowledge base written to %s with %s records", final_output, len(records)
    )
    return records


if __name__ == "__main__":
    output_path = Path(__file__).resolve().parents[2] / "knowledge_base_with_formatting_final.json"
    urls_file = Path(__file__).resolve().parents[2] / "urls.json"
    result = open_help_document_and_extract(
        output_path=output_path, urls_file=urls_file
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
