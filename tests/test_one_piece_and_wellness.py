"""Tests for One Piece skins, signature moves, auto To-Do list, and wellness reminders."""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.intelligence.personality import PersonalityEngine, SKIN_DEFAULT_TRAITS
from piko.intelligence.wellness import WellnessEngine
from piko.sprites import render_pet_frame
from piko.tracker_service import TrackerService


def test_one_piece_skins_moves_and_voice_prompts() -> None:
    for skin in ("luffy", "zoro", "chopper"):
        for move in ("", "gum_gum_focus", "santoryu_slash", "chopper_heal", "haki_shield"):
            img = render_pet_frame(skin=skin, mood="happy", active_move=move, move_frame=1)
            assert img.size == (96, 96)

    prompt = PersonalityEngine.build_persona_prompt(
        "Luffy", "luffy", SKIN_DEFAULT_TRAITS["luffy"], anime_voice="luffy"
    )
    assert "Straw Hat" in prompt
    assert "Gomu Gomu" in prompt


def test_wellness_timers_idle_reset_snooze_and_quiet_hours() -> None:
    cfg = AppConfig(
        wellness_enabled=True,
        eye_rest_interval_min=20,
        break_interval_min=50,
        hydration_interval_min=60,
        quiet_hours_start="22:30",
        quiet_hours_end="07:30",
    )
    w = WellnessEngine()
    daytime = datetime(2026, 12, 21, 14, 0)
    night = datetime(2026, 12, 21, 23, 0)

    # Quiet hours suppress reminders
    assert w.tick(delta_sec=1300, is_idle=False, cfg=cfg, now=night) is None

    # 20m active triggers eye_rest with chopper_heal move
    alert = w.tick(delta_sec=20 * 60, is_idle=False, cfg=cfg, now=daytime)
    assert alert is not None and alert["kind"] == "eye_rest" and alert["move"] == "chopper_heal"

    # Idle break resets eye_rest and break timers
    assert w.tick(delta_sec=5, is_idle=True, cfg=cfg, now=daytime) is None
    assert w.get_status(cfg)["timers"]["eye_rest"]["remaining_sec"] == 20 * 60

    # Manual reset increments water count
    w.reset("hydration")
    assert w.get_status(cfg)["water_cups_today"] == 1

    # Snooze keeps timer positive
    w.snooze("break", minutes=10)
    assert w.get_status(cfg)["timers"]["break"]["remaining_sec"] >= 600


def test_daily_summary_auto_adds_todos_and_api_routes(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    db.record_tick(
        day="2026-12-21",
        ts="2026-12-21T10:00:00",
        duration_sec=1200,
        app_name="Code.exe",
        window_title="main.py",
        category="coding",
    )

    with patch("piko.ai_ollama.httpx.Client", side_effect=OSError("offline")):
        res = svc.trigger_daily_summary(day="2026-12-21", cleanup_if_configured=False)

    assert res["todos_added"] >= 1
    assert svc.get_snapshot()["active_move"] == "santoryu_slash"

    client = TestClient(create_app(svc))
    todos = client.get("/api/todos").json()["todos"]
    assert len(todos) >= 1

    r_add = client.post("/api/todos", json={"title": "Review Santoryu PR"})
    assert r_add.status_code == 200
    tid = r_add.json()["id"]

    assert client.patch(f"/api/todos/{tid}", json={"completed": True}).status_code == 200
    assert client.post("/api/move", json={"move": "gum_gum_focus"}).status_code == 200
    assert svc.get_snapshot()["active_move"] == "gum_gum_focus"
    assert client.post("/api/wellness/ack", json={"kind": "hydration", "snooze_min": 0}).status_code == 200
    assert client.delete(f"/api/todos/{tid}").status_code == 200
    db.close()


def test_focus_paced_grand_line_voyage(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")

    # 360 ticks * 5s = 30 min of deep focus completes 1 voyage to Laugh Tale
    assert svc.get_snapshot()["journey_island"] == "Foosha Village (East Blue)"
    assert svc._advance_journey("coding", 5) is False
    snap = svc.get_snapshot()
    assert snap["journey_pace"] == "full_sail"
    assert snap["journey_progress"] > 0

    # Distracted drifts slightly back (Calm Belt)
    p_before = snap["journey_progress"]
    svc._advance_journey("entertainment", 5)
    snap2 = svc.get_snapshot()
    assert snap2["journey_pace"] == "calm_belt_drift"
    assert snap2["journey_progress"] < p_before

    # Neutral advances gently
    p_mid = snap2["journey_progress"]
    svc._advance_journey("browsing", 10)
    assert svc.get_snapshot()["journey_pace"] == "gentle_breeze"
    assert svc.get_snapshot()["journey_progress"] > p_mid

    # Reach 100% -> Laugh Tale celebration + wrap to 0%
    completed = False
    for _ in range(365):
        if svc._advance_journey("coding", 5):
            completed = True
            break
    assert completed is True
    snap_end = svc.get_snapshot()
    assert snap_end["voyages_completed_today"] == 1
    assert snap_end["journey_progress"] == 0.0
    assert snap_end["journey_island"] == "Foosha Village (East Blue)"
    db.close()
