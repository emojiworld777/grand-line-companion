"""Configuration models and defaults for Piko AI Desktop Pet."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_DATA_DIR = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "PikoPet" / "data"
    if "onedrive" in str(BASE_DIR).lower()
    else BASE_DIR / "data"
)
DATA_DIR = Path(os.environ["PIKO_DATA_DIR"]) if os.environ.get("PIKO_DATA_DIR") else _DEFAULT_DATA_DIR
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
    ollama_on_demand: bool = True
    ollama_idle_timeout_min: int = 30
    vision_model: str = "auto"
    summary_model: str = "auto"
    vision_min_interval_sec: int = 45
    pet_skin: str = "luffy"  # luffy | zoro | chopper | cat | owl | slime
    pet_name: str = "Luffy"
    pet_x: int | None = None
    pet_y: int | None = None
    dashboard_port: int = 8765
    proactive_enabled: bool = True
    proactive_cooldown_min: int = 45
    quiet_hours_start: str = "22:30"
    quiet_hours_end: str = "07:30"
    equipped_accessory: str = "auto"  # auto | none | scarf | crown | aura
    incognito_auto_stop: bool = True
    roaming_enabled: bool = True
    anime_voice: str = "luffy"  # default | luffy | zoro | chopper | sanji
    theme_style: str = "grand_line"  # grand_line | midnight
    wellness_enabled: bool = True
    break_interval_min: int = 50
    hydration_interval_min: int = 60
    eye_rest_interval_min: int = 20
    local_only_strict: bool = True
    redact_sensitive_text: bool = True
    encrypt_memories: bool = True
    capture_schedule_enabled: bool = False
    capture_schedule_start: str = "08:00"
    capture_schedule_end: str = "22:00"
    app_privacy_rules: dict[str, str] = field(default_factory=dict)  # exe -> allow|title_only|block
    productive_categories: list[str] = field(
        default_factory=lambda: ["coding", "study", "writing", "design"]
    )
    distracted_categories: list[str] = field(
        default_factory=lambda: ["entertainment", "social"]
    )
    productive_apps: list[str] = field(default_factory=list)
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
        if merged["pet_skin"] not in {"luffy", "zoro", "chopper", "cat", "owl", "slime"}:
            merged["pet_skin"] = "luffy"
        merged["proactive_cooldown_min"] = max(
            5, min(360, int(merged["proactive_cooldown_min"]))
        )
        if merged["equipped_accessory"] not in {"auto", "none", "scarf", "crown", "aura"}:
            merged["equipped_accessory"] = "auto"
        if merged["anime_voice"] not in {"default", "luffy", "zoro", "chopper", "sanji"}:
            merged["anime_voice"] = "luffy"
        if merged["theme_style"] not in {"grand_line", "midnight"}:
            merged["theme_style"] = "grand_line"
        merged["wellness_enabled"] = bool(merged["wellness_enabled"])
        merged["break_interval_min"] = max(5, min(240, int(merged["break_interval_min"])))
        merged["hydration_interval_min"] = max(10, min(240, int(merged["hydration_interval_min"])))
        merged["eye_rest_interval_min"] = max(5, min(120, int(merged["eye_rest_interval_min"])))
        merged["roaming_enabled"] = bool(merged["roaming_enabled"])
        merged["incognito_auto_stop"] = bool(merged["incognito_auto_stop"])
        merged["ollama_on_demand"] = bool(merged["ollama_on_demand"])
        merged["ollama_idle_timeout_min"] = max(1, min(240, int(merged["ollama_idle_timeout_min"])))
        merged["local_only_strict"] = bool(merged["local_only_strict"])
        merged["redact_sensitive_text"] = bool(merged["redact_sensitive_text"])
        merged["encrypt_memories"] = bool(merged["encrypt_memories"])
        merged["capture_schedule_enabled"] = bool(merged["capture_schedule_enabled"])
        raw_rules = merged.get("app_privacy_rules")
        clean_rules: dict[str, str] = {}
        if isinstance(raw_rules, dict):
            for k, v in raw_rules.items():
                mode = str(v).strip().lower()
                if mode in {"allow", "title_only", "block"} and str(k).strip():
                    clean_rules[str(k).strip().lower()] = mode
        merged["app_privacy_rules"] = clean_rules
        for list_key, fallback in (
            ("productive_categories", ["coding", "study", "writing", "design"]),
            ("distracted_categories", ["entertainment", "social"]),
            ("productive_apps", []),
        ):
            val = merged.get(list_key)
            if isinstance(val, list):
                merged[list_key] = [str(x).strip().lower() for x in val if str(x).strip()]
            else:
                merged[list_key] = list(fallback)
        return cls(**merged)


def ensure_data_dirs() -> None:
    """Create local data directories if they do not exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARIES_DIR.mkdir(parents=True, exist_ok=True)
