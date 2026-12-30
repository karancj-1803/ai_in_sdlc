from __future__ import annotations

import os
from pathlib import Path

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": DEFAULT_GEMINI_MODEL,
    "anthropic": "claude-3-haiku-20240307",
    "groq": "llama-3.1-8b-instant",
}


def load_code_review_env(project_root: Path | None = None) -> None:
    """Load code-review environment variables without overriding process values."""
    if project_root is None:
        project_root = Path(__file__).resolve().parents[2]

    candidates = (
        project_root / ".env",
        Path.cwd() / ".env",
        project_root.parent / ".env",
    )

    seen: set[Path] = set()
    for env_path in candidates:
        env_path = env_path.resolve()
        if env_path in seen or not env_path.exists():
            continue
        seen.add(env_path)
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)


def get_gemini_config(api_key: str | None = None, model: str | None = None) -> tuple[str, str]:
    """Resolve explicit arguments, then the shared provider configuration."""
    load_code_review_env()

    resolved_api_key = (
        api_key
        or os.getenv("GEMINI_API_KEY")
        or ""
    )

    configured_provider = (
        os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "gemini"
    ).strip().lower()
    shared_model = os.getenv("LLM_MODEL", "").strip() if configured_provider == "gemini" else ""
    resolved_model = (
        model
        or shared_model
        or os.getenv("GEMINI_MODEL")
        or DEFAULT_GEMINI_MODEL
    )

    return resolved_api_key.strip(), resolved_model.strip()


def get_llm_config(
    api_key: str | None = None,
    model: str | None = None,
    provider: str | None = None,
) -> tuple[str, str, str]:
    """Resolve provider, API key, and model from the shared environment settings."""
    load_code_review_env()

    try:
        from app.llm.provider import get_provider, resolve_api_key, resolve_model

        provider = provider.strip().lower() if provider and provider.strip() else get_provider()
        provider = "azure" if provider in {"azure_openai", "azure-openai"} else provider
        resolved_api_key = (
            api_key.strip()
            if api_key and api_key.strip()
            else resolve_api_key(provider)
        )
        resolved_model = resolve_model(provider, model)
        return provider, resolved_api_key, resolved_model
    except (ImportError, RuntimeError):
        provider = (
            os.getenv("API_PROVIDER")
            or os.getenv("LLM_PROVIDER")
            or "gemini"
        ).strip().lower()
        provider = "azure" if provider in {"azure_openai", "azure-openai"} else provider

        key_names = {
            "openai": ("OPENAI_API_KEY",),
            "azure": ("AZURE_OPENAI_API_KEY",),
            "gemini": ("GEMINI_API_KEY",),
            "anthropic": ("ANTHROPIC_API_KEY",),
            "groq": ("GROQ_API_KEY",),
        }
        if provider not in key_names:
            raise RuntimeError(
                f"Unsupported LLM provider '{provider}'. Choose openai, azure, gemini, anthropic, or groq."
            )

        resolved_api_key = api_key.strip() if api_key and api_key.strip() else ""
        if not resolved_api_key:
            for key_name in (*key_names[provider], "API_KEY"):
                resolved_api_key = os.getenv(key_name, "").strip()
                if resolved_api_key:
                    break

        if model and model.strip():
            resolved_model = model.strip()
        elif provider == "azure":
            resolved_model = (
                os.getenv("LLM_MODEL", "").strip()
                or os.getenv("AZURE_OPENAI_DEPLOYMENT", "").strip()
                or os.getenv("AZURE_MODEL", "").strip()
            )
        else:
            resolved_model = (
                os.getenv("LLM_MODEL", "").strip()
                or os.getenv(f"{provider.upper()}_MODEL", "").strip()
                or DEFAULT_MODELS.get(provider, "")
            )

        if not resolved_model:
            raise RuntimeError(f"No model configured for provider '{provider}'.")
        return provider, resolved_api_key, resolved_model


def get_code_review_input_config() -> dict[str, str]:
    """Resolve selectable JSON/Git input settings from environment variables."""
    load_code_review_env()
    default_ticket_json = (
        Path(__file__).resolve().parents[2]
        / "examples"
        / "bug-fltr-101-git-ticket.json"
    )
    return {
        "mode": os.getenv("CODE_REVIEW_INPUT_MODE", "state").strip().lower(),
        "repository_path": os.getenv(
            "CODE_REVIEW_REPOSITORY_PATH",
            os.getenv("BASE_ROOT_DIRECTORY", ""),
        ).strip(),
        "codebase_folder": os.getenv("CODE_REVIEW_CODEBASE_FOLDER", "backend/app/agents/code_review/demo-flight-booking").strip(),
        "base_branch": os.getenv("CODE_REVIEW_BASE_BRANCH", "feat_code_review_enhancement").strip(),
        "source_branch": os.getenv("CODE_REVIEW_SOURCE_BRANCH", "BUG-FLTR-101").strip(),
        "ticket_json": os.getenv(
            "CODE_REVIEW_TICKET_JSON",
            str(default_ticket_json),
        ).strip(),
    }
