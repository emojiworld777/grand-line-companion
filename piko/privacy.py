"""Privacy blocklist checking and screenshot retention cleanup."""

from __future__ import annotations

import shutil
from datetime import datetime, timedelta
from pathlib import Path

from .config import AppConfig
from .db import ActivityDB


def is_private_context(app_name: str, window_title: str, cfg: AppConfig) -> bool:
    """Return True if the active app or window title matches the privacy blocklist."""
    app_l = (app_name or "").strip().lower()
    title_l = (window_title or "").strip().lower()

    for proc in cfg.privacy_processes:
        proc_l = proc.strip().lower()
        if proc_l and (app_l == proc_l or proc_l in app_l):
            return True

    for kw in cfg.privacy_keywords:
        kw_l = kw.strip().lower()
        if kw_l and (kw_l in title_l or kw_l in app_l):
            return True

    return False


def delete_screenshots_for_day(
    db: ActivityDB, screenshots_root: Path, day: str
) -> dict[str, int]:
    """Delete raw screenshot files for a day while preserving text summaries."""
    keyframes = db.get_keyframes_for_day(day, include_deleted=False)
    deleted_ids: list[int] = []
    files_removed = 0
    bytes_freed = 0

    for kf in keyframes:
        fp = Path(kf["file_path"])
        if fp.exists() and fp.is_file():
            try:
                bytes_freed += fp.stat().st_size
                fp.unlink()
                files_removed += 1
            except OSError:
                continue
        deleted_ids.append(int(kf["id"]))

    db.mark_keyframes_deleted(deleted_ids)

    day_dir = Path(screenshots_root) / day
    if day_dir.exists() and day_dir.is_dir():
        try:
            shutil.rmtree(day_dir, ignore_errors=True)
        except OSError:
            pass

    return {"files_removed": files_removed, "bytes_freed": bytes_freed}


def enforce_retention(
    db: ActivityDB, screenshots_root: Path, cfg: AppConfig, now: datetime | None = None
) -> dict[str, int]:
    """Enforce retention age limits and max disk cap across screenshot folders."""
    now = now or datetime.now()
    files_removed = 0
    bytes_freed = 0

    if not Path(screenshots_root).exists():
        return {"files_removed": 0, "bytes_freed": 0}

    max_age_days = 7 if cfg.retention_mode == "keep_7d" else 1
    cutoff_day = (now - timedelta(days=max_age_days)).strftime("%Y-%m-%d")

    for sub in sorted(Path(screenshots_root).iterdir()):
        if not sub.is_dir():
            continue
        day_name = sub.name
        if day_name < cutoff_day:
            res = delete_screenshots_for_day(db, screenshots_root, day_name)
            files_removed += res["files_removed"]
            bytes_freed += res["bytes_freed"]

    # Enforce hard max_storage_mb cap oldest-first while keeping SQLite synced
    max_bytes = cfg.max_storage_mb * 1024 * 1024
    usage = db.get_storage_usage()
    current_bytes = usage["bytes"]
    while current_bytes > max_bytes:
        batch = db.get_oldest_active_keyframes(limit=100)
        if not batch:
            break
        pruned_ids: list[int] = []
        for kf in batch:
            if current_bytes <= max_bytes:
                break
            fp = Path(kf["file_path"])
            sz = int(kf["file_size_bytes"])
            if fp.exists() and fp.is_file():
                try:
                    sz = fp.stat().st_size
                    fp.unlink()
                    files_removed += 1
                    bytes_freed += sz
                except OSError:
                    continue
            current_bytes = max(0, current_bytes - sz)
            pruned_ids.append(int(kf["id"]))
        db.mark_keyframes_deleted(pruned_ids)
        if not pruned_ids:
            break

    return {"files_removed": files_removed, "bytes_freed": bytes_freed}
