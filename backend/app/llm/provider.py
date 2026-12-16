"""Shared provider configuration and LangChain chat-model factory."""
from __future__ import annotations

import importlib
import os
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_PROJECT_ROOT = _BACKEND_ROOT.parent
load_dotenv(_BACKEND_ROOT / ".env")
load_dotenv(_PROJECT_ROOT / ".env")

_PROVIDER_ALIASES = {
    "azure_openai": "azure",
    "azure-openai": "azure",
}
_KEY_ENV_VARS = {
    "openai": ("OPENAI_API_KEY",),
    "azure": ("AZURE_OPENAI_API_KEY",),
    "gemini": ("GEMINI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "groq": ("GROQ_API_KEY",),
}
_DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": "gemini-3.5-flash-lite",
    "anthropic": "claude-3-haiku-20240307",
    "groq": "llama-3.1-8b-instant",
}


class LLMConfigError(RuntimeError):
    """Raised when an LLM provider cannot be configured."""


def get_provider(provider: Optional[str] = None) -> str:
    """Return a normalized provider name from an override or application settings."""
    raw = provider or os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "gemini"
    return _PROVIDER_ALIASES.get(raw.strip().lower(), raw.strip().lower())


def _require_supported_provider(provider: str) -> str:
    if provider not in _KEY_ENV_VARS:
        raise LLMConfigError(
            f"Unsupported LLM provider '{provider}'. Choose from "
            f"{', '.join(sorted(_KEY_ENV_VARS))}."
        )
    return provider


def resolve_api_key(
    provider: Optional[str] = None,
    *,
    credential_scope: str = "shared",
) -> str:
    """Resolve a provider key, isolating Code Analysis behind its own required key."""
    normalized_provider = _require_supported_provider(get_provider(provider))
    if credential_scope == "code_analysis":
        key = os.getenv("CODE_ANALYSIS_API_KEY", "").strip()
        if not key:
            raise LLMConfigError(
                "CODE_ANALYSIS_API_KEY is required for the Code Analysis Agent; "
                "it does not fall back to shared provider keys."
            )
        return key
    if credential_scope != "shared":
        raise LLMConfigError(f"Unknown LLM credential scope '{credential_scope}'.")

    for env_name in (*_KEY_ENV_VARS[normalized_provider], "API_KEY"):
        key = os.getenv(env_name, "").strip()
        if key:
            return key

    expected_names = ", ".join((*_KEY_ENV_VARS[normalized_provider], "API_KEY"))
    raise LLMConfigError(
        f"No API key configured for provider '{normalized_provider}'. Set one of: {expected_names}."
    )


def required_api_key_env_names(provider: Optional[str] = None) -> tuple[str, ...]:
    """Return the accepted shared-key environment variables for a provider."""
    normalized_provider = _require_supported_provider(get_provider(provider))
    return (*_KEY_ENV_VARS[normalized_provider], "API_KEY")


def resolve_model(
    provider: Optional[str] = None,
    model_override: Optional[str] = None,
) -> str:
    """Resolve an explicit override, the active provider's global model, then provider defaults."""
    normalized_provider = _require_supported_provider(get_provider(provider))
    if model_override and model_override.strip():
        return model_override.strip()

    global_model = (
        os.getenv("LLM_MODEL", "").strip()
        if normalized_provider == get_provider()
        else ""
    )
    if normalized_provider == "azure":
        configured = (
            global_model
            or os.getenv("AZURE_OPENAI_DEPLOYMENT", "").strip()
            or os.getenv("AZURE_MODEL", "").strip()
        )
    else:
        configured = (
            global_model
            or os.getenv(f"{normalized_provider.upper()}_MODEL", "").strip()
            or _DEFAULT_MODELS.get(normalized_provider, "")
        )
    if not configured:
        model_setting = (
            "AZURE_OPENAI_DEPLOYMENT" if normalized_provider == "azure"
            else f"{normalized_provider.upper()}_MODEL"
        )
        raise LLMConfigError(
            f"No model configured for provider '{normalized_provider}'. "
            f"Set LLM_MODEL or {model_setting}."
        )
    return configured


