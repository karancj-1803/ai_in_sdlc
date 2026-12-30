"""Typed readers for tuning settings kept in the application .env.

Every reader returns the given default when the variable is unset, blank or invalid, so an
untouched .env keeps the behaviour the code had before the setting existed.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def env_str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def env_int(name: str, default: int, minimum: int | None = None) -> int:
    try:
        value = int(env_str(name, str(default)))
    except ValueError:
        return default
    return default if minimum is not None and value < minimum else value


def env_float(name: str, default: float, minimum: float | None = None) -> float:
    try:
        value = float(env_str(name, str(default)))
    except ValueError:
        return default
    return default if minimum is not None and value < minimum else value


def env_bool(name: str, default: bool) -> bool:
    value = env_str(name, "").lower()
    if value in ("1", "true", "yes", "y", "on"):
        return True
    if value in ("0", "false", "no", "n", "off"):
        return False
    return default


def env_path(name: str, default: Path) -> Path:
    value = env_str(name, "")
    if not value:
        return default

    path = Path(value.replace("\\", "/")).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def env_model_reference(name: str, default: str | Path) -> str:
    value = env_str(name, "")
    if not value:
        return str(default)

    normalized_value = value.replace("\\", "/")
    path = Path(normalized_value).expanduser()
    if path.is_absolute():
        return str(path.resolve())

    project_relative_path = (PROJECT_ROOT / path).resolve()
    if project_relative_path.exists() or normalized_value.startswith(
        ("backend/", "./", "../")
    ):
        return str(project_relative_path)
    return value
