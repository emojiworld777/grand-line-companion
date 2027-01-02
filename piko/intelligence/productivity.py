"""Phase 5: Personal Productivity Intelligence — customizable answers to 'Where is my time going?'."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from ..config import AppConfig
from ..db import ActivityDB

IGNORE_PROJECT_TOKENS = {
    "google chrome", "microsoft edge", "mozilla firefox", "brave", "new tab",
    "antigravity", "visual studio code", "file explorer", "desktop", "untitled",
    "downloads", "documents", "windows", "settings", "youtube", "gmail",
}

KNOWN_PROJECT_PATTERNS = (
    re.compile(r"(?:piko-pet|grand-line-companion)", re.I),
    re.compile(r"\b([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]{2,36})\b"),  # GitHub owner/repo
    re.compile(r"\b([a-zA-Z][a-zA-Z0-9_-]{3,28}(?:App|Bot|Pet|API|UI|Automation|Companion|Project|Studio))\b"),
    re.compile(r"[\\/](?:scratch|projects|repos|work)[\\/]([A-Za-z0-9_.-]{2,32})", re.I),
)


def _fmt_hm(sec: int) -> str:
    sec = max(0, int(sec))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m"
    return f"{m}m" if m else f"{s}s"


def classify_productivity(app_name: str, category: str, cfg: AppConfig) -> str:
    """Classify an activity segment using the USER's customizable productivity rules."""
    app_l = (app_name or "").strip().lower()
    cat_l = (category or "other").strip().lower()
    prod_apps = {a.strip().lower() for a in (cfg.productive_apps or [])}
    prod_cats = {c.strip().lower() for c in (cfg.productive_categories or [])}
    dist_cats = {c.strip().lower() for c in (cfg.distracted_categories or [])}

    if app_l in prod_apps or any(pa in app_l for pa in prod_apps if pa):
        return "productive"
    if cat_l in prod_cats:
        return "productive"
    if cat_l in dist_cats:
        return "distracting"
    return "neutral"


def extract_project_label(app_name: str, window_title: str, category: str) -> str:
    """Infer a concise project name from window titles or fall back to app/category group."""
    title = (window_title or "").strip()
    low = title.lower()
    if "grand line" in low or "grand-line-companion" in low or "piko-pet" in low or "piko" in low:
        return "grand-line-companion"
    for pat in KNOWN_PROJECT_PATTERNS[1:]:
        m = pat.search(title)
        if m:
            cand = m.group(1).strip(" -|—/")
            if cand.lower() not in IGNORE_PROJECT_TOKENS and len(cand) >= 3:
                return cand[:34]
    # IDE titles often use "file.py — ProjectName — Visual Studio Code"
    parts = [p.strip() for p in re.split(r"\s+[—–-]\s+", title) if p.strip()]
    if len(parts) >= 2 and category in {"coding", "writing", "design"}:
        cand = parts[-2] if parts[-1].lower() in IGNORE_PROJECT_TOKENS else parts[0]
        if cand.lower() not in IGNORE_PROJECT_TOKENS and len(cand) >= 3:
            return cand[:34]
    if category == "study":
        return "Research & Study"
    if category == "entertainment":
        return "Entertainment"
    if category == "social":
        return "Social & Messaging"
    return f"General ({app_name})"


