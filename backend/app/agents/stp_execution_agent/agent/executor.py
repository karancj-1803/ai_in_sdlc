"""Runs testcases in Playwright. For every step: snapshot page -> ask the LLM for
the best approach -> perform actions -> screenshot. Failed steps are re-planned
with the error fed back to the LLM."""
import logging
import os
import re
import time
from urllib.parse import urljoin

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import expect, sync_playwright

from .models import StepResult, TestResult

logger = logging.getLogger(__name__)

ACTION_ALIASES = {
    "assertVisible": "assert_element_visible",
    "assertCss": "assert_css",
    "assertTextVisible": "assert_text_visible",
    "assertTextAbsent": "assert_text_absent",
    "assertUrlContains": "assert_url_contains",
    "assertTitleContains": "assert_title_contains",
    "assertValue": "assert_value",
}

SNAPSHOT_JS = """
() => {
  const sel = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=checkbox],' +
              '[role=radio],[role=tab],[role=menuitem],[role=option],[onclick],[contenteditable=true]';
  document.querySelectorAll('[data-agent-id]').forEach(e => e.removeAttribute('data-agent-id'));
  const out = []; let id = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect(), st = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none') continue;
    id++; el.setAttribute('data-agent-id', String(id));
    const type = el.getAttribute('type') || '';
    const clean = s => (s || '').trim().replace(/\\s+/g, ' ').slice(0, 80);
    out.push({
      id, tag: el.tagName.toLowerCase(), type,
      text: clean(el.innerText || (type !== 'password' ? el.value : '')),
      placeholder: el.getAttribute('placeholder') || '',
      aria: el.getAttribute('aria-label') || '',
      name: el.getAttribute('name') || '', elid: el.id || '',
      role: el.getAttribute('role') || '',
      testid: el.getAttribute('data-testid') || el.getAttribute('data-test') || '',
      href: (el.getAttribute('href') || '').slice(0, 80),
      value: (['input','textarea'].includes(el.tagName.toLowerCase()) && type !== 'password') ? clean(el.value) : '',
      disabled: !!el.disabled, checked: !!el.checked,
    });
    if (id >= 200) break;
  }
  return { url: location.href, title: document.title, elements: out,
           text: (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').slice(0, 2000) };
}
"""


def expand_env(value):
    """Replace ${VAR} with environment values (secrets never go to the LLM)."""
    if isinstance(value, str):
        return re.sub(r"\$\{(\w+)\}", lambda m: os.getenv(m.group(1), m.group(0)), value)
    return value