def build_chat_model(
    *,
    provider: Optional[str] = None,
    model_override: Optional[str] = None,
    temperature: float = 0.1,
    credential_scope: str = "shared",
    timeout: Optional[float] = None,
    max_retries: Optional[int] = None,
) -> Any:
    """Construct a LangChain chat model using the shared provider configuration."""
    normalized_provider = get_provider(provider)
    api_key = resolve_api_key(normalized_provider, credential_scope=credential_scope)
    limits: dict[str, Any] = {}
    if timeout is not None:
        limits["timeout"] = timeout
    if max_retries is not None:
        limits["max_retries"] = max_retries

    try:
        if normalized_provider == "openai":
            client = importlib.import_module("langchain_openai").ChatOpenAI
            return client(
                model=resolve_model(normalized_provider, model_override),
                temperature=temperature,
                api_key=api_key,
                **limits,
            )
        if normalized_provider == "azure":
            endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
            if not endpoint:
                raise LLMConfigError(
                    "Azure needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT."
                )
            deployment = resolve_model(normalized_provider, model_override)
            if not deployment:
                raise LLMConfigError(
                    "Azure needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT."
                )
            client = importlib.import_module("langchain_openai").AzureChatOpenAI
            return client(
                azure_deployment=deployment,
                azure_endpoint=endpoint,
                api_key=api_key,
                api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01"),
                temperature=temperature,
                **limits,
            )
        if normalized_provider == "gemini":
            client = importlib.import_module(
                "langchain_google_genai"
            ).ChatGoogleGenerativeAI
            return client(
                model=resolve_model(normalized_provider, model_override),
                temperature=temperature,
                google_api_key=api_key,
                **limits,
            )
        if normalized_provider == "anthropic":
            client = importlib.import_module("langchain_anthropic").ChatAnthropic
            return client(
                model=resolve_model(normalized_provider, model_override),
                temperature=temperature,
                api_key=api_key,
                **limits,
            )
        if normalized_provider == "groq":
            client = importlib.import_module("langchain_groq").ChatGroq
            return client(
                model=resolve_model(normalized_provider, model_override),
                temperature=temperature,
                api_key=api_key,
                **limits,
            )
    except ImportError as exc:
        raise LLMConfigError(
            f"Missing package for provider '{normalized_provider}': {exc}"
        ) from exc

    raise LLMConfigError(f"Unsupported LLM provider '{normalized_provider}'.")


def build_provider_client(
    provider: Optional[str] = None,
    *,
    credential_scope: str = "shared",
    api_key_override: Optional[str] = None,
    **client_options: Any,
) -> Any:
    """Construct a provider SDK client for agents with provider-specific protocols."""
    normalized_provider = _require_supported_provider(get_provider(provider))
    api_key = (
        api_key_override.strip()
        if api_key_override and api_key_override.strip()
        else resolve_api_key(normalized_provider, credential_scope=credential_scope)
    )

    try:
        if normalized_provider == "gemini":
            client = importlib.import_module("google.genai")
            return client.Client(api_key=api_key, **client_options)
        if normalized_provider == "openai":
            client = importlib.import_module("openai")
            return client.OpenAI(api_key=api_key, **client_options)
        if normalized_provider == "azure":
            endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
            deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "").strip()
            if not endpoint or not deployment:
                raise LLMConfigError(
                    "Azure needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT."
                )
            client = importlib.import_module("openai")
            return client.AzureOpenAI(
                api_key=api_key,
                azure_endpoint=endpoint,
                api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01"),
                **client_options,
            )
        if normalized_provider == "anthropic":
            client = importlib.import_module("anthropic")
            return client.Anthropic(api_key=api_key, **client_options)
        if normalized_provider == "groq":
            client = importlib.import_module("groq")
            return client.Groq(api_key=api_key, **client_options)
    except ImportError as exc:
        raise LLMConfigError(
            f"Missing package for provider '{normalized_provider}': {exc}"
        ) from exc

    raise LLMConfigError(f"Unsupported LLM provider '{normalized_provider}'.")
