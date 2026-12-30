import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

SRC = Path(__file__).resolve().parents[1] / "app" / "agents" / "code_review" / "src"
sys.path.insert(0, str(SRC))

from code_review_agent.providers import gemini_provider as gp  # noqa: E402


def _ok():
    return SimpleNamespace(text='{"ok": true}', usage_metadata=None)


class CodeReviewRetryTests(unittest.TestCase):
    def _run(self, side_effect, env):
        client = SimpleNamespace(models=SimpleNamespace(generate_content=Mock(side_effect=side_effect)))
        with patch.dict(os.environ, env, clear=False), \
                patch("google.genai.Client", return_value=client), \
                patch.object(gp.time, "sleep") as sleep:
            provider = gp.GeminiProvider("key", "main-model")
            try:
                result = provider.generate("sys", "user")
            except gp.GeminiProviderError as exc:
                result = exc
        return result, client.models.generate_content, sleep

    def test_retries_a_busy_model_until_it_recovers(self):
        busy = RuntimeError("503 UNAVAILABLE high demand")
        result, call, sleep = self._run([busy, busy, _ok()], {"CODE_REVIEW_LLM_MAX_RETRIES": "3", "LLM_FALLBACK_MODEL": ""})
        self.assertEqual(result[0], {"ok": True})
        self.assertEqual(call.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_switches_to_backup_model_after_retries(self):
        busy = RuntimeError("503 UNAVAILABLE")
        result, call, _ = self._run([busy, busy, _ok()], {"CODE_REVIEW_LLM_MAX_RETRIES": "1", "LLM_FALLBACK_MODEL": "backup"})
        self.assertEqual(result[0], {"ok": True})
        self.assertEqual(call.call_args_list[-1].kwargs["model"], "backup")

    def test_gives_up_with_clear_error_when_still_busy(self):
        busy = RuntimeError("503 UNAVAILABLE")
        result, call, _ = self._run(busy, {"CODE_REVIEW_LLM_MAX_RETRIES": "2", "LLM_FALLBACK_MODEL": ""})
        self.assertIsInstance(result, gp.GeminiProviderError)
        self.assertIn("busy", str(result))
        self.assertEqual(call.call_count, 3)

    def test_openai_provider_uses_matching_chat_completion_api(self):
        usage = SimpleNamespace(prompt_tokens=12, completion_tokens=5, total_tokens=17)
        message = SimpleNamespace(content='{"ok": true}')
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=usage,
        )
        completions = SimpleNamespace(create=Mock(return_value=response))
        openai = SimpleNamespace(
            OpenAI=Mock(return_value=SimpleNamespace(chat=SimpleNamespace(completions=completions))),
        )
        with patch.dict(
            os.environ,
            {
                "API_PROVIDER": "openai",
                "OPENAI_API_KEY": "test-key",
                "OPENAI_MODEL": "test-model",
            },
            clear=True,
        ), patch.object(gp.importlib, "import_module", return_value=openai):
            provider = gp.LLMProvider("test-key", "test-model")
            result = provider.generate("system", "user")

        self.assertEqual(result[0], {"ok": True})
        self.assertEqual(result[1]["totalTokens"], 17)
        self.assertEqual(provider.name, "openai")

    def test_permanent_errors_are_not_retried(self):
        result, call, sleep = self._run(RuntimeError("401 api key invalid"), {"CODE_REVIEW_LLM_MAX_RETRIES": "3"})
        self.assertIsInstance(result, gp.GeminiProviderError)
        self.assertEqual(call.call_count, 1)
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
