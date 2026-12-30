import datetime
import json
import os
import tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.agents.stp_preparation import agent as prep
from app.agents.stp_execution_agent.agent import executor as ex
from app.agents.stp_execution_agent.agent.config import Settings
from app.agents.stp_execution_agent.agent.models import TestCase, TestStep
from app.agents.stp_execution_agent.agent.planner import Planner
from app.agents.stp_execution_agent.execution import LazyLLM, check_application_reachable


def _case(**overrides):
    case = {
        "tc_no": "TC001",
        "precondition": "A task exists",
        "description": "Verify the task",
        "expected_result": "Task shown",
        "execution_steps": [{"phase": "test", "step": "Open the page", "expected": ""}],
    }
    case.update(overrides)
    return case


def _plan(*cases):
    return {"summary": {"title": "STP"}, "metadata": {}, "test_cases": list(cases)}


os.environ.setdefault("STP_MIN_TEST_CASES", "1")


class EnvAllowListTests(unittest.TestCase):
    @patch.dict(os.environ, {"APP_USERNAME": "tester", "JIRA_TOKEN": "secret"}, clear=True)
    def test_only_allow_listed_names_are_expanded(self):
        self.assertEqual(ex.expand_env("${APP_USERNAME}"), "tester")
        self.assertEqual(ex.expand_env("x=${JIRA_TOKEN}"), "x=${JIRA_TOKEN}")

    @patch.dict(os.environ, {"EXTRA": "v", "STP_ALLOWED_ENV": "EXTRA"}, clear=True)
    def test_extra_names_can_be_allowed(self):
        self.assertEqual(ex.expand_env("${EXTRA}"), "v")


class HostRestrictionTests(unittest.TestCase):
    def test_same_host_is_allowed(self):
        ex.ensure_same_host("http://localhost:3000/tasks", "http://localhost:3000/")

    def test_other_host_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "BLOCKED_NAVIGATION"):
            ex.ensure_same_host("https://evil.example/?t=1", "http://localhost:3000/")

    def test_other_port_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "BLOCKED_NAVIGATION"):
            ex.ensure_same_host("http://localhost:4000/", "http://localhost:3000/")

    def test_file_urls_stay_within_file_scheme(self):
        ex.ensure_same_host("file:///demo/login.html", "file:///demo/")
        with self.assertRaises(ValueError):
            ex.ensure_same_host("http://localhost/", "file:///demo/")


class ClassificationTests(unittest.TestCase):
    def _err(self, exc, action):
        exc.stp_action = action
        return exc

    def test_text_assertion_failure_is_a_product_fail(self):
        error = self._err(AssertionError("Locator expected to be visible ... element(s) not found"), "assert_text_visible")
        self.assertEqual(ex.TestExecutor._classify(error), "FAIL")

    def test_missing_selector_assertion_is_an_error(self):
        error = self._err(AssertionError("Locator expected to be visible ... element(s) not found"), "assert_element_visible")
        self.assertEqual(ex.TestExecutor._classify(error), "ERROR")

    def test_wrong_css_value_is_a_fail(self):
        error = self._err(AssertionError("Locator expected to have CSS color 'red'; Actual value: blue"), "assert_css")
        self.assertEqual(ex.TestExecutor._classify(error), "FAIL")

    def test_non_assertion_exception_is_an_error(self):
        self.assertEqual(ex.TestExecutor._classify(ValueError("bad plan")), "ERROR")


class FakeLLM:
    def __init__(self, plan):
        self.plan, self.calls = plan, 0

    def generate_json(self, system, prompt, context=""):
        self.calls += 1
        return self.plan


