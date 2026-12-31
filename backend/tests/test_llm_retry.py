import os
import unittest
from unittest.mock import Mock, patch

from app.agents.code_development import agent as code_development
from app.agents.jira_analysis import agent as jira_analysis
from app.agents.stp_execution_agent.agent.llm import Completion, LLMClient
from app.llm.retry import call_with_retry, is_transient_llm_error

BUSY = RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
ENV = {"LLM_MAX_RETRIES": "3", "LLM_RETRY_BACKOFF_SECONDS": "1", "LLM_FALLBACK_MODEL": ""}


class TransientClassificationTests(unittest.TestCase):
    def test_busy_and_rate_limit_are_transient(self):
        for text in ("503 UNAVAILABLE", "429 RESOURCE_EXHAUSTED", "Request timed out", "model is overloaded"):
            self.assertTrue(is_transient_llm_error(RuntimeError(text)), text)

    def test_bad_key_and_bad_request_are_not(self):
        for text in ("401 API key not valid", "400 invalid argument", "ValidationError in output"):
            self.assertFalse(is_transient_llm_error(RuntimeError(text)), text)


@patch("app.llm.retry.time.sleep")
class CallWithRetryTests(unittest.TestCase):
    @patch.dict(os.environ, ENV)
    def test_recovers_after_busy_responses(self, sleep):
        call = Mock(side_effect=[BUSY, BUSY, "ok"])
        self.assertEqual(call_with_retry(call, "t"), "ok")
        self.assertEqual(call.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])

    @patch.dict(os.environ, {**ENV, "LLM_MAX_RETRIES": "1", "LLM_FALLBACK_MODEL": "backup-model"})
    def test_switches_to_backup_model(self, sleep):
        call = Mock(side_effect=[BUSY, BUSY, "ok"])
        self.assertEqual(call_with_retry(call, "t"), "ok")
        self.assertEqual([c.args[0] for c in call.call_args_list], [None, None, "backup-model"])

    @patch.dict(os.environ, {**ENV, "LLM_MAX_RETRIES": "2"})
    def test_gives_up_with_original_error(self, sleep):
        call = Mock(side_effect=BUSY)
        with self.assertRaises(RuntimeError):
            call_with_retry(call, "t")
        self.assertEqual(call.call_count, 3)

    @patch.dict(os.environ, ENV)
    def test_permanent_error_is_not_retried(self, sleep):
        call = Mock(side_effect=RuntimeError("401 API key not valid"))
        with self.assertRaises(RuntimeError):
            call_with_retry(call, "t")
        self.assertEqual(call.call_count, 1)
        sleep.assert_not_called()


@patch("app.llm.retry.time.sleep")
class AgentWiringTests(unittest.TestCase):
    @patch.dict(os.environ, ENV)
    def test_jira_analysis_retries_a_busy_model(self, sleep):
        with patch.object(jira_analysis, "_invoke_llm_analysis_once", side_effect=[BUSY, {"ok": 1}]) as once:
            self.assertEqual(jira_analysis._invoke_llm_analysis({}, []), {"ok": 1})
        self.assertEqual(once.call_count, 2)

    @patch.dict(os.environ, ENV)
    def test_jira_analysis_does_not_swallow_a_busy_error(self, sleep):
        # A busy structured call must reach call_with_retry, not be hidden by the old `except: pass`.
        class Model:
            def with_structured_output(self, *a, **k):
                raise BUSY

            def invoke(self, *a, **k):
                raise BUSY

        with patch.object(jira_analysis, "_build_langchain_model", return_value=Model()):
            with self.assertRaises(RuntimeError):
                jira_analysis._invoke_llm_analysis_once({"Summary": "s"}, [])

    @patch.dict(os.environ, ENV)
    def test_code_development_retries_a_busy_model(self, sleep):
        agent = code_development.CodingAgent.__new__(code_development.CodingAgent)
        with patch.object(code_development.CodingAgent, "_generate_patch_once", side_effect=[BUSY, "patch"]) as once:
            result = agent.generate_patch(ticket_id="T", target_file=None, likely_file=None, single_problem={},
                                          context_lines=[], function_block=[], patch_prompt="p")
        self.assertEqual(result, "patch")
        self.assertEqual(once.call_count, 2)


