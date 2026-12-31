"""STP preparation plans executed by the real STP execution agent against small, unrelated demo apps.

Proves the agents are not tied to one application: a login form, a searchable table and a
multi-step form, each driven only by the generic action vocabulary. No LLM is needed because
every step carries explicit actions.
"""
import functools
import http.server
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("STP_MIN_TEST_CASES", "1")

try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as _p:
        _p.chromium.launch().close()
    HAVE_BROWSER = True
except Exception:  # pragma: no cover - environment without Chromium
    HAVE_BROWSER = False

from app.agents.stp_preparation import agent as prep
from app.runs.events import run_event_context
from app.runs.store import RunStore
from app.agents.stp_execution_agent.stp_execution import run_stp_execution

FIXTURES = Path(__file__).parent / "fixtures" / "stp_apps"


def step(text, actions, expected="", phase="test"):
    return {"step": text, "expected": expected, "phase": phase, "actions": actions}


def case(tc_no, steps, **extra):
    return {"tc_no": tc_no, "description": f"{tc_no} generic", "precondition": "App is open",
            "expected_result": "as designed", "execution_steps": steps, **extra}


def plan(*cases):
    return {"summary": {"title": "Generic app suite"}, "metadata": {}, "test_cases": list(cases)}


def goto(page):
    return step("Open the app", [{"action": "goto", "url": ""}], phase="test")