class ExecutorFallbackTests(unittest.TestCase):
    def _executor(self, llm, tmp):
        executor = ex.TestExecutor(Planner(llm), Settings(max_retries=1), tmp)
        executor._snapshot = lambda page: {"url": "u", "title": "t", "elements": [], "text": ""}
        executor._screenshot = lambda *a, **k: ""
        return executor

    def _run(self, performer, llm, step):
        with tempfile.TemporaryDirectory() as tmp:
            executor = self._executor(llm, tmp)
            executor._perform = performer
            tc = TestCase(id="TC1", title="t", steps=[step], base_url="http://x")
            return executor._run_step(None, tc, 1, step, [])

    def test_missing_selector_falls_back_to_planner_and_passes(self):
        def performer(page, action, snapshot, base_url):
            if action.get("selector") == "#guessed":
                raise ValueError("selector matched nothing")
            return "ok"

        llm = FakeLLM({"reasoning": "use real element", "actions": [{"action": "click", "selector": "#real"}]})
        step = TestStep(description="click it", actions=[{"action": "click", "selector": "#guessed"}])
        result = self._run(performer, llm, step)
        self.assertEqual(result.status, "PASS")
        self.assertTrue(result.fallback_used)
        self.assertEqual(llm.calls, 1)

    def test_assertion_failure_is_not_replanned(self):
        def performer(page, action, snapshot, base_url):
            error = AssertionError("expected text not visible")
            error.stp_action = action["action"]
            raise error

        llm = FakeLLM({"actions": [{"action": "assert_text_visible", "text": "anything"}]})
        step = TestStep(
            description="verify", expected="shown",
            actions=[{"action": "assert_text_visible", "text": "Overdue"}],
        )
        result = self._run(performer, llm, step)
        self.assertEqual(result.status, "FAIL")
        self.assertFalse(result.fallback_used)
        self.assertEqual(llm.calls, 0)

    def test_unavailable_planner_keeps_the_original_error(self):
        def performer(page, action, snapshot, base_url):
            raise ValueError("selector matched nothing")

        with patch("app.agents.stp_execution_agent.execution.create_llm", side_effect=RuntimeError("no key")):
            lazy = LazyLLM("gemini", "m", 0)
            step = TestStep(description="click", actions=[{"action": "click", "selector": "#a"}])
            result = self._run(performer, lazy, step)
        self.assertEqual(result.status, "ERROR")
        self.assertIn("selector matched nothing", result.error)
        self.assertIn("planner fallback unavailable", result.error)


class ReachabilityTests(unittest.TestCase):
    def test_unreachable_application_raises_clear_error(self):
        with self.assertRaisesRegex(ValueError, "not reachable"):
            check_application_reachable("http://127.0.0.1:9/", timeout_sec=1)

    def test_file_urls_are_not_probed(self):
        check_application_reachable("file:///tmp/")


class PreparationValidationTests(unittest.TestCase):
    def test_declared_setup_without_setup_step_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "phase 'setup'"):
            prep.validate_stp_data(_plan(_case(requires_setup=True)))

    def test_declared_setup_with_setup_step_is_accepted(self):
        steps = [
            {"phase": "setup", "step": "Create a task", "expected": ""},
            {"phase": "test", "step": "Open the list", "expected": ""},
        ]
        prep.validate_stp_data(_plan(_case(requires_setup=True, execution_steps=steps)))

    def test_no_setup_required_is_accepted(self):
        prep.validate_stp_data(_plan(_case(requires_setup=False)))


class PreparationContextTests(unittest.TestCase):
    def _state(self):
        return {
            "ticket_id": "DUM-7",
            "jira_raw_data": {"Summary": "Delete bug"},
            "analysis_report": {
                "issue_summary": {"reported_problem": "p"},
                "root_cause_analysis": {"likely_root_cause": "r"},
                "recommended_action": {"primary_recommendation": "x"},
            },
            "code_analysis_report": {
                "impact_analysis": {"affected_files": ["src/TaskList.jsx"], "affected_screens": ["Task list"]},
                "evidence": [{"file": "src/TaskList.jsx", "function": "remove", "snippet": '<button data-testid="delete-btn">'}],
            },
            "code_patch": {"summary": "Guard delete", "patched_files": [{"file_path": "a", "diff": "+ guard()"}]},
            "review_feedback": {"is_passed": True},
        }

    def test_requirement_carries_code_context(self):
        text = prep._build_requirement_from_state(self._state())
        self.assertIn("src/TaskList.jsx", text)
        self.assertIn('data-testid="delete-btn"', text)
        self.assertIn("+ guard()", text)
        self.assertIn("Code review passed: yes", text)

    def test_requirement_without_code_context_still_builds(self):
        state = self._state()
        for key in ("code_analysis_report", "code_patch", "review_feedback"):
            state.pop(key)
        text = prep._build_requirement_from_state(state)
        self.assertNotIn("Code context", text)

    def test_long_snippets_and_diffs_are_truncated(self):
        state = self._state()
        state["code_patch"]["patched_files"][0]["diff"] = "d" * 10000
        context = prep._extract_code_context(state)
        self.assertLessEqual(len(context["patch_diff"]), prep.MAX_DIFF_CHARS + 5)

    def test_output_path_is_named_by_ticket(self):
        self.assertEqual(prep._ticket_output_path("DUM-7").name, "DUM-7_STP.xlsx")
        self.assertEqual(prep._ticket_output_path("a/b c").name, "a_b_c_STP.xlsx")


