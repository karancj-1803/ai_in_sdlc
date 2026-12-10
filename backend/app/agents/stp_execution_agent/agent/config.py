"""Central configuration, read from the application environment."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_BACKEND_ROOT = _PROJECT_ROOT / "backend"
load_dotenv(_PROJECT_ROOT / ".env")
load_dotenv(_BACKEND_ROOT / ".env")

DEFAULT_MODELS = {
    # Free-tier friendly. Change via LLM_MODEL if Google renames/retires models.
    "gemini": "gemini-3.5-flash-lite",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-sonnet-5-5",
}


def _provider():
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider in ("google", "gemini"):
        return "gemini"
    return provider


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "y")


@dataclass
class Settings:
    provider: str = field(default_factory=_provider)
    model: str = field(default_factory=lambda: os.getenv("LLM_MODEL") or os.getenv("GOOGLE_MODEL") or "")
    min_interval_sec: float = field(default_factory=lambda: float(os.getenv("LLM_MIN_INTERVAL_SEC", "6")))
    headless: bool = field(default_factory=lambda: _bool("HEADLESS", True))
    dialog_policy: str = field(default_factory=lambda: os.getenv("STP_DIALOG_POLICY", "accept"))
    step_timeout_ms: int = field(default_factory=lambda: int(os.getenv("STEP_TIMEOUT_MS", "10000")))
    network_idle_timeout_ms: int = field(default_factory=lambda: int(os.getenv("NETWORK_IDLE_TIMEOUT_MS", "3000")))
    max_retries: int = field(default_factory=lambda: int(os.getenv("MAX_RETRIES_PER_STEP", "2")))
    viewport_width: int = field(default_factory=lambda: int(os.getenv("VIEWPORT_WIDTH", "1366")))
    viewport_height: int = field(default_factory=lambda: int(os.getenv("VIEWPORT_HEIGHT", "768")))
    strict_selectors: bool = field(default_factory=lambda: _bool("STP_STRICT_SELECTORS", True))
    planner_fallback: bool = field(default_factory=lambda: _bool("STP_ENABLE_PLANNER_FALLBACK", True))
    reset_url: str = field(default_factory=lambda: os.getenv("STP_RESET_URL", "").strip())
    reset_method: str = field(default_factory=lambda: os.getenv("STP_RESET_METHOD", "POST").strip().upper())
    expected_text: str = field(default_factory=lambda: os.getenv("STP_EXPECTED_TEXT", "").strip())
    min_pass_rate: float = field(default_factory=lambda: float(os.getenv("STP_MIN_PASS_RATE", "100")))
    output_dir: str = "output"

    def __post_init__(self):
        if not self.model:
            self.model = DEFAULT_MODELS.get(self.provider, "")
