"""Phase 2: Proactive AI Companion — context-aware nudges, silence detection & adaptive feedback learning."""

from __future__ import annotations

import json
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from ..config import AppConfig
from ..db import ActivityDB
from .behaviour import is_in_quiet_hours

TRIGGER_TYPES = (
    "rapid_switching",
    "coding_session",
    "unfinished_task",
    "repetitive_workflow",
)

SETTINGS_KEY = "proactive_learning_state"


@dataclass
class ProactiveSignal:
    """One actionable companion nudge ready for the UI or floating pet bubble."""

    trigger: str
    title: str
    message: str
    suggested_action: str  # summarize_progress | view_todos | suggest_automation | focus_reset
    confidence: float
    created_at: str
    move: str = "gum_gum_focus"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _default_trigger_state() -> dict[str, dict[str, Any]]:
    return {
        t: {
            "weight": 1.0,
            "shown": 0,
            "accepted": 0,
            "dismissed": 0,
            "last_shown_at": "",
            "muted_until": "",
        }
        for t in TRIGGER_TYPES
    }


class ProactiveEngine:
    """Detects workflow patterns and learns when to speak up vs. stay silent."""

    def __init__(self, db: ActivityDB) -> None:
        self.db = db
        self._events: deque[tuple[datetime, str, str, str]] = deque(maxlen=240)
        self._coding_streak_sec: int = 0
        self._last_coding_signal_sec: int = 0
        self._active_signal: dict[str, Any] | None = None
        self._last_any_nudge_at: datetime | None = None
        self._silence_reason: str = "waiting for activity"
        self._state: dict[str, dict[str, Any]] = self._load_state()

    def _load_state(self) -> dict[str, dict[str, Any]]:
        raw = self._read_setting(SETTINGS_KEY)
        state = _default_trigger_state()
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k in state and isinstance(v, dict):
                    state[k].update(v)
        return state

    def _save_state(self) -> None:
        try:
            with self.db._lock:
                self.db._conn.execute(
                    """
                    INSERT INTO settings (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (SETTINGS_KEY, json.dumps(self._state)),
                )
                self.db._conn.commit()
        except Exception:
            pass

    def _read_setting(self, key: str) -> Any:
        try:
            with self.db._lock:
                row = self.db._conn.execute(
                    "SELECT value FROM settings WHERE key = ?", (key,)
                ).fetchone()
                return json.loads(row["value"]) if row else None
        except Exception:
            return None

    def observe_tick(
        self,
        *,
        app_name: str,
        window_title: str,
        category: str,
        delta_sec: int,
        is_idle: bool,
        is_private: bool,
        paused: bool,
        cfg: AppConfig,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Analyze one tracker tick and return a proactive nudge only when genuinely helpful."""
        ref = now or datetime.now()

        # Respect breaks, privacy, quiet hours, and user opt-out (silence rules)
        if not cfg.proactive_enabled:
            self._silence_reason = "proactive mode disabled"
            return None
        if paused:
            self._silence_reason = "tracking paused"
            return None
        if is_private:
            self._silence_reason = "privacy shield active (silent)"
            return None
        if is_idle:
            self._silence_reason = "taking a break / idle (notifications paused)"
            self._coding_streak_sec = 0
            return None
        if is_in_quiet_hours(ref, cfg.quiet_hours_start, cfg.quiet_hours_end):
            self._silence_reason = "quiet hours active (silent)"
            return None

        self._events.append((ref, app_name, window_title, category))
        if category == "coding":
            self._coding_streak_sec += max(0, int(delta_sec))
        elif category in {"idle", "entertainment", "social"}:
            self._coding_streak_sec = 0

        # Global cooldown between unprompted interruptions
        min_gap = timedelta(minutes=max(5, int(cfg.proactive_cooldown_min)))
        if self._last_any_nudge_at and (ref - self._last_any_nudge_at) < min_gap:
            rem_min = max(1, round((min_gap - (ref - self._last_any_nudge_at)).total_seconds() / 60))
            self._silence_reason = f"cooling down ({rem_min}m remaining)"
            return None

        candidates = self._evaluate_candidates(ref=ref, category=category)
        best = self._select_best(candidates, ref=ref, cfg=cfg)
        if not best:
            self._silence_reason = "focused / no interruption needed"
            return None

        st = self._state[best.trigger]
        st["shown"] = int(st.get("shown", 0)) + 1
        st["last_shown_at"] = ref.isoformat(timespec="seconds")
        self._save_state()

        self._last_any_nudge_at = ref
        if best.trigger == "coding_session":
            self._last_coding_signal_sec = self._coding_streak_sec
        self._active_signal = best.to_dict()
        self._silence_reason = "active nudge"
        return self._active_signal

    def _evaluate_candidates(
        self, *, ref: datetime, category: str
    ) -> list[ProactiveSignal]:
        ts_iso = ref.isoformat(timespec="seconds")
        out: list[ProactiveSignal] = []

        # 1. Rapid app switching (8+ switches inside last 5 minutes)
        win_5m = [e for e in self._events if (ref - e[0]).total_seconds() <= 300]
        switches_5m = sum(
            1 for i in range(1, len(win_5m)) if win_5m[i][1] != win_5m[i - 1][1]
        )
        if switches_5m >= 8:
            conf = min(0.95, 0.65 + (switches_5m - 8) * 0.05)
            out.append(
                ProactiveSignal(
                    trigger="rapid_switching",
                    title="Lots of app switching spotted",
                    message=(
                        f"You switched apps {switches_5m} times in the last 5 minutes. "
                        "Need help untangling something or want a 1-tab focus reset?"
                    ),
                    suggested_action="focus_reset",
                    confidence=round(conf, 2),
                    created_at=ts_iso,
                    move="haki_shield",
                )
            )

        # 2. Long coding session (30m+ streak) -> offer dev progress summary
        if (
            self._coding_streak_sec >= 1800
            and (self._coding_streak_sec - self._last_coding_signal_sec) >= 1800
        ):
            mins = round(self._coding_streak_sec / 60)
            out.append(
                ProactiveSignal(
                    trigger="coding_session",
                    title="Solid coding streak!",
                    message=(
                        f"You've been coding for ~{mins} minutes straight. "
                        "Want me to summarize your development progress so far?"
                    ),
                    suggested_action="summarize_progress",
                    confidence=0.82,
                    created_at=ts_iso,
                    move="gum_gum_focus",
                )
            )

        # 3. Repetitive workflow (A -> B -> A -> B loop >= 4 alternating transitions in 10m)
        win_10m = [e for e in self._events if (ref - e[0]).total_seconds() <= 600]
        compressed_apps: list[str] = []
        for _, app, _, _ in win_10m:
            if not compressed_apps or compressed_apps[-1] != app:
                compressed_apps.append(app)
        best_pair: tuple[str, str] | None = None
        best_loops = 0
        for i in range(len(compressed_apps) - 3):
            a, b = compressed_apps[i], compressed_apps[i + 1]
            if a == b:
                continue
            loops = 0
            j = i
            while j + 1 < len(compressed_apps) and compressed_apps[j] == a and compressed_apps[j + 1] == b:
                loops += 1
                j += 2
            if loops > best_loops:
                best_loops = loops
                best_pair = (a, b)
        if best_pair and best_loops >= 3:
            out.append(
                ProactiveSignal(
                    trigger="repetitive_workflow",
                    title="Repetitive workflow detected",
                    message=(
                        f"You cycled between {best_pair[0]} and {best_pair[1]} {best_loops} times. "
                        "Want to split-screen them or brainstorm a quick automation script?"
                    ),
                    suggested_action="suggest_automation",
                    confidence=min(0.92, 0.62 + best_loops * 0.06),
                    created_at=ts_iso,
                    move="santoryu_slash",
                )
            )

        # 4. Unfinished task reminder (when drifting in browsing/entertainment or idle return)
        if category in {"browsing", "entertainment", "other"} and len(self._events) >= 12:
            open_todos = self.db.list_todos(include_completed=False, limit=1)
            if open_todos:
                task = open_todos[0]["title"]
                out.append(
                    ProactiveSignal(
                        trigger="unfinished_task",
                        title="Unfinished quest waiting",
                        message=f"Quick reminder — still open: \"{task[:90]}\". Want to knock out the first 2 minutes?",
                        suggested_action="view_todos",
                        confidence=0.68,
                        created_at=ts_iso,
                        move="chopper_heal",
                    )
                )

        return out

    def _select_best(
        self, candidates: list[ProactiveSignal], *, ref: datetime, cfg: AppConfig
    ) -> ProactiveSignal | None:
        ranked: list[tuple[float, ProactiveSignal]] = []
        for sig in candidates:
            st = self._state.get(sig.trigger) or {}
            muted_until = str(st.get("muted_until") or "")
            if muted_until:
                try:
                    if ref < datetime.fromisoformat(muted_until):
                        continue
                except ValueError:
                    pass
            weight = float(st.get("weight", 1.0))
            eff = sig.confidence * weight
            if eff >= 0.55:
                ranked.append((eff, sig))
        if not ranked:
            return None
        ranked.sort(key=lambda x: x[0], reverse=True)
        return ranked[0][1]

    def record_feedback(
        self, trigger: str, *, helpful: bool, now: datetime | None = None
    ) -> dict[str, Any]:
        """Adapt future intervention threshold from user Helpful / Not-Now feedback."""
        ref = now or datetime.now()
        if trigger not in self._state:
            return self.get_status()
        st = self._state[trigger]
        if helpful:
            st["accepted"] = int(st.get("accepted", 0)) + 1
            st["weight"] = round(min(1.5, float(st.get("weight", 1.0)) + 0.12), 2)
            st["muted_until"] = ""
        else:
            st["dismissed"] = int(st.get("dismissed", 0)) + 1
            st["weight"] = round(max(0.2, float(st.get("weight", 1.0)) - 0.22), 2)
            mute_hours = 24 if int(st["dismissed"]) >= 3 else 2
            st["muted_until"] = (ref + timedelta(hours=mute_hours)).isoformat(timespec="seconds")
        self._active_signal = None
        self._save_state()
        return self.get_status()

    def dismiss_active(self) -> None:
        self._active_signal = None

    def get_status(self) -> dict[str, Any]:
        """Return active nudge, silence reason, coding streak, and learned weights."""
        return {
            "active_signal": self._active_signal,
            "silence_reason": self._silence_reason,
            "coding_streak_min": round(self._coding_streak_sec / 60, 1),
            "triggers": self._state,
        }
