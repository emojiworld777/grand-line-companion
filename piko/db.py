"""SQLite persistence layer for activity ticks, keyframes, summaries, and config."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import AppConfig


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today_str() -> str:
    """Return local calendar date string YYYY-MM-DD."""
    return datetime.now().strftime("%Y-%m-%d")


class ActivityDB:
    """Thread-safe SQLite repository for Piko activity tracking and summaries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS activity_segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    day TEXT NOT NULL,
                    start_ts TEXT NOT NULL,
                    end_ts TEXT NOT NULL,
                    duration_sec INTEGER NOT NULL,
                    app_name TEXT NOT NULL,
                    window_title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    is_idle INTEGER NOT NULL DEFAULT 0,
                    is_private INTEGER NOT NULL DEFAULT 0,
                    vision_caption TEXT DEFAULT '',
                    focus_quality TEXT DEFAULT 'neutral',
                    keyframe_id INTEGER DEFAULT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_segments_day
                    ON activity_segments(day, start_ts);

                CREATE TABLE IF NOT EXISTS keyframes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    day TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL DEFAULT 0,
                    app_name TEXT NOT NULL,
                    window_title TEXT NOT NULL,
                    diff_score REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    category TEXT DEFAULT '',
                    caption TEXT DEFAULT '',
                    focus_quality TEXT DEFAULT '',
                    model_used TEXT DEFAULT '',
                    error_msg TEXT DEFAULT '',
                    deleted INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_keyframes_day_status
                    ON keyframes(day, status, deleted);

                CREATE TABLE IF NOT EXISTS daily_summaries (
                    day TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    total_tracked_sec INTEGER NOT NULL,
                    deep_work_sec INTEGER NOT NULL,
                    distracted_sec INTEGER NOT NULL,
                    idle_sec INTEGER NOT NULL,
                    context_switches INTEGER NOT NULL,
                    focus_score INTEGER NOT NULL,
                    summary_markdown TEXT NOT NULL,
                    highlights_json TEXT NOT NULL,
                    improvements_json TEXT NOT NULL,
                    category_breakdown_json TEXT NOT NULL,
                    screenshots_cleaned INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS pets (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    skin TEXT NOT NULL,
                    energy INTEGER NOT NULL DEFAULT 85,
                    happiness INTEGER NOT NULL DEFAULT 80,
                    curiosity_drive INTEGER NOT NULL DEFAULT 70,
                    current_activity TEXT NOT NULL DEFAULT 'exploring',
                    last_activity_at TEXT NOT NULL,
                    last_proactive_at TEXT DEFAULT '',
                    user_emotion TEXT NOT NULL DEFAULT 'neutral',
                    user_emotion_corrected INTEGER NOT NULL DEFAULT 0,
                    physical_xp INTEGER NOT NULL DEFAULT 0,
                    intellectual_xp INTEGER NOT NULL DEFAULT 0,
                    personality_xp INTEGER NOT NULL DEFAULT 0,
                    physical_stage TEXT NOT NULL DEFAULT 'Sprout',
                    intellectual_stage TEXT NOT NULL DEFAULT 'Observer',
                    personality_stage TEXT NOT NULL DEFAULT 'Awakening',
                    unlocked_accessories_json TEXT NOT NULL DEFAULT '[]',
                    unlocked_skills_json TEXT NOT NULL DEFAULT '["Pattern Spotter"]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS personality_traits (
                    pet_id TEXT PRIMARY KEY,
                    playfulness INTEGER NOT NULL,
                    curiosity INTEGER NOT NULL,
                    friendliness INTEGER NOT NULL,
                    energy INTEGER NOT NULL,
                    mischievousness INTEGER NOT NULL,
                    intelligence_expression INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_id TEXT NOT NULL DEFAULT 'default',
                    memory_type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    importance REAL NOT NULL DEFAULT 0.6,
                    confidence REAL NOT NULL DEFAULT 0.85,
                    source TEXT NOT NULL DEFAULT 'conversation',
                    embedding_json TEXT DEFAULT '[]',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    access_count INTEGER NOT NULL DEFAULT 0,
                    last_accessed_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_memories_type
                    ON memories(pet_id, memory_type, importance DESC);

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_id TEXT NOT NULL DEFAULT 'default',
                    day TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    detected_emotion TEXT DEFAULT 'neutral',
                    corrected_emotion TEXT DEFAULT '',
                    pet_mood TEXT DEFAULT 'happy',
                    memory_ids_json TEXT DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_day
                    ON messages(pet_id, id DESC);

                CREATE TABLE IF NOT EXISTS pet_life_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_id TEXT NOT NULL DEFAULT 'default',
                    day TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    is_fictional INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS evolution_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pet_id TEXT NOT NULL DEFAULT 'default',
                    axis TEXT NOT NULL,
                    milestone TEXT NOT NULL,
                    details TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    day TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'user',
                    priority TEXT NOT NULL DEFAULT 'normal',
                    completed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    completed_at TEXT DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_todos_day
                    ON todos(completed, day, id DESC);

                CREATE TABLE IF NOT EXISTS computer_index (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_type TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    day TEXT NOT NULL,
                    start_ts TEXT NOT NULL,
                    end_ts TEXT NOT NULL,
                    duration_sec INTEGER NOT NULL DEFAULT 0,
                    app_name TEXT NOT NULL,
                    window_title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'other',
                    text_content TEXT NOT NULL,
                    files_json TEXT NOT NULL DEFAULT '[]',
                    domains_json TEXT NOT NULL DEFAULT '[]',
                    errors_json TEXT NOT NULL DEFAULT '[]',
                    embedding_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL,
                    UNIQUE(source_type, source_id)
                );

                CREATE INDEX IF NOT EXISTS idx_comp_idx_day
                    ON computer_index(day, start_ts DESC);

                CREATE TABLE IF NOT EXISTS task_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    day TEXT NOT NULL,
                    source_files_json TEXT NOT NULL DEFAULT '[]',
                    report_path TEXT NOT NULL DEFAULT '',
                    markdown_content TEXT NOT NULL,
                    model_used TEXT NOT NULL DEFAULT 'local-task-engine',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_task_reports_day
                    ON task_reports(id DESC);

                CREATE TABLE IF NOT EXISTS capture_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    day TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    app_name TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    redacted_types_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE INDEX IF NOT EXISTS idx_audit_day
                    ON capture_audit_log(day, id DESC);
                """
            )
            self._fts_enabled = False
            try:
                cur.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS computer_index_fts USING fts5(
                        doc_id UNINDEXED,
                        app_name,
                        window_title,
                        text_content,
                        artifacts,
                        category
                    );
                    """
                )
                self._fts_enabled = True
            except sqlite3.OperationalError:
                self._fts_enabled = False
            self._conn.commit()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    def load_config(self) -> AppConfig:
        """Load AppConfig from settings table, falling back to defaults."""
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = 'app_config'"
            ).fetchone()
            if not row:
                cfg = AppConfig()
                self.save_config(cfg)
                return cfg
            try:
                return AppConfig.from_dict(json.loads(row["value"]))
            except (json.JSONDecodeError, TypeError):
                return AppConfig()

    def save_config(self, cfg: AppConfig) -> None:
        """Persist AppConfig to the settings table."""
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO settings (key, value) VALUES ('app_config', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (cfg.to_json(),),
            )
            self._conn.commit()

    def record_tick(
        self,
        *,
        day: str,
        ts: str,
        duration_sec: int,
        app_name: str,
        window_title: str,
        category: str,
        is_idle: bool = False,
        is_private: bool = False,
        keyframe_id: int | None = None,
    ) -> int:
        """Merge a 5-second tick into the active segment if context matches, else insert."""
        with self._lock:
            last = self._conn.execute(
                """
                SELECT id, app_name, window_title, category, is_idle, is_private, end_ts
                FROM activity_segments
                WHERE day = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (day,),
            ).fetchone()

            if (
                last is not None
                and last["app_name"] == app_name
                and last["window_title"] == window_title
                and bool(last["is_idle"]) == is_idle
                and bool(last["is_private"]) == is_private
                and self._within_merge_window(last["end_ts"], ts, duration_sec * 3)
            ):
                new_keyframe_sql = (
                    ", keyframe_id = COALESCE(keyframe_id, ?)" if keyframe_id else ""
                )
                params: list[Any] = [ts, duration_sec]
                if keyframe_id:
                    params.append(keyframe_id)
                params.append(last["id"])
                self._conn.execute(
                    f"""
                    UPDATE activity_segments
                    SET end_ts = ?, duration_sec = duration_sec + ? {new_keyframe_sql}
                    WHERE id = ?
                    """,
                    params,
                )
                self._conn.commit()
                return int(last["id"])

            cur = self._conn.execute(
                """
                INSERT INTO activity_segments (
                    day, start_ts, end_ts, duration_sec, app_name, window_title,
                    category, is_idle, is_private, keyframe_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    day,
                    ts,
                    ts,
                    duration_sec,
                    app_name,
                    window_title,
                    category,
                    int(is_idle),
                    int(is_private),
                    keyframe_id,
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    @staticmethod
    def _within_merge_window(prev_ts: str, curr_ts: str, max_gap_sec: int) -> bool:
        try:
            delta = (
                datetime.fromisoformat(curr_ts) - datetime.fromisoformat(prev_ts)
            ).total_seconds()
            return 0 <= delta <= max_gap_sec
        except ValueError:
            return False

    def insert_keyframe(
        self,
        *,
        day: str,
        ts: str,
        file_path: str,
        file_size_bytes: int,
        app_name: str,
        window_title: str,
        diff_score: float,
        status: str = "pending",
    ) -> int:
        """Insert a captured keyframe screenshot record."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO keyframes (
                    day, ts, file_path, file_size_bytes, app_name, window_title,
                    diff_score, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    day,
                    ts,
                    file_path,
                    file_size_bytes,
                    app_name,
                    window_title,
                    diff_score,
                    status,
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_pending_keyframes(self, limit: int = 5) -> list[dict[str, Any]]:
        """Fetch non-deleted keyframes awaiting Ollama vision analysis."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM keyframes
                WHERE status = 'pending' AND deleted = 0
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def prune_stale_pending_keyframes(self, keep_latest: int = 3) -> int:
        """Mark older queued keyframes as rule_only so CPU vision stays live."""
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE keyframes
                SET status = 'rule_only'
                WHERE status = 'pending' AND deleted = 0
                  AND id NOT IN (
                      SELECT id FROM keyframes
                      WHERE status = 'pending' AND deleted = 0
                      ORDER BY id DESC
                      LIMIT ?
                  )
                """,
                (max(1, keep_latest),),
            )
            self._conn.commit()
            return int(cur.rowcount)

    def update_keyframe_analysis(
        self,
        keyframe_id: int,
        *,
        status: str,
        category: str = "",
        caption: str = "",
        focus_quality: str = "",
        model_used: str = "",
        error_msg: str = "",
    ) -> None:
        """Store AI vision analysis result and enrich matching activity segment."""
        with self._lock:
            self._conn.execute(
                """
                UPDATE keyframes
                SET status = ?, category = ?, caption = ?, focus_quality = ?,
                    model_used = ?, error_msg = ?
                WHERE id = ?
                """,
                (
                    status,
                    category,
                    caption,
                    focus_quality,
                    model_used,
                    error_msg,
                    keyframe_id,
                ),
            )
            if caption or category:
                self._conn.execute(
                    """
                    UPDATE activity_segments
                    SET vision_caption = CASE WHEN ? != '' THEN ? ELSE vision_caption END,
                        category = CASE WHEN ? != '' THEN ? ELSE category END,
                        focus_quality = CASE WHEN ? != '' THEN ? ELSE focus_quality END
                    WHERE keyframe_id = ?
                    """,
                    (
                        caption,
                        caption,
                        category,
                        category,
                        focus_quality,
                        focus_quality,
                        keyframe_id,
                    ),
                )
            self._conn.commit()

    def mark_keyframes_deleted(self, keyframe_ids: list[int]) -> None:
        """Mark screenshot records as deleted on disk while keeping metadata."""
        if not keyframe_ids:
            return
        with self._lock:
            placeholders = ",".join("?" for _ in keyframe_ids)
            self._conn.execute(
                f"UPDATE keyframes SET deleted = 1 WHERE id IN ({placeholders})",
                keyframe_ids,
            )
            self._conn.commit()

    def get_keyframes_for_day(
        self, day: str, include_deleted: bool = False
    ) -> list[dict[str, Any]]:
        """Return keyframes for a given date."""
        with self._lock:
            where_del = "" if include_deleted else "AND deleted = 0"
            rows = self._conn.execute(
                f"SELECT * FROM keyframes WHERE day = ? {where_del} ORDER BY id DESC",
                (day,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_keyframe_by_id(self, keyframe_id: int) -> dict[str, Any] | None:
        """Fetch a single keyframe record by primary key."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM keyframes WHERE id = ?", (keyframe_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_segments_for_day(self, day: str) -> list[dict[str, Any]]:
        """Return chronological activity segments for a given date."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT s.*, k.caption AS kf_caption, k.file_path AS kf_path, k.deleted AS kf_deleted
                FROM activity_segments s
                LEFT JOIN keyframes k ON s.keyframe_id = k.id
                WHERE s.day = ?
                ORDER BY s.start_ts ASC, s.id ASC
                """,
                (day,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_day_stats(self, day: str) -> dict[str, Any]:
        """Compute duration totals, category breakdown, top apps, and switch count."""
        segments = self.get_segments_for_day(day)
        total_sec = 0
        idle_sec = 0
        private_sec = 0
        deep_work_sec = 0
        distracted_sec = 0
        category_secs: dict[str, int] = {}
        app_secs: dict[str, int] = {}
        context_switches = max(0, len(segments) - 1)

        for seg in segments:
            dur = int(seg["duration_sec"])
            total_sec += dur
            cat = seg["category"] or "other"
            category_secs[cat] = category_secs.get(cat, 0) + dur

            if seg["is_idle"]:
                idle_sec += dur
            elif seg["is_private"]:
                private_sec += dur
            else:
                app = seg["app_name"] or "Unknown"
                app_secs[app] = app_secs.get(app, 0) + dur

            fq = seg.get("focus_quality") or ""
            if fq == "deep_work" or cat in {"coding", "study", "writing", "design"}:
                if not seg["is_idle"]:
                    deep_work_sec += dur
            elif fq == "distracted" or cat in {"entertainment", "social"}:
                if not seg["is_idle"]:
                    distracted_sec += dur

        active_sec = max(0, total_sec - idle_sec)
        focus_score = 0
        if active_sec > 0:
            raw = (deep_work_sec * 100 + (active_sec - deep_work_sec - distracted_sec) * 55) / active_sec
            switch_penalty = min(20, context_switches // 8)
            focus_score = max(0, min(100, round(raw - switch_penalty)))

        top_apps = sorted(app_secs.items(), key=lambda x: x[1], reverse=True)[:8]
        return {
            "day": day,
            "total_tracked_sec": total_sec,
            "active_sec": active_sec,
            "idle_sec": idle_sec,
            "private_sec": private_sec,
            "deep_work_sec": deep_work_sec,
            "distracted_sec": distracted_sec,
            "context_switches": context_switches,
            "focus_score": focus_score,
            "category_breakdown": category_secs,
            "top_apps": [{"app": a, "seconds": s} for a, s in top_apps],
            "segment_count": len(segments),
        }

    def save_daily_summary(
        self,
        *,
        day: str,
        model_used: str,
        stats: dict[str, Any],
        summary_markdown: str,
        highlights: list[str],
        improvements: list[str],
        screenshots_cleaned: int = 0,
    ) -> None:
        """Upsert an end-of-day AI summary."""
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO daily_summaries (
                    day, created_at, model_used, total_tracked_sec, deep_work_sec,
                    distracted_sec, idle_sec, context_switches, focus_score,
                    summary_markdown, highlights_json, improvements_json,
                    category_breakdown_json, screenshots_cleaned
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(day) DO UPDATE SET
                    created_at = excluded.created_at,
                    model_used = excluded.model_used,
                    total_tracked_sec = excluded.total_tracked_sec,
                    deep_work_sec = excluded.deep_work_sec,
                    distracted_sec = excluded.distracted_sec,
                    idle_sec = excluded.idle_sec,
                    context_switches = excluded.context_switches,
                    focus_score = excluded.focus_score,
                    summary_markdown = excluded.summary_markdown,
                    highlights_json = excluded.highlights_json,
                    improvements_json = excluded.improvements_json,
                    category_breakdown_json = excluded.category_breakdown_json,
                    screenshots_cleaned = daily_summaries.screenshots_cleaned + excluded.screenshots_cleaned
                """,
                (
                    day,
                    _now_iso(),
                    model_used,
                    stats["total_tracked_sec"],
                    stats["deep_work_sec"],
                    stats["distracted_sec"],
                    stats["idle_sec"],
                    stats["context_switches"],
                    stats["focus_score"],
                    summary_markdown,
                    json.dumps(highlights),
                    json.dumps(improvements),
                    json.dumps(stats["category_breakdown"]),
                    screenshots_cleaned,
                ),
            )
            self._conn.commit()

    def get_summary(self, day: str) -> dict[str, Any] | None:
        """Fetch the daily summary for a specific date."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM daily_summaries WHERE day = ?", (day,)
            ).fetchone()
            if not row:
                return None
            return self._decode_summary_row(row)

    def list_summaries(self, limit: int = 14) -> list[dict[str, Any]]:
        """List recent daily summaries."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM daily_summaries ORDER BY day DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._decode_summary_row(r) for r in rows]

    @staticmethod
    def _decode_summary_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for json_col, target in [
            ("highlights_json", "highlights"),
            ("improvements_json", "improvements"),
            ("category_breakdown_json", "category_breakdown"),
        ]:
            try:
                item[target] = json.loads(item.pop(json_col))
            except (json.JSONDecodeError, TypeError):
                item[target] = [] if target != "category_breakdown" else {}
        return item

    def get_storage_usage(self) -> dict[str, Any]:
        """Count active non-deleted screenshots and total bytes."""
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS cnt, COALESCE(SUM(file_size_bytes), 0) AS bytes
                FROM keyframes WHERE deleted = 0
                """
            ).fetchone()
            return {
                "active_screenshots": int(row["cnt"]),
                "bytes": int(row["bytes"]),
                "mb": round(int(row["bytes"]) / (1024 * 1024), 2),
            }

    def get_oldest_active_keyframes(self, limit: int = 200) -> list[dict[str, Any]]:
        """Return oldest non-deleted keyframes for disk-cap pruning."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, file_path, file_size_bytes
                FROM keyframes
                WHERE deleted = 0
                ORDER BY id ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Companion Pet, Personality, Memory, Chat, Autonomy & Evolution ---

    def ensure_pet_profile(
        self, pet_id: str, name: str, skin: str, default_traits: dict[str, int]
    ) -> dict[str, Any]:
        """Ensure pet profile and persistent personality traits exist."""
        now = _now_iso()
        with self._lock:
            row = self._conn.execute("SELECT * FROM pets WHERE id = ?", (pet_id,)).fetchone()
            if not row:
                self._conn.execute(
                    """
                    INSERT INTO pets (id, name, skin, last_activity_at, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (pet_id, name, skin, now, now),
                )
            trow = self._conn.execute(
                "SELECT * FROM personality_traits WHERE pet_id = ?", (pet_id,)
            ).fetchone()
            if not trow:
                self._conn.execute(
                    """
                    INSERT INTO personality_traits (
                        pet_id, playfulness, curiosity, friendliness, energy,
                        mischievousness, intelligence_expression, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pet_id,
                        default_traits["playfulness"],
                        default_traits["curiosity"],
                        default_traits["friendliness"],
                        default_traits["energy"],
                        default_traits["mischievousness"],
                        default_traits["intelligence_expression"],
                        now,
                    ),
                )
            self._conn.commit()
        return self.get_pet_profile(pet_id)

    def get_pet_profile(self, pet_id: str = "default") -> dict[str, Any]:
        """Return combined pet state and personality traits."""
        with self._lock:
            pet = self._conn.execute("SELECT * FROM pets WHERE id = ?", (pet_id,)).fetchone()
            traits = self._conn.execute(
                "SELECT * FROM personality_traits WHERE pet_id = ?", (pet_id,)
            ).fetchone()
            if not pet:
                return {}
            data = dict(pet)
            for col, target in [
                ("unlocked_accessories_json", "unlocked_accessories"),
                ("unlocked_skills_json", "unlocked_skills"),
            ]:
                try:
                    data[target] = json.loads(data.pop(col))
                except (json.JSONDecodeError, TypeError):
                    data[target] = []
            data["traits"] = dict(traits) if traits else {}
            return data

    def update_pet_fields(self, pet_id: str, updates: dict[str, Any]) -> None:
        """Update allowed columns on pets table."""
        allowed = {
            "name",
            "skin",
            "energy",
            "happiness",
            "curiosity_drive",
            "current_activity",
            "last_activity_at",
            "last_proactive_at",
            "user_emotion",
            "user_emotion_corrected",
            "physical_xp",
            "intellectual_xp",
            "personality_xp",
            "physical_stage",
            "intellectual_stage",
            "personality_stage",
            "unlocked_accessories_json",
            "unlocked_skills_json",
        }
        filtered = {k: v for k, v in updates.items() if k in allowed}
        if not filtered:
            return
        assigns = ", ".join(f"{k} = ?" for k in filtered)
        values = list(filtered.values()) + [pet_id]
        with self._lock:
            self._conn.execute(f"UPDATE pets SET {assigns} WHERE id = ?", values)
            self._conn.commit()

    def update_personality_traits(self, pet_id: str, traits: dict[str, int]) -> None:
        """Persist updated 0-100 personality trait values."""
        allowed = (
            "playfulness",
            "curiosity",
            "friendliness",
            "energy",
            "mischievousness",
            "intelligence_expression",
        )
        filtered = {k: max(0, min(100, int(traits[k]))) for k in allowed if k in traits}
        if not filtered:
            return
        filtered["updated_at"] = _now_iso()
        assigns = ", ".join(f"{k} = ?" for k in filtered)
        values = list(filtered.values()) + [pet_id]
        with self._lock:
            self._conn.execute(
                f"UPDATE personality_traits SET {assigns} WHERE pet_id = ?", values
            )
            self._conn.commit()

    def add_memory(
        self,
        *,
        pet_id: str = "default",
        memory_type: str,
        content: str,
        importance: float = 0.6,
        confidence: float = 0.85,
        source: str = "conversation",
        embedding: list[float] | None = None,
        pinned: bool = False,
    ) -> int:
        """Insert a structured long-term memory or refresh if identical content exists."""
        now = _now_iso()
        clean_content = content.strip()
        with self._lock:
            existing = self._conn.execute(
                """
                SELECT id, importance FROM memories
                WHERE pet_id = ? AND memory_type = ? AND lower(content) = lower(?)
                LIMIT 1
                """,
                (pet_id, memory_type, clean_content),
            ).fetchone()
            if existing:
                new_imp = max(float(existing["importance"]), float(importance))
                self._conn.execute(
                    """
                    UPDATE memories
                    SET importance = ?, confidence = ?, updated_at = ?, last_accessed_at = ?
                    WHERE id = ?
                    """,
                    (new_imp, confidence, now, now, existing["id"]),
                )
                self._conn.commit()
                return int(existing["id"])

            cur = self._conn.execute(
                """
                INSERT INTO memories (
                    pet_id, memory_type, content, importance, confidence, source,
                    embedding_json, pinned, access_count, last_accessed_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    pet_id,
                    memory_type,
                    clean_content,
                    float(importance),
                    float(confidence),
                    source,
                    json.dumps(embedding or []),
                    int(pinned),
                    now,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_memories(
        self,
        *,
        pet_id: str = "default",
        memory_type: str | None = None,
        search: str = "",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """List memories filtered optionally by type and substring query."""
        with self._lock:
            clauses = ["pet_id = ?"]
            params: list[Any] = [pet_id]
            if memory_type and memory_type != "all":
                clauses.append("memory_type = ?")
                params.append(memory_type)
            if search.strip():
                clauses.append("lower(content) LIKE ?")
                params.append(f"%{search.strip().lower()}%")
            where_sql = " AND ".join(clauses)
            params.append(limit)
            rows = self._conn.execute(
                f"""
                SELECT * FROM memories
                WHERE {where_sql}
                ORDER BY pinned DESC, importance DESC, updated_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                try:
                    item["embedding"] = json.loads(item.pop("embedding_json") or "[]")
                except (json.JSONDecodeError, TypeError):
                    item["embedding"] = []
                out.append(item)
            return out

    def update_memory(self, memory_id: int, fields: dict[str, Any]) -> bool:
        """Edit an existing memory record (content, memory_type, importance, pinned)."""
        updates: dict[str, Any] = {}
        if "content" in fields and str(fields["content"]).strip():
            updates["content"] = str(fields["content"]).strip()
        if "memory_type" in fields:
            updates["memory_type"] = str(fields["memory_type"]).strip()
        if "importance" in fields:
            updates["importance"] = max(0.1, min(1.0, float(fields["importance"])))
        if "pinned" in fields:
            updates["pinned"] = int(bool(fields["pinned"]))
        if not updates:
            return False
        updates["updated_at"] = _now_iso()
        assigns = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [memory_id]
        with self._lock:
            cur = self._conn.execute(f"UPDATE memories SET {assigns} WHERE id = ?", values)
            self._conn.commit()
            return cur.rowcount > 0

    def delete_memory(self, memory_id: int) -> bool:
        """Delete a stored long-term memory."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def touch_memories(self, memory_ids: list[int]) -> None:
        """Increment access count and refresh last_accessed_at for retrieved memories."""
        if not memory_ids:
            return
        now = _now_iso()
        placeholders = ",".join("?" for _ in memory_ids)
        with self._lock:
            self._conn.execute(
                f"""
                UPDATE memories
                SET access_count = access_count + 1, last_accessed_at = ?
                WHERE id IN ({placeholders})
                """,
                [now, *memory_ids],
            )
            self._conn.commit()

    def add_message(
        self,
        *,
        pet_id: str = "default",
        day: str,
        role: str,
        content: str,
        detected_emotion: str = "neutral",
        pet_mood: str = "happy",
        memory_ids: list[int] | None = None,
    ) -> int:
        """Store a chat message in conversation history."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO messages (
                    pet_id, day, role, content, detected_emotion, pet_mood,
                    memory_ids_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pet_id,
                    day,
                    role,
                    content,
                    detected_emotion,
                    pet_mood,
                    json.dumps(memory_ids or []),
                    _now_iso(),
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_recent_messages(
        self, pet_id: str = "default", limit: int = 30
    ) -> list[dict[str, Any]]:
        """Return recent messages in chronological order."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM messages
                WHERE pet_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (pet_id, limit),
            ).fetchall()
            out = []
            for r in reversed(rows):
                item = dict(r)
                try:
                    item["memory_ids"] = json.loads(item.pop("memory_ids_json") or "[]")
                except (json.JSONDecodeError, TypeError):
                    item["memory_ids"] = []
                out.append(item)
            return out

    def correct_message_emotion(self, message_id: int, emotion: str) -> bool:
        """Let the user correct a misdetected emotion on a message."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE messages SET corrected_emotion = ? WHERE id = ?",
                (emotion.strip().lower(), message_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def add_life_event(
        self,
        *,
        pet_id: str = "default",
        day: str,
        event_type: str,
        title: str,
        description: str,
        is_fictional: bool = False,
    ) -> int:
        """Record an autonomous pet activity, greeting, or clearly marked fictional dream."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO pet_life_events (
                    pet_id, day, event_type, title, description, is_fictional, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pet_id,
                    day,
                    event_type,
                    title,
                    description,
                    int(is_fictional),
                    _now_iso(),
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_life_events(
        self, pet_id: str = "default", limit: int = 25
    ) -> list[dict[str, Any]]:
        """Return recent autonomous life events and fictional dreams."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM pet_life_events
                WHERE pet_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (pet_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_evolution_milestone(
        self, *, pet_id: str = "default", axis: str, milestone: str, details: str
    ) -> int:
        """Log a physical, intellectual, or personality evolution milestone."""
        with self._lock:
            existing = self._conn.execute(
                """
                SELECT id FROM evolution_history
                WHERE pet_id = ? AND axis = ? AND milestone = ?
                LIMIT 1
                """,
                (pet_id, axis, milestone),
            ).fetchone()
            if existing:
                return int(existing["id"])
            cur = self._conn.execute(
                """
                INSERT INTO evolution_history (pet_id, axis, milestone, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (pet_id, axis, milestone, details, _now_iso()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_evolution_history(
        self, pet_id: str = "default", limit: int = 30
    ) -> list[dict[str, Any]]:
        """List unlocked evolution milestones newest-first."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM evolution_history
                WHERE pet_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (pet_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- To-Do Quest Log ---

    def add_todo(
        self,
        *,
        title: str,
        day: str | None = None,
        source: str = "user",
        priority: str = "normal",
    ) -> int:
        """Add a to-do item, deduplicating identical open titles."""
        clean = title.strip()
        if not clean:
            return 0
        target_day = day or today_str()
        with self._lock:
            existing = self._conn.execute(
                """
                SELECT id FROM todos
                WHERE completed = 0 AND lower(title) = lower(?)
                LIMIT 1
                """,
                (clean,),
            ).fetchone()
            if existing:
                return int(existing["id"])
            cur = self._conn.execute(
                """
                INSERT INTO todos (day, title, source, priority, completed, created_at)
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                (target_day, clean[:220], source, priority, _now_iso()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_todos(
        self, *, include_completed: bool = True, limit: int = 60
    ) -> list[dict[str, Any]]:
        """List to-do items with incomplete tasks first."""
        with self._lock:
            where = "" if include_completed else "WHERE completed = 0"
            rows = self._conn.execute(
                f"""
                SELECT * FROM todos
                {where}
                ORDER BY completed ASC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_todo(self, todo_id: int, fields: dict[str, Any]) -> bool:
        """Update title, priority, or completion state of a to-do item."""
        updates: dict[str, Any] = {}
        if "title" in fields and str(fields["title"]).strip():
            updates["title"] = str(fields["title"]).strip()[:220]
        if "priority" in fields and fields["priority"] in {"high", "normal"}:
            updates["priority"] = fields["priority"]
        if "completed" in fields:
            done = bool(fields["completed"])
            updates["completed"] = int(done)
            updates["completed_at"] = _now_iso() if done else ""
        if not updates:
            return False
        assigns = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [todo_id]
        with self._lock:
            cur = self._conn.execute(f"UPDATE todos SET {assigns} WHERE id = ?", values)
            self._conn.commit()
            return cur.rowcount > 0

    def delete_todo(self, todo_id: int) -> bool:
        """Delete a to-do item permanently."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # --- Phase 1: Personal Computer Memory Index ---

    def upsert_computer_index(
        self,
        *,
        source_type: str,
        source_id: str,
        day: str,
        start_ts: str,
        end_ts: str,
        duration_sec: int,
        app_name: str,
        window_title: str,
        category: str,
        text_content: str,
        files: list[str] | None = None,
        domains: list[str] | None = None,
        errors: list[str] | None = None,
        embedding: list[float] | None = None,
        commit: bool = True,
    ) -> int:
        """Insert or update an indexed activity/screenshot/summary chunk and sync FTS5."""
        files_list = files or []
        domains_list = domains or []
        errors_list = errors or []
        emb_json = json.dumps(embedding) if embedding is not None else None
        now = _now_iso()
        with self._lock:
            existing = self._conn.execute(
                "SELECT id, embedding_json FROM computer_index WHERE source_type = ? AND source_id = ?",
                (source_type, source_id),
            ).fetchone()
            final_emb = emb_json if emb_json is not None else (
                existing["embedding_json"] if existing else "[]"
            )
            if existing:
                doc_id = int(existing["id"])
                self._conn.execute(
                    """
                    UPDATE computer_index
                    SET day = ?, start_ts = ?, end_ts = ?, duration_sec = ?,
                        app_name = ?, window_title = ?, category = ?, text_content = ?,
                        files_json = ?, domains_json = ?, errors_json = ?,
                        embedding_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        day, start_ts, end_ts, int(duration_sec),
                        app_name, window_title, category, text_content,
                        json.dumps(files_list), json.dumps(domains_list), json.dumps(errors_list),
                        final_emb, now, doc_id,
                    ),
                )
            else:
                cur = self._conn.execute(
                    """
                    INSERT INTO computer_index (
                        source_type, source_id, day, start_ts, end_ts, duration_sec,
                        app_name, window_title, category, text_content,
                        files_json, domains_json, errors_json, embedding_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_type, source_id, day, start_ts, end_ts, int(duration_sec),
                        app_name, window_title, category, text_content,
                        json.dumps(files_list), json.dumps(domains_list), json.dumps(errors_list),
                        final_emb, now,
                    ),
                )
                doc_id = int(cur.lastrowid)

            if self._fts_enabled:
                artifacts_txt = " ".join(files_list + domains_list + errors_list)
                self._conn.execute(
                    "DELETE FROM computer_index_fts WHERE doc_id = ?", (str(doc_id),)
                )
                self._conn.execute(
                    """
                    INSERT INTO computer_index_fts (
                        doc_id, app_name, window_title, text_content, artifacts, category
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (str(doc_id), app_name, window_title, text_content, artifacts_txt, category),
                )
            if commit:
                self._conn.commit()
            return doc_id

    def commit(self) -> None:
        """Flush any batched uncommitted writes in a single transaction."""
        with self._lock:
            self._conn.commit()

    @staticmethod
    def _decode_computer_row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for col, key in (
            ("files_json", "files"),
            ("domains_json", "domains"),
            ("errors_json", "errors"),
            ("embedding_json", "embedding"),
        ):
            try:
                d[key] = json.loads(d.pop(col, "[]") or "[]")
            except (json.JSONDecodeError, TypeError):
                d[key] = []
        return d

    def list_computer_index(
        self,
        *,
        start_day: str | None = None,
        end_day: str | None = None,
        limit: int = 400,
    ) -> list[dict[str, Any]]:
        """List indexed computer memory rows optionally bounded by day range."""
        clauses: list[str] = []
        params: list[Any] = []
        if start_day:
            clauses.append("day >= ?")
            params.append(start_day)
        if end_day:
            clauses.append("day <= ?")
            params.append(end_day)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM computer_index {where} ORDER BY start_ts DESC LIMIT ?",
                params,
            ).fetchall()
            return [self._decode_computer_row(r) for r in rows]

    def search_computer_index_fts(
        self,
        fts_query: str,
        *,
        start_day: str | None = None,
        end_day: str | None = None,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        """Run fast FTS5 keyword search over computer_index when supported."""
        if not self._fts_enabled or not fts_query.strip():
            return []
        clauses: list[str] = ["computer_index_fts MATCH ?"]
        params: list[Any] = [fts_query]
        if start_day:
            clauses.append("c.day >= ?")
            params.append(start_day)
        if end_day:
            clauses.append("c.day <= ?")
            params.append(end_day)
        params.append(limit)
        with self._lock:
            try:
                rows = self._conn.execute(
                    f"""
                    SELECT c.*, bm25(computer_index_fts) AS bm25_rank
                    FROM computer_index_fts
                    JOIN computer_index c ON c.id = CAST(computer_index_fts.doc_id AS INTEGER)
                    WHERE {' AND '.join(clauses)}
                    ORDER BY bm25_rank ASC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()
                return [self._decode_computer_row(r) for r in rows]
            except sqlite3.OperationalError:
                return []

    def get_unembedded_computer_index(self, limit: int = 12) -> list[dict[str, Any]]:
        """Return newest indexed rows that do not yet have vector embeddings."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM computer_index
                WHERE embedding_json = '[]' OR embedding_json = ''
                ORDER BY start_ts DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [self._decode_computer_row(r) for r in rows]

    def update_computer_index_embedding(self, doc_id: int, embedding: list[float]) -> bool:
        """Persist vector embedding for an indexed computer memory entry."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE computer_index SET embedding_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(embedding), _now_iso(), doc_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def get_computer_index_stats(self) -> dict[str, Any]:
        """Return counts and date coverage for the Personal Computer Memory index."""
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN source_type = 'segment' THEN 1 ELSE 0 END) AS segments,
                    SUM(CASE WHEN source_type = 'keyframe' THEN 1 ELSE 0 END) AS keyframes,
                    SUM(CASE WHEN source_type = 'summary' THEN 1 ELSE 0 END) AS summaries,
                    SUM(CASE WHEN embedding_json != '[]' AND embedding_json != '' THEN 1 ELSE 0 END) AS embedded,
                    MIN(day) AS first_day,
                    MAX(day) AS last_day
                FROM computer_index
                """
            ).fetchone()
            return {
                "total": int(row["total"] or 0),
                "segments": int(row["segments"] or 0),
                "keyframes": int(row["keyframes"] or 0),
                "summaries": int(row["summaries"] or 0),
                "embedded": int(row["embedded"] or 0),
                "first_day": row["first_day"] or "",
                "last_day": row["last_day"] or "",
                "fts_enabled": self._fts_enabled,
            }

    def fetch_activity_for_indexing(self, days_back: int = 30) -> dict[str, list[dict[str, Any]]]:
        """Fetch non-private, non-idle activity segments, analyzed keyframes, and summaries."""
        with self._lock:
            segs = self._conn.execute(
                """
                SELECT id, day, start_ts, end_ts, duration_sec, app_name, window_title,
                       category, vision_caption, focus_quality
                FROM activity_segments
                WHERE is_private = 0 AND is_idle = 0
                  AND day >= date('now', 'localtime', ?)
                ORDER BY id DESC
                LIMIT 5000
                """,
                (f"-{max(1, int(days_back))} day",),
            ).fetchall()
            kfs = self._conn.execute(
                """
                SELECT id, day, ts, app_name, window_title, category, caption, focus_quality
                FROM keyframes
                WHERE status = 'analyzed' AND caption != ''
                  AND day >= date('now', 'localtime', ?)
                ORDER BY id DESC
                LIMIT 2000
                """,
                (f"-{max(1, int(days_back))} day",),
            ).fetchall()
            sums = self._conn.execute(
                """
                SELECT day, created_at, focus_score, deep_work_sec, distracted_sec,
                       summary_markdown, highlights_json, improvements_json
                FROM daily_summaries
                ORDER BY day DESC
                LIMIT 60
                """
            ).fetchall()
            return {
                "segments": [dict(r) for r in segs],
                "keyframes": [dict(r) for r in kfs],
                "summaries": [dict(r) for r in sums],
            }

    def get_indexed_days(self, limit: int = 14) -> list[str]:
        """Return distinct calendar days present in computer_index newest-first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT day FROM computer_index ORDER BY day DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [str(r["day"]) for r in rows]

    # --- Phase 3: Task Reports ---

    def save_task_report(
        self,
        *,
        task_type: str,
        title: str,
        day: str,
        source_files: list[str],
        report_path: str,
        markdown_content: str,
        model_used: str,
    ) -> int:
        """Persist a locally generated task report."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO task_reports (
                    task_type, title, day, source_files_json, report_path,
                    markdown_content, model_used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_type,
                    title[:200],
                    day,
                    json.dumps(source_files),
                    report_path,
                    markdown_content,
                    model_used,
                    _now_iso(),
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    @staticmethod
    def _decode_report_row(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        try:
            d["source_files"] = json.loads(d.pop("source_files_json", "[]") or "[]")
        except (json.JSONDecodeError, TypeError):
            d["source_files"] = []
        return d

    def list_task_reports(self, limit: int = 25) -> list[dict[str, Any]]:
        """List saved task reports newest-first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM task_reports ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._decode_report_row(r) for r in rows]

    def get_task_report(self, report_id: int) -> dict[str, Any] | None:
        """Return one task report by id."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM task_reports WHERE id = ?", (report_id,)
            ).fetchone()
            return self._decode_report_row(row) if row else None

    def delete_task_report(self, report_id: int) -> dict[str, Any] | None:
        """Delete a task report record and return its previous row (for optional file cleanup)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM task_reports WHERE id = ?", (report_id,)
            ).fetchone()
            if not row:
                return None
            self._conn.execute("DELETE FROM task_reports WHERE id = ?", (report_id,))
            self._conn.commit()
            return self._decode_report_row(row)

    # --- Phase 4: Auditable Capture History ---

    def log_capture_audit(
        self,
        *,
        ts: str,
        day: str,
        decision: str,
        app_name: str,
        reason: str = "",
        redacted_types: list[str] | None = None,
    ) -> int:
        """Record an auditable privacy/capture decision for every tick."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO capture_audit_log (
                    ts, day, decision, app_name, reason, redacted_types_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ts, day, decision, app_name[:80], reason[:200], json.dumps(redacted_types or [])),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_capture_audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return newest auditable capture decisions."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM capture_audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                try:
                    d["redacted_types"] = json.loads(d.pop("redacted_types_json", "[]") or "[]")
                except (json.JSONDecodeError, TypeError):
                    d["redacted_types"] = []
                out.append(d)
            return out

    def get_capture_audit_summary(self, day: str | None = None) -> dict[str, int]:
        """Return counts grouped by decision for today or a specified day."""
        target = day or today_str()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT decision, COUNT(*) AS cnt
                FROM capture_audit_log
                WHERE day = ?
                GROUP BY decision
                """,
                (target,),
            ).fetchall()
            return {str(r["decision"]): int(r["cnt"] or 0) for r in rows}

    def prune_capture_audit_log(self, keep_days: int = 14) -> int:
        """Trim audit entries older than keep_days."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM capture_audit_log WHERE day < date('now', 'localtime', ?)",
                (f"-{max(1, int(keep_days))} day",),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)
