"""Tests for privacy blocklist and screenshot retention cleanup."""

from datetime import datetime, timedelta
from pathlib import Path

from piko.config import AppConfig
from piko.db import ActivityDB
from piko.privacy import (
    delete_screenshots_for_day,
    enforce_retention,
    is_private_context,
)


def test_privacy_blocklist_matches_process_and_keywords() -> None:
    cfg = AppConfig()
    assert is_private_context("Bitwarden.exe", "Vault", cfg) is True
    assert is_private_context("chrome.exe", "My Bank - InPrivate", cfg) is True
    assert is_private_context("notepad.exe", "editing .env secrets", cfg) is True
    assert is_private_context("Code.exe", "tracker.py - piko-pet", cfg) is False


def test_delete_screenshots_for_day_keeps_metadata(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    sc_root = tmp_path / "screenshots"
    day_dir = sc_root / "2026-12-16"
    day_dir.mkdir(parents=True)
    img_path = day_dir / "120000_000.jpg"
    img_path.write_bytes(b"fake-jpeg-data")

    kf_id = db.insert_keyframe(
        day="2026-12-16",
        ts="2026-12-16T12:00:00",
        file_path=str(img_path),
        file_size_bytes=14,
        app_name="Code.exe",
        window_title="main.py",
        diff_score=0.5,
    )
    db.record_tick(
        day="2026-12-16",
        ts="2026-12-16T12:00:00",
        duration_sec=5,
        app_name="Code.exe",
        window_title="main.py",
        category="coding",
        keyframe_id=kf_id,
    )

    res = delete_screenshots_for_day(db, sc_root, "2026-12-16")
    assert res["files_removed"] == 1
    assert not img_path.exists()
    assert not day_dir.exists()
    assert db.get_storage_usage()["active_screenshots"] == 0
    assert len(db.get_segments_for_day("2026-12-16")) == 1
    db.close()


def test_enforce_retention_prunes_old_days(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    sc_root = tmp_path / "screenshots"
    now = datetime(2026, 12, 16, 20, 0, 0)
    old_day = (now - timedelta(days=3)).strftime("%Y-%m-%d")
    today = now.strftime("%Y-%m-%d")

    for d in (old_day, today):
        ddir = sc_root / d
        ddir.mkdir(parents=True)
        fp = ddir / "100000_000.jpg"
        fp.write_bytes(b"x" * 2048)
        db.insert_keyframe(
            day=d,
            ts=f"{d}T10:00:00",
            file_path=str(fp),
            file_size_bytes=2048,
            app_name="Code.exe",
            window_title="app.py",
            diff_score=0.3,
        )

    cfg = AppConfig(retention_mode="keep_24h")
    res = enforce_retention(db, sc_root, cfg, now=now)
    assert res["files_removed"] == 1
    assert not (sc_root / old_day).exists()
    assert (sc_root / today / "100000_000.jpg").exists()
    db.close()
