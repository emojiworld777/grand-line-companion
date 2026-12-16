"""Tests for Pet Brain: 5-type memory, personality, emotion, autonomy, evolution, and API."""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from piko.brain.orchestrator import PetBrain
from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.intelligence.behaviour import is_in_quiet_hours, select_pet_activity
from piko.intelligence.emotion import analyze_emotion
from piko.intelligence.personality import SKIN_DEFAULT_TRAITS
from piko.sprites import render_pet_frame
from piko.tracker_service import TrackerService


def test_five_type_memory_extraction_ranking_and_crud(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    brain = PetBrain(db)
    brain.ensure_initialized(AppConfig())

    brain.memory.extract_and_store_from_message("My name is Alex and I prefer quiet mornings")
    brain.memory.extract_and_store_from_message("I have an important examination next week")
    brain.memory.extract_and_store_from_message("Feeling stressed about the deadline today")
    brain.memory.extract_and_store_from_message("I usually study in the evening after 7 PM")
    brain.memory.remember(
        memory_type="relationship",
        content="Solved our first midnight coding riddle together",
        importance=0.9,
        pinned=True,
    )

    all_types = {m["memory_type"] for m in db.list_memories()}
    assert {"personal", "episodic", "emotional_context", "routine", "relationship"} <= all_types

    hits = brain.memory.retrieve_relevant("How is my examination prep going?", limit=3)
    assert any("examination" in h["content"].lower() for h in hits)

    target_id = int(hits[0]["id"])
    assert db.update_memory(target_id, {"content": "Examination moved to Friday", "pinned": True}) is True
    assert db.delete_memory(target_id) is True
    db.close()


def test_personality_distinct_skins_and_bounded_adaptation(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    brain = PetBrain(db)

    cat_traits = brain.personality.get_traits(skin="cat", name="Piko")
    assert cat_traits["playfulness"] == SKIN_DEFAULT_TRAITS["cat"]["playfulness"]

    for _ in range(30):
        updated = brain.personality.adapt_from_experience("play_game", skin="cat", name="Piko")
    assert 0 <= updated["playfulness"] <= 100
    assert updated["playfulness"] >= cat_traits["playfulness"]

    prompt = brain.personality.build_persona_prompt("Piko", "cat", updated)
    assert "Piko" in prompt and "Playfulness=" in prompt
    db.close()


def test_emotion_detection_and_user_correction(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    brain = PetBrain(db)
    brain.ensure_initialized(AppConfig())

    emo = analyze_emotion("Ugh, this bug is broken and I am stuck!")
    assert emo.emotion == "frustrated"
    assert "medical" in emo.disclaimer.lower()

    with patch("piko.brain.orchestrator.check_ollama_status") as mock_ol:
        mock_ol.return_value.reachable = False
        res = brain.handle_user_message(
            "I feel super stressed about my exam tomorrow",
            cfg=AppConfig(),
            live_snapshot={"current_app": "Code.exe", "current_category": "coding"},
        )
    assert res["emotion"]["emotion"] == "stressed"

    corr = brain.correct_emotion(res["user_message_id"], "excited")
    assert corr["ok"] is True and corr["emotion"] == "excited"
    msgs = db.get_recent_messages()
    assert msgs[0]["corrected_emotion"] == "excited"
    db.close()


def test_autonomy_quiet_hours_fictional_dreams_and_evolution(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    brain = PetBrain(db)
    cfg = AppConfig(quiet_hours_start="22:30", quiet_hours_end="07:30", proactive_cooldown_min=30)
    brain.ensure_initialized(cfg)

    assert is_in_quiet_hours(datetime(2026, 12, 16, 23, 0), "22:30", "07:30") is True
    assert is_in_quiet_hours(datetime(2026, 12, 16, 14, 0), "22:30", "07:30") is False

    assert select_pet_activity(
        energy=90, mood="happy", user_available=True, now=datetime(2026, 12, 16, 23, 30), cfg=cfg
    ) == "resting"
    assert select_pet_activity(
        energy=90, mood="happy", user_available=True, now=datetime(2026, 12, 16, 8, 30), cfg=cfg
    ) == "waking_up"

    step_res = brain.autonomy.step_autonomy(
        cfg=cfg, user_idle=False, now=datetime(2026, 12, 16, 9, 0)
    )
    assert step_res["created_event"]["is_fictional"] is True
    assert step_res["proactive_message"] != ""

    # Second immediate step must respect proactive cooldown
    step_res2 = brain.autonomy.step_autonomy(
        cfg=cfg, user_idle=False, now=datetime(2026, 12, 16, 9, 5)
    )
    assert step_res2["proactive_message"] == ""

    # Evolution across 3 axes + sprite rendering with accessories
    evo = brain.evolution.award_xp(physical=400, intellectual=320, personality=120, reason="milestone test")
    assert evo["physical"]["stage"] == "Guardian"
    assert "crown" in evo["physical"]["accessories"]
    assert evo["intellectual"]["stage"] == "Scholar"
    assert evo["personality"]["stage"] == "Expressive"

    for acc in ("none", "scarf", "crown", "aura"):
        img = render_pet_frame(skin="cat", mood="happy", accessory=acc)
        assert img.size == (96, 96)
    db.close()


def test_pet_brain_api_endpoints(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    client = TestClient(create_app(svc))

    with patch("piko.brain.orchestrator.check_ollama_status") as mock_ol, patch(
        "piko.dashboard.check_ollama_status"
    ) as mock_dash_ol:
        mock_ol.return_value.reachable = False
        mock_dash_ol.return_value.reachable = False
        mock_dash_ol.return_value.to_dict.return_value = {"reachable": False, "models": []}

        r_pet = client.get("/api/pet")
        assert r_pet.status_code == 200
        assert r_pet.json()["profile"]["traits"]["curiosity"] >= 0

        r_chat = client.post("/api/chat", json={"message": "My name is Alex and play a riddle"})
        assert r_chat.status_code == 200
        assert "riddle" in r_chat.json()["reply"].lower()

        r_mems = client.get("/api/memories")
        assert r_mems.status_code == 200
        assert len(r_mems.json()["memories"]) >= 1
        mem_id = r_mems.json()["memories"][0]["id"]

        assert client.patch(f"/api/memories/{mem_id}", json={"pinned": True}).status_code == 200
        assert client.post("/api/personality", json={"playfulness": 88}).status_code == 200
        assert client.post("/api/adventure", json={"event_type": "fictional_dream"}).status_code == 200
        assert client.delete(f"/api/memories/{mem_id}").status_code == 200

    db.close()
