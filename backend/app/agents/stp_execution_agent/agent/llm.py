"""LLM provider layer.

Every provider implements `generate_json(system, prompt) -> dict`, so swapping
Gemini (free) for OpenAI or Anthropic is a one-line config change
(LLM_PROVIDER=openai / anthropic).
"""
import json
import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from app.agents.llm_retry import call_with_retry, is_transient_llm_error
from app.llm.provider import build_provider_client
from app.run_events import publish_current_run_event

logger = logging.getLogger(__name__)


@dataclass
class Completion:
    text: str
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


def extract_json(text: str) -> dict:
    """Parse JSON from a model reply, tolerating code fences and stray prose."""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


class LLMClient(ABC):
    def __init__(self, model: str, min_interval_sec: float = 0.0, max_attempts: int = 2):
        self.model = model
        self.min_interval_sec = min_interval_sec
        self.max_attempts = max_attempts
        self._last_call = 0.0
        self.usage_totals = {
            "calls": 0,
            "reported_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
        }

    def _call_model(self, system: str, prompt: str, model_override=None) -> Completion:
        self._model_override = model_override  # the Gemini client uses it for the backup model
        return self._complete(system, prompt)

    @abstractmethod
    def _complete(self, system: str, prompt: str) -> Completion:
        """Return the raw reply and provider-reported token usage."""

    def generate_json(self, system: str, prompt: str, context: str = "LLM request") -> dict:
        last_err = None
        request = system + prompt
        request_chars = len(request)
        request_bytes = len(request.encode("utf-8"))
        for attempt in range(1, self.max_attempts + 1):  # attempts here are for unreadable JSON only
            wait = self.min_interval_sec - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self.usage_totals["calls"] += 1
            call_number = self.usage_totals["calls"]
            logger.info(
                "LLM call %d started | %s | model=%s | request_text_chars=%d | request_text_bytes=%d | attempt=%d/%d",
                call_number, context, self.model, request_chars, request_bytes, attempt, self.max_attempts,
            )
            completion = None
            try:
                self._last_call = time.time()
                # A busy provider is waited out (and a backup model tried) by the shared helper.
                completion = call_with_retry(lambda model: self._call_model(system, prompt, model), "STP Execution Agent")
                self._record_usage(completion)
                logger.info(
                    "LLM call %d response | %s | input_tokens=%s | output_tokens=%s | total_tokens=%s",
                    call_number, context, _format_count(completion.input_tokens),
                    _format_count(completion.output_tokens), _format_count(completion.total_tokens),
                )
                result = extract_json(completion.text)
                logger.info("LLM call %d completed | %s", call_number, context)
                return result
            except Exception as e:  # noqa: BLE001
                last_err = e
                msg = str(e).lower()
                transient = is_transient_llm_error(e)  # still busy after every retry: stop here
                bad_json = isinstance(e, json.JSONDecodeError)
                if transient or not bad_json or attempt == self.max_attempts:
                    logger.error("LLM call %d failed | %s | %s", call_number, context, str(e)[:200])
                    break
                delay = 1
                logger.warning(
                    "LLM call %d failed | %s | %s; retrying in %ds",
                    call_number, context, str(e)[:150], delay,
                )
                publish_current_run_event(
                    "log",
                    {
                        "message": (
                            "[STP Execution Agent] Response wasn't valid JSON; "
                            f"retrying in {delay}s"
                        )
                    },
                )
                time.sleep(delay)
        if last_err is not None and is_transient_llm_error(last_err):
            raise LLMProviderUnavailable(
                f"LLM call failed after retries (provider quota exhausted or still busy; run stopped): {last_err}"
            )
        raise RuntimeError(f"LLM call failed after retries: {last_err}")

    def _record_usage(self, completion: Completion):
        usage = self.usage_totals
        if completion.input_tokens is None and completion.output_tokens is None:
            return
        usage["reported_calls"] += 1
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            count = getattr(completion, key)
            if count is not None:
                usage[key] += count


class LLMProviderUnavailable(RuntimeError):
    """The provider is out of quota or stayed busy through every retry. Running more cases cannot help, so the run stops."""


def _format_count(count):
    return count if count is not None else "unavailable"


class GeminiClient(LLMClient):
    def __init__(self, model, **kw):
        super().__init__(model, **kw)
        from google.genai import types

        # 60s hard timeout so a hung request can never freeze the run
        self._client = build_provider_client(
            "gemini", http_options=types.HttpOptions(timeout=60000)
        )

    def _complete(self, system, prompt):
        from google.genai import types

        resp = self._client.models.generate_content(
            model=getattr(self, "_model_override", None) or self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        usage = resp.usage_metadata
        return Completion(
            text=resp.text or "",
            input_tokens=getattr(usage, "prompt_token_count", None),
            output_tokens=getattr(usage, "candidates_token_count", None),
            total_tokens=getattr(usage, "total_token_count", None),
        )


class OpenAICompatibleClient(LLMClient):
    provider = "openai"

    def __init__(self, model, **kw):
        super().__init__(model, **kw)
        self._client = build_provider_client(self.provider)

    def _complete(self, system, prompt):
        resp = self._client.chat.completions.create(
            model=self.model,
            temperature=0.1,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        )
        usage = resp.usage
        return Completion(
            text=resp.choices[0].message.content or "",
            input_tokens=getattr(usage, "prompt_tokens", None),
            output_tokens=getattr(usage, "completion_tokens", None),
            total_tokens=getattr(usage, "total_tokens", None),
        )


class OpenAIClient(OpenAICompatibleClient):
    provider = "openai"


class AzureClient(OpenAICompatibleClient):
    provider = "azure"


class GroqClient(OpenAICompatibleClient):
    provider = "groq"


class AnthropicClient(LLMClient):
    def __init__(self, model, **kw):
        super().__init__(model, **kw)
        self._client = build_provider_client("anthropic")

    def _complete(self, system, prompt):
        resp = self._client.messages.create(
            model=self.model,
            max_tokens=2048,
            temperature=0.1,
            system=system + "\nReply with a single JSON object only.",
            messages=[{"role": "user", "content": prompt}],
        )
        usage = resp.usage
        input_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
        total_tokens = (
            input_tokens + output_tokens
            if input_tokens is not None and output_tokens is not None
            else None
        )
        return Completion(
            text="".join(b.text for b in resp.content if getattr(b, "type", "") == "text"),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )


def create_llm(provider: str, model: str, min_interval_sec: float = 0.0) -> LLMClient:
    providers = {
        "gemini": GeminiClient,
        "openai": OpenAIClient,
        "azure": AzureClient,
        "anthropic": AnthropicClient,
        "groq": GroqClient,
    }
    if provider not in providers:
        raise ValueError(f"Unknown provider '{provider}'. Choose from {list(providers)}")
    return providers[provider](model, min_interval_sec=min_interval_sec)
