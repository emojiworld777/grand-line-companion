"""Tests for Phase 5: Personal Productivity Intelligence ('Where is my time going?')."""

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.intelligence.productivity import (
    ProductivityEngine,
    classify_productivity,
    extract_project_label,
)
from piko.tracker_service import TrackerService


def test_custom_productivity_rules_and_project_labels() -> None:
    cfg = AppConfig(
        productive_categories=["coding", "research"],
        distracted_categories=["entertainment"],
        productive_apps=["obsidian.exe"],
    )
    assert classify_productivity("Code.exe", "coding", cfg) == "productive"
    assert classify_productivity("obsidian.exe", "other", cfg) == "productive"
    assert classify_productivity("vlc.exe", "entertainment", cfg) == "distracting"
    assert classify_productivity("chrome.exe", "browsing", cfg) == "neutral"

    assert extract_project_label("Code.exe", "dashboard.py — piko-pet", "coding") == "grand-line-companion"
    assert extract_project_label("chrome.exe", "owner/cool-repo - GitHub", "browsing") == "owner/cool-repo"
    assert extract_project_label("Acrobat.exe", "attention.pdf", "study") == "Research & Study"


def test_productivity_report_focus_sessions_switching_and_api(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    now = datetime.now().replace(hour=18, minute=0, second=0, microsecond=0)
    day_s = now.strftime("%Y-%m-%d")

    # 30m uninterrupted coding session (counts as >=25m focus session!)
    db.record_tick(
        day=day_s,
        ts=f"{day_s}T10:00:00",
        duration_sec=1800,
        app_name="Code.exe",
        window_title="piko-pet/tracker_service.py",
        category="coding",
    )
    # 10m distraction + switches
    db.record_tick(
        day=day_s,
        ts=f"{day_s}T10:30:30",
        duration_sec=600,
        app_name="chrome.exe",
        window_title="YouTube",
        category="entertainment",
    )
    db.record_tick(
        day=day_s,
        ts=f"{day_s}T10:41:00",
        duration_sec=300,
        app_name="obsidian.exe",
        window_title="Daily Notes",
        category="other",
    )
    # Private row MUST be excluded
    db.record_tick(
        day=day_s,
        ts=f"{day_s}T10:50:00",
        duration_sec=300,
        app_name="Private",
        window_title="Incognito",
        category="private",
        is_private=True,
    )

    eng = ProductivityEngine(db)
    rep = eng.build_report(AppConfig(), days=7, now=now)
    assert rep["total_active_sec"] == 2700
    assert rep["focus_sessions"]["count_25m"] == 1
    assert rep["focus_sessions"]["longest_min"] == 30.0
    assert rep["focus_sessions"]["peak_focus_hour"] == 10
    assert rep["switching"]["total_switches"] == 2
    assert any(p["project"] == "grand-line-companion" for p in rep["projects"])
    assert len(rep["hourly"]) == 24
    assert len(rep["suggestions"]) >= 1

    # API round-trip: reclassify obsidian.exe as productive -> productive_sec increases
    client = TestClient(create_app(svc))
    before = client.get("/api/productivity/report?days=7").json()["buckets"]["productive_sec"]
    upd = client.post(
        "/api/productivity/rules",
        json={
            "productive_categories": ["coding", "study", "writing", "design"],
            "distracted_categories": ["entertainment", "social"],
            "productive_apps": ["obsidian.exe"],
        },
    )
    assert upd.status_code == 200
    after = upd.json()["report"]["buckets"]["productive_sec"]
    assert after == before + 300
    db.close()
