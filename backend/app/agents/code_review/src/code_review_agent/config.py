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
    """Resolve explicit provider settings, code-review settings, then generic settings."""
    load_code_review_env()

    resolved_api_key = (
        api_key
        or os.getenv("CODE_REVIEW_GEMINI_API_KEY")
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or ""
    )

    resolved_model = (
        model
        or os.getenv("CODE_REVIEW_GEMINI_MODEL")
        or os.getenv("GEMINI_MODEL")
        or os.getenv("GOOGLE_MODEL")
        or DEFAULT_GEMINI_MODEL
    )

    return resolved_api_key.strip(), resolved_model.strip()
