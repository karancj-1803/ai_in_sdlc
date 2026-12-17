from __future__ import annotations

import os
from pathlib import Path

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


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
