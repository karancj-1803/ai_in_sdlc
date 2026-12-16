"""Central configuration, read from the application environment."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from app.llm.provider import get_provider, resolve_model

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_BACKEND_ROOT = _PROJECT_ROOT / "backend"
load_dotenv(_PROJECT_ROOT / ".env")
load_dotenv(_BACKEND_ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "y")


@dataclass
class Settings:
    provider: str = field(default_factory=get_provider)
    model: str = field(default_factory=lambda: resolve_model(get_provider()))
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
