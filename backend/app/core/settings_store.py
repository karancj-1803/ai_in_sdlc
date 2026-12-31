"""Allowlisted application settings persisted in the repository's ignored .env file."""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

from dotenv import set_key

from app.core.env_config import PROJECT_ROOT


@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    group: str
    kind: str = "text"
    description: str = ""
    default: str = ""
    secret: bool = False
    choices: tuple[str, ...] = ()
    minimum: int | float | None = None
    maximum: int | float | None = None


SETTINGS: tuple[Setting, ...] = (
    Setting("JIRA_AUTH_MODE", "Jira authentication mode", "Jira", kind="select", default="basic", choices=("basic", "bearer"), description="Basic for Jira Cloud; Bearer for Jira Server/Data Center."),
    Setting("JIRA_DOMAIN", "Jira URL", "Jira", kind="url", description="Base URL of your Jira instance."),
    Setting("JIRA_EMAIL", "Jira email", "Jira", description="Account email used with basic authentication."),
    Setting("JIRA_TOKEN", "Jira API token", "Jira", kind="secret", secret=True, description="Stored locally; never returned by the settings API."),
    Setting("JIRA_FIXED_STATUS", "Closure target status", "Jira", default="Fixed"),
    Setting("RAG", "Enable Jira analysis RAG", "RAG", kind="boolean", default="false"),
    Setting("HELP_PORTAL_BASE_URL", "Help portal URL", "RAG", kind="url"),
    Setting("DETAIL_PAGE_URL", "Help portal detail page URL", "RAG", kind="url"),
    Setting("HELP_PORTAL_USERNAME", "Help portal username", "RAG"),
    Setting("HELP_PORTAL_PASSWORD", "Help portal password", "RAG", kind="secret", secret=True),
    Setting("QDRANT_URL", "Qdrant database path", "RAG"),
    Setting("QDRANT_COLLECTION_NAME", "Qdrant collection", "RAG", default="help_portal_knowledge_with_url"),
    Setting("EMBEDDING_MODEL_URL", "Embedding model path or URL", "RAG"),
    Setting("PROJECT_NAME", "Project name", "Repository and analysis"),
    Setting("GITHUB_INTEGRATION_ENABLED", "Enable GitHub integration", "GitHub", kind="boolean", default="false", description="Use per-run ticket branches and GitHub publishing for new workflow runs."),
    Setting("GITHUB_TOKEN", "GitHub personal access token", "GitHub", kind="secret", secret=True, description="Stored locally and used only for GitHub operations; never returned by the settings API."),
    Setting("BASE_ROOT_DIRECTORY", "Repository directory", "Code analysis", kind="directory", description="Local repository analyzed by the Code Analysis agent."),
    Setting("CODE_ANALYSIS_ARTIFACTS_FOLDER", "Analysis artifacts folder", "Repository and analysis"),
    Setting("CODE_ANALYSIS_MAX_TURNS", "Analysis turn limit", "Repository and analysis", kind="integer", default="30", minimum=1, maximum=100),
    Setting("CODE_ANALYSIS_MAX_TOKENS", "Analysis token limit", "Repository and analysis", kind="integer", default="300000", minimum=1000, maximum=1000000),
    Setting("CODE_ANALYSIS_PROPOSE_FIX", "Allow proposed code fixes", "Repository and analysis", kind="boolean", default="true"),
    Setting("STP_APPLICATION_URL", "Application URL", "STP and browser", kind="url"),
    Setting("APP_USERNAME", "Application username", "STP and browser"),
    Setting("APP_PASSWORD", "Application password", "STP and browser", kind="secret", secret=True),
    Setting("HEADLESS", "Run browser headlessly", "STP and browser", kind="boolean", default="true"),
    Setting("STP_MIN_TEST_CASES", "Minimum test cases", "STP and browser", kind="integer", default="5", minimum=1, maximum=100),
    Setting("STP_MIN_PASS_RATE", "Minimum pass rate (%)", "STP and browser", kind="number", default="100", minimum=0, maximum=100),
    Setting("MAX_RETRIES_PER_STEP", "Browser retries per step", "STP and browser", kind="integer", default="2", minimum=0, maximum=10),
    Setting("LLM_MIN_INTERVAL_SEC", "Minimum model request interval (seconds)", "STP and browser", kind="number", default="6", minimum=0, maximum=300),
    Setting("STEP_TIMEOUT_MS", "Browser step timeout (ms)", "STP and browser", kind="integer", default="10000", minimum=1000, maximum=300000),
    Setting("NETWORK_IDLE_TIMEOUT_MS", "Network idle timeout (ms)", "STP and browser", kind="integer", default="3000", minimum=0, maximum=120000),
    Setting("VIEWPORT_WIDTH", "Browser viewport width", "STP and browser", kind="integer", default="1366", minimum=320, maximum=7680),
    Setting("VIEWPORT_HEIGHT", "Browser viewport height", "STP and browser", kind="integer", default="768", minimum=240, maximum=4320),
    Setting("LLM_MAX_RETRIES", "Shared retry count", "Retry behavior", kind="integer", default="5", minimum=0, maximum=10),
    Setting("LLM_RETRY_BACKOFF_SECONDS", "Shared initial retry delay (seconds)", "Retry behavior", kind="integer", default="3", minimum=0, maximum=60),
    Setting("LLM_MAX_RETRY_BACKOFF_SECONDS", "Shared maximum retry delay (seconds)", "Retry behavior", kind="integer", default="60", minimum=1, maximum=300),
    Setting("STP_LLM_MAX_RETRIES", "STP retry count", "Retry behavior", kind="integer", default="5", minimum=0, maximum=10),
    Setting("STP_LLM_RETRY_BACKOFF_SECONDS", "STP initial retry delay (seconds)", "Retry behavior", kind="integer", default="3", minimum=0, maximum=60),
    Setting("STP_LLM_MAX_RETRY_BACKOFF_SECONDS", "STP maximum retry delay (seconds)", "Retry behavior", kind="integer", default="60", minimum=1, maximum=300),
    Setting("CODE_REVIEW_LLM_MAX_RETRIES", "Code Review retry count", "Retry behavior", kind="integer", default="5", minimum=0, maximum=10),
    Setting("CODE_REVIEW_LLM_RETRY_BACKOFF_SECONDS", "Code Review initial retry delay (seconds)", "Retry behavior", kind="integer", default="3", minimum=0, maximum=60),
    Setting("CODE_REVIEW_LLM_MAX_RETRY_BACKOFF_SECONDS", "Code Review maximum retry delay (seconds)", "Retry behavior", kind="integer", default="60", minimum=1, maximum=300),
)

