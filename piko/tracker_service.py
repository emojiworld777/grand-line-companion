"""Background coordinator for 5-second tracking, vision analysis, and daily summaries."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from .ai_ollama import (
    OllamaStatus,
    analyze_keyframe_with_ollama,
    check_ollama_status,
    generate_daily_summary,
)
from .brain.orchestrator import PetBrain
from .capture import capture_screen, compute_frame_diff, save_keyframe_image, should_save_keyframe
from .config import AppConfig, SCREENSHOTS_DIR, SUMMARIES_DIR
from .db import ActivityDB, today_str
from .privacy import (
    delete_screenshots_for_day,
    enforce_retention,
    find_active_privacy_reason,
)
from .intelligence.privacy_engine import (
    MemoryCipher,
    get_app_policy,
    get_privacy_report,
    is_within_capture_schedule,
    redact_sensitive_info,
)
from .intelligence.proactive import ProactiveEngine
from .intelligence.productivity import ProductivityEngine
from .intelligence.tasks import TaskEngine
from .intelligence.wellness import WellnessEngine
from .ollama_power import OllamaPowerManager, is_sleep_command, is_wake_command
from .window_info import classify_activity, get_active_window, get_visible_windows


GRAND_LINE_ISLANDS: list[tuple[float, str]] = [
    (0.0, "Foosha Village (East Blue)"),
    (0.25, "Water 7"),
    (0.50, "Sabaody Archipelago"),
    (0.75, "Wano Country"),
    (1.0, "Laugh Tale"),
]
JOURNEY_TARGET_FOCUS_SEC = 1800.0  # 30 minutes of deep focus for a full voyage


def island_for_progress(progress: float) -> str:
    """Return the current Grand Line island name for a 0.0..1.0 voyage progress."""
    p = max(0.0, min(1.0, progress))
    current = GRAND_LINE_ISLANDS[0][1]
    for threshold, name in GRAND_LINE_ISLANDS:
        if p >= threshold - 1e-6:
            current = name
    return current


@dataclass
class TrackerSnapshot:
    """Thread-safe observable status exposed to the pet UI and web dashboard."""

    paused: bool = False
    paused_until: str | None = None
    current_app: str = "Desktop"
    current_title: str = ""
    current_category: str = "idle"
    current_caption: str = ""
    pet_mood: str = "happy"  # happy|coding|study|distracted|sleeping|summary_ready|private
    last_tick_ts: str = ""
    next_capture_in_sec: int = 5
    capture_flash_until: float = 0.0
    ticks_today: int = 0
    keyframes_saved_today: int = 0
    pending_vision_count: int = 0
    last_summary_day: str = ""
    summary_ready_banner: str = ""
    proactive_nudge: str = ""
    incognito_shield_active: bool = False
    privacy_reason: str = ""
    active_move: str = ""
    active_move_until: float = 0.0
    wellness_alert: dict[str, str] | None = None
    journey_progress: float = 0.0
    journey_island: str = GRAND_LINE_ISLANDS[0][1]
    journey_pace: str = "anchored"  # full_sail|gentle_breeze|calm_belt_drift|anchored
    voyages_completed_today: int = 0
    ollama_status: dict[str, Any] = field(default_factory=dict)


class TrackerService:
    """Runs 5-second capture, local Ollama vision worker, and scheduled daily summary."""

    def __init__(
        self,
        db: ActivityDB,
        screenshots_dir: Path = SCREENSHOTS_DIR,
        summaries_dir: Path = SUMMARIES_DIR,
    ) -> None:
        self.db = db
        self.screenshots_dir = Path(screenshots_dir)
        self.summaries_dir = Path(summaries_dir)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.summaries_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []

        self._cfg: AppConfig = self.db.load_config()
        self._paused: bool = False
        self._paused_until_dt: datetime | None = None
        self._prev_sig: np.ndarray | None = None
        self._prev_context: tuple[str, str] | None = None
        self._last_saved_ts: float = 0.0
        self._next_capture_at: float = time.monotonic()
        self._auto_summarized_days: set[str] = set()

        self._snap = TrackerSnapshot()
        self.brain = PetBrain(self.db, pet_id="default")
        self.brain.ensure_initialized(self._cfg)
        self.computer_memory = self.brain.computer_memory
        self.proactive = ProactiveEngine(self.db)
        self.productivity = ProductivityEngine(self.db)
        self.tasks = self.brain.tasks
        self.cipher = MemoryCipher()
        self.ollama_power = OllamaPowerManager()
        self.wellness = WellnessEngine()
        self._last_autonomy_check_at: float = 0.0
        self._was_idle_last_tick: bool = False
        self._user_priority_count: int = 0
        self._ollama_lock = threading.Lock()
        today_stats = self.db.get_day_stats(today_str())
        self._snap.ticks_today = round(
            today_stats["total_tracked_sec"] / max(1, self._cfg.capture_interval_sec)
        )
        self._snap.keyframes_saved_today = len(
            self.db.get_keyframes_for_day(today_str(), include_deleted=True)
        )
        self._ollama_cache: OllamaStatus | None = None
        self._ollama_checked_at: float = 0.0

    def start(self) -> None:
        """Start capture, Ollama vision, and maintenance background threads."""
        if self._threads:
            return
        self._stop_event.clear()
        self._refresh_ollama_status(force=True)
        for name, target in [
            ("piko-capture", self._capture_loop),
            ("piko-vision", self._vision_loop),
            ("piko-maintenance", self._maintenance_loop),
        ]:
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        """Signal all background threads to stop gracefully."""
        self._stop_event.set()
        for t in self._threads:
            t.join(timeout=2.0)
        self._threads.clear()

    def get_config(self) -> AppConfig:
        """Return current active configuration."""
        with self._lock:
            return self._cfg

    def update_config(self, patch: dict[str, Any]) -> AppConfig:
        """Merge partial settings update, validate, and persist."""
        with self._lock:
            merged = json.loads(self._cfg.to_json())
            merged.update(patch)
            self._cfg = AppConfig.from_dict(merged)
            self.db.save_config(self._cfg)
        self.brain.ensure_initialized(self._cfg)
        self._refresh_ollama_status(force=True)
        return self._cfg

    def pause(self, minutes: int | None = None) -> None:
        """Pause screenshot & activity capture indefinitely or for N minutes."""
        with self._lock:
            self._paused = True
            self._paused_until_dt = (
                datetime.now() + timedelta(minutes=minutes) if minutes else None
            )
            self._snap.paused = True
            self._snap.paused_until = (
                self._paused_until_dt.isoformat(timespec="minutes")
                if self._paused_until_dt
                else None
            )
            self._snap.pet_mood = "sleeping"

    def resume(self) -> None:
        """Resume capture immediately."""
        with self._lock:
            self._paused = False
            self._paused_until_dt = None
            self._snap.paused = False
            self._snap.paused_until = None
            self._snap.pet_mood = "happy"
            self._next_capture_at = time.monotonic()

    def clear_summary_banner(self) -> None:
        """Dismiss the pet's summary-ready, proactive, and wellness alert banners."""
        self.proactive.dismiss_active()
        with self._lock:
            self._snap.summary_ready_banner = ""
            self._snap.proactive_nudge = ""
            self._snap.wellness_alert = None

    def proactive_feedback(self, trigger: str, helpful: bool) -> dict[str, Any]:
        """Record user feedback so ProactiveEngine learns when to stay silent."""
        status = self.proactive.record_feedback(trigger, helpful=helpful)
        with self._lock:
            self._snap.proactive_nudge = ""
        return status

    def trigger_move(self, move_name: str, duration_sec: float = 3.2) -> None:
        """Play a One Piece signature move overlay animation on the floating pet."""
        valid = {"gum_gum_focus", "santoryu_slash", "chopper_heal", "haki_shield"}
        if move_name not in valid:
            return
        with self._lock:
            self._snap.active_move = move_name
            self._snap.active_move_until = time.monotonic() + max(0.8, duration_sec)

    def acknowledge_wellness(self, kind: str, snooze_min: int = 0) -> dict[str, Any]:
        """Reset or snooze a wellness reminder and clear its bubble alert."""
        if snooze_min > 0:
            self.wellness.snooze(kind, minutes=snooze_min)
        else:
            self.wellness.reset(kind)
            self.trigger_move("chopper_heal", duration_sec=2.8)
            self.brain.evolution.award_xp(
                physical=6, intellectual=0, personality=4, reason=f"wellness {kind}"
            )
        with self._lock:
            self._snap.wellness_alert = None
        return self.wellness.get_status(self.get_config())

    def complete_todo(self, todo_id: int, completed: bool = True) -> bool:
        """Toggle a to-do item and play Santoryu celebration slash on completion."""
        ok = self.db.update_todo(todo_id, {"completed": completed})
        if ok and completed:
            self.trigger_move("santoryu_slash", duration_sec=2.8)
            self.brain.evolution.award_xp(
                physical=8, intellectual=10, personality=6, reason="completed daily quest"
            )
        return ok

    def get_snapshot(self) -> dict[str, Any]:
        """Return current tracker status snapshot for UI polling."""
        profile = self.db.get_pet_profile("default")
        with self._lock:
            remaining = max(0, round(self._next_capture_at - time.monotonic()))
            cfg = self._cfg
            acc = cfg.equipped_accessory
            if acc == "auto":
                unlocked = profile.get("unlocked_accessories") or []
                acc = unlocked[-1] if unlocked else "none"
            move = (
                self._snap.active_move
                if time.monotonic() < self._snap.active_move_until
                else ""
            )
            progress = round(max(0.0, min(1.0, self._snap.journey_progress)), 4)
            eta_min = max(0, round((1.0 - progress) * (JOURNEY_TARGET_FOCUS_SEC / 60.0)))
            return {
                "paused": self._snap.paused,
                "paused_until": self._snap.paused_until,
                "current_app": self._snap.current_app,
                "current_title": self._snap.current_title,
                "current_category": self._snap.current_category,
                "current_caption": self._snap.current_caption,
                "pet_mood": self._snap.pet_mood,
                "last_tick_ts": self._snap.last_tick_ts,
                "next_capture_in_sec": remaining,
                "is_capturing_flash": time.monotonic() < self._snap.capture_flash_until,
                "ticks_today": self._snap.ticks_today,
                "keyframes_saved_today": self._snap.keyframes_saved_today,
                "pending_vision_count": len(self.db.get_pending_keyframes(limit=100)),
                "last_summary_day": self._snap.last_summary_day,
                "summary_ready_banner": self._snap.summary_ready_banner,
                "proactive_nudge": self._snap.proactive_nudge,
                "incognito_shield_active": self._snap.incognito_shield_active,
                "privacy_reason": self._snap.privacy_reason,
                "active_move": move,
                "wellness_alert": self._snap.wellness_alert,
                "wellness": self.wellness.get_status(cfg),
                "proactive": self.proactive.get_status(),
                "journey_progress": progress,
                "journey_island": self._snap.journey_island,
                "journey_pace": self._snap.journey_pace,
                "voyages_completed_today": self._snap.voyages_completed_today,
                "journey_eta_min": eta_min,
                "equipped_accessory": acc,
                "pet_profile": profile,
                "ollama": self._snap.ollama_status,
                "ollama_power": self.ollama_power.get_status(cfg),
                "storage": self.db.get_storage_usage(),
            }

    def wipe_day_screenshots(self, day: str | None = None) -> dict[str, int]:
        """Immediately delete all raw screenshots for a given day (default today)."""
        target_day = day or today_str()
        res = delete_screenshots_for_day(self.db, self.screenshots_dir, target_day)
        with self._lock:
            self._prev_sig = None
        return res

    def get_privacy_status(self) -> dict[str, Any]:
        """Return full Phase 4 Privacy Engine status and audit log."""
        return get_privacy_report(self.db, self.get_config(), self.cipher)

    def encrypt_memories_now(self) -> dict[str, int]:
        """Encrypt existing plaintext memories at rest using Fernet."""
        return self.cipher.encrypt_existing_memories(self.db)

    def get_productivity_report(self, days: int = 7) -> dict[str, Any]:
        """Compute Phase 5 'Where is my time going?' intelligence report."""
        return self.productivity.build_report(self.get_config(), days=days)

    def wake_ollama(self) -> dict[str, Any]:
        """Start Ollama on demand and refresh status snapshot."""
        cfg = self.get_config()
        res = self.ollama_power.wake_up(cfg)
        self._refresh_ollama_status(force=True)
        return res

    def sleep_ollama(self, reason: str = "manual sleep") -> dict[str, Any]:
        """Stop Ollama to free RAM/CPU and refresh status snapshot."""
        cfg = self.get_config()
        res = self.ollama_power.sleep(cfg, reason=reason)
        with self._lock:
            self._ollama_cache = None
            self._snap.ollama_status = {
                "reachable": False,
                "models": [],
                "vision_models": [],
                "selected_vision_model": None,
                "selected_summary_model": None,
                "setup_hint": "",
            }
        return res

    def ask_computer_memory(self, query: str, days: int | None = None) -> dict[str, Any]:
        """Answer a natural-language recall question from indexed computer activity history."""
        cfg = self.get_config()
        ol = self._refresh_ollama_status(force=False)
        model = ol.selected_summary_model if ol.reachable else None
        if model:
            self.ollama_power.touch()
            with self._lock:
                self._user_priority_count += 1
            try:
                with self._ollama_lock:
                    return self.computer_memory.answer_query(
                        query, cfg=cfg, model=model, explicit_days=days
                    )
            finally:
                with self._lock:
                    self._user_priority_count = max(0, self._user_priority_count - 1)
        return self.computer_memory.answer_query(query, explicit_days=days)

    def reindex_computer_memory(self, embed: bool = True) -> dict[str, Any]:
        """Sync non-private activity/keyframes/summaries into the searchable index."""
        synced = self.computer_memory.sync_index(days_back=30)
        embedded_now = 0
        if embed:
            cfg = self.get_config()
            ol = self._refresh_ollama_status(force=False)
            model = ol.selected_summary_model if ol.reachable else None
            if model and self._ollama_lock.acquire(blocking=False):
                try:
                    embedded_now = self.computer_memory.embed_pending(cfg, model, limit=12)
                finally:
                    self._ollama_lock.release()
        return {
            **synced,
            "embedded_now": embedded_now,
            "stats": self.db.get_computer_index_stats(),
        }

    def compare_papers_task(
        self,
        *,
        pdf_paths: list[str] | None = None,
        day: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        """Run Phase 3 multi-PDF paper comparison and save report locally."""
        self.computer_memory.sync_index(days_back=30)
        cfg = self.get_config()
        ol = self._refresh_ollama_status(force=False)
        model = ol.selected_summary_model if ol.reachable else None
        if model:
            self.ollama_power.touch()
            with self._lock:
                self._user_priority_count += 1
            try:
                with self._ollama_lock:
                    res = self.tasks.compare_papers(
                        pdf_paths=pdf_paths, day=day, title=title, cfg=cfg, model=model
                    )
            finally:
                with self._lock:
                    self._user_priority_count = max(0, self._user_priority_count - 1)
        else:
            res = self.tasks.compare_papers(pdf_paths=pdf_paths, day=day, title=title)
        if res.get("ok"):
            self.trigger_move("santoryu_slash", duration_sec=3.0)
            self.brain.evolution.award_xp(
                physical=6, intellectual=18, personality=8, reason="paper comparison report"
            )
        return res

    def chat_message(self, message: str) -> dict[str, Any]:
        """Handle a user chat turn with priority over background vision jobs."""
        cfg = self.get_config()
        if is_wake_command(message):
            res = self.wake_ollama()
            self.db.add_message(pet_id="default", day=today_str(), role="user", content=message.strip(), detected_emotion="neutral", pet_mood="happy")
            self.db.add_message(pet_id="default", day=today_str(), role="assistant", content=res["message"], detected_emotion="neutral", pet_mood="happy" if res["ok"] else "sleeping")
            return {"reply": res["message"], "pet_mood": "happy" if res["ok"] else "sleeping", "ollama_power": res["power"]}
        if is_sleep_command(message):
            res = self.sleep_ollama(reason="user command")
            self.db.add_message(pet_id="default", day=today_str(), role="user", content=message.strip(), detected_emotion="neutral", pet_mood="sleeping")
            self.db.add_message(pet_id="default", day=today_str(), role="assistant", content=res["message"], detected_emotion="neutral", pet_mood="sleeping")
            return {"reply": res["message"], "pet_mood": "sleeping", "ollama_power": res["power"]}

        if self.ollama_power.is_awake():
            self.ollama_power.touch()

        with self._lock:
            self._user_priority_count += 1
        try:
            snap = self.get_snapshot()
            with self._ollama_lock:
                result = self.brain.handle_user_message(
                    message, cfg=cfg, live_snapshot=snap
                )
            if self.ollama_power.is_awake():
                self.ollama_power.touch()
            if "pet_mood" in result:
                with self._lock:
                    if not self._snap.summary_ready_banner:
                        self._snap.pet_mood = result["pet_mood"]
            return result
        finally:
            with self._lock:
                self._user_priority_count = max(0, self._user_priority_count - 1)

    def trigger_daily_summary(
        self, day: str | None = None, cleanup_if_configured: bool = True
    ) -> dict[str, Any]:
        """Generate and store the End-of-Day summary now and optionally clean screenshots."""
        target_day = day or today_str()
        cfg = self.get_config()
        stats = self.db.get_day_stats(target_day)
        segments = self.db.get_segments_for_day(target_day)
        with self._lock:
            self._user_priority_count += 1
        try:
            with self._ollama_lock:
                result = generate_daily_summary(
                    day=target_day, stats=stats, segments=segments, cfg=cfg
                )
            if self.ollama_power.is_awake():
                self.ollama_power.touch()
        finally:
            with self._lock:
                self._user_priority_count = max(0, self._user_priority_count - 1)

        cleaned = {"files_removed": 0, "bytes_freed": 0}
        if cleanup_if_configured and cfg.retention_mode == "delete_after_summary":
            cleaned = delete_screenshots_for_day(
                self.db, self.screenshots_dir, target_day
            )

        self.db.save_daily_summary(
            day=target_day,
            model_used=result["model_used"],
            stats=stats,
            summary_markdown=result["summary_markdown"],
            highlights=result["highlights"],
            improvements=result["improvements"],
            screenshots_cleaned=cleaned["files_removed"],
        )
        out_md = self.summaries_dir / f"{target_day}.md"
        out_md.write_text(result["summary_markdown"], encoding="utf-8")

        # Store continuity memory + evolve from daily reflection
        self.brain.memory.remember(
            memory_type="relationship",
            content=(
                f"On {target_day}, Focus Score was {stats['focus_score']}/100 with "
                f"{round(stats['deep_work_sec'] / 60)}m deep work."
            ),
            importance=0.82,
            confidence=0.95,
            source="daily_summary",
        )
        self.brain.personality.adapt_from_experience(
            "daily_summary", skin=cfg.pet_skin, name=cfg.pet_name
        )
        self.brain.evolution.award_xp(
            physical=15, intellectual=20, personality=12, reason="daily summary reflection"
        )

        # Auto-add suggested improvements to the To-Do Quest Log
        todos_added = 0
        for imp in result.get("improvements") or []:
            if str(imp).strip():
                self.db.add_todo(
                    title=str(imp).strip(),
                    day=target_day,
                    source="summary",
                    priority="normal",
                )
                todos_added += 1
        self.trigger_move("santoryu_slash", duration_sec=3.6)

        with self._lock:
            self._auto_summarized_days.add(target_day)
            self._snap.last_summary_day = target_day
            self._snap.summary_ready_banner = (
                f"Daily summary ready for {target_day}! "
                f"Focus score: {stats['focus_score']}/100"
            )
            self._snap.pet_mood = "summary_ready"

        return {
            "day": target_day,
            "stats": stats,
            "summary": self.db.get_summary(target_day),
            "cleaned": cleaned,
            "todos_added": todos_added,
        }

    def run_single_tick(self, now: datetime | None = None) -> None:
        """Execute one 5-second capture & activity tracking tick."""
        now = now or datetime.now()
        day = now.strftime("%Y-%m-%d")
        ts_iso = now.isoformat(timespec="seconds")

        with self._lock:
            cfg = self._cfg
            if self._paused:
                if self._paused_until_dt and now >= self._paused_until_dt:
                    self._paused = False
                    self._paused_until_dt = None
                    self._snap.paused = False
                    self._snap.paused_until = None
                else:
                    self._snap.pet_mood = "sleeping"
                    self._snap.journey_pace = "anchored"
                    self._snap.last_tick_ts = ts_iso
                    self.db.log_capture_audit(
                        ts=ts_iso, day=day, decision="skipped_paused", app_name="Paused", reason="User paused capture"
                    )
                    self.proactive.observe_tick(
                        app_name="Paused", window_title="", category="idle",
                        delta_sec=cfg.capture_interval_sec, is_idle=True,
                        is_private=False, paused=True, cfg=cfg, now=now,
                    )
                    return

        if not is_within_capture_schedule(now, cfg):
            with self._lock:
                self._prev_sig = None
                self._snap.pet_mood = "sleeping"
                self._snap.journey_pace = "anchored"
                self._snap.last_tick_ts = ts_iso
            self.db.log_capture_audit(
                ts=ts_iso, day=day, decision="skipped_schedule", app_name="Schedule",
                reason=f"Outside {cfg.capture_schedule_start}–{cfg.capture_schedule_end}",
            )
            return

        win = get_active_window()
        visible = get_visible_windows()
        privacy_reason = find_active_privacy_reason(win, visible, cfg)
        if privacy_reason:
            self.db.record_tick(
                day=day,
                ts=ts_iso,
                duration_sec=cfg.capture_interval_sec,
                app_name="Private",
                window_title=privacy_reason,
                category="private",
                is_private=True,
            )
            self.db.log_capture_audit(
                ts=ts_iso, day=day, decision="skipped_privacy", app_name=win.app_name, reason=privacy_reason
            )
            with self._lock:
                self._prev_sig = None
                self._snap.current_app = "Privacy Shield"
                self._snap.current_title = privacy_reason
                self._snap.current_category = "private"
                self._snap.incognito_shield_active = True
                self._snap.privacy_reason = privacy_reason
                self._snap.pet_mood = "private"
                self._snap.journey_pace = "anchored"
                self._snap.last_tick_ts = ts_iso
                self._snap.ticks_today += 1
            self.proactive.observe_tick(
                app_name="Private", window_title="", category="private",
                delta_sec=cfg.capture_interval_sec, is_idle=False,
                is_private=True, paused=False, cfg=cfg, now=now,
            )
            self.trigger_move("haki_shield", duration_sec=3.0)
            return

        with self._lock:
            self._snap.incognito_shield_active = False
            self._snap.privacy_reason = ""

        if win.idle_sec >= cfg.idle_threshold_sec:
            self.db.record_tick(
                day=day,
                ts=ts_iso,
                duration_sec=cfg.capture_interval_sec,
                app_name="Idle",
                window_title="Away from keyboard",
                category="idle",
                is_idle=True,
            )
            with self._lock:
                self._was_idle_last_tick = True
                self._snap.current_app = "Idle"
                self._snap.current_title = f"No input for {int(win.idle_sec)}s"
                self._snap.current_category = "idle"
                self._snap.pet_mood = "sleeping"
                self._snap.journey_pace = "anchored"
                self._snap.last_tick_ts = ts_iso
                self._snap.ticks_today += 1
            self.wellness.tick(
                delta_sec=cfg.capture_interval_sec, is_idle=True, cfg=cfg, now=now
            )
            self.proactive.observe_tick(
                app_name="Idle", window_title="", category="idle",
                delta_sec=cfg.capture_interval_sec, is_idle=True,
                is_private=False, paused=False, cfg=cfg, now=now,
            )
            return

        app_policy = get_app_policy(win.app_name, cfg)
        if app_policy == "block":
            self.db.record_tick(
                day=day, ts=ts_iso, duration_sec=cfg.capture_interval_sec,
                app_name="Private", window_title="Per-app privacy block", category="private", is_private=True,
            )
            self.db.log_capture_audit(
                ts=ts_iso, day=day, decision="skipped_app_policy", app_name=win.app_name, reason="app_policy=block"
            )
            with self._lock:
                self._prev_sig = None
                self._snap.incognito_shield_active = True
                self._snap.privacy_reason = f"{win.app_name} blocked by app policy"
                self._snap.pet_mood = "private"
                self._snap.journey_pace = "anchored"
                self._snap.last_tick_ts = ts_iso
            return

        safe_title = win.window_title
        redacted_types: list[str] = []
        if cfg.redact_sensitive_text:
            safe_title, redacted_types = redact_sensitive_info(win.window_title)

        category = classify_activity(win.app_name, safe_title)
        img = None if app_policy == "title_only" else capture_screen(max_width=1280)
        keyframe_id: int | None = None
        audit_decision = "title_only" if app_policy == "title_only" else "captured"
        audit_reason = "app_policy=title_only (no screenshot)" if app_policy == "title_only" else ""

        # TOCTOU race-condition guard: re-verify privacy right AFTER screenshot grab
        if img is not None:
            post_fg = get_active_window()
            post_vis = get_visible_windows()
            post_reason = find_active_privacy_reason(post_fg, post_vis, cfg)
            if post_reason:
                img = None
                audit_decision = "skipped_race_guard"
                audit_reason = f"Post-capture guard discarded frame: {post_reason}"
                with self._lock:
                    self._prev_sig = None
                    self._snap.incognito_shield_active = True
                    self._snap.privacy_reason = post_reason
                    self._snap.pet_mood = "private"

        if img is not None:
            mono_now = time.monotonic()
            with self._lock:
                diff_score, new_sig = compute_frame_diff(self._prev_sig, img)
                ctx = (win.app_name, safe_title)
                ctx_changed = ctx != self._prev_context
                since_save = mono_now - self._last_saved_ts

            if should_save_keyframe(
                diff_score=diff_score,
                diff_threshold=cfg.diff_threshold,
                context_changed=ctx_changed,
                seconds_since_last_save=since_save,
                force_interval_sec=cfg.force_keyframe_interval_sec,
            ):
                stem = now.strftime("%H%M%S_%f")[:10]
                fp, fsize = save_keyframe_image(img, self.screenshots_dir, day, stem)
                keyframe_id = self.db.insert_keyframe(
                    day=day,
                    ts=ts_iso,
                    file_path=str(fp),
                    file_size_bytes=fsize,
                    app_name=win.app_name,
                    window_title=safe_title,
                    diff_score=round(diff_score, 4),
                    status="pending",
                )
                with self._lock:
                    self._last_saved_ts = mono_now
                    self._snap.keyframes_saved_today += 1
                audit_decision = "saved_keyframe"
            else:
                audit_decision = "diff_skipped"

            with self._lock:
                self._prev_sig = new_sig
                self._prev_context = (win.app_name, safe_title)
                self._snap.capture_flash_until = time.monotonic() + 0.6

        self.db.record_tick(
            day=day,
            ts=ts_iso,
            duration_sec=cfg.capture_interval_sec,
            app_name=win.app_name,
            window_title=safe_title,
            category=category,
            keyframe_id=keyframe_id,
        )
        self.db.log_capture_audit(
            ts=ts_iso,
            day=day,
            decision=audit_decision,
            app_name=win.app_name,
            reason=audit_reason,
            redacted_types=redacted_types,
        )

        mood = self._mood_for_category(category)
        with self._lock:
            self._was_idle_last_tick = False
            self._snap.current_app = win.app_name
            self._snap.current_title = win.window_title
            self._snap.current_category = category
            if not self._snap.summary_ready_banner:
                self._snap.pet_mood = mood
            self._snap.last_tick_ts = ts_iso
            self._snap.ticks_today += 1
            ticks_now = self._snap.ticks_today

        # Advance 30-min focus-paced Grand Line journey
        reached_laugh_tale = self._advance_journey(category, cfg.capture_interval_sec)
        if reached_laugh_tale:
            self.trigger_move("gum_gum_focus", duration_sec=4.0)
            self.brain.evolution.award_xp(
                physical=20,
                intellectual=20,
                personality=15,
                reason="reached Laugh Tale (30m focus voyage)",
            )
            with self._lock:
                self._snap.proactive_nudge = (
                    "Reached Laugh Tale! 30-min focus voyage complete — setting sail again!"
                )

        # Advance break / hydration / eye-rest wellness timers
        alert = self.wellness.tick(
            delta_sec=cfg.capture_interval_sec, is_idle=False, cfg=cfg, now=now
        )
        if alert:
            with self._lock:
                self._snap.wellness_alert = alert
            self.trigger_move(alert["move"], duration_sec=4.0)

        # Phase 2: Proactive AI Companion (adaptive nudges & break-aware silence)
        pro_sig = self.proactive.observe_tick(
            app_name=win.app_name,
            window_title=win.window_title,
            category=category,
            delta_sec=cfg.capture_interval_sec,
            is_idle=False,
            is_private=False,
            paused=False,
            cfg=cfg,
            now=now,
        )
        if pro_sig:
            with self._lock:
                self._snap.proactive_nudge = f"{pro_sig['title']}: {pro_sig['message']}"
            self.trigger_move(pro_sig.get("move", "gum_gum_focus"), duration_sec=3.5)

        # Continuous positive growth every ~5 minutes of active tracking
        if ticks_now % 60 == 0:
            self.brain.evolution.award_xp(
                physical=6,
                intellectual=4 if category in {"coding", "study", "writing"} else 1,
                personality=2,
                reason="time spent together",
            )
            if category in {"coding", "study", "writing"}:
                self.brain.personality.adapt_from_experience(
                    "deep_work_session", skin=cfg.pet_skin, name=cfg.pet_name
                )

    def _advance_journey(self, category: str, delta_sec: int) -> bool:
        """Advance journey_progress on a 30-min focus pace. Returns True when Laugh Tale is reached."""
        base = max(0.0, float(delta_sec)) / JOURNEY_TARGET_FOCUS_SEC
        if category in {"coding", "study", "writing", "design"}:
            delta = base * 1.0
            pace = "full_sail"
        elif category in {"entertainment", "social"}:
            delta = -base * 0.15
            pace = "calm_belt_drift"
        else:
            delta = base * 0.35
            pace = "gentle_breeze"

        completed = False
        with self._lock:
            nxt = max(0.0, self._snap.journey_progress + delta)
            if nxt >= 1.0:
                completed = True
                self._snap.voyages_completed_today += 1
                self._snap.journey_progress = 0.0
            else:
                self._snap.journey_progress = nxt
            self._snap.journey_pace = pace
            self._snap.journey_island = island_for_progress(self._snap.journey_progress)
        return completed

    @staticmethod
    def _mood_for_category(category: str) -> str:
        if category == "coding":
            return "coding"
        if category in {"study", "writing", "design"}:
            return "study"
        if category == "entertainment":
            return "distracted"
        return "happy"

    def _refresh_ollama_status(self, force: bool = False) -> OllamaStatus:
        cfg = self.get_config()
        if cfg.ollama_on_demand and not self.ollama_power.is_awake() and not force:
            sleeping = OllamaStatus(
                reachable=False,
                models=[],
                vision_models=[],
                selected_vision_model=None,
                selected_summary_model=None,
                setup_hint="",
            )
            with self._lock:
                self._ollama_cache = sleeping
                self._ollama_checked_at = time.monotonic()
                self._snap.ollama_status = sleeping.to_dict()
            return sleeping
        now = time.monotonic()
        if not force and self._ollama_cache and (now - self._ollama_checked_at) < 25.0:
            return self._ollama_cache
        status = check_ollama_status(cfg)
        with self._lock:
            self._ollama_cache = status
            self._ollama_checked_at = now
            self._snap.ollama_status = status.to_dict()
        return status

    def _capture_loop(self) -> None:
        while not self._stop_event.is_set():
            cfg = self.get_config()
            self._next_capture_at = time.monotonic() + cfg.capture_interval_sec
            try:
                self.run_single_tick()
            except Exception:
                pass
            wait_sec = max(0.5, self._next_capture_at - time.monotonic())
            self._stop_event.wait(wait_sec)

    def _vision_loop(self) -> None:
        # Let user open dashboard / chat immediately on startup before first CPU vision job
        self._stop_event.wait(10.0)
        while not self._stop_event.is_set():
            if self._user_priority_count > 0:
                self._stop_event.wait(1.0)
                continue

            cfg = self.get_config()
            if cfg.ollama_on_demand and not self.ollama_power.is_awake():
                self._stop_event.wait(10.0)
                continue
            status = self._refresh_ollama_status(force=False)
            if not status.reachable or not status.selected_vision_model:
                self._stop_event.wait(15.0)
                continue

            # Keep CPU vision fresh instead of grinding through stale historical queues
            self.db.prune_stale_pending_keyframes(keep_latest=3)
            pending = self.db.get_pending_keyframes(limit=1)
            if not pending:
                self._stop_event.wait(4.0)
                continue

            kf = pending[0]
            fp = Path(kf["file_path"])
            if not fp.exists():
                self.db.update_keyframe_analysis(
                    int(kf["id"]),
                    status="missing_file",
                    error_msg="Screenshot file no longer exists",
                )
                continue

            try:
                with self._ollama_lock:
                    if self._user_priority_count > 0:
                        continue
                    res = analyze_keyframe_with_ollama(
                        image_path=fp,
                        app_name=kf["app_name"],
                        window_title=kf["window_title"],
                        ollama_url=cfg.ollama_url,
                        model=status.selected_vision_model,
                    )
                self.db.update_keyframe_analysis(
                    int(kf["id"]),
                    status="analyzed",
                    category=res["category"],
                    caption=res["caption"],
                    focus_quality=res["focus_quality"],
                    model_used=status.selected_vision_model,
                )
                with self._lock:
                    self._snap.current_caption = res["caption"]
            except Exception as exc:
                self.db.update_keyframe_analysis(
                    int(kf["id"]),
                    status="error",
                    error_msg=str(exc)[:200],
                )

            self._stop_event.wait(float(cfg.vision_min_interval_sec))

    def _maintenance_loop(self) -> None:
        while not self._stop_event.is_set():
            cfg = self.get_config()
            try:
                enforce_retention(self.db, self.screenshots_dir, cfg)
                self.ollama_power.check_idle_shutdown(
                    cfg, is_busy=(self._user_priority_count > 0 or self._ollama_lock.locked())
                )
                now = datetime.now()
                today = now.strftime("%Y-%m-%d")
                hh_mm = now.strftime("%H:%M")
                if (
                    hh_mm >= cfg.eod_summary_time
                    and today not in self._auto_summarized_days
                ):
                    stats = self.db.get_day_stats(today)
                    if stats["total_tracked_sec"] >= 60 and not self.db.get_summary(today):
                        self.trigger_daily_summary(day=today, cleanup_if_configured=True)
                    else:
                        self._auto_summarized_days.add(today)

                mono = time.monotonic()
                if (mono - self._last_autonomy_check_at) >= 120.0:
                    self._last_autonomy_check_at = mono
                    self.computer_memory.sync_index(days_back=14)
                    self.db.prune_capture_audit_log(keep_days=14)
                    ol = self._refresh_ollama_status(force=False)
                    sum_model = ol.selected_summary_model if ol.reachable else None
                    auto_res = self.brain.autonomy.step_autonomy(
                        cfg=cfg,
                        user_idle=self._was_idle_last_tick,
                        now=now,
                        summary_model=sum_model,
                    )
                    nudge = auto_res.get("proactive_message") or ""
                    if nudge:
                        with self._lock:
                            self._snap.proactive_nudge = nudge
            except Exception:
                pass
            self._stop_event.wait(30.0)