class DatePlaceholderTests(unittest.TestCase):
    def test_named_dates(self):
        today = datetime.date.today()
        self.assertEqual(ex.expand_env("${TODAY}"), today.isoformat())
        self.assertEqual(ex.expand_env("${TODAY_YYYY_MM_DD}"), today.isoformat())
        self.assertEqual(ex.expand_env("${YESTERDAY_YYYY_MM_DD}"), (today - datetime.timedelta(days=1)).isoformat())
        self.assertEqual(ex.expand_env("${TOMORROW}"), (today + datetime.timedelta(days=1)).isoformat())

    def test_offsets(self):
        today = datetime.date.today()
        self.assertEqual(ex.expand_env("${TODAY_PLUS_30}"), (today + datetime.timedelta(days=30)).isoformat())
        self.assertEqual(ex.expand_env("${TODAY_MINUS_2}"), (today - datetime.timedelta(days=2)).isoformat())

    @patch.dict(os.environ, {"JIRA_TOKEN": "secret"}, clear=True)
    def test_unknown_names_are_not_resolved(self):
        self.assertEqual(ex.expand_env("${JIRA_TOKEN}"), "${JIRA_TOKEN}")
        self.assertEqual(ex.expand_dates("${JIRA_TOKEN} ${TODAY}"), "${JIRA_TOKEN} " + datetime.date.today().isoformat())

    def test_dates_are_not_masked_but_secrets_are(self):
        self.assertFalse(ex.has_secret_placeholder("${TODAY}"))
        self.assertTrue(ex.has_secret_placeholder("${APP_PASSWORD}"))


class _FakeLocator:
    def __init__(self, count):
        self._count = count
        self.first = "first-element"

    def count(self):
        return self._count


class _FakePage:
    def __init__(self, count):
        self._count = count

    def locator(self, selector):
        return _FakeLocator(self._count)


class StrictSelectorTests(unittest.TestCase):
    def _executor(self, strict):
        with tempfile.TemporaryDirectory() as tmp:
            return ex.TestExecutor(Planner(None), Settings(strict_selectors=strict), tmp)

    def test_selector_matching_many_elements_is_an_error(self):
        executor = self._executor(True)
        with self.assertRaisesRegex(ValueError, "AMBIGUOUS_SELECTOR"):
            executor._locator(_FakePage(3), {"action": "assert_css", "selector": ".due-date"})
        self.assertEqual(ex.TestExecutor._classify(ValueError("AMBIGUOUS_SELECTOR")), "ERROR")

    def test_dates_inside_selectors_are_expanded(self):
        seen = []

        class Page(_FakePage):
            def locator(self, selector):
                seen.append(selector)
                return super().locator(selector)

        self._executor(True)._locator(Page(1), {"selector": ".d:has-text('${YESTERDAY}')"})
        self.assertNotIn("${", seen[0])
        self.assertIn(str(datetime.date.today() - datetime.timedelta(days=1)), seen[0])

    def test_unique_selector_is_accepted(self):
        self.assertEqual(self._executor(True)._locator(_FakePage(1), {"selector": ".a"}), "first-element")

    def test_strict_mode_can_be_turned_off(self):
        self.assertEqual(self._executor(False)._locator(_FakePage(3), {"selector": ".a"}), "first-element")

    def test_ambiguous_explicit_selector_falls_back_to_planner(self):
        def performer(page, action, snapshot, base_url):
            if action.get("selector") == ".due-date":
                raise ValueError("AMBIGUOUS_SELECTOR: matches 3 elements")
            return "ok"

        llm = FakeLLM({"actions": [{"action": "click", "selector": "li:has-text('A') .due-date"}]})
        step = TestStep(description="check", actions=[{"action": "click", "selector": ".due-date"}])
        with tempfile.TemporaryDirectory() as tmp:
            executor = ex.TestExecutor(Planner(llm), Settings(max_retries=1), tmp)
            executor._snapshot = lambda page: {"url": "u", "title": "t", "elements": [], "text": ""}
            executor._screenshot = lambda *a, **k: ""
            executor._perform = performer
            tc = TestCase(id="TC1", title="t", steps=[step], base_url="http://x")
            result = executor._run_step(None, tc, 1, step, [])
        self.assertEqual(result.status, "PASS")
        self.assertTrue(result.fallback_used)


