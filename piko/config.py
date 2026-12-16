"""Configuration models and defaults for Piko AI Desktop Pet."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
SUMMARIES_DIR = DATA_DIR / "summaries"
DB_PATH = DATA_DIR / "piko.db"

DEFAULT_PRIVACY_KEYWORDS = [
    "1password",
    "bitwarden",
    "keepass",
    "lastpass",
    "dashlane",
    "incognito",
    "inprivate",
    "private browsing",
    "private window",
    "new private tab",
    "(private)",
    "tor browser",
    "fire window",
    "password",
    "passkey",
    "authenticator",
    "banking",
    "netbanking",
    "secret",
    ".env",
]

DEFAULT_PRIVACY_PROCESSES = [
    "1password.exe",
    "bitwarden.exe",
    "keepass.exe",
    "keepassxc.exe",
]


@dataclass
class AppConfig:
    """Persistent user settings for capture, privacy, Ollama AI, and pet UI."""

    capture_interval_sec: int = 5
    idle_threshold_sec: int = 120
    diff_threshold: float = 0.025
    force_keyframe_interval_sec: int = 60
    retention_mode: str = "delete_after_summary"  # delete_after_summary | keep_24h | keep_7d
    max_storage_mb: int = 500
    eod_summary_time: str = "21:30"
    ollama_url: str = "http://127.0.0.1:11434"
    vision_model: str = "auto"
    summary_model: str = "auto"
    vision_min_interval_sec: int = 45
    pet_skin: str = "cat"  # cat | owl | slime
    pet_name: str = "Piko"
    pet_x: int | None = None
    pet_y: int | None = None
    dashboard_port: int = 8765
    proactive_enabled: bool = True
    proactive_cooldown_min: int = 45
    quiet_hours_start: str = "22:30"
    quiet_hours_end: str = "07:30"
    equipped_accessory: str = "auto"  # auto | none | scarf | crown | aura
    incognito_auto_stop: bool = True
    privacy_keywords: list[str] = field(
        default_factory=lambda: list(DEFAULT_PRIVACY_KEYWORDS)
    )
    privacy_processes: list[str] = field(
        default_factory=lambda: list(DEFAULT_PRIVACY_PROCESSES)
    )

    def to_json(self) -> str:
        """Serialize configuration to a JSON string."""
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_dict(cls, raw: dict) -> AppConfig:
        """Construct an AppConfig from a partial dictionary, ignoring unknown keys."""
        defaults = asdict(cls())
        merged = {k: raw[k] if k in raw else v for k, v in defaults.items()}
        merged["capture_interval_sec"] = max(2, int(merged["capture_interval_sec"]))
        merged["idle_threshold_sec"] = max(15, int(merged["idle_threshold_sec"]))
        merged["diff_threshold"] = max(0.002, min(0.5, float(merged["diff_threshold"])))
        merged["force_keyframe_interval_sec"] = max(
            10, int(merged["force_keyframe_interval_sec"])
        )
        merged["vision_min_interval_sec"] = max(
            5, int(merged["vision_min_interval_sec"])
        )
        merged["max_storage_mb"] = max(50, int(merged["max_storage_mb"]))
        if merged["retention_mode"] not in {"delete_after_summary", "keep_24h", "keep_7d"}:
            merged["retention_mode"] = "delete_after_summary"
        if merged["pet_skin"] not in {"cat", "owl", "slime"}:
            merged["pet_skin"] = "cat"
        merged["proactive_cooldown_min"] = max(
            5, min(360, int(merged["proactive_cooldown_min"]))
        )
        if merged["equipped_accessory"] not in {"auto", "none", "scarf", "crown", "aura"}:
            merged["equipped_accessory"] = "auto"
        merged["incognito_auto_stop"] = bool(merged["incognito_auto_stop"])
        return cls(**merged)


def ensure_data_dirs() -> None:
    """Create local data directories if they do not exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARIES_DIR.mkdir(parents=True, exist_ok=True)