SETTINGS_BY_KEY = {setting.key: setting for setting in SETTINGS}
RUN_ENV_KEYS = (
    "GITHUB_REPO_URL",
    "GITHUB_BASE_BRANCH",
    "GITHUB_BRANCH_PREFIX",
    "GITHUB_TARGET_DIRECTORY",
    "STP_PREVIEW_READY_URL",
)
_SETTINGS_LOCK = threading.RLock()
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SettingsValidationError(ValueError):
    def __init__(self, errors: Mapping[str, str]):
        self.errors = dict(errors)
        super().__init__("One or more settings are invalid.")


class SettingsStore:
    def __init__(self, env_file: Path = PROJECT_ROOT / ".env"):
        self.env_file = Path(env_file)

    def _value(self, setting: Setting) -> str:
        current = os.environ.get(setting.key)
        return setting.default if current is None or (not current and setting.default) else current

    def public_settings(self) -> dict[str, Any]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for setting in SETTINGS:
            current = self._value(setting)
            field: dict[str, Any] = {
                "key": setting.key,
                "label": setting.label,
                "kind": setting.kind,
                "description": setting.description,
                "secret": setting.secret,
                "configured": bool(current),
            }
            if setting.secret:
                field["value"] = None
            elif setting.kind == "boolean":
                field["value"] = current.strip().lower() in {"1", "true", "yes", "on"}
            else:
                field["value"] = current
            if setting.choices:
                field["choices"] = list(setting.choices)
            if setting.minimum is not None:
                field["minimum"] = setting.minimum
            if setting.maximum is not None:
                field["maximum"] = setting.maximum
            groups.setdefault(setting.group, []).append(field)
        return {
            "groups": [
                {"name": name, "settings": values}
                for name, values in groups.items()
            ]
        }

    def safe_snapshot(self) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for setting in SETTINGS:
            current = self._value(setting)
            if setting.secret:
                values[setting.key] = {"configured": bool(current)}
            elif setting.kind == "boolean":
                values[setting.key] = (
                    "true"
                    if current.strip().lower() in {"1", "true", "yes", "on"}
                    else "false"
                )
            else:
                values[setting.key] = current
        for key in RUN_ENV_KEYS:
            values[key] = os.environ.get(key, "")
        return {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "values": values,
        }

    def worker_environment(self, snapshot: Mapping[str, Any] | None) -> dict[str, str]:
        if snapshot is None:
            return {}
        snapshot_values = (snapshot or {}).get("values", {})
        environment: dict[str, str] = {}
        for setting in SETTINGS:
            if setting.secret:
                environment[setting.key] = os.environ.get(setting.key, "")
                continue
            saved_value = snapshot_values.get(setting.key, setting.default)
            if isinstance(saved_value, str):
                environment[setting.key] = saved_value
        for key in RUN_ENV_KEYS:
            saved_value = snapshot_values.get(key, "")
            if isinstance(saved_value, str):
                environment[key] = saved_value
        return environment

    def update(
        self,
        values: Mapping[str, Any],
        clear_secrets: list[str] | None = None,
    ) -> dict[str, Any]:
        errors: dict[str, str] = {}
        updates: dict[str, str] = {}
        for key, raw_value in values.items():
            setting = SETTINGS_BY_KEY.get(key)
            if setting is None:
                errors[key] = "This setting is not configurable."
                continue
            if setting.secret and (raw_value is None or raw_value == ""):
                continue
            if setting.kind == "boolean":
                if isinstance(raw_value, bool):
                    updates[key] = "true" if raw_value else "false"
                    continue
                if isinstance(raw_value, str) and raw_value.strip().lower() in {
                    "1", "true", "yes", "on", "0", "false", "no", "off"
                }:
                    updates[key] = (
                        "true"
                        if raw_value.strip().lower() in {"1", "true", "yes", "on"}
                        else "false"
                    )
                    continue
                errors[key] = "Choose enabled or disabled."
                continue
            if isinstance(raw_value, bool) or raw_value is None:
                errors[key] = "Enter a valid value."
                continue
            value = str(raw_value).strip()
            message = self._validate(setting, value)
            if message:
                errors[key] = message
            else:
                updates[key] = value.lower() if setting.choices else value

        requested_clears = clear_secrets or []
        for key in requested_clears:
            setting = SETTINGS_BY_KEY.get(key)
            if setting is None or not setting.secret:
                errors[key] = "Only allowlisted secret settings can be cleared."
        if errors:
            raise SettingsValidationError(errors)

        for key in requested_clears:
            updates[key] = ""

        with _SETTINGS_LOCK:
            for key, value in updates.items():
                self.env_file.parent.mkdir(parents=True, exist_ok=True)
                persisted, _, _ = set_key(
                    str(self.env_file), key, value, quote_mode="always"
                )
                if not persisted:
                    raise OSError(f"Could not persist setting {key}.")
                os.environ[key] = value
        return self.public_settings()

    @staticmethod
    def _validate(setting: Setting, value: str) -> str | None:
        if len(value) > 2048:
            return "Value must be 2048 characters or fewer."
        if not value:
            if setting.choices:
                return "Choose a value."
            return None

        if setting.choices and value.lower() not in setting.choices:
            return f"Choose one of: {', '.join(setting.choices)}."
        if setting.kind in {"integer", "number"}:
            try:
                number = int(value) if setting.kind == "integer" else float(value)
            except ValueError:
                return "Enter a valid number."
            if not isfinite(number):
                return "Enter a finite number."
            if setting.minimum is not None and number < setting.minimum:
                return f"Value must be at least {setting.minimum}."
            if setting.maximum is not None and number > setting.maximum:
                return f"Value must be at most {setting.maximum}."
        if setting.kind == "url":
            parsed = urlparse(value)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                return "Enter a valid http or https URL."
            if parsed.username or parsed.password:
                return "Do not include credentials in a URL."
        if setting.kind == "directory" and not Path(value).expanduser().is_dir():
            return "Choose an existing directory."
        if setting.key == "JIRA_EMAIL" and not _EMAIL_RE.fullmatch(value):
            return "Enter a valid email address."
        if setting.secret and any(ord(character) < 32 for character in value):
            return "Secret values cannot contain control characters."
        return None


settings_store = SettingsStore()
