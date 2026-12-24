"""Tests for Phase 1: Personal Computer Memory (indexing, FTS5/temporal/vector recall, privacy & API)."""

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.intelligence.computer_memory import (
    ComputerMemoryEngine,
    extract_artifacts,
    is_computer_memory_query,
    parse_temporal_window,
)
from piko.tracker_service import TrackerService


def test_temporal_parser_and_artifact_extractor() -> None:
    now = datetime(2026, 12, 24, 18, 0)
    assert parse_temporal_window("What was I working on yesterday?", now=now)[:2] == (
        "2026-12-23",
        "2026-12-23",
    )
    assert parse_temporal_window("Summarize my work over the last seven days.", now=now)[:2] == (
        "2026-12-18",
        "2026-12-24",
    )
    assert parse_temporal_window("research paper I read last week", now=now)[:2] == (
        "2026-12-18",
        "2026-12-24",
    )
    assert parse_temporal_window("Show 2026-12-20", now=now)[:2] == (
        "2026-12-20",
        "2026-12-20",
    )

    arts = extract_artifacts(
        "Editing dashboard.py and report.pdf — TypeError: bad arg on arxiv.org/abs/2401.12345"
    )
    assert "dashboard.py" in arts["files"]
    assert "report.pdf" in arts["files"]
    assert any("arxiv.org" in d for d in arts["domains"])
    assert any("TypeError" in e for e in arts["errors"])
    assert is_computer_memory_query("What was I working on yesterday?") is True


def test_computer_memory_privacy_recall_compression_and_api(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    now = datetime(2026, 12, 24, 18, 0)

    # Seed realistic non-private records across yesterday and last week
    db.record_tick(
        day="2026-12-23",
        ts="2026-12-23T14:00:00",
        duration_sec=900,
        app_name="Code.exe",
        window_title="tracker_service.py — AttributeError: NoneType has no attribute isatty",
        category="coding",
    )
    db.record_tick(
        day="2026-12-20",
        ts="2026-12-20T11:00:00",
        duration_sec=600,
        app_name="chrome.exe",
        window_title="Attention Is All You Need - arxiv.org/abs/1706.03762 research paper.pdf",
        category="study",
    )
    # Seed private & idle records (MUST NEVER be indexed)
    db.record_tick(
        day="2026-12-23",
        ts="2026-12-23T15:00:00",
        duration_sec=300,
        app_name="Private",
        window_title="SecretBank incognito_secret_token",
        category="private",
        is_private=True,
    )
    db.record_tick(
        day="2026-12-23",
        ts="2026-12-23T15:10:00",
        duration_sec=300,
        app_name="Idle",
        window_title="Away from keyboard",
        category="idle",
        is_idle=True,
    )

    # Force indexer to include seeded dates cleanly regardless of real clock
    eng = ComputerMemoryEngine(db)
    sync = eng.sync_index(days_back=30)
    assert sync["segments_indexed"] == 2

    all_rows = db.list_computer_index(limit=50)
    assert all("incognito_secret_token" not in r["text_content"] for r in all_rows)
    assert all(r["app_name"] != "Idle" for r in all_rows)

    # 1. Yesterday
    r1 = eng.answer_query("What was I working on yesterday?", now=now)
    assert "tracker_service.py" in r1["answer"] or "Code.exe" in r1["answer"]

    # 2. Website / research paper last week
    r2 = eng.answer_query("Which website had that research paper I read last week?", now=now)
    assert any("arxiv.org" in d for d in r2["artifacts"]["domains"])

    # 3. Coding error
    r3 = eng.answer_query("What was the error I encountered while coding?", now=now)
    assert any("AttributeError" in e for e in r3["artifacts"]["errors"])

    # 4. Project files
    r4 = eng.answer_query("Which files did I work on for my project?", now=now)
    assert "tracker_service.py" in r4["artifacts"]["files"]

    # 5. Last seven days summary + compression
    r5 = eng.answer_query("Summarize my work over the last seven days.", now=now)
    assert len(r5["compressed_context"]) > 10
    assert "Code.exe" in r5["compressed_context"]

    # FastAPI endpoints + PetBrain chat integration
    client = TestClient(create_app(svc))
    st = client.get("/api/computer-memory/stats").json()
    assert st["segments"] == 2
    assert client.post("/api/computer-memory/reindex").status_code == 200
    assert client.get("/api/computer-memory/search?q=arxiv").json()["hits"]
    ask = client.post(
        "/api/computer-memory/ask",
        json={"query": "What was the error I encountered while coding?"},
    )
    assert ask.status_code == 200
    assert "AttributeError" in ask.json()["answer"]

    # PetBrain routes recall query through Computer Memory offline
    brain_res = svc.brain.handle_user_message(
        "Which files did I work on for my project?",
        cfg=AppConfig(ollama_url="http://127.0.0.1:1"),
    )
    assert "tracker_service.py" in brain_res["reply"]
    db.close()
