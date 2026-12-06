"""Provider-agnostic LangChain chat-model factory.

Unlike the original, nothing is swallowed: a missing key, model name, or package
raises LLMConfigError with an actionable message, which the agent logs and
reports in the output instead of silently degrading.

Environment:
    API_PROVIDER / LLM_PROVIDER   openai | azure | google | anthropic   (default google)
    <PROVIDER>_API_KEY or API_KEY
    LLM_MODEL or <PROVIDER>_MODEL (REQUIRED; no stale hard-coded default)
    Azure also needs AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_DEPLOYMENT.
"""
from __future__ import annotations

import os
from typing import Any, Optional

from dotenv import load_dotenv
load_dotenv()


class LLMConfigError(RuntimeError):
    pass


def get_provider() -> str:
    raw = (os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "google").strip().lower()
    return {"gemini": "google", "azure_openai": "azure", "azure-openai": "azure"}.get(raw, raw)


def _key(provider: str) -> str:
    names = {"openai": ["OPENAI_API_KEY"], "azure": ["AZURE_OPENAI_API_KEY"],
             "google": ["GOOGLE_API_KEY", "GEMINI_API_KEY"], "anthropic": ["ANTHROPIC_API_KEY"]}
    api_key_names = names.get(provider, []) + ["API_KEY"]
    for name in api_key_names:
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    raise LLMConfigError(f"No API key for provider '{provider}'. Set {names.get(provider, ['API_KEY'])[0]} or API_KEY.")


def _model(provider: str) -> str:
    value = (os.getenv(f"{provider.upper()}_MODEL") or os.getenv("LLM_MODEL") or "").strip()
    if not value:
        raise LLMConfigError(f"No model configured. Set {provider.upper()}_MODEL or LLM_MODEL to a currently available model name.")
    return value


def build_llm(temperature: float = 0.1) -> Any:
    provider = get_provider()
    key = _key(provider)
    # Bounded waiting and retries: a stuck or rate-limited call must end the run.
    limits = {"timeout": 120, "max_retries": 3}
    try:
        if provider == "openai":
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(model=_model(provider), temperature=temperature, api_key=key, **limits)
        if provider == "azure":
            from langchain_openai import AzureChatOpenAI
            endpoint, deployment = os.getenv("AZURE_OPENAI_ENDPOINT"), os.getenv("AZURE_OPENAI_DEPLOYMENT")
            if not endpoint or not deployment:
                raise LLMConfigError("Azure needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT.")
            return AzureChatOpenAI(azure_deployment=deployment, azure_endpoint=endpoint, api_key=key,
                                   api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01"),
                                   temperature=temperature, **limits)
        if provider == "google":
            from langchain_google_genai import ChatGoogleGenerativeAI
            return ChatGoogleGenerativeAI(model=_model(provider), temperature=temperature,
                                          google_api_key=key, **limits)
        if provider == "anthropic":
            from langchain_anthropic import ChatAnthropic
            return ChatAnthropic(model=_model(provider), temperature=temperature, api_key=key, **limits)
    except ImportError as exc:
        raise LLMConfigError(f"Missing package for provider '{provider}': {exc}") from exc
    raise LLMConfigError(f"Unsupported provider '{provider}'.")


def response_text(response: Any) -> str:
    content = getattr(response, "content", response)
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content or "")