class ProductivityEngine:
    """Computes hourly patterns, project splits, switching, focus sessions, and tailored advice."""

    def __init__(self, db: ActivityDB) -> None:
        self.db = db

    def build_report(
        self,
        cfg: AppConfig,
        *,
        days: int = 7,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Build a comprehensive 'Where is my time going?' intelligence report."""
        ref = now or datetime.now()
        days = max(1, min(60, int(days)))
        end_day = ref.strftime("%Y-%m-%d")
        start_day = (ref - timedelta(days=days - 1)).strftime("%Y-%m-%d")

        with self.db._lock:
            rows = [
                dict(r)
                for r in self.db._conn.execute(
                    """
                    SELECT day, start_ts, end_ts, duration_sec, app_name, window_title, category
                    FROM activity_segments
                    WHERE is_private = 0 AND is_idle = 0
                      AND day >= ? AND day <= ?
                    ORDER BY start_ts ASC
                    """,
                    (start_day, end_day),
                ).fetchall()
            ]

        total_sec = 0
        bucket_sec = {"productive": 0, "neutral": 0, "distracting": 0}
        by_app: dict[str, dict[str, Any]] = {}
        by_project: dict[str, int] = defaultdict(int)
        by_hour: list[dict[str, Any]] = [
            {"hour": h, "productive": 0, "neutral": 0, "distracting": 0, "switches": 0}
            for h in range(24)
        ]
        by_day: dict[str, dict[str, Any]] = {}

        total_switches = 0
        prev_app = ""
        prev_end_dt: datetime | None = None
        curr_block_sec = 0
        block_durations: list[int] = []
        focus_streak_sec = 0
        focus_sessions: list[dict[str, Any]] = []
        focus_start_ts = ""

        def _flush_focus(end_ts: str, day_str: str) -> None:
            nonlocal focus_streak_sec, focus_start_ts
            if focus_streak_sec >= 900:  # >= 15 min uninterrupted productive session
                focus_sessions.append(
                    {
                        "day": day_str,
                        "start_ts": focus_start_ts,
                        "end_ts": end_ts,
                        "duration_sec": focus_streak_sec,
                    }
                )
            focus_streak_sec = 0
            focus_start_ts = ""

        for r in rows:
            dur = max(0, int(r["duration_sec"] or 0))
            if dur == 0:
                continue
            app = str(r["app_name"])
            title = str(r["window_title"] or "")
            cat = str(r["category"] or "other")
            day_str = str(r["day"])
            bucket = classify_productivity(app, cat, cfg)

            total_sec += dur
            bucket_sec[bucket] += dur

            app_rec = by_app.setdefault(
                app, {"app_name": app, "duration_sec": 0, "category": cat, "bucket": bucket}
            )
            app_rec["duration_sec"] += dur

            proj = extract_project_label(app, title, cat)
            by_project[proj] += dur

            day_rec = by_day.setdefault(
                day_str,
                {"day": day_str, "active_sec": 0, "productive_sec": 0, "distracting_sec": 0, "switches": 0, "focus_sessions": 0},
            )
            day_rec["active_sec"] += dur
            if bucket == "productive":
                day_rec["productive_sec"] += dur
            elif bucket == "distracting":
                day_rec["distracting_sec"] += dur

            try:
                st_dt = datetime.fromisoformat(r["start_ts"])
                raw_en = datetime.fromisoformat(r["end_ts"])
                en_dt = max(raw_en, st_dt + timedelta(seconds=dur))
                hr = max(0, min(23, st_dt.hour))
            except ValueError:
                st_dt, en_dt, hr = None, None, 12

            by_hour[hr][bucket] += dur

            # Switching & uninterrupted block math
            gap_sec = (st_dt - prev_end_dt).total_seconds() if (st_dt and prev_end_dt) else 0
            same_session = prev_end_dt is not None and 0 <= gap_sec <= 180
            if same_session and app != prev_app:
                total_switches += 1
                day_rec["switches"] += 1
                by_hour[hr]["switches"] += 1
                if curr_block_sec > 0:
                    block_durations.append(curr_block_sec)
                curr_block_sec = dur
            elif same_session:
                curr_block_sec += dur
            else:
                if curr_block_sec > 0:
                    block_durations.append(curr_block_sec)
                curr_block_sec = dur

            if bucket == "productive" and (same_session or focus_streak_sec == 0):
                if focus_streak_sec == 0:
                    focus_start_ts = r["start_ts"]
                focus_streak_sec += dur
            elif bucket == "productive":
                _flush_focus(r["end_ts"], day_str)
                focus_start_ts = r["start_ts"]
                focus_streak_sec = dur
            else:
                _flush_focus(r["end_ts"], day_str)

            prev_app = app
            prev_end_dt = en_dt

        if curr_block_sec > 0:
            block_durations.append(curr_block_sec)
        if rows:
            _flush_focus(rows[-1]["end_ts"], rows[-1]["day"])

        for fs in focus_sessions:
            if fs["day"] in by_day:
                by_day[fs["day"]]["focus_sessions"] += 1

        # Rollups
        apps_sorted = sorted(by_app.values(), key=lambda x: x["duration_sec"], reverse=True)[:10]
        for a in apps_sorted:
            a["pct"] = round((a["duration_sec"] / max(1, total_sec)) * 100, 1)

        projects_sorted = [
            {
                "project": name,
                "duration_sec": sec,
                "pct": round((sec / max(1, total_sec)) * 100, 1),
            }
            for name, sec in sorted(by_project.items(), key=lambda x: x[1], reverse=True)[:8]
        ]

        active_hours = max(0.25, total_sec / 3600.0)
        switches_per_hr = round(total_switches / active_hours, 1)
        avg_block_min = round((sum(block_durations) / max(1, len(block_durations))) / 60, 1)
        longest_focus_min = round(max((s["duration_sec"] for s in focus_sessions), default=0) / 60, 1)
        sessions_25m = sum(1 for s in focus_sessions if s["duration_sec"] >= 1500)

        peak_focus_hr = max(by_hour, key=lambda x: x["productive"])
        peak_switch_hr = max(by_hour, key=lambda x: x["switches"])

        trend = [by_day[d] for d in sorted(by_day.keys())]
        prod_pct = round((bucket_sec["productive"] / max(1, total_sec)) * 100, 1)
        dist_pct = round((bucket_sec["distracting"] / max(1, total_sec)) * 100, 1)

        suggestions = self._generate_suggestions(
            total_sec=total_sec,
            prod_pct=prod_pct,
            dist_pct=dist_pct,
            switches_per_hr=switches_per_hr,
            avg_block_min=avg_block_min,
            longest_focus_min=longest_focus_min,
            peak_focus_hr=peak_focus_hr,
            peak_switch_hr=peak_switch_hr,
            top_project=projects_sorted[0] if projects_sorted else None,
        )

        narrative = self._build_narrative(
            days=days,
            total_sec=total_sec,
            prod_pct=prod_pct,
            dist_pct=dist_pct,
            projects=projects_sorted,
            peak_focus_hr=peak_focus_hr,
        )

        return {
            "window_days": days,
            "start_day": start_day,
            "end_day": end_day,
            "total_active_sec": total_sec,
            "buckets": {
                "productive_sec": bucket_sec["productive"],
                "neutral_sec": bucket_sec["neutral"],
                "distracting_sec": bucket_sec["distracting"],
                "productive_pct": prod_pct,
                "distracting_pct": dist_pct,
            },
            "switching": {
                "total_switches": total_switches,
                "switches_per_hr": switches_per_hr,
                "avg_block_min": avg_block_min,
                "peak_switch_hour": peak_switch_hr["hour"] if peak_switch_hr["switches"] > 0 else None,
                "peak_switch_count": peak_switch_hr["switches"],
            },
            "focus_sessions": {
                "count_15m": len(focus_sessions),
                "count_25m": sessions_25m,
                "longest_min": longest_focus_min,
                "peak_focus_hour": peak_focus_hr["hour"] if peak_focus_hr["productive"] > 0 else None,
            },
            "hourly": by_hour,
            "daily_trend": trend,
            "projects": projects_sorted,
            "apps": apps_sorted,
            "narrative": narrative,
            "suggestions": suggestions,
            "rules": {
                "productive_categories": cfg.productive_categories,
                "distracted_categories": cfg.distracted_categories,
                "productive_apps": cfg.productive_apps,
            },
        }

    @staticmethod
    def _build_narrative(
        *,
        days: int,
        total_sec: int,
        prod_pct: float,
        dist_pct: float,
        projects: list[dict[str, Any]],
        peak_focus_hr: dict[str, Any],
    ) -> str:
        if total_sec == 0:
            return f"No active non-private work recorded in the last {days} day(s) yet."
        top_p = f"Top project: {projects[0]['project']} ({_fmt_hm(projects[0]['duration_sec'])}, {projects[0]['pct']}%)." if projects else ""
        pk = f" Peak deep-work hour: {peak_focus_hr['hour']:02d}:00." if peak_focus_hr["productive"] > 0 else ""
        return (
            f"Over the last {days} day(s), you logged {_fmt_hm(total_sec)} active: "
            f"{prod_pct}% in your productive rules and {dist_pct}% in distracting rules. "
            f"{top_p}{pk}"
        ).strip()

    @staticmethod
    def _generate_suggestions(
        *,
        total_sec: int,
        prod_pct: float,
        dist_pct: float,
        switches_per_hr: float,
        avg_block_min: float,
        longest_focus_min: float,
        peak_focus_hr: dict[str, Any],
        peak_switch_hr: dict[str, Any],
        top_project: dict[str, Any] | None,
    ) -> list[str]:
        if total_sec < 300:
            return ["Keep tracking for at least 15–30 minutes to unlock tailored hourly & switching patterns."]
        tips: list[str] = []
        if switches_per_hr >= 35:
            pk = f" (worst around {peak_switch_hr['hour']:02d}:00)" if peak_switch_hr["switches"] > 0 else ""
            tips.append(
                f"Context switching is high ({switches_per_hr}/hr{pk}). Batch chat/browsing into 2 short check-ins."
            )
        if avg_block_min < 6.0:
            tips.append(
                f"Average uninterrupted block is {avg_block_min}m. Try aiming for one 25-min full-screen sprint."
            )
        if peak_focus_hr["productive"] >= 1800:
            tips.append(
                f"Protect your peak focus hour ({peak_focus_hr['hour']:02d}:00–{(peak_focus_hr['hour'] + 1) % 24:02d}:00) for your hardest task."
            )
        if dist_pct >= 25.0:
            tips.append(
                f"{dist_pct}% of active time fell under your distracting rules. If an app is actually work, reclassify it below."
            )
        if longest_focus_min >= 25.0:
            tips.append(
                f"Strong deep work stamina — longest uninterrupted focus session was {longest_focus_min}m!"
            )
        if not tips and top_project:
            tips.append(f"Steady focus on {top_project['project']} ({prod_pct}% productive). Keep pacing breaks every 50m.")
        return tips[:5]