class PromptGuidanceTests(unittest.TestCase):
    def test_planner_prompt_covers_scoping_dates_and_assertions(self):
        from app.agents.stp_execution_agent.agent.planner import SYSTEM_PROMPT
        for text in ("AMBIGUOUS_SELECTOR", "${TODAY}", "Never return only actions"):
            self.assertIn(text, SYSTEM_PROMPT)

    @patch("app.agents.stp_preparation.agent._get_client")
    def test_stp_prompt_covers_seed_data_and_dates(self, mock_client):
        captured = {}

        def fake_generate(model, contents, config):
            captured["prompt"] = contents
            return SimpleNamespace(text=json.dumps(_plan(_case(requires_setup=False))))

        mock_client.return_value = SimpleNamespace(
            close=lambda: None, models=SimpleNamespace(generate_content=fake_generate)
        )
        prep.generate_stp_data("req")
        for text in ("Never state that it is empty", "${TODAY}", "exactly one element"):
            self.assertIn(text, captured["prompt"])


class UnavailableModelTests(unittest.TestCase):
    OVERLOADED = RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")

    def _client(self, side_effect):
        client = SimpleNamespace()
        client.close = lambda: None
        client.models = SimpleNamespace(generate_content=Mock(side_effect=side_effect))
        return client

    def _valid_response(self):
        data = {
            "summary": {"title": "STP"},
            "metadata": {},
            "test_cases": [_case(requires_setup=False)],
        }
        return SimpleNamespace(text=json.dumps(data))

    def test_overload_is_retryable(self):
        self.assertTrue(prep._is_retryable_stp_error(self.OVERLOADED))

    @patch.dict(os.environ, {"STP_LLM_MAX_RETRIES": "2", "STP_FALLBACK_MODEL": ""}, clear=False)
    @patch("app.agents.stp_preparation.agent.time.sleep")
    @patch("app.agents.stp_preparation.agent._get_client")
    def test_retries_until_the_model_recovers(self, mock_client, mock_sleep):
        client = self._client([self.OVERLOADED, self.OVERLOADED, self._valid_response()])
        mock_client.return_value = client
        result = prep.generate_stp_data("req")
        self.assertEqual(result["summary"]["title"], "STP")
        self.assertEqual(client.models.generate_content.call_count, 3)

    @patch.dict(os.environ, {"STP_LLM_MAX_RETRIES": "1", "STP_FALLBACK_MODEL": "backup-model"}, clear=False)
    @patch("app.agents.stp_preparation.agent.time.sleep")
    @patch("app.agents.stp_preparation.agent._get_client")
    def test_switches_to_fallback_model_after_retries(self, mock_client, mock_sleep):
        client = self._client([self.OVERLOADED, self.OVERLOADED, self._valid_response()])
        mock_client.return_value = client
        prep.generate_stp_data("req")
        models_used = [c.kwargs["model"] for c in client.models.generate_content.call_args_list]
        self.assertEqual(models_used[-1], "backup-model")
        self.assertEqual(len(models_used), 3)

    @patch.dict(os.environ, {"STP_LLM_MAX_RETRIES": "1", "STP_FALLBACK_MODEL": ""}, clear=False)
    @patch("app.agents.stp_preparation.agent.time.sleep")
    @patch("app.agents.stp_preparation.agent._get_client")
    def test_node_returns_error_state_instead_of_raising(self, mock_client, mock_sleep):
        mock_client.return_value = self._client(self.OVERLOADED)
        state = {
            "ticket_id": "DUM-7",
            "jira_raw_data": {"Summary": "s"},
            "analysis_report": {
                "issue_summary": {"reported_problem": "p"},
                "root_cause_analysis": {"likely_root_cause": "r"},
                "recommended_action": {"primary_recommendation": "x"},
            },
        }
        result = prep.run_stp_preparation(state)
        self.assertIn("high demand", result["error"])
        self.assertIsNone(result["stp_plan"])
        self.assertIsNone(result["pending_approval"])
        self.assertEqual(result["pending_retry"], "stp_preparation")
        self.assertIsNone(result["approval_next"])
        self.assertEqual(result["completed_steps"], [])


