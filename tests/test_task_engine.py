"""Tests for Phase 3: Task-Performing AI (multi-PDF discovery, extraction, comparison & local report saving)."""

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from piko.config import AppConfig
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.intelligence.tasks import (
    TaskEngine,
    extract_paper_profile_from_text,
    is_task_command,
)
from piko.tracker_service import TrackerService


def test_paper_extraction_and_task_command_detection() -> None:
    assert is_task_command("Prepare a comparison of the papers I read today.") is True
    assert is_task_command("How is my focus?") is False

    sample_a = (
        "Methodology\nWe propose a sparse attention Transformer architecture using linear routing.\n\n"
        "Datasets\nEvaluated on GLUE and WikiText benchmarks across three seeds.\n\n"
        "Results\nOur model achieves 91.4% accuracy and outperforms dense baselines by 2.1% F1.\n\n"
        "Limitations\nA key limitation is higher latency on short sequences and extra memory overhead."
    )
    prof = extract_paper_profile_from_text(
        title="Sparse Routing Transformer",
        source="sparse.pdf",
        text=sample_a,
        pages=10,
    )
    assert "sparse attention" in prof.methodology.lower()
    assert "GLUE" in prof.datasets
    assert "91.4%" in prof.results
    assert "limitation" in prof.limitations.lower() or "latency" in prof.limitations.lower()


def test_compare_papers_saves_local_report_and_api_works(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    reports_dir = tmp_path / "reports"
    svc.tasks = TaskEngine(db, reports_dir=reports_dir)
    svc.brain.tasks = svc.tasks

    p1 = tmp_path / "paper_alpha.pdf"
    p2 = tmp_path / "paper_beta.pdf"
    p1.write_bytes(b"%PDF-1.4 mock")
    p2.write_bytes(b"%PDF-1.4 mock")

    def fake_read(path: Path, max_pages: int = 12):
        if "alpha" in path.name:
            return (
                "We propose AlphaNet with graph convolutions. Evaluated on ImageNet dataset. "
                "Achieves 88.2% accuracy. Limitation: struggles with occluded objects.",
                8,
            )
        return (
            "We propose BetaViT using hierarchical patch tokens. Evaluated on COCO and ImageNet. "
            "Achieves 92.5% accuracy. Limitation: expensive GPU training overhead.",
            12,
        )

    with patch("piko.intelligence.tasks.read_pdf_text", side_effect=fake_read):
        res = svc.tasks.compare_papers(pdf_paths=[str(p1), str(p2)], day="2026-12-24")

    assert res["ok"] is True
    assert res["papers_count"] == 2
    saved = Path(res["report_path"])
    assert saved.exists()
    md = saved.read_text(encoding="utf-8")
    assert "Side-by-Side Comparison" in md
    assert "88.2%" in md and "92.5%" in md
    assert "ImageNet" in md and "COCO" in md

    # Seed metadata discovery & verify API + PetBrain routing
    db.record_tick(
        day="2026-12-24",
        ts="2026-12-24T10:00:00",
        duration_sec=300,
        app_name="chrome.exe",
        window_title="Attention Is All You Need - arxiv.org/abs/1706.03762",
        category="study",
    )
    db.record_tick(
        day="2026-12-24",
        ts="2026-12-24T10:15:00",
        duration_sec=300,
        app_name="Acrobat.exe",
        window_title="survey_rag_2026.pdf - Adobe Acrobat",
        category="study",
    )
    svc.computer_memory.sync_index(days_back=5)

    client = TestClient(create_app(svc))
    disc = client.get("/api/tasks/discover-papers?day=2026-12-24").json()
    assert disc["multi_pdf_detected"] is True
    assert len(disc["papers"]) >= 2

    reps = client.get("/api/tasks/reports").json()["reports"]
    assert len(reps) == 1
    rid = reps[0]["id"]
    assert client.get(f"/api/tasks/reports/{rid}").status_code == 200

    # PetBrain handles natural language task command offline
    brain = svc.brain.handle_user_message(
        "Prepare a comparison of the papers I read today.",
        cfg=AppConfig(ollama_url="http://127.0.0.1:1"),
    )
    assert "task_report" in brain and brain["task_report"]["ok"] is True

    assert client.delete(f"/api/tasks/reports/{rid}").status_code == 200
    assert not saved.exists()
    db.close()
