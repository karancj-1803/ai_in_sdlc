"""Runs testcases in Playwright. For every step: snapshot page -> ask the LLM for
the best approach -> perform actions -> screenshot. Failed steps are re-planned
with the error fed back to the LLM."""
import logging
import os
import re
import time
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import expect, sync_playwright

from app.agents.stp_preparation.placeholders import (  # noqa: F401  (re-exported for callers and tests)
    date_placeholder,
    expand_dates,
    has_secret_placeholder,
)

from app.runs.events import publish_progress
from .llm import LLMProviderUnavailable
from .models import StepResult, TestResult
from .planner import weak_style_assertion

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
  const texts = [];
  for (const el of document.body ? document.body.querySelectorAll('*') : []) {
    if (texts.length >= 60) break;
    if (el.children.length || ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(el.tagName)) continue;
    const t = (el.innerText || '').trim();
    if (!t || t.length > 60) continue;
    const r = el.getBoundingClientRect(), st = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden' || st.display === 'none') continue;
    const p = el.parentElement;
    texts.push({
      tag: el.tagName.toLowerCase(), cls: (el.getAttribute('class') || '').trim().slice(0, 60),
      text: t.replace(/\\s+/g, ' '), color: st.color,
      parent: p ? p.tagName.toLowerCase() + ((p.getAttribute('class') || '').trim() ? '.' + p.getAttribute('class').trim().split(/\\s+/)[0] : '') : '',
    });
  }
  return { url: location.href, title: document.title, elements: out, texts,
           text: (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').slice(0, 2000) };
}
"""


LOCATOR_ASSERTIONS = {"assert_element_visible", "assert_value", "assert_css"}
DEFAULT_ALLOWED_ENV = ("APP_USERNAME", "APP_PASSWORD")


def _case_goal(tc):
    """What the whole test case is for, so a planned step is checked against the real goal."""
    return f"{tc.title} | overall expected result: {getattr(tc, 'expected_result', '') or '(not specified)'}"


def allowed_env_names():
    """Only these variables may be expanded from a plan; the plan is LLM-generated from Jira text."""
    names = set(DEFAULT_ALLOWED_ENV)
    names.update(n.strip() for n in os.getenv("STP_ALLOWED_ENV", "").split(",") if n.strip())
    return names


def expand_env(value):
    """Replace ${VAR} with environment values (secrets never go to the LLM).

    Built-in date placeholders (TODAY, YESTERDAY, TOMORROW, TODAY_PLUS_N, TODAY_MINUS_N) become
    YYYY-MM-DD dates.

    Names outside the allow-list are left unexpanded, so a plan cannot read arbitrary secrets
    such as API tokens.
    """
    if isinstance(value, str):
        allowed = allowed_env_names()

        def replace(match):
            name = match.group(1)
            date = date_placeholder(name)
            if date is not None:
                return date
            return os.getenv(name, match.group(0)) if name in allowed else match.group(0)

        return re.sub(r"\$\{(\w+)\}", replace, value)
    return value


def ensure_same_host(url, base_url):
    """Plans may only navigate within the application under test."""
    if not base_url:
        return
    base = urlparse(base_url)
    target = urlparse(url)
    if base.scheme == "file" or target.scheme == "file":
        if base.scheme == target.scheme:
            return
    elif (target.scheme, target.netloc.lower()) == (base.scheme, base.netloc.lower()):
        return
    raise ValueError(f"BLOCKED_NAVIGATION: '{url}' is outside the application under test")


class TestExecutor:
    def __init__(self, planner, settings, run_dir):
        self.planner = planner
        self.cfg = settings
        self.run_dir = run_dir
        self.shot_dir = os.path.join(run_dir, "screenshots")
        os.makedirs(self.shot_dir, exist_ok=True)

    # ------------------------------------------------------------------ public
    def run_all(self, testcases, on_result=None):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=self.cfg.headless)
            try:
                results = self._run_cases(browser, testcases, on_result)
            finally:
                browser.close()
        return results

    def _run_cases(self, browser, testcases, on_result):
        results = []
        if testcases:
            self._preflight(browser, testcases[0].base_url)
        for tc in testcases:
            self._reset_app_data(tc.base_url)
            context = browser.new_context(
                viewport={"width": self.cfg.viewport_width, "height": self.cfg.viewport_height}
            )
            context.set_default_timeout(self.cfg.step_timeout_ms)
            page = context.new_page()
            self._dialogs = []
            page.on("dialog", self._on_dialog)
            publish_progress("STP Execution Agent", f"{tc.id} started ({len(tc.steps)} step(s)).")
            result = self._run_testcase(page, tc)
            publish_progress("STP Execution Agent", f"{tc.id} finished: {result.status}.")
            context.close()
            results.append(result)
            if on_result:
                on_result(result)
        return results

    def _preflight(self, browser, base_url):
        """Entry check: the page under test loads, is not blank, and (optionally) shows the expected build text.

        A failure here is an environment problem, so it ends the run instead of producing a report full of
        meaningless FAIL results.
        """
        if not base_url:
            return
        context = browser.new_context(viewport={"width": self.cfg.viewport_width, "height": self.cfg.viewport_height})
        context.set_default_timeout(self.cfg.step_timeout_ms)
        try:
            page = context.new_page()
            try:
                response = page.goto(base_url, wait_until="load", timeout=self.cfg.step_timeout_ms)
                self._wait_for_page_ready(page, "pre-flight")
                snapshot = page.evaluate(SNAPSHOT_JS)
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"PREFLIGHT_FAILED: could not open {base_url}: {str(exc).splitlines()[0][:200]}") from exc
            if response is not None and response.status >= 400:
                raise ValueError(f"PREFLIGHT_FAILED: {base_url} answered HTTP {response.status}")
            if not snapshot["elements"] and not snapshot["text"].strip():
                raise ValueError(f"PREFLIGHT_FAILED: {base_url} rendered a blank page; check that the right build is served")
            wanted = [t.strip() for t in str(getattr(self.cfg, "expected_text", "") or "").split(",") if t.strip()]
            haystack = f"{snapshot['title']} {snapshot['text']}".lower()
            missing = [t for t in wanted if t.lower() not in haystack]
            if missing:
                raise ValueError(
                    f"PREFLIGHT_FAILED: {base_url} does not show the expected text {missing}; "
                    "this is probably not the build under test"
                )
        finally:
            context.close()

    def _reset_app_data(self, base_url):
        """Optional per-test reset of server-side data (STP_RESET_URL). Browser storage is already fresh per test."""
        reset_url = str(getattr(self.cfg, "reset_url", "") or "")
        if not reset_url:
            return
        url = urljoin(base_url or "", reset_url)
        ensure_same_host(url, base_url)
        method = str(getattr(self.cfg, "reset_method", "POST") or "POST").upper()
        try:
            urlopen(Request(url, method=method, data=b"" if method != "GET" else None), timeout=8).close()
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"RESET_FAILED: {method} {url} failed: {exc}") from exc

    def _on_dialog(self, dialog):
        """Native alert/confirm/prompt: remember what was shown, then accept (or dismiss per STP_DIALOG_POLICY)."""
        self._dialogs.append(dialog.message)
        if str(getattr(self.cfg, "dialog_policy", "accept")).lower() == "dismiss":
            dialog.dismiss()
        else:
            dialog.accept()

    # ----------------------------------------------------------------- testcase
    def _run_testcase(self, page, tc):
        t0 = time.time()
        result = TestResult(testcase=tc)
        history, failed, failed_status = [], False, "FAIL"
        self._dialogs = []

        for i, step in enumerate(tc.steps, 1):
            if failed:
                result.steps.append(StepResult(i, step.description, step.expected, status="SKIPPED"))
                logger.info("%s step %d skipped because an earlier step failed", tc.id, i)
                continue
            sr = self._run_step(page, tc, i, step, history)
            if step.phase == "setup" and sr.status == "FAIL":
                # The state this test needs was not reached, so nothing after it says anything about the product.
                sr.status, sr.error = "ERROR", f"Setup step did not reach the expected state: {sr.error}"
            result.steps.append(sr)
            done = "; ".join(sr.actions_run or [])[:300]
            history.append(f"Step {i} [{sr.status}]: {step.description}" + (f" -> did: {done}" if done else ""))
            if sr.status in ("FAIL", "ERROR"):
                failed = True
                failed_status = sr.status
                result.error = f"Step {i} {'errored' if sr.status == 'ERROR' else 'failed'}: {sr.error}"

        result.status = failed_status if failed else "PASS"
        result.duration_sec = time.time() - t0
        return result

    # --------------------------------------------------------------------- step
    def _run_step(self, page, tc, index, step, history):
        t0 = time.time()
        sr = StepResult(index, step.description, step.expected)
        last_error = None
        first_error = None
        use_explicit = bool(step.actions)
        failed_assertions = []  # what the previous attempt tried to verify, so a re-plan cannot quietly verify less
        already_ran = False  # the page-changing actions of this step ran; a retry may only re-check, never repeat them
        ran_plan = []
        attempts_allowed = self.cfg.max_retries + 1

        logger.info("%s step %d started | %s", tc.id, index, step.description)
        publish_progress("STP Execution Agent", f"{tc.id} step {index}: {str(step.description)[:120]}")
        attempt = 0
        while attempt < attempts_allowed:
            attempt += 1
            current_plan = None
            sr.attempts = attempt
            if attempt > 1:
                logger.warning("%s step %d retry %d | %s", tc.id, index, attempt - 1, last_error)
            try:
                if use_explicit:  # actions supplied by the plan: no LLM call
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
                    # Assertions supplied by the plan that cannot prove a styling outcome (for example only "the title
                    # text is visible" for "not highlighted in red") are re-planned on the live page, which has the
                    # real classes and colours. Never after the step's actions ran, so nothing is repeated.
                    weak_supplied = (
                        has_assertion
                        and not already_ran
                        and getattr(self.planner, "llm", None) is not None
                        and weak_style_assertion(step, normalized_actions)
                    )
                    if str(step.expected or "").strip() and (not has_assertion or weak_supplied):
                        if getattr(self.planner, "llm", None) is None:
                            raise ValueError("INVALID_PLAN: Expected outcome was provided but the plan contains no assert_* action; add an assert_* that checks the resulting state")
                        snapshot = self._snapshot(page)
                        plan = self.planner.plan(
                            step, snapshot, history, last_error,
                            call_context=f"{tc.id} step {index} attempt {attempt}",
                            case_goal=_case_goal(tc),
                            actions_already_ran=already_ran,
                            failed_assertions=failed_assertions,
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
                        case_goal=_case_goal(tc),
                        actions_already_ran=already_ran,
                        failed_assertions=failed_assertions,
                    )
                sr.approach = plan.get("reasoning", "")
                current_plan = plan
                if not already_ran:
                    sr.actions_run = []
                execution_actions = [
                    action for action in plan["actions"]
                    if not action.get("action", "").startswith("assert_")
                ]
                assertions = [
                    action for action in plan["actions"]
                    if action.get("action", "").startswith("assert_")
                ]
                if already_ran:
                    execution_actions = []  # never repeat clicks/typing that already changed the page
                logger.info(
                    "%s step %d plan received | execution_actions=%d | assertions=%d",
                    tc.id, index, len(execution_actions), len(assertions),
                )

                logger.info("%s step %d execution phase started", tc.id, index)
                self._run_actions(page, execution_actions, snapshot, tc, index, sr)
                if execution_actions:
                    already_ran = True
                    ran_plan = list(execution_actions)
                sr.plan_actions = ran_plan + assertions
                logger.info("%s step %d execution phase completed", tc.id, index)

                logger.info("%s step %d assertion phase started", tc.id, index)
                if step.expected and not assertions:
                    raise ValueError("Expected outcome was provided but the plan contains no assert_* action; add an assert_* that checks the resulting state")
                if assertions:
                    self._run_actions(page, assertions, snapshot, tc, index, sr)
                    logger.info("%s step %d assertion phase passed", tc.id, index)
                else:
                    logger.info("%s step %d assertion phase skipped | no assertions provided", tc.id, index)
                sr.status, sr.error = "PASS", ""
                logger.info("%s step %d attempt %d passed", tc.id, index, attempt)
                break
            except LLMProviderUnavailable:
                raise  # quota/outage: abort the whole run instead of marking every remaining case ERROR
            except Exception as e:  # noqa: BLE001
                message = str(e).splitlines()[0][:300] if str(e) else ""
                last_error = f"{type(e).__name__}: {message}"
                sr.status, sr.error = self._classify(e), last_error
                failed_assertions = [
                    a for a in (current_plan or {}).get("actions", [])
                    if str(a.get("action") or "").startswith("assert_")
                ] or failed_assertions
                logger.error("%s step %d attempt %d %s | %s", tc.id, index, attempt, sr.status, last_error)
                if sr.status == "FAIL":
                    # The application behaved differently from the expected result. That is the finding: re-planning
                    # would only let the model loosen the assertion until it passes.
                    break
                if "LLM_UNAVAILABLE" in last_error:
                    if first_error:
                        sr.error = f"{first_error} (planner fallback unavailable: {last_error})"
                    break
                if use_explicit:
                    # A wrong or missing selector is a plan problem, so let the planner look at the live
                    # page. A genuine assertion FAIL is a product result and is never re-planned.
                    if sr.status == "ERROR" and self.cfg.planner_fallback and self.planner.llm is not None:
                        first_error = last_error
                        use_explicit = False
                        sr.fallback_used = True
                        attempts_allowed += 1
                        logger.warning("%s step %d re-planning on the live page", tc.id, index)
                        continue
                    break

        sr.screenshot = self._screenshot(page, tc.id, index, sr.status)
        sr.duration_sec = time.time() - t0
        logger.info(
            "%s step %d finished | status=%s | attempts=%d | duration=%.2fs | screenshot=%s",
            tc.id, index, sr.status, sr.attempts, sr.duration_sec,
            os.path.basename(sr.screenshot) if sr.screenshot else "unavailable",
        )
        publish_progress("STP Execution Agent", f"{tc.id} step {index} {sr.status}.")
        return sr

    def _run_actions(self, page, actions, snapshot, tc, step_index, result):
        for action_index, action in enumerate(actions, 1):
            action_name = action.get("action", "unknown")
            logger.info(
                "%s step %d action %d/%d started | %s",
                tc.id, step_index, action_index, len(actions), action_name,
            )
            try:
                action_result = self._perform(page, action, snapshot, tc.base_url)
            except Exception as exc:  # noqa: BLE001
                exc.stp_action = action_name
                raise
            result.actions_run.append(action_result)
            logger.info(
                "%s step %d action %d/%d completed | %s",
                tc.id, step_index, action_index, len(actions), action_name,
            )

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _classify(error):
        """FAIL: the application did not behave as expected. ERROR: the step could not be carried out."""
        if isinstance(error, AssertionError):
            action = getattr(error, "stp_action", "")
            if action in LOCATOR_ASSERTIONS and "not found" in str(error).lower():
                return "ERROR"  # the selector matched nothing, which says nothing about the product
            return "FAIL"
        return "ERROR"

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

    def _locator(self, page, a):
        if a.get("element_id") is not None:
            return page.locator(f'[data-agent-id="{int(a["element_id"])}"]').first
        if a.get("selector"):
            selector = expand_dates(a["selector"])
            located = page.locator(selector)
            if self.cfg.strict_selectors:
                count = located.count()
                if count > 1:
                    raise ValueError(
                        f"AMBIGUOUS_SELECTOR: '{selector}' matches {count} elements; narrow it to one "
                        "element, for example by scoping it to the row that contains the item's title"
                    )
            return located.first
        raise ValueError(f"Action '{a.get('action')}' needs element_id or selector")

    def _existing(self, page, a, timeout):
        """Locator for an assertion. A selector that matches nothing is a blocked step (ERROR), never a product FAIL."""
        loc = self._locator(page, a)
        try:
            loc.wait_for(state="attached", timeout=timeout)
        except PWTimeout as exc:
            raise LookupError(
                f"ELEMENT_NOT_FOUND: '{a.get('selector') or a.get('element_id')}' matches no element, so the step could not be checked"
            ) from exc
        return loc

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
            ensure_same_host(url, base_url)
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
            shown = "********" if has_secret_placeholder(a.get("value", "")) else expand_dates(a.get("value", ""))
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
            expect(page.get_by_text(expand_dates(a["text"])).first).to_be_visible(timeout=t)
            return f"Wait for text '{a['text']}'"

        if act == "wait":
            page.wait_for_timeout(int(a.get("ms", 1000)))
            return f"Wait {a.get('ms', 1000)} ms"

        if act == "assert_dialog_shown":
            wanted = expand_dates(a["text"]).lower()
            shown = getattr(self, "_dialogs", [])
            if not any(wanted in message.lower() for message in shown):
                raise AssertionError(f"Expected a dialog containing '{a['text']}'; dialogs shown: {shown or 'none'}")
            return f"Verify a dialog containing '{a['text']}' was shown"

        if act == "assert_text_visible":
            expect(page.get_by_text(expand_dates(a["text"])).first).to_be_visible(timeout=t)
            return f"Verify text '{a['text']}' is visible"

        if act == "assert_text_absent":
            # "absent" means not visible to a user: text kept in a hidden element does not count as present.
            expect(page.get_by_text(expand_dates(a["text"])).locator("visible=true")).to_have_count(0, timeout=t)
            return f"Verify text '{a['text']}' is not present"

        if act in ("assert_url_contains", "assert_title_contains") and not str(a.get("value") or "").strip():
            raise ValueError(f"{act} needs a non-empty 'value'; assert on a real part of the {act.split('_')[1]} instead")

        if act == "assert_url_contains":
            expect(page).to_have_url(re.compile(re.escape(expand_dates(a["value"]))), timeout=t)
            return f"Verify URL contains '{a['value']}'"

        if act == "assert_title_contains":
            expect(page).to_have_title(re.compile(re.escape(expand_dates(a["value"])), re.I), timeout=t)
            return f"Verify page title contains '{a['value']}'"

        if act == "assert_element_visible":
            expect(self._existing(page, a, t)).to_be_visible(timeout=t)
            return f"Verify '{self._label(snapshot, a)}' is visible"

        if act == "assert_value":
            expect(self._existing(page, a, t)).to_have_value(expand_env(a["value"]), timeout=t)
            return f"Verify '{self._label(snapshot, a)}' has value '{a['value']}'"

        if act == "assert_css":
            property_name = str(a.get("property") or "").strip()
            expected_value = expand_env(str(a.get("value") or ""))
            if not property_name:
                raise ValueError("assert_css requires 'property'")
            expect(self._existing(page, a, t)).to_have_css(property_name, expected_value, timeout=t)
            return f"Verify '{self._label(snapshot, a)}' CSS {property_name} is '{expected_value}'"

        raise ValueError(f"Unknown action '{act}'")

    def _settle(self, page):
        """Give navigations / re-renders triggered by an interaction a moment to finish."""
        self._wait_for_page_ready(page, "after browser interaction")
        page.wait_for_timeout(300)