if __name__ == "__main__":
    unittest.main()


class PlanValidationTests(unittest.TestCase):
    def _plan(self, steps, **extra):
        case = {"tc_no": "TC001", "description": "d", "precondition": "p", "expected_result": "e",
                "execution_steps": steps, **extra}
        return {"summary": {"title": "T"}, "metadata": {}, "test_cases": [case]}

    def test_unresolvable_placeholder_is_rejected(self):
        steps = [{"step": "type", "data": "${TODAY_PLUS_N}"}]
        with self.assertRaisesRegex(prep.STPValidationError, "TODAY_PLUS_N"):
            prep.validate_stp_data(self._plan(steps))

    def test_known_placeholders_are_accepted(self):
        steps = [{"step": "type", "data": "${TODAY_PLUS_7} ${APP_USERNAME}"}]
        prep.validate_stp_data(self._plan(steps))

    def test_bad_actions_are_dropped_not_fatal(self):
        steps = [{"step": "check", "expected": "shown",
                  "actions": [{"action": "assert_text_visible"}]}]
        data = prep.validate_stp_data(self._plan(steps))
        self.assertIsNone(data["test_cases"][0]["execution_steps"][0]["actions"])

    def test_value_is_accepted_for_text(self):
        steps = [{"step": "check", "expected": "shown",
                  "actions": [{"action": "assert_text_visible", "value": "Hello"}]}]
        data = prep.validate_stp_data(self._plan(steps))
        self.assertEqual(data["test_cases"][0]["execution_steps"][0]["actions"][0]["text"], "Hello")

    def test_duplicate_tc_numbers_are_rejected(self):
        plan = self._plan([{"step": "x"}])
        plan["test_cases"].append(dict(plan["test_cases"][0]))
        with self.assertRaisesRegex(prep.STPValidationError, "unique"):
            prep.validate_stp_data(plan)


class MinimumCoverageTests(unittest.TestCase):
    @patch.dict(os.environ, {"STP_MIN_TEST_CASES": "3"})
    def test_thin_plan_is_rejected(self):
        plan = PlanValidationTests()._plan([{"step": "x"}])
        with self.assertRaisesRegex(prep.STPValidationError, "at least 3"):
            prep.validate_stp_data(plan)


class LockedWorkbookTests(unittest.TestCase):
    def test_locked_workbook_gets_a_new_file_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "DUM-32_STP.xlsx"
            target.write_text("x")
            with patch.object(Path, "unlink", side_effect=PermissionError("[WinError 32] in use")):
                result = prep._overwrite_output_path(target)
            self.assertNotEqual(result, target)
            self.assertTrue(result.name.startswith("DUM-32_STP_") and result.suffix == ".xlsx")

    def test_unlocked_workbook_is_replaced_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "T_STP.xlsx"
            target.write_text("x")
            self.assertEqual(prep._overwrite_output_path(target), target)
            self.assertFalse(target.exists())


class EmptyContainsValueTests(unittest.TestCase):
    def test_preparation_rejects_an_empty_title_assertion(self):
        for name in ("assert_title_contains", "assert_url_contains"):
            with self.assertRaisesRegex(ValueError, "non-empty"):
                prep.normalize_stp_action({"action": name, "value": "  "})

    def test_empty_assert_value_is_still_allowed(self):
        prep.normalize_stp_action({"action": "assert_value", "selector": "#x", "value": ""})

    def test_executor_reports_an_empty_title_check_as_error_not_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            executor = ex.TestExecutor(Planner(None), Settings(), tmp)
            with self.assertRaisesRegex(ValueError, "non-empty"):
                executor._perform(None, {"action": "assert_title_contains", "value": ""}, {}, "http://x")
        self.assertEqual(ex.TestExecutor._classify(ValueError("x")), "ERROR")


