"""Tests for SQLite activity merging, day stats, and TrackerService tick & EOD flow."""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from piko.db import ActivityDB
from piko.tracker_service import TrackerService
from piko.window_info import ActiveWindowInfo


def test_db_segment_merging_and_stats(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    day = "2026-12-16"
    db.record_tick(
        day=day,
        ts=f"{day}T10:00:00",
        duration_sec=5,
        app_name="Code.exe",
        window_title="tracker.py",
        category="coding",
    )
    db.record_tick(
        day=day,
        ts=f"{day}T10:00:05",
        duration_sec=5,
        app_name="Code.exe",
        window_title="tracker.py",
        category="coding",
    )
    db.record_tick(
        day=day,
        ts=f"{day}T10:00:10",
        duration_sec=5,
        app_name="chrome.exe",
        window_title="YouTube - Music",
        category="entertainment",
    )

    segs = db.get_segments_for_day(day)
    assert len(segs) == 2
    assert segs[0]["duration_sec"] == 10
    assert segs[1]["duration_sec"] == 5

    stats = db.get_day_stats(day)
    assert stats["total_tracked_sec"] == 15
    assert stats["deep_work_sec"] == 10
    assert stats["distracted_sec"] == 5
    assert stats["context_switches"] == 1
    assert 0 < stats["focus_score"] <= 100
    db.close()


def test_tracker_tick_respects_privacy_and_eod_cleanup(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    sc_dir = tmp_path / "screenshots"
    sum_dir = tmp_path / "summaries"
    svc = TrackerService(db, sc_dir, sum_dir)

    # 1) Private window tick should NEVER capture or save screenshot
    with patch(
        "piko.tracker_service.get_active_window",
        return_value=ActiveWindowInfo("Bitwarden.exe", "Unlock Vault", 1.0),
    ), patch("piko.tracker_service.get_visible_windows", return_value=[]), patch(
        "piko.tracker_service.capture_screen"
    ) as mock_grab:
        svc.run_single_tick(now=datetime(2026, 12, 16, 14, 0, 0))
        mock_grab.assert_not_called()

    # 2) Coding window tick captures & saves a keyframe
    dummy_img = Image.new("RGB", (400, 240), (20, 30, 40))
    with patch(
        "piko.tracker_service.get_active_window",
        return_value=ActiveWindowInfo("Code.exe", "run.py - VS Code", 0.5),
    ), patch("piko.tracker_service.get_visible_windows", return_value=[]), patch(
        "piko.tracker_service.capture_screen", return_value=dummy_img
    ):
        svc.run_single_tick(now=datetime(2026, 12, 16, 14, 0, 5))

    assert db.get_storage_usage()["active_screenshots"] == 1

    # 3) Trigger EOD summary with Ollama unreachable -> fallback summary + delete screenshots
    with patch("piko.ai_ollama.httpx.Client", side_effect=OSError("offline")):
        res = svc.trigger_daily_summary(day="2026-12-16", cleanup_if_configured=True)

    assert res["cleaned"]["files_removed"] == 1
    assert db.get_storage_usage()["active_screenshots"] == 0
    assert (sum_dir / "2026-12-16.md").exists()
    assert res["summary"]["model_used"] == "local-rules-fallback"
    db.close()