class TestExecutor:
    def __init__(self, planner, settings, run_dir):
        self.planner = planner
        self.cfg = settings
        self.run_dir = run_dir
        self.shot_dir = os.path.join(run_dir, "screenshots")
        os.makedirs(self.shot_dir, exist_ok=True)

    # ------------------------------------------------------------------ public
    def run_all(self, testcases, on_result=None):
        results = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=self.cfg.headless)
            for tc in testcases:
                context = browser.new_context(
                    viewport={"width": self.cfg.viewport_width, "height": self.cfg.viewport_height}
                )
                context.set_default_timeout(self.cfg.step_timeout_ms)
                page = context.new_page()
                result = self._run_testcase(page, tc)
                context.close()
                results.append(result)
                if on_result:
                    on_result(result)
            browser.close()
        return results

    # ----------------------------------------------------------------- testcase
    def _run_testcase(self, page, tc):
        t0 = time.time()
        result = TestResult(testcase=tc)
        history, failed = [], False

        for i, step in enumerate(tc.steps, 1):
            if failed:
                result.steps.append(StepResult(i, step.description, step.expected, status="SKIPPED"))
                logger.info("%s step %d skipped because an earlier step failed", tc.id, i)
                continue
            sr = self._run_step(page, tc, i, step, history)
            result.steps.append(sr)
            history.append(f"Step {i} [{sr.status}]: {step.description}")
            if sr.status == "FAIL":
                failed = True
                result.error = f"Step {i} failed: {sr.error}"

        result.status = "FAIL" if failed else "PASS"
        result.duration_sec = time.time() - t0
        return result

    # --------------------------------------------------------------------- step
    def _run_step(self, page, tc, index, step, history):
        t0 = time.time()
        sr = StepResult(index, step.description, step.expected)
        last_error = None

        logger.info("%s step %d started | %s", tc.id, index, step.description)
        for attempt in range(1, self.cfg.max_retries + 2):
            sr.attempts = attempt
            if attempt > 1:
                logger.warning("%s step %d retry %d | %s", tc.id, index, attempt - 1, last_error)
            try:
                if step.actions:  # hand-written actions: no LLM call
                    normalized_actions = []
                    for action in step.actions:
                        if not isinstance(action, dict):
                            raise ValueError("INVALID_PLAN: STP execution action must be an object")
                        normalized_action = dict(action)
                        name = str(normalized_action.get("action") or "").strip()
                        normalized_action["action"] = ACTION_ALIASES.get(name, name)
                        normalized_actions.append(normalized_action)

                    plan = {"reasoning": "Actions supplied in the testcase JSON (LLM not used).", "actions": normalized_actions}
                    has_assertion = any(
                        str(action.get("action") or "").startswith("assert_")
                        for action in normalized_actions
                    )
                    if str(step.expected or "").strip() and not has_assertion:
                        if getattr(self.planner, "llm", None) is None:
                            raise ValueError("INVALID_PLAN: Expected outcome was provided but the plan contains no assert_* action")
                        snapshot = self._snapshot(page)
                        plan = self.planner.plan(
                            step, snapshot, history, last_error,
                            call_context=f"{tc.id} step {index} attempt {attempt}",
                        )
                        sr.approach = plan.get("reasoning", "")
                    else:
                        snapshot = self._snapshot(page) if any("element_id" in a for a in normalized_actions) else None
                    logger.info("%s step %d using %d testcase-defined action(s)", tc.id, index, len(normalized_actions))
                else:
                    snapshot = self._snapshot(page)
                    logger.info(
                        "%s step %d snapshot captured | interactive_elements=%d",
                        tc.id, index, len(snapshot["elements"]),
                    )
                    plan = self.planner.plan(
                        step, snapshot, history, last_error,
                        call_context=f"{tc.id} step {index} attempt {attempt}",
                    )
                sr.approach = plan.get("reasoning", "")
                sr.actions_run = []
                execution_actions = [
                    action for action in plan["actions"]
                    if not action.get("action", "").startswith("assert_")
                ]
                assertions = [
                    action for action in plan["actions"]
                    if action.get("action", "").startswith("assert_")
                ]
                logger.info(
                    "%s step %d plan received | execution_actions=%d | assertions=%d",
                    tc.id, index, len(execution_actions), len(assertions),
                )

                logger.info("%s step %d execution phase started", tc.id, index)
                self._run_actions(page, execution_actions, snapshot, tc, index, sr)
                logger.info("%s step %d execution phase completed", tc.id, index)

                logger.info("%s step %d assertion phase started", tc.id, index)
                if step.expected and not assertions:
                    raise ValueError("Expected outcome was provided but the plan contains no assert_* action")
                if assertions:
                    self._run_actions(page, assertions, snapshot, tc, index, sr)
                    logger.info("%s step %d assertion phase passed", tc.id, index)
                else:
                    logger.info("%s step %d assertion phase skipped | no assertions provided", tc.id, index)
                sr.status, sr.error = "PASS", ""
                logger.info("%s step %d attempt %d passed", tc.id, index, attempt)
                break
            except Exception as e:  # noqa: BLE001
                last_error = f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"
                sr.status, sr.error = "FAIL", last_error
                logger.error("%s step %d attempt %d failed | %s", tc.id, index, attempt, last_error)
                if step.actions:  # nothing to re-plan
                    break

        sr.screenshot = self._screenshot(page, tc.id, index, sr.status)
        sr.duration_sec = time.time() - t0
        logger.info(
            "%s step %d finished | status=%s | attempts=%d | duration=%.2fs | screenshot=%s",
            tc.id, index, sr.status, sr.attempts, sr.duration_sec,
            os.path.basename(sr.screenshot) if sr.screenshot else "unavailable",
        )
        return sr

    def _run_actions(self, page, actions, snapshot, tc, step_index, result):
        for action_index, action in enumerate(actions, 1):
            action_name = action.get("action", "unknown")
            logger.info(
                "%s step %d action %d/%d started | %s",
                tc.id, step_index, action_index, len(actions), action_name,
            )
            action_result = self._perform(page, action, snapshot, tc.base_url)
            result.actions_run.append(action_result)
            logger.info(
                "%s step %d action %d/%d completed | %s",
                tc.id, step_index, action_index, len(actions), action_name,
            )

    # ------------------------------------------------------------------ helpers
    def _snapshot(self, page):
        self._wait_for_page_ready(page, "before page snapshot")
        return page.evaluate(SNAPSHOT_JS)

    def _wait_for_page_ready(self, page, context):
        page.wait_for_load_state("load", timeout=self.cfg.step_timeout_ms)
        try:
            page.wait_for_load_state("networkidle", timeout=self.cfg.network_idle_timeout_ms)
        except PWTimeout:
            logger.warning(
                "%s: network idle timed out after %dms; continuing because the page reached load state",
                context, self.cfg.network_idle_timeout_ms,
            )

    def _screenshot(self, page, tc_id, index, status):
        name = f"{tc_id}_step{index:02d}_{status.lower()}.png"
        path = os.path.join(self.shot_dir, name)
        try:
            page.screenshot(path=path)
        except Exception:  # noqa: BLE001
            return ""
        return path

    @staticmethod
    def _locator(page, a):
        if a.get("element_id") is not None:
            return page.locator(f'[data-agent-id="{int(a["element_id"])}"]').first
        if a.get("selector"):
            return page.locator(a["selector"]).first
        raise ValueError(f"Action '{a.get('action')}' needs element_id or selector")

    @staticmethod
    def _label(snapshot, a):
        """Readable name of the target element for the report."""
        if snapshot and a.get("element_id") is not None:
            for e in snapshot["elements"]:
                if e["id"] == int(a["element_id"]):
                    return e["text"] or e["placeholder"] or e["aria"] or e["name"] or e["elid"] or e["tag"]
        return a.get("selector", "element")

    def _perform(self, page, a, snapshot, base_url):
        act = a.get("action")
        t = self.cfg.step_timeout_ms

        if act == "goto":
            url = expand_env(a["url"])
            if base_url and not re.match(r"^[a-z]+:", url):
                url = urljoin(base_url, url)
            page.goto(url, wait_until="load", timeout=t)
            self._wait_for_page_ready(page, "after navigation")
            return f"Navigate to {url}"

        if act in ("click", "dblclick", "hover"):
            loc = self._locator(page, a)
            label = self._label(snapshot, a)
            if act == "click":
                loc.click()
            elif act == "dblclick":
                loc.dblclick()
            else:
                loc.hover()
            self._settle(page)
            return f"{act.capitalize()} '{label}'"

        if act == "fill":
            value = expand_env(a.get("value", ""))
            self._locator(page, a).fill(value)
            shown = "********" if "${" in str(a.get("value", "")) else a.get("value", "")
            return f"Fill '{self._label(snapshot, a)}' with '{shown}'"

        if act == "select_option":
            loc, val = self._locator(page, a), expand_env(a.get("value", ""))
            try:
                loc.select_option(label=val)
            except Exception:  # noqa: BLE001
                loc.select_option(value=val)
            return f"Select '{val}' in '{self._label(snapshot, a)}'"

        if act in ("check", "uncheck"):
            getattr(self._locator(page, a), act)()
            return f"{act.capitalize()} '{self._label(snapshot, a)}'"

        if act == "press":
            if a.get("element_id") is not None or a.get("selector"):
                self._locator(page, a).press(a["key"])
            else:
                page.keyboard.press(a["key"])
            self._settle(page)
            return f"Press key {a['key']}"

        if act == "wait_for_text":
            expect(page.get_by_text(a["text"]).first).to_be_visible(timeout=t)
            return f"Wait for text '{a['text']}'"

        if act == "wait":
            page.wait_for_timeout(int(a.get("ms", 1000)))
            return f"Wait {a.get('ms', 1000)} ms"

        if act == "assert_text_visible":
            expect(page.get_by_text(a["text"]).first).to_be_visible(timeout=t)
            return f"Verify text '{a['text']}' is visible"

        if act == "assert_text_absent":
            expect(page.get_by_text(a["text"])).to_have_count(0, timeout=t)
            return f"Verify text '{a['text']}' is not present"

        if act == "assert_url_contains":
            expect(page).to_have_url(re.compile(re.escape(a["value"])), timeout=t)
            return f"Verify URL contains '{a['value']}'"

        if act == "assert_title_contains":
            expect(page).to_have_title(re.compile(re.escape(a["value"]), re.I), timeout=t)
            return f"Verify page title contains '{a['value']}'"

        if act == "assert_element_visible":
            expect(self._locator(page, a)).to_be_visible(timeout=t)
            return f"Verify '{self._label(snapshot, a)}' is visible"

        if act == "assert_value":
            expect(self._locator(page, a)).to_have_value(expand_env(a["value"]), timeout=t)
            return f"Verify '{self._label(snapshot, a)}' has value '{a['value']}'"

        if act == "assert_css":
            property_name = str(a.get("property") or "").strip()
            expected_value = expand_env(str(a.get("value") or ""))
            if not property_name:
                raise ValueError("assert_css requires 'property'")
            expect(self._locator(page, a)).to_have_css(property_name, expected_value, timeout=t)
            return f"Verify '{self._label(snapshot, a)}' CSS {property_name} is '{expected_value}'"

        raise ValueError(f"Unknown action '{act}'")

    def _settle(self, page):
        """Give navigations / re-renders triggered by an interaction a moment to finish."""
        self._wait_for_page_ready(page, "after browser interaction")
        page.wait_for_timeout(300)
