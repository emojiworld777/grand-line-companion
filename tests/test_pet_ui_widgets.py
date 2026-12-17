"""Tests for floating pet speech bubble minimize and styled summary popup."""

from pathlib import Path

from fastapi.testclient import TestClient

from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.pet_ui import PetWindow
from piko.tracker_service import TrackerService


def test_bubble_minimize_clears_banners_and_stays_closed(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    with svc._lock:
        svc._snap.summary_ready_banner = "Daily summary ready!"
        svc._snap.proactive_nudge = "Morning dream!"

    pet = PetWindow(svc)
    try:
        # _render_tick on init popped the bubble for the banner
        assert pet._bubble_win is not None and pet._bubble_win.winfo_exists()

        # Closing/minimizing must clear banners so next render tick keeps it closed
        pet.close_bubble()
        assert pet._bubble_win is None
        snap = svc.get_snapshot()
        assert snap["summary_ready_banner"] == ""
        assert snap["proactive_nudge"] == ""

        pet._render_tick()
        assert pet._bubble_win is None

        # Styled summary popup builds cleanly
        pet.show_summary_popup(
            {
                "day": "2026-12-17",
                "focus_score": 84,
                "deep_work_sec": 3600,
                "context_switches": 12,
                "screenshots_cleaned": 18,
                "model_used": "qwen2.5vl:3b",
                "summary_markdown": "# Report\n## What You Did\n- Built features\n> Keep going!",
            }
        )
        assert pet._summary_win is not None and pet._summary_win.winfo_exists()
    finally:
        pet.quit_app()
        db.close()


def test_dashboard_includes_visual_summary_ring(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    client = TestClient(create_app(svc))
    html = client.get("/").text
    assert "renderSummaryCard" in html
    assert "sum-hero" in html
    db.close()