class PlannerContextTests(unittest.TestCase):
    def test_planner_prompt_carries_case_goal_and_earlier_actions(self):
        class Capturing(FakeLLM):
            def generate_json(self, system, prompt, context=""):
                self.prompt = prompt
                return super().generate_json(system, prompt, context)

        llm = Capturing({"actions": [{"action": "assert_text_visible", "text": "x"}]})
        step = TestStep(description="check it", expected="date is shown")
        snapshot = {"url": "u", "title": "t", "elements": [], "text": ""}
        Planner(llm).plan(step, snapshot, ["Step 1 [PASS]: add -> did: Fill 'Add a task' with 'Unique Title'"],
                          case_goal="Dates persist | overall expected result: saved")
        prompt = llm.prompt
        self.assertIn("Dates persist", prompt)
        self.assertIn("Unique Title", prompt)

    def test_planner_rules_demand_specific_assertions_on_the_right_record(self):
        from app.agents.stp_execution_agent.agent.planner import SYSTEM_PROMPT
        for text in ("Verify what EXPECTED actually says", "Act only on the record created by an earlier step"):
            self.assertIn(text, SYSTEM_PROMPT)


class WeakAssertionTests(unittest.TestCase):
    SNAP = {"url": "u", "title": "t", "elements": [], "text": ""}

    def test_text_only_assertion_for_a_visual_expectation_is_sent_back_once(self):
        weak = {"actions": [{"action": "assert_text_visible", "text": "Task"}]}
        strong = {"actions": [{"action": "assert_css", "selector": "li .d", "property": "color", "value": "rgb(1, 2, 3)"}]}

        class Seq(FakeLLM):
            def generate_json(self, system, prompt, context=""):
                self.calls += 1
                self.last_prompt = prompt
                return weak if self.calls == 1 else strong

        llm = Seq(None)
        plan = Planner(llm).plan(TestStep(description="s", expected="shown in red"), self.SNAP, [])
        self.assertEqual(plan, strong)
        self.assertEqual(llm.calls, 2)
        self.assertIn("TOO WEAK", llm.last_prompt)

    def test_plain_expectation_is_not_second_guessed(self):
        llm = FakeLLM({"actions": [{"action": "assert_text_visible", "text": "Task"}]})
        Planner(llm).plan(TestStep(description="s", expected="the task is listed"), self.SNAP, [])
        self.assertEqual(llm.calls, 1)

    def test_still_weak_second_answer_keeps_the_first_plan(self):
        weak = {"actions": [{"action": "assert_text_visible", "text": "Task"}]}
        llm = FakeLLM(weak)
        plan = Planner(llm).plan(TestStep(description="s", expected="shown in red"), self.SNAP, [])
        self.assertEqual(plan, weak)
        self.assertEqual(llm.calls, 2)


class RetryAfterAssertionTests(unittest.TestCase):
    def test_planner_is_told_not_to_repeat_actions_after_an_assertion_failure(self):
        class Capturing(FakeLLM):
            def generate_json(self, system, prompt, context=""):
                self.prompt = prompt
                return super().generate_json(system, prompt, context)

        llm = Capturing({"actions": [{"action": "assert_text_visible", "text": "x"}]})
        Planner(llm).plan(TestStep(description="s", expected="listed"), {"url": "u", "title": "t", "elements": [], "text": ""},
                          [], last_error="AssertionError: Locator expected to be visible")
        self.assertIn("ALREADY RAN", llm.prompt)
        self.assertIn("ONLY assert_*", llm.prompt)

    def test_a_timeout_error_may_still_plan_actions(self):
        class Capturing(FakeLLM):
            def generate_json(self, system, prompt, context=""):
                self.prompt = prompt
                return super().generate_json(system, prompt, context)

        llm = Capturing({"actions": [{"action": "click", "selector": "#a"}]})
        Planner(llm).plan(TestStep(description="s"), {"url": "u", "title": "t", "elements": [], "text": ""},
                          [], last_error="TimeoutError: Locator.fill: Timeout 10000ms exceeded.")
        self.assertNotIn("ALREADY RAN", llm.prompt)
