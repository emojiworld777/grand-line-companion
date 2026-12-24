"""Tests for Phase 2: Proactive AI Companion (signals, silence rules & feedback learning)."""

from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.intelligence.proactive import ProactiveEngine
from piko.tracker_service import TrackerService


def test_proactive_silence_rules_idle_private_paused_and_quiet_hours(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    eng = ProactiveEngine(db)
    cfg = AppConfig(proactive_enabled=True, quiet_hours_start="22:30", quiet_hours_end="07:30")
    day = datetime(2026, 12, 24, 14, 0)
    night = datetime(2026, 12, 24, 23, 0)

    assert eng.observe_tick(app_name="Idle", window_title="", category="idle", delta_sec=5, is_idle=True, is_private=False, paused=False, cfg=cfg, now=day) is None
    assert "break" in eng.get_status()["silence_reason"]

    assert eng.observe_tick(app_name="Private", window_title="", category="private", delta_sec=5, is_idle=False, is_private=True, paused=False, cfg=cfg, now=day) is None
    assert "privacy" in eng.get_status()["silence_reason"]

    assert eng.observe_tick(app_name="Code.exe", window_title="", category="coding", delta_sec=5, is_idle=False, is_private=False, paused=True, cfg=cfg, now=day) is None
    assert "paused" in eng.get_status()["silence_reason"]

    assert eng.observe_tick(app_name="Code.exe", window_title="", category="coding", delta_sec=5, is_idle=False, is_private=False, paused=False, cfg=cfg, now=night) is None
    assert "quiet" in eng.get_status()["silence_reason"]
    db.close()


def test_proactive_rapid_switching_coding_streak_repetitive_and_feedback(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    eng = ProactiveEngine(db)
    cfg = AppConfig(proactive_enabled=True, proactive_cooldown_min=5, quiet_hours_start="23:55", quiet_hours_end="00:05")
    t0 = datetime(2026, 12, 24, 14, 0)

    # 1. Rapid app switching (9 switches in 2 min)
    apps = ["Code.exe", "chrome.exe", "explorer.exe", "Terminal.exe", "notepad.exe", "chrome.exe", "Code.exe", "slack.exe", "figma.exe", "Code.exe"]
    sig = None
    for i, a in enumerate(apps):
        out = eng.observe_tick(app_name=a, window_title="t", category="coding", delta_sec=5, is_idle=False, is_private=False, paused=False, cfg=cfg, now=t0 + timedelta(seconds=i * 10))
        if out:
            sig = out
    assert sig is not None and sig["trigger"] == "rapid_switching"

    # Feedback lowers weight and mutes trigger
    st = eng.record_feedback("rapid_switching", helpful=False, now=t0 + timedelta(minutes=2))
    assert st["triggers"]["rapid_switching"]["weight"] < 1.0
    assert st["triggers"]["rapid_switching"]["dismissed"] == 1

    # 2. Coding streak >= 30m offers dev progress summary (after cooldown)
    t1 = t0 + timedelta(minutes=15)
    sig2 = None
    for i in range(360):
        out = eng.observe_tick(app_name="Code.exe", window_title="main.py", category="coding", delta_sec=5, is_idle=False, is_private=False, paused=False, cfg=cfg, now=t1 + timedelta(seconds=i * 5))
        if out:
            sig2 = out
    assert sig2 is not None and sig2["trigger"] == "coding_session"
    st2 = eng.record_feedback("coding_session", helpful=True, now=t1 + timedelta(minutes=31))
    assert st2["triggers"]["coding_session"]["weight"] > 1.0

    # 3. Repetitive workflow A <-> B loop
    t2 = t1 + timedelta(minutes=45)
    sig3 = None
    for i in range(8):
        app = "Excel.exe" if i % 2 == 0 else "chrome.exe"
        out = eng.observe_tick(app_name=app, window_title="sheet", category="other", delta_sec=5, is_idle=False, is_private=False, paused=False, cfg=cfg, now=t2 + timedelta(seconds=i * 10))
        if out:
            sig3 = out
    assert sig3 is not None and sig3["trigger"] == "repetitive_workflow"

    # 4. API endpoints
    client = TestClient(create_app(svc))
    assert client.get("/api/proactive/status").status_code == 200
    fb = client.post("/api/proactive/feedback", json={"trigger": "unfinished_task", "helpful": True})
    assert fb.status_code == 200
    assert fb.json()["proactive"]["triggers"]["unfinished_task"]["accepted"] == 1
    db.close()
