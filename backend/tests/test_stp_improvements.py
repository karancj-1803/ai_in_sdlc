"""Behaviour added to STP execution: unique run ids, safe retries, blocked results, pre-flight, re-run, exit criteria."""
import functools
import http.server
import tempfile
import threading
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as _p:
        _p.chromium.launch().close()
    HAVE_BROWSER = True
except Exception:  # pragma: no cover
    HAVE_BROWSER = False

from app.agents.stp_execution_agent.agent.config import Settings
from app.agents.stp_execution_agent.agent.executor import TestExecutor
from app.agents.stp_execution_agent.agent.models import StepResult, TestCase, TestResult, TestStep
from app.agents.stp_execution_agent.conversions import convert_stp_plan
from app.agents.stp_execution_agent.execution import _prepare_testcases, exit_criteria, merge_rerun
from app.agents.stp_preparation.placeholders import expand_run_id, unknown_placeholders

PAGE = """<!doctype html><title>Demo</title><body><button id="add" onclick="
const li=document.createElement('li');li.textContent='item';document.getElementById('l').appendChild(li)">Add</button>
<ul id="l"></ul></body>"""


class FakePlanner:
    llm = None

    def __init__(self, plans):
        self.plans, self.calls = list(plans), []

    def plan(self, step, snapshot, history, last_error=None, call_context="", case_goal="", actions_already_ran=False, failed_assertions=None):
        self.calls.append((last_error, actions_already_ran))
        return self.plans.pop(0)


class PlanLevelTests(unittest.TestCase):
    def test_run_id_is_expanded_everywhere_and_is_a_valid_placeholder(self):
        value = {"step": "Add ${RUN_ID}", "actions": [{"action": "fill", "value": "T-${RUN_ID}"}]}
        self.assertEqual(expand_run_id(value, "ab12")["actions"][0]["value"], "T-ab12")
        self.assertEqual(unknown_placeholders(value), [])

    def test_priority_and_trace_come_from_the_plan(self):
        _, cases = convert_stp_plan({"test_cases": [{
            "tc_no": "TC1", "description": "d", "expected_result": "e", "execution_steps": ["x"],
            "priority": "Critical", "brs": "BR-1", "trs": "TR-9"}]})
        self.assertEqual(cases[0].priority, "critical")
        self.assertEqual(cases[0].trace, {"brs": "BR-1", "trs": "TR-9"})

    def test_every_case_starts_with_a_deterministic_goto(self):
        case = TestCase(id="TC1", title="t", steps=[TestStep(description="do")])
        _prepare_testcases([case], "http://x/", "r1")
        self.assertEqual(case.steps[0].actions, [{"action": "goto", "url": "http://x/"}])
        _prepare_testcases([case], "http://x/", "r1")  # already has a goto: nothing more is added
        self.assertEqual(len(case.steps), 2)

    def test_exit_criteria_blocks_on_a_failed_critical_case(self):
        def result(tc_id, status, priority):
            return TestResult(testcase=TestCase(id=tc_id, title="", steps=[], priority=priority), status=status)
        gate = exit_criteria([result("A", "PASS", "low"), result("B", "FAIL", "critical")], 50)
        self.assertFalse(gate["met"])
        self.assertEqual(gate["blocking_cases"], ["B"])
        self.assertTrue(exit_criteria([result("A", "PASS", "high")], 100)["met"])

    def test_rerun_merges_earlier_passes_with_the_new_results(self):
        kept = [{"id": "A", "status": "PASS", "priority": "high"}]
        rerun = {"test_results": [{"id": "B", "status": "PASS", "priority": "high"}]}
        merged = merge_rerun(kept, rerun, ["A", "B"], 100)
        self.assertEqual(merged["total_tests"], 2)
        self.assertEqual(merged["overall_status"], "PASSED")
        self.assertTrue(merged["exit_criteria"]["met"])


