"""Best-effort outline of the live application's interactive elements, so STP preparation can write real selectors."""
from __future__ import annotations

import os
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, NamedTuple

from app.core.terminal_logging import log_agent_message


class LiveOutline(NamedTuple):
    section: str = ""  # added to the STP preparation prompt
    hidden_title: str = ""  # the browser tab title, when the page does not show it as text


def build_outline(title: str, elements: str, page_text: str) -> LiveOutline:
    section = (
        "LIVE APPLICATION (the running build; these are the REAL ids, names, placeholders and visible texts you may "
        "use in selectors; never use a selector that is not supported by this list or by the requirement's code):\n"
        f"BROWSER TAB TITLE: {title} (this is not text on the page; check it only with assert_title_contains)\n"
        f"INTERACTIVE ELEMENTS:\n{elements}\n"
    )
    title = title.strip()
    return LiveOutline(section, "" if title.lower() in page_text.lower() else title)


def fix_title_checks(data: dict[str, Any], hidden_title: str) -> int:
    """Turn checks that look for the tab title on the page into title checks. Returns how many changed."""
    changed = 0
    if not hidden_title:
        return changed
    for test_case in data["test_cases"]:
        for step in test_case["execution_steps"]:
            for action in step.get("actions") or []:
                if (action["action"] in {"assert_text_visible", "wait_for_text"}
                        and str(action["text"]).strip().lower() == hidden_title.lower()):
                    action.clear()
                    action.update(action="assert_title_contains", value=hidden_title)
                    changed += 1
    return changed


def _capture(url: str) -> LiveOutline:
    from playwright.sync_api import sync_playwright

    from app.agents.stp_execution_agent.agent.executor import SNAPSHOT_JS
    from app.agents.stp_execution_agent.agent.planner import _format_elements

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="load", timeout=10000)
            try:
                page.wait_for_load_state("networkidle", timeout=3000)
            except Exception:  # noqa: BLE001
                pass
            snap = page.evaluate(SNAPSHOT_JS)
            page_text = page.inner_text("body")
        finally:
            browser.close()
    return build_outline(snap["title"], _format_elements(snap["elements"]), page_text)


def live_outline() -> LiveOutline:
    """An outline of the running app, or an empty one when it is not configured or not reachable."""
    url = os.getenv("STP_APPLICATION_URL", "").strip()
    if not url:
        return LiveOutline()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:  # own thread: Playwright's sync API cannot run inside an event loop
            return pool.submit(_capture, url).result(timeout=40)
    except Exception as exc:  # noqa: BLE001
        log_agent_message(
            f"Live application outline skipped: {exc}",
            level=logging.WARNING,
        )
        return LiveOutline()
