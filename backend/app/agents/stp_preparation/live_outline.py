"""Best-effort outline of the live application's interactive elements, so STP preparation can write real selectors."""
from __future__ import annotations

import os
import logging
from concurrent.futures import ThreadPoolExecutor

from app.utils import log_agent_message


def _capture(url: str) -> str:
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
        finally:
            browser.close()
    return f"PAGE TITLE: {snap['title']}\nINTERACTIVE ELEMENTS:\n{_format_elements(snap['elements'])}"


def live_outline_section() -> str:
    """A prompt section describing the running app, or '' when it is not configured or not reachable."""
    url = os.getenv("STP_APPLICATION_URL", "").strip()
    if not url:
        return ""
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:  # own thread: Playwright's sync API cannot run inside an event loop
            outline = pool.submit(_capture, url).result(timeout=40)
    except Exception as exc:  # noqa: BLE001
        log_agent_message(
            f"Live application outline skipped: {exc}",
            level=logging.WARNING,
        )
        return ""
    return (
        "LIVE APPLICATION (the running build; these are the REAL ids, names, placeholders and visible texts you may "
        "use in selectors; never use a selector that is not supported by this list or by the requirement's code):\n"
        + outline + "\n"
    )