@unittest.skipUnless(HAVE_BROWSER, "Chromium is not installed")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        (Path(cls.tmp.name) / "index.html").write_text(PAGE, encoding="utf-8")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=cls.tmp.name)
        handler.log_message = lambda *args, **kwargs: None
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/index.html"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def settings(self, **kw):
        s = Settings()
        s.step_timeout_ms, s.network_idle_timeout_ms, s.max_retries = 1500, 300, 2
        for k, v in kw.items():
            setattr(s, k, v)
        return s

    def case(self, *steps):
        return TestCase(id="TC1", title="t", steps=list(steps), base_url=self.url)

    def test_retry_never_repeats_a_click(self):
        click = {"action": "click", "selector": "#add"}
        planner = FakePlanner([
            {"reasoning": "", "actions": [click, {"action": "assert_element_visible", "selector": "#nope"}]},
            {"reasoning": "", "actions": [click, {"action": "assert_element_visible", "selector": "li"}]},
        ])
        with tempfile.TemporaryDirectory() as run_dir:
            ex = TestExecutor(planner, self.settings(), run_dir)
            step = TestStep(description="add one item", expected="an item is listed")
            go = TestStep(description="open", actions=[{"action": "goto", "url": self.url}])
            result = ex.run_all([self.case(go, step)])[0]
            self.assertEqual(result.status, "PASS", result.error)
            self.assertEqual(result.steps[1].attempts, 2)
            self.assertTrue(planner.calls[1][1])  # second plan was told the actions already ran
            page_count = sum(a.startswith("Click") for a in result.steps[1].actions_run)
            self.assertEqual(page_count, 1)  # exactly one click in total

    def test_plan_supplied_text_only_assertion_for_a_style_outcome_is_replanned(self):
        step = TestStep(
            description="add", expected="the task is not highlighted in red",
            actions=[{"action": "click", "selector": "#add"}, {"action": "assert_text_visible", "text": "Add"}],
        )
        go = TestStep(description="open", actions=[{"action": "goto", "url": self.url}])
        planner = FakePlanner([{"reasoning": "stronger", "actions": [
            {"action": "click", "selector": "#add"},
            {"action": "assert_element_visible", "selector": "li:not(.overdue)"}]}])
        planner.llm = object()  # a planner with an LLM behind it
        with tempfile.TemporaryDirectory() as run_dir:
            result = TestExecutor(planner, self.settings(), run_dir).run_all([self.case(go, step)])[0]
        self.assertEqual(result.status, "PASS", result.error)
        self.assertEqual(len(planner.calls), 1)  # the weak supplied assertion was replaced by a planned one
        self.assertTrue(any(a["action"] == "assert_element_visible" for a in result.steps[1].plan_actions))

    def test_selector_matching_nothing_is_an_error_not_a_fail(self):
        step = TestStep(description="check", expected="x",
                        actions=[{"action": "assert_element_visible", "selector": "#missing"}])
        go = TestStep(description="open", actions=[{"action": "goto", "url": self.url}])
        with tempfile.TemporaryDirectory() as run_dir:
            result = TestExecutor(FakePlanner([]), self.settings(planner_fallback=False), run_dir).run_all([self.case(go, step)])[0]
            self.assertEqual(result.status, "ERROR")
            self.assertIn("ELEMENT_NOT_FOUND", result.steps[1].error)

    def test_provider_quota_exhaustion_aborts_the_run(self):
        from app.agents.stp_execution_agent.agent.llm import LLMProviderUnavailable

        class QuotaPlanner(FakePlanner):
            def plan(self, *args, **kwargs):
                raise LLMProviderUnavailable("429 RESOURCE_EXHAUSTED")

        step = TestStep(description="needs the llm", expected="x")
        go = TestStep(description="open", actions=[{"action": "goto", "url": self.url}])
        with tempfile.TemporaryDirectory() as run_dir:
            ex = TestExecutor(QuotaPlanner([]), self.settings(), run_dir)
            with self.assertRaises(LLMProviderUnavailable):
                ex.run_all([self.case(go, step), self.case(go, step)])

    def test_preflight_stops_the_run_on_the_wrong_build(self):
        with tempfile.TemporaryDirectory() as run_dir:
            ex = TestExecutor(FakePlanner([]), self.settings(expected_text="TaskPilot"), run_dir)
            with self.assertRaisesRegex(ValueError, "PREFLIGHT_FAILED"):
                ex.run_all([self.case(TestStep(description="x"))])
            missing = self.case(TestStep(description="x"))
            missing.base_url = self.url.replace("index.html", "nope.html")
            with self.assertRaisesRegex(ValueError, "PREFLIGHT_FAILED"):
                TestExecutor(FakePlanner([]), self.settings(), run_dir).run_all([missing])


if __name__ == "__main__":
    unittest.main()