@unittest.skipUnless(HAVE_BROWSER, "Chromium is not installed")
class GenericAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES))
        handler.log_message = lambda *args, **kwargs: None
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def run_plan(self, page_name, stp_plan, **env):
        prep.validate_stp_data(stp_plan)  # the plan must also be a valid preparation output
        url = f"http://127.0.0.1:{self.server.server_address[1]}/{page_name}"
        with tempfile.TemporaryDirectory() as tmp:
            values = {"STP_APPLICATION_URL": url, "STP_ARTIFACTS_DIR": tmp, "APP_USERNAME": "demo",
                      "APP_PASSWORD": "secret", "STP_ENABLE_PLANNER_FALLBACK": "false",
                      "STP_HEADLESS": "true", **env}
            with patch.dict(os.environ, values):
                result = run_stp_execution({"ticket_id": "GEN-1", "stp_plan": stp_plan})
        self.assertIsNone(result.get("error"), result.get("error"))
        return {t["id"]: t for t in result["stp_execution_report"]["test_results"]}

    def test_each_browser_step_reaches_the_run_log_while_it_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            store = RunStore(Path(folder) / "runs.sqlite3")
            with run_event_context(store, "r"):
                self.run_plan("login.html", plan(case("TC-01", [goto("login.html")])))
            lines = [entry["message"] for entry in store.get_event_snapshot("r")[1]]

        for expected in ("TC-01 started (1 step(s)).", "TC-01 step 1: Open the app", "TC-01 step 1 PASS.",
                         "TC-01 finished: PASS."):
            self.assertIn(f"[STP Execution Agent] {expected}", lines)

    # ---- login form
    def test_login_flows(self):
        login = [{"action": "fill", "selector": "[aria-label=Username]", "value": "${APP_USERNAME}"},
                 {"action": "fill", "selector": "[aria-label=Password]", "value": "${APP_PASSWORD}"},
                 {"action": "click", "selector": "button[type=submit]"}]
        bad = [{"action": "fill", "selector": "[aria-label=Username]", "value": "demo"},
               {"action": "fill", "selector": "[aria-label=Password]", "value": "wrong"},
               {"action": "click", "selector": "button[type=submit]"}]
        results = self.run_plan("login.html", plan(
            case("TC1", [goto(1), step("Sign in", login + [{"action": "assert_text_visible", "text": "Welcome, demo"}], "welcome shown")]),
            case("TC2", [goto(1), step("Wrong password", bad + [{"action": "assert_text_visible", "text": "Invalid credentials"}], "error shown")]),
            case("TC3", [goto(1),
                         step("Sign in first", login, phase="setup"),
                         step("Sign out", [{"action": "click", "selector": "#logout"},
                                           {"action": "assert_text_visible", "text": "Signed out"}], "signed out")],
                 requires_setup=True),
        ))
        self.assertEqual({k: v["status"] for k, v in results.items()}, {"TC1": "PASS", "TC2": "PASS", "TC3": "PASS"})

    # ---- searchable table
    def test_table_flows_and_outcomes(self):
        results = self.run_plan("table.html", plan(
            case("TC1", [goto(1), step("Search", [
                {"action": "fill", "selector": "#search", "value": "An"},
                {"action": "assert_text_visible", "text": "Ann"},
                {"action": "assert_text_absent", "text": "Bob"}], "filtered")]),
            case("TC2", [goto(1), step("Filter by role and status", [
                {"action": "select_option", "selector": "#role", "value": "viewer"},
                {"action": "check", "selector": "#active"},
                {"action": "assert_text_visible", "text": "Bob"},
                {"action": "assert_text_absent", "text": "Cy"}], "viewers who are active")]),
            case("TC3", [goto(1), step("Delete one row", [
                {"action": "click", "selector": "tr:has-text('Bob') .del"},
                {"action": "assert_text_absent", "text": "Bob"}], "row removed")]),
            # a real product mismatch: must be FAIL, not ERROR
            case("TC4", [goto(1), step("Expect a user that does not exist", [
                {"action": "assert_text_visible", "text": "Zed"}], "Zed is listed")]),
            # the step cannot be carried out: must be ERROR, not FAIL
            case("TC5", [goto(1), step("Ambiguous delete button", [
                {"action": "click", "selector": ".del"},
                {"action": "assert_text_absent", "text": "Nobody"}], "something removed")]),
        ))
        status = {k: v["status"] for k, v in results.items()}
        self.assertEqual(status["TC1"], "PASS")
        self.assertEqual(status["TC2"], "PASS")
        self.assertEqual(status["TC3"], "PASS")
        self.assertEqual(status["TC4"], "FAIL")
        self.assertEqual(status["TC5"], "ERROR")

    # ---- multi-step form
    def test_wizard_validation_and_happy_path(self):
        results = self.run_plan("wizard.html", plan(
            case("TC1", [goto(1), step("Empty quantity", [
                {"action": "click", "selector": "#next1"},
                {"action": "assert_text_visible", "text": "Quantity must be positive"}], "validation shown")]),
            case("TC2", [goto(1),
                         step("Fill step 1", [
                             {"action": "fill", "selector": "#qty", "value": "3"},
                             {"action": "check", "selector": "input[value=large]"},
                             {"action": "click", "selector": "#next1"},
                             {"action": "assert_text_visible", "text": "3 x large"}], "summary shown"),
                         step("Confirm", [
                             {"action": "check", "selector": "#terms"},
                             {"action": "click", "selector": "#confirmBtn"},
                             {"action": "assert_text_visible", "text": "Order placed"}], "order placed")]),
            case("TC3", [goto(1), step("Quantity is kept", [
                {"action": "fill", "selector": "#qty", "value": "7"},
                {"action": "assert_value", "selector": "#qty", "value": "7"}], "value kept")]),
        ))
        self.assertEqual({k: v["status"] for k, v in results.items()}, {"TC1": "PASS", "TC2": "PASS", "TC3": "PASS"})

    # ---- native dialogs and content that appears after a delay
    def test_dialogs_accepted_and_asserted(self):
        results = self.run_plan("dialogs.html", plan(
            case("TC1", [goto(1), step("Remove the item", [
                {"action": "click", "selector": "#remove"},
                {"action": "assert_dialog_shown", "text": "Remove Report.pdf"},
                {"action": "assert_text_visible", "text": "Item removed"}], "confirmed and removed")]),
            case("TC2", [goto(1), step("Wrong dialog text", [
                {"action": "click", "selector": "#remove"},
                {"action": "assert_dialog_shown", "text": "Format disk"}], "other dialog")]),
        ))
        self.assertEqual(results["TC1"]["status"], "PASS")
        self.assertEqual(results["TC2"]["status"], "FAIL")

    def test_dismiss_policy_cancels_the_action(self):
        results = self.run_plan("dialogs.html", plan(
            case("TC1", [goto(1), step("Cancel the removal", [
                {"action": "click", "selector": "#remove"},
                {"action": "assert_text_visible", "text": "Removal cancelled"}], "cancelled")]),
        ), STP_DIALOG_POLICY="dismiss")
        self.assertEqual(results["TC1"]["status"], "PASS")

    def test_assertions_wait_for_delayed_content(self):
        results = self.run_plan("dialogs.html", plan(
            case("TC1", [goto(1), step("Load details", [
                {"action": "click", "selector": "#load"},
                {"action": "assert_text_visible", "text": "Details loaded"}], "details appear")]),
        ))
        self.assertEqual(results["TC1"]["status"], "PASS")

    def test_text_in_a_hidden_element_counts_as_absent(self):
        results = self.run_plan("wizard.html", plan(
            case("TC1", [goto(1), step("Order is not placed yet", [
                {"action": "assert_text_absent", "text": "Order placed"}], "not shown")]),
        ))
        self.assertEqual(results["TC1"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