class AgentSpecificSettingsTests(unittest.TestCase):
    @patch("app.llm.retry.time.sleep")
    @patch.dict(os.environ, {"LLM_MAX_RETRIES": "5", "STP_LLM_MAX_RETRIES": "1", "LLM_FALLBACK_MODEL": "global-backup",
                             "STP_FALLBACK_MODEL": "stp-backup", "LLM_RETRY_BACKOFF_SECONDS": "1"})
    def test_agent_settings_win_over_global_ones(self, sleep):
        call = Mock(side_effect=[BUSY, BUSY, "ok"])
        self.assertEqual(call_with_retry(call, "t", prefix="STP_LLM_", fallback_env="STP_FALLBACK_MODEL"), "ok")
        self.assertEqual([c.args[0] for c in call.call_args_list], [None, None, "stp-backup"])

    @patch("app.llm.retry.time.sleep")
    @patch.dict(os.environ, {"LLM_MAX_RETRIES": "2", "LLM_FALLBACK_MODEL": "", "STP_FALLBACK_MODEL": ""}, clear=False)
    def test_global_settings_apply_when_agent_has_none(self, sleep):
        os.environ.pop("STP_LLM_MAX_RETRIES", None)
        call = Mock(side_effect=BUSY)
        with self.assertRaises(RuntimeError):
            call_with_retry(call, "t", prefix="STP_LLM_")
        self.assertEqual(call.call_count, 3)


class _FakeClient(LLMClient):
    def __init__(self, replies):
        super().__init__("main-model")
        self.replies, self.models_used = list(replies), []

    def _complete(self, system, prompt):
        self.models_used.append(getattr(self, "_model_override", None) or self.model)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Completion(text=reply, input_tokens=1, output_tokens=1, total_tokens=2)


@patch("app.llm.retry.time.sleep")
class StpExecutionClientTests(unittest.TestCase):
    @patch.dict(os.environ, {"LLM_MAX_RETRIES": "3", "LLM_RETRY_BACKOFF_SECONDS": "1", "LLM_FALLBACK_MODEL": ""})
    def test_busy_model_is_retried(self, sleep):
        client = _FakeClient([BUSY, BUSY, '{"actions": []}'])
        self.assertEqual(client.generate_json("s", "p"), {"actions": []})
        self.assertEqual(len(client.models_used), 3)

    @patch.dict(os.environ, {"LLM_MAX_RETRIES": "1", "LLM_RETRY_BACKOFF_SECONDS": "1", "LLM_FALLBACK_MODEL": "backup"})
    def test_backup_model_is_used_when_still_busy(self, sleep):
        client = _FakeClient([BUSY, BUSY, '{"ok": true}'])
        client.generate_json("s", "p")
        self.assertEqual(client.models_used, ["main-model", "main-model", "backup"])

    @patch.dict(os.environ, {"LLM_MAX_RETRIES": "1", "LLM_RETRY_BACKOFF_SECONDS": "1", "LLM_FALLBACK_MODEL": ""})
    def test_still_busy_raises_clear_error(self, sleep):
        with self.assertRaisesRegex(RuntimeError, "LLM call failed after retries"):
            _FakeClient([BUSY, BUSY]).generate_json("s", "p")

    @patch.dict(os.environ, {"LLM_MAX_RETRIES": "3", "LLM_RETRY_BACKOFF_SECONDS": "1"})
    def test_unreadable_json_gets_one_more_try(self, sleep):
        client = _FakeClient(["not json", '{"ok": 1}'])
        self.assertEqual(client.generate_json("s", "p"), {"ok": 1})


if __name__ == "__main__":
    unittest.main()
