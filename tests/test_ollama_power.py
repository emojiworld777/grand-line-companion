"""Tests for on-demand Ollama power manager (wake up command & 30-min idle auto-stop)."""

import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from piko.ai_ollama import OllamaStatus
from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.ollama_power import OllamaPowerManager, is_sleep_command, is_wake_command
from piko.tracker_service import TrackerService


def test_wake_and_sleep_phrase_detection() -> None:
    assert is_wake_command("wake up") is True
    assert is_wake_command("Wake up!") is True
    assert is_wake_command("start ollama") is True
    assert is_wake_command("hello there") is False

    assert is_sleep_command("sleep ollama") is True
    assert is_sleep_command("turn off ollama") is True
    assert is_sleep_command("how is my focus?") is False


def test_wake_idle_shutdown_and_chat_routes(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    cfg = AppConfig(ollama_on_demand=True, ollama_idle_timeout_min=30)
    mgr = OllamaPowerManager()

    reachable = OllamaStatus(
        reachable=True,
        models=["qwen2.5vl:3b"],
        vision_models=["qwen2.5vl:3b"],
        selected_vision_model="qwen2.5vl:3b",
        selected_summary_model="qwen2.5vl:3b",
        setup_hint="",
    )
    offline = OllamaStatus(
        reachable=False,
        models=[],
        vision_models=[],
        selected_vision_model=None,
        selected_summary_model=None,
        setup_hint="",
    )

    with patch("piko.ollama_power.check_ollama_status", side_effect=[offline, reachable]), \
         patch("piko.ollama_power.find_ollama_binary", return_value="ollama.exe"), \
         patch("piko.ollama_power.subprocess.Popen") as popen_mock:
        res = mgr.wake_up(cfg, wait_sec=2.0)
        assert res["ok"] is True
        popen_mock.assert_called_once()
        assert mgr.is_awake() is True

    # Not idle long enough -> stays awake
    assert mgr.check_idle_shutdown(cfg, is_busy=False) is False

    # Simulate 31 minutes idle -> auto-shuts down
    mgr._last_activity_mono = time.monotonic() - (31 * 60)
    with patch("piko.ollama_power.subprocess.run") as run_mock:
        assert mgr.check_idle_shutdown(cfg, is_busy=False) is True
        assert mgr.is_awake() is False
        assert run_mock.called

    # Busy guard prevents shutting down mid-inference
    mgr._awake = True
    mgr._last_activity_mono = time.monotonic() - (40 * 60)
    assert mgr.check_idle_shutdown(cfg, is_busy=True) is False
    mgr._awake = False

    # Chat command & API routes
    client = TestClient(create_app(svc))
    pwr = client.get("/api/ollama/power").json()
    assert pwr["on_demand"] is True and pwr["idle_timeout_min"] == 30 and pwr["awake"] is False

    with patch.object(svc, "wake_ollama", return_value={"ok": True, "message": "Ollama is awake!", "power": pwr}):
        r_chat = svc.chat_message("wake up")
        assert "awake" in r_chat["reply"].lower()
    with patch.object(svc, "sleep_ollama", return_value={"ok": True, "message": "Ollama turned off.", "power": pwr}):
        r_sleep = svc.chat_message("turn off ollama")
        assert "turned off" in r_sleep["reply"].lower()

    # Exact arithmetic + greeting regression tests
    assert svc.chat_message("2+2")["reply"] == "4"
    assert svc.chat_message("what is 12 * 8?")["reply"] == "96"
    hi_reply = svc.chat_message("hi")["reply"]
    assert "adventure" not in hi_reply.lower()
    db.close()
