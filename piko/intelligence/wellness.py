"""Wellness reminder engine: 20-20-20 eye rest, hydration, and stretch breaks."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..config import AppConfig
from .behaviour import is_in_quiet_hours

WELLNESS_MESSAGES: dict[str, tuple[str, str, str]] = {
    "eye_rest": (
        "Chopper's 20-20-20 Check",
        "20 min of screen time! Look 20 feet away for 20 seconds to rest your eyes.",
        "chopper_heal",
    ),
    "break": (
        "Deck Break Reminder",
        "You've been grinding hard! Stand up, roll your shoulders, and stretch for 2 min.",
        "chopper_heal",
    ),
    "hydration": (
        "Sanji's Hydration Call",
        "Time to drink a full glass of water! Stay hydrated on the Grand Line.",
        "chopper_heal",
    ),
}


class WellnessEngine:
    """Tracks continuous active screen time and triggers respectful wellness reminders."""

    def __init__(self) -> None:
        self._elapsed_sec: dict[str, float] = {
            "eye_rest": 0.0,
            "break": 0.0,
            "hydration": 0.0,
        }
        self._snooze_sec: dict[str, float] = {
            "eye_rest": 0.0,
            "break": 0.0,
            "hydration": 0.0,
        }
        self._water_cups_today: int = 0
        self._breaks_today: int = 0
        self._last_day: str = datetime.now().strftime("%Y-%m-%d")

    def _roll_day_if_needed(self, now: datetime) -> None:
        day = now.strftime("%Y-%m-%d")
        if day != self._last_day:
            self._last_day = day
            self._water_cups_today = 0
            self._breaks_today = 0

    def reset(self, kind: str) -> None:
        """Reset a wellness timer and log credit when the user completes it."""
        if kind not in self._elapsed_sec:
            return
        self._elapsed_sec[kind] = 0.0
        self._snooze_sec[kind] = 0.0
        if kind == "hydration":
            self._water_cups_today += 1
        elif kind in {"break", "eye_rest"}:
            self._breaks_today += 1

    def snooze(self, kind: str, minutes: int = 10) -> None:
        """Delay a specific wellness reminder by N minutes."""
        if kind in self._snooze_sec:
            self._snooze_sec[kind] = max(60.0, minutes * 60.0)

    def tick(
        self,
        *,
        delta_sec: int,
        is_idle: bool,
        cfg: AppConfig,
        now: datetime | None = None,
    ) -> dict[str, str] | None:
        """Advance active timers by delta_sec; return a reminder payload when due."""
        now = now or datetime.now()
        self._roll_day_if_needed(now)

        if not cfg.wellness_enabled:
            return None

        if is_idle:
            # Taking a real idle break naturally resets eye rest & stretch timers
            self._elapsed_sec["eye_rest"] = 0.0
            self._elapsed_sec["break"] = 0.0
            return None

        if is_in_quiet_hours(now, cfg.quiet_hours_start, cfg.quiet_hours_end):
            return None

        thresholds = {
            "break": cfg.break_interval_min * 60.0,
            "hydration": cfg.hydration_interval_min * 60.0,
            "eye_rest": cfg.eye_rest_interval_min * 60.0,
        }

        for kind in ("break", "hydration", "eye_rest"):
            if self._snooze_sec[kind] > 0:
                self._snooze_sec[kind] = max(0.0, self._snooze_sec[kind] - delta_sec)
            else:
                self._elapsed_sec[kind] += delta_sec

        # Prioritize bigger break -> hydration -> eye rest, firing at most one per tick
        for kind in ("break", "hydration", "eye_rest"):
            if self._snooze_sec[kind] <= 0 and self._elapsed_sec[kind] >= thresholds[kind]:
                self._elapsed_sec[kind] = 0.0
                title, msg, move = WELLNESS_MESSAGES[kind]
                return {"kind": kind, "title": title, "message": msg, "move": move}

        return None

    def get_status(self, cfg: AppConfig) -> dict[str, Any]:
        """Return remaining seconds for each wellness timer plus daily counts."""
        thresholds = {
            "eye_rest": cfg.eye_rest_interval_min * 60.0,
            "break": cfg.break_interval_min * 60.0,
            "hydration": cfg.hydration_interval_min * 60.0,
        }
        return {
            "enabled": cfg.wellness_enabled,
            "water_cups_today": self._water_cups_today,
            "breaks_today": self._breaks_today,
            "timers": {
                k: {
                    "remaining_sec": max(
                        0,
                        round(
                            max(
                                self._snooze_sec[k],
                                thresholds[k] - self._elapsed_sec[k],
                            )
                        ),
                    ),
                    "interval_min": round(thresholds[k] / 60),
                }
                for k in ("eye_rest", "break", "hydration")
            },
        }
