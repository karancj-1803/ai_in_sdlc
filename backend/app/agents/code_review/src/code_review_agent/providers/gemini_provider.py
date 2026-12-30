from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Type
from app.runs.events import publish_current_run_event

from code_review_agent.config import DEFAULT_GEMINI_MODEL, get_gemini_config
from pydantic import BaseModel


class GeminiProviderError(RuntimeError):
    pass


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str = "",
        model: str = "",
        response_schema: Type[BaseModel] | None = None,
    ) -> None:
        resolved_api_key, resolved_model = get_gemini_config(api_key or None, model or None)
        if not resolved_api_key:
            raise GeminiProviderError("GEMINI_API_KEY is required")
        self.api_key = resolved_api_key
        self.model = resolved_model or DEFAULT_GEMINI_MODEL
        self.response_schema = response_schema
        self.raw_response = ""
        self.raw_error = ""

    def generate(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        self.raw_response = ""
        self.raw_error = ""
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            self.raw_error = str(exc)
            raise GeminiProviderError("The google-genai package is not installed") from exc

        max_retries = self._int_env("CODE_REVIEW_LLM_MAX_RETRIES", 5)
        backoff = self._int_env("CODE_REVIEW_LLM_RETRY_BACKOFF_SECONDS", 3)
        max_backoff = self._int_env("CODE_REVIEW_LLM_MAX_RETRY_BACKOFF_SECONDS", 60)
        fallback = os.getenv("LLM_FALLBACK_MODEL", "").strip()
        models = [self.model] + ([fallback] if fallback and fallback != self.model else [])

        response = None
        try:
            client = genai.Client(api_key=self.api_key)
            for model_index, model in enumerate(models):
                try:
                    for attempt in range(max_retries + 1):
                        try:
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
                    # Only a busy model hands over to the backup; any other error is final.
                    if model_index == len(models) - 1 or not self._is_transient(exc):
                        raise
        except GeminiProviderError:
            raise
        except Exception as exc:
            self.raw_error = str(exc)
            raise GeminiProviderError(self._sanitize_error(exc)) from exc

        text = getattr(response, "text", "") or ""
        self.raw_response = text
        parsed = self._parse_json(text)
        usage = getattr(response, "usage_metadata", None)
        usage_data = {
            "promptTokens": getattr(usage, "prompt_token_count", 0) if usage else 0,
            "completionTokens": getattr(usage, "candidates_token_count", 0) if usage else 0,
            "totalTokens": getattr(usage, "total_token_count", 0) if usage else 0,
        }
        usage_available = any(usage_data.values())
        return parsed, usage_data, "" if usage_available else "usage metadata unavailable"

    @staticmethod
    def _int_env(name: str, default: int) -> int:
        try:
            return max(0, int(os.getenv(name, str(default))))
        except ValueError:
            return default

    def _is_transient(self, exc: Exception) -> bool:
        """Busy, rate-limited, timed-out or briefly unavailable: worth waiting and trying again."""
        return self._sanitize_error(exc) in {
            "Gemini server busy",
            "Gemini request timed out",
            "Gemini quota or rate limit exceeded",
            "Gemini provider unavailable",
        }

    def _parse_json(self, text: str) -> dict[str, Any]:
        cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            result = json.loads(cleaned)
        except json.JSONDecodeError:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start < 0 or end <= start:
                raise GeminiProviderError("Gemini did not return valid JSON")
            try:
                result = json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError as exc:
                raise GeminiProviderError("Gemini did not return valid JSON") from exc
        if not isinstance(result, dict):
            raise GeminiProviderError("Gemini JSON response must be an object")
        return result

    def _sanitize_error(self, exc: Exception) -> str:
        text = str(exc).lower()
        if "deadline" in text or "timeout" in text:
            return "Gemini request timed out"
        if "429" in text or "resource_exhausted" in text or "quota" in text:
            return "Gemini quota or rate limit exceeded"
        if "401" in text or "403" in text or "api key" in text:
            return "Gemini authentication or authorization failed"
        if "404" in text or "not found" in text:
            return "Gemini model or endpoint not found"
        if "400" in text:
            return "Gemini rejected the review request"
        if "503" in text or "unavailable" in text or "overloaded" in text or "server busy" in text:
            return "Gemini server busy"
        if "500" in text:
            return "Gemini provider unavailable"
        return "Gemini request failed"
