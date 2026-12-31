"""Tests for Phase 4: Local AI Privacy Engine (redaction, Fernet vault, schedule, per-app policy, remote session & TOCTOU race guard)."""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.intelligence.privacy_engine import (
    ENC_PREFIX,
    MemoryCipher,
    get_app_policy,
    is_loopback_url,
    is_within_capture_schedule,
    redact_sensitive_info,
)
from piko.privacy import find_active_privacy_reason
from piko.tracker_service import TrackerService
from piko.window_info import ActiveWindowInfo


def test_redaction_loopback_schedule_and_app_policy() -> None:
    sample = (
        "key=sk-1234567890abcdefghijklmnop "
        "token=ghp_1234567890abcdefghijklmnop "
        "mail=alice@example.com "
        "password=supersecretpass"
    )
    redacted, types = redact_sensitive_info(sample)
    assert "sk-1234567890" not in redacted
    assert "ghp_1234567890" not in redacted
    assert "alice@example.com" not in redacted
    assert "supersecretpass" not in redacted
    assert {"openai_key", "github_token", "email", "secret_assign"}.issubset(set(types))

    assert is_loopback_url("http://127.0.0.1:11434") is True
    assert is_loopback_url("http://localhost:11434") is True
    assert is_loopback_url("https://api.example.com") is False

    cfg = AppConfig(
        capture_schedule_enabled=True,
        capture_schedule_start="09:00",
        capture_schedule_end="18:00",
        app_privacy_rules={"slack.exe": "title_only", "wallet.exe": "block"},
    )
    assert is_within_capture_schedule(datetime(2026, 12, 24, 10, 0), cfg) is True
    assert is_within_capture_schedule(datetime(2026, 12, 24, 21, 0), cfg) is False
    assert get_app_policy("slack.exe", cfg) == "title_only"
    assert get_app_policy("wallet.exe", cfg) == "block"
    assert get_app_policy("Code.exe", cfg) == "allow"


def test_fernet_memory_cipher_and_remote_session_shield(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    cipher = MemoryCipher(key_path=tmp_path / ".memory.key")
    mid = db.add_memory(memory_type="personal", content="Owner prefers Python 3.12")
    stats = cipher.encrypt_existing_memories(db)
    assert stats["encrypted_now"] == 1

    raw = db.list_memories()[0]["content"]
    assert raw.startswith(ENC_PREFIX)
    assert cipher.decrypt_text(raw) == "Owner prefers Python 3.12"

    # Remote session stops screenshot capture even if not focused
    cfg = AppConfig()
    fg = ActiveWindowInfo(app_name="Code.exe", window_title="app.py", idle_sec=0)
    rdp = ActiveWindowInfo(app_name="mstsc.exe", window_title="Remote Desktop Connection", idle_sec=0)
    reason = find_active_privacy_reason(fg, [rdp], cfg)
    assert reason is not None and "remote desktop" in reason.lower()
    db.close()


def test_toctou_race_guard_title_only_and_privacy_api(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    svc.cipher = MemoryCipher(key_path=tmp_path / ".memory.key")

    # 1. TOCTOU race guard: Incognito appears AFTER capture_screen starts -> frame discarded!
    safe_win = ActiveWindowInfo(app_name="Code.exe", window_title="main.py", idle_sec=0)
    priv_win = ActiveWindowInfo(app_name="chrome.exe", window_title="New Tab - Incognito", idle_sec=0)
    with patch("piko.tracker_service.get_active_window", side_effect=[safe_win, priv_win]), \
         patch("piko.tracker_service.get_visible_windows", return_value=[]), \
         patch("piko.tracker_service.capture_screen", return_value=Image.new("RGB", (64, 64), "white")):
        svc.run_single_tick(now=datetime(2026, 12, 24, 12, 0))

    assert len(db.get_keyframes_for_day("2026-12-24", include_deleted=True)) == 0
    audit = db.get_capture_audit_log(limit=5)
    assert audit[0]["decision"] == "skipped_race_guard"

    # 2. Per-app title_only policy records duration with NO screenshot
    svc.update_config({"app_privacy_rules": {"slack.exe": "title_only"}})
    slack_win = ActiveWindowInfo(app_name="slack.exe", window_title="team chat alice@example.com", idle_sec=0)
    with patch("piko.tracker_service.get_active_window", return_value=slack_win), \
         patch("piko.tracker_service.get_visible_windows", return_value=[]), \
         patch("piko.tracker_service.capture_screen") as cap_mock:
        svc.run_single_tick(now=datetime(2026, 12, 24, 12, 1))
        cap_mock.assert_not_called()
    latest_audit = db.get_capture_audit_log(limit=1)[0]
    assert latest_audit["decision"] == "title_only"
    assert "email" in latest_audit["redacted_types"]

    # 3. API endpoints
    client = TestClient(create_app(svc))
    assert client.get("/api/privacy/status").status_code == 200
    assert client.get("/api/privacy/audit").status_code == 200
    r = client.post("/api/privacy/redact-test", json={"text": "token=sk-1234567890abcdefghij"}).json()
    assert "openai_key" in r["detected_types"]
    assert client.post("/api/privacy/encrypt-memories").status_code == 200
    db.close()
