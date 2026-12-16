"""Tests for Ollama vision/summary client and FastAPI dashboard routes."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from piko.ai_ollama import (
    analyze_keyframe_with_ollama,
    check_ollama_status,
    generate_daily_summary,
)
from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.tracker_service import TrackerService


def test_check_ollama_status_selects_vision_and_summary_models() -> None:
    cfg = AppConfig()
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "models": [
            {"name": "nomic-embed-text:latest"},
            {"name": "qwen2.5vl:3b"},
            {"name": "qwen2.5:3b"},
        ]
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value.get.return_value = mock_resp

    with patch("piko.ai_ollama.httpx.Client", return_value=mock_client):
        st = check_ollama_status(cfg)

    assert st.reachable is True
    assert st.selected_vision_model == "qwen2.5vl:3b"
    assert st.selected_summary_model == "qwen2.5:3b"
    assert st.setup_hint == ""


def test_analyze_keyframe_and_generate_summary_with_mocked_ollama(tmp_path: Path) -> None:
    img_path = tmp_path / "shot.jpg"
    Image.new("RGB", (640, 360), (50, 60, 70)).save(img_path)

    vision_resp = MagicMock()
    vision_resp.json.return_value = {
        "message": {
            "content": '{"caption": "Writing Python tests in VS Code", "category": "coding", "focus_quality": "deep_work"}'
        }
    }
    vision_client = MagicMock()
    vision_client.__enter__.return_value.post.return_value = vision_resp

    with patch("piko.ai_ollama.httpx.Client", return_value=vision_client):
        res = analyze_keyframe_with_ollama(
            image_path=img_path,
            app_name="Code.exe",
            window_title="test_app.py",
            ollama_url="http://127.0.0.1:11434",
            model="qwen2.5vl:3b",
        )
    assert res["category"] == "coding"
    assert res["focus_quality"] == "deep_work"
    assert "VS Code" in res["caption"]

    tags_resp = MagicMock()
    tags_resp.json.return_value = {"models": [{"name": "qwen2.5:3b"}]}
    sum_resp = MagicMock()
    sum_resp.json.return_value = {
        "message": {
            "content": '{"highlights": ["Built desktop pet"], "improvements": ["Take 5m walk breaks"], "pet_note": "Proud of your focus!", "summary_markdown": "# Summary\\nGreat focus today."}'
        }
    }
    seq_client = MagicMock()
    seq_client.__enter__.return_value.get.return_value = tags_resp
    seq_client.__enter__.return_value.post.return_value = sum_resp

    cfg = AppConfig()
    stats = {
        "total_tracked_sec": 300,
        "active_sec": 300,
        "deep_work_sec": 240,
        "distracted_sec": 30,
        "idle_sec": 0,
        "context_switches": 3,
        "focus_score": 88,
        "category_breakdown": {"coding": 240, "browsing": 60},
        "top_apps": [{"app": "Code.exe", "seconds": 240}],
    }
    with patch("piko.ai_ollama.httpx.Client", return_value=seq_client):
        out = generate_daily_summary(day="2026-12-16", stats=stats, segments=[], cfg=cfg)

    assert out["model_used"] == "qwen2.5:3b"
    assert out["highlights"] == ["Built desktop pet"]
    assert "Proud of your focus!" in out["summary_markdown"]


def test_dashboard_api_endpoints(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "screenshots", tmp_path / "summaries")
    app = create_app(svc)
    client = TestClient(app)

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "Piko" in r_home.text

    with patch("piko.ai_ollama.httpx.Client", side_effect=OSError("offline")):
        r_status = client.get("/api/status")
        assert r_status.status_code == 200
        assert r_status.json()["config"]["capture_interval_sec"] == 5

        r_pause = client.post("/api/pause", json={"minutes": 15})
        assert r_pause.status_code == 200
        assert r_pause.json()["snapshot"]["paused"] is True

        r_resume = client.post("/api/resume")
        assert r_resume.status_code == 200
        assert r_resume.json()["snapshot"]["paused"] is False

        r_cfg = client.post("/api/settings", json={"pet_skin": "owl", "pet_name": "Hoot"})
        assert r_cfg.status_code == 200
        assert svc.get_config().pet_skin == "owl"

        r_sum = client.post("/api/summarize", json={"day": "2026-12-16", "cleanup": True})
        assert r_sum.status_code == 200
        assert r_sum.json()["summary"]["day"] == "2026-12-16"

    db.close()
