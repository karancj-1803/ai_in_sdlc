from __future__ import annotations

import importlib
import json
import os
import re
import time
from typing import Any, Type
from app.runs.events import publish_current_run_event

from code_review_agent.config import get_llm_config
from pydantic import BaseModel


class LLMProviderError(RuntimeError):
    pass


# Kept as compatibility aliases for existing imports and tests.
GeminiProviderError = LLMProviderError


class LLMProvider:
    def __init__(
        self,
        api_key: str = "",
        model: str = "",
        response_schema: Type[BaseModel] | None = None,
        provider: str | None = None,
    ) -> None:
        provider_name, resolved_api_key, resolved_model = get_llm_config(
            api_key or None,
            model or None,
        )
        if provider and provider.strip():
            provider_name = provider.strip().lower()
            provider_name = "azure" if provider_name in {"azure_openai", "azure-openai"} else provider_name
        self.name = provider_name
        if not resolved_api_key:
            raise LLMProviderError(f"{provider_name.upper()} API key is required")
        self.api_key = resolved_api_key
        self.model = resolved_model
        self.response_schema = response_schema
        self.raw_response = ""
        self.raw_error = ""

    def generate(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        self.raw_response = ""
        self.raw_error = ""
        max_retries = self._int_env("CODE_REVIEW_LLM_MAX_RETRIES", 5)
        backoff = self._int_env("CODE_REVIEW_LLM_RETRY_BACKOFF_SECONDS", 3)
        max_backoff = self._int_env("CODE_REVIEW_LLM_MAX_RETRY_BACKOFF_SECONDS", 60)
        fallback = os.getenv("LLM_FALLBACK_MODEL", "").strip()
        models = [self.model] + ([fallback] if fallback and fallback != self.model else [])

        response = None
        text = ""
        usage_data: dict[str, int] = {}
        try:
            for model_index, model in enumerate(models):
                try:
                    for attempt in range(max_retries + 1):
                        try:
                            response, text, usage_data = self._generate_once(model, system_prompt, user_prompt)
                            break
                        except Exception as exc:
                            if attempt >= max_retries or not self._is_transient(exc):
                                raise
                            delay = min(backoff * (2 ** attempt), max_backoff)
                            publish_current_run_event(
                                "log",
                                {
                                    "message": (
                                        "[Code Review Agent] Model busy; "
                                        f"retrying in {delay}s"
                                    )
                                },
                            )
                            time.sleep(delay)
                    break
                except Exception as exc:
                    if model_index == len(models) - 1 or not self._is_transient(exc):
                        raise
        except Exception as exc:
            self.raw_error = str(exc)
            raise LLMProviderError(self._sanitize_error(exc)) from exc

        self.raw_response = text
        parsed = self._parse_json(text)
        usage_available = any(usage_data.values())
        return parsed, usage_data, "" if usage_available else "usage metadata unavailable"

    def _generate_once(self, model: str, system_prompt: str, user_prompt: str):
        if self.name == "gemini":
            return self._generate_gemini(model, system_prompt, user_prompt)
        if self.name == "openai":
            return self._generate_openai_compatible(model, system_prompt, user_prompt, "openai")
        if self.name == "azure":
            return self._generate_openai_compatible(model, system_prompt, user_prompt, "azure")
        if self.name == "anthropic":
            return self._generate_anthropic(model, system_prompt, user_prompt)
        if self.name == "groq":
            return self._generate_openai_compatible(model, system_prompt, user_prompt, "groq")
        raise LLMProviderError(f"Unsupported LLM provider '{self.name}'")

    def _generate_gemini(self, model: str, system_prompt: str, user_prompt: str):
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMProviderError("The google-genai package is not installed") from exc

        client = genai.Client(api_key=self.api_key)
        config_kwargs = {
            "http_options": types.HttpOptions(
                timeout=60000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
            "system_instruction": system_prompt,
            "temperature": 0.1,
            "response_mime_type": "application/json",
        }
        if self.response_schema is not None:
            config_kwargs["response_schema"] = self.response_schema
        response = client.models.generate_content(
            model=model,
            contents=user_prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )
        text = getattr(response, "text", "") or ""
        usage = getattr(response, "usage_metadata", None)
        usage_data = {
            "promptTokens": getattr(usage, "prompt_token_count", 0) if usage else 0,
            "completionTokens": getattr(usage, "candidates_token_count", 0) if usage else 0,
            "totalTokens": getattr(usage, "total_token_count", 0) if usage else 0,
        }
        return response, text, usage_data

    def _generate_openai_compatible(self, model: str, system_prompt: str, user_prompt: str, provider: str):
        try:
            openai = importlib.import_module("openai")
            if provider == "azure":
                endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
                if not endpoint:
                    raise LLMProviderError("Azure needs AZURE_OPENAI_ENDPOINT")
                client = openai.AzureOpenAI(
                    api_key=self.api_key,
                    azure_endpoint=endpoint,
                    api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01"),
                )
            elif provider == "groq":
                groq = importlib.import_module("groq")
                client = groq.Groq(api_key=self.api_key)
            else:
                client = openai.OpenAI(api_key=self.api_key)
        except ImportError as exc:
            raise LLMProviderError(f"The {provider} package is not installed") from exc

        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        text = response.choices[0].message.content or ""
        usage = getattr(response, "usage", None)
        usage_data = {
            "promptTokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
            "completionTokens": getattr(usage, "completion_tokens", 0) if usage else 0,
            "totalTokens": getattr(usage, "total_tokens", 0) if usage else 0,
        }
        return response, text, usage_data

    def _generate_anthropic(self, model: str, system_prompt: str, user_prompt: str):
        try:
            anthropic = importlib.import_module("anthropic")
            client = anthropic.Anthropic(api_key=self.api_key)
        except ImportError as exc:
            raise LLMProviderError("The anthropic package is not installed") from exc

        response = client.messages.create(
            model=model,
            max_tokens=4096,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            temperature=0.1,
        )
        content = getattr(response, "content", []) or []
        text = "".join(
            getattr(part, "text", "")
            for part in content
            if getattr(part, "type", "") == "text"
        )
        usage = getattr(response, "usage", None)
        input_tokens = getattr(usage, "input_tokens", 0) if usage else 0
        output_tokens = getattr(usage, "output_tokens", 0) if usage else 0
        usage_data = {
            "promptTokens": input_tokens,
            "completionTokens": output_tokens,
            "totalTokens": input_tokens + output_tokens,
        }
        return response, text, usage_data

    @staticmethod
    def _int_env(name: str, default: int) -> int:
        try:
            return max(0, int(os.getenv(name, str(default))))
        except ValueError:
            return default

    def _is_transient(self, exc: Exception) -> bool:
        text = str(exc).lower()
        return any(marker in text for marker in (
            "429", "503", "502", "504", "500",
            "busy", "timeout", "timed out", "rate limit", "quota",
            "unavailable", "overloaded", "resource exhausted",
        ))

    def _parse_json(self, text: str) -> dict[str, Any]:
        cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            result = json.loads(cleaned)
        except json.JSONDecodeError:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start < 0 or end <= start:
                raise LLMProviderError(f"{self.name.capitalize()} did not return valid JSON")
            try:
                result = json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError as exc:
                raise LLMProviderError(f"{self.name.capitalize()} did not return valid JSON") from exc
        if not isinstance(result, dict):
            raise LLMProviderError(f"{self.name.capitalize()} JSON response must be an object")
        return result

    def _sanitize_error(self, exc: Exception) -> str:
        text = str(exc).lower()
        label = self.name.capitalize()
        if "deadline" in text or "timeout" in text:
            return f"{label} request timed out"
        if "429" in text or "resource_exhausted" in text or "quota" in text:
            return f"{label} quota or rate limit exceeded"
        if "401" in text or "403" in text or "api key" in text:
            return f"{label} authentication or authorization failed"
        if "404" in text or "not found" in text:
            return f"{label} model or endpoint not found"
        if "400" in text:
            return f"{label} rejected the review request"
        if "503" in text or "unavailable" in text or "overloaded" in text or "server busy" in text:
            return f"{label} server busy"
        if "500" in text:
            return f"{label} provider unavailable"
        return f"{label} request failed"


# Compatibility name: existing Code Review orchestration uses GeminiProvider.
GeminiProvider = LLMProvider
