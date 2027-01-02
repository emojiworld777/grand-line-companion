"""FastAPI companion backend and self-contained offline 4-screen HTML dashboard."""

from __future__ import annotations

import socket
import threading
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from .ai_ollama import check_ollama_status
from .autostart import disable_autostart, enable_autostart, is_autostart_enabled
from .db import today_str
from .tracker_service import TrackerService


class PauseRequest(BaseModel):
    minutes: int | None = None


class AutostartRequest(BaseModel):
    enabled: bool


class SummarizeRequest(BaseModel):
    day: str | None = None
    cleanup: bool = True


class ChatRequest(BaseModel):
    message: str


class EmotionCorrectRequest(BaseModel):
    message_id: int
    emotion: str


class MemoryCreateRequest(BaseModel):
    memory_type: str = "personal"
    content: str
    importance: float = 0.75
    pinned: bool = False


class AdventureRequest(BaseModel):
    event_type: str = "fictional_adventure"


class TodoCreateRequest(BaseModel):
    title: str
    priority: str = "normal"
    source: str = "user"


class MoveRequest(BaseModel):
    move: str


class WellnessAckRequest(BaseModel):
    kind: str
    snooze_min: int = 0


class ComputerMemoryAskRequest(BaseModel):
    query: str
    days: int | None = None


class ProactiveFeedbackRequest(BaseModel):
    trigger: str
    helpful: bool


class ComparePapersRequest(BaseModel):
    pdf_paths: list[str] | None = None
    day: str | None = None
    title: str | None = None


class RedactTestRequest(BaseModel):
    text: str


class ProductivityRulesRequest(BaseModel):
    productive_categories: list[str]
    distracted_categories: list[str]
    productive_apps: list[str]


def find_free_port(preferred: int = 8765) -> int:
    """Return preferred TCP port if available on localhost, else pick an open port."""
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return preferred


def create_app(service: TrackerService) -> FastAPI:
    """Create the FastAPI application bound to a running TrackerService."""
    app = FastAPI(title="Piko AI Companion", version="0.2.0")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return DASHBOARD_HTML

    @app.get("/api/status")
    def get_status() -> dict[str, Any]:
        day = today_str()
        cfg = service.get_config()
        return {
            "snapshot": service.get_snapshot(),
            "stats": service.db.get_day_stats(day),
            "config": {
                "capture_interval_sec": cfg.capture_interval_sec,
                "idle_threshold_sec": cfg.idle_threshold_sec,
                "diff_threshold": cfg.diff_threshold,
                "force_keyframe_interval_sec": cfg.force_keyframe_interval_sec,
                "retention_mode": cfg.retention_mode,
                "max_storage_mb": cfg.max_storage_mb,
                "eod_summary_time": cfg.eod_summary_time,
                "ollama_url": cfg.ollama_url,
                "ollama_on_demand": cfg.ollama_on_demand,
                "ollama_idle_timeout_min": cfg.ollama_idle_timeout_min,
                "vision_model": cfg.vision_model,
                "summary_model": cfg.summary_model,
                "vision_min_interval_sec": cfg.vision_min_interval_sec,
                "pet_skin": cfg.pet_skin,
                "pet_name": cfg.pet_name,
                "proactive_enabled": cfg.proactive_enabled,
                "proactive_cooldown_min": cfg.proactive_cooldown_min,
                "quiet_hours_start": cfg.quiet_hours_start,
                "quiet_hours_end": cfg.quiet_hours_end,
                "equipped_accessory": cfg.equipped_accessory,
                "roaming_enabled": cfg.roaming_enabled,
                "anime_voice": cfg.anime_voice,
                "theme_style": cfg.theme_style,
                "wellness_enabled": cfg.wellness_enabled,
                "break_interval_min": cfg.break_interval_min,
                "hydration_interval_min": cfg.hydration_interval_min,
                "eye_rest_interval_min": cfg.eye_rest_interval_min,
                "incognito_auto_stop": cfg.incognito_auto_stop,
                "local_only_strict": cfg.local_only_strict,
                "redact_sensitive_text": cfg.redact_sensitive_text,
                "encrypt_memories": cfg.encrypt_memories,
                "capture_schedule_enabled": cfg.capture_schedule_enabled,
                "capture_schedule_start": cfg.capture_schedule_start,
                "capture_schedule_end": cfg.capture_schedule_end,
                "app_privacy_rules": cfg.app_privacy_rules,
                "productive_categories": cfg.productive_categories,
                "distracted_categories": cfg.distracted_categories,
                "productive_apps": cfg.productive_apps,
                "autostart_enabled": is_autostart_enabled(),
                "privacy_keywords": cfg.privacy_keywords,
                "privacy_processes": cfg.privacy_processes,
            },
        }

    @app.get("/api/day/{day}")
    def get_day(day: str) -> dict[str, Any]:
        return {
            "day": day,
            "stats": service.db.get_day_stats(day),
            "segments": service.db.get_segments_for_day(day)[-120:],
            "keyframes": service.db.get_keyframes_for_day(day, include_deleted=False)[:40],
            "summary": service.db.get_summary(day),
        }

    @app.get("/api/keyframe-image/{keyframe_id}")
    def get_keyframe_image(keyframe_id: int) -> FileResponse:
        row = service.db.get_keyframe_by_id(keyframe_id)
        if not row or row["deleted"]:
            raise HTTPException(status_code=404, detail="Screenshot cleaned or missing")
        fp = Path(row["file_path"])
        if not fp.exists():
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(fp, media_type="image/jpeg")

    @app.get("/api/summaries")
    def list_summaries() -> dict[str, Any]:
        return {"summaries": service.db.list_summaries(limit=20)}

    @app.post("/api/summarize")
    def summarize_day(req: SummarizeRequest) -> dict[str, Any]:
        return service.trigger_daily_summary(
            day=req.day or today_str(), cleanup_if_configured=req.cleanup
        )

    @app.post("/api/pause")
    def pause_tracking(req: PauseRequest) -> dict[str, Any]:
        service.pause(req.minutes)
        return {"ok": True, "snapshot": service.get_snapshot()}

    @app.post("/api/resume")
    def resume_tracking() -> dict[str, Any]:
        service.resume()
        return {"ok": True, "snapshot": service.get_snapshot()}

    @app.post("/api/wipe-screenshots")
    def wipe_screenshots() -> dict[str, Any]:
        res = service.wipe_day_screenshots()
        return {"ok": True, **res}

    @app.get("/api/ollama/status")
    def ollama_status() -> dict[str, Any]:
        return check_ollama_status(service.get_config()).to_dict()

    @app.get("/api/ollama/power")
    def ollama_power_status() -> dict[str, Any]:
        return service.ollama_power.get_status(service.get_config())

    @app.post("/api/ollama/wake")
    def ollama_wake() -> dict[str, Any]:
        return service.wake_ollama()

    @app.post("/api/ollama/sleep")
    def ollama_sleep() -> dict[str, Any]:
        return service.sleep_ollama(reason="dashboard button")

    @app.post("/api/settings")
    def update_settings(payload: dict[str, Any]) -> dict[str, Any]:
        cfg = service.update_config(payload)
        return {"ok": True, "ollama": check_ollama_status(cfg).to_dict()}

    @app.post("/api/autostart")
    def set_autostart(req: AutostartRequest) -> dict[str, Any]:
        if req.enabled:
            lnk = enable_autostart()
            return {"ok": True, "enabled": True, "path": str(lnk)}
        disable_autostart()
        return {"ok": True, "enabled": False}

    # --- Central Pet Brain, Memory, Personality, Emotion, Autonomy & Evolution ---

    @app.get("/api/pet")
    def get_pet_state() -> dict[str, Any]:
        cfg = service.get_config()
        profile = service.brain.ensure_initialized(cfg)
        return {
            "profile": profile,
            "evolution": service.brain.evolution.get_progress(),
            "life_events": service.db.get_life_events("default", limit=15),
        }

    @app.post("/api/chat")
    def chat_with_pet(req: ChatRequest) -> dict[str, Any]:
        result = service.chat_message(req.message)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result

    @app.get("/api/messages")
    def get_messages(limit: int = 40) -> dict[str, Any]:
        return {"messages": service.db.get_recent_messages("default", limit=limit)}

    @app.post("/api/emotion/correct")
    def correct_emotion(req: EmotionCorrectRequest) -> dict[str, Any]:
        return service.brain.correct_emotion(req.message_id, req.emotion)

    @app.get("/api/memories")
    def list_memories(memory_type: str = "all", q: str = "") -> dict[str, Any]:
        items = service.db.list_memories(
            pet_id="default", memory_type=memory_type, search=q, limit=150
        )
        for item in items:
            item["content"] = service.cipher.decrypt_text(str(item.get("content") or ""))
        return {"memories": items}

    @app.post("/api/memories")
    def create_memory(req: MemoryCreateRequest) -> dict[str, Any]:
        if not req.content.strip():
            raise HTTPException(status_code=400, detail="Memory content required")
        cfg = service.get_config()
        content = req.content.strip()
        if cfg.redact_sensitive_text:
            content, _ = __import__("piko.intelligence.privacy_engine", fromlist=["redact_sensitive_info"]).redact_sensitive_info(content)
        if cfg.encrypt_memories:
            content = service.cipher.encrypt_text(content)
        mid = service.brain.memory.remember(
            memory_type=req.memory_type,
            content=content,
            importance=req.importance,
            confidence=1.0,
            source="user_added",
            pinned=req.pinned,
        )
        return {"ok": True, "id": mid}

    @app.patch("/api/memories/{memory_id}")
    def patch_memory(memory_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        cfg = service.get_config()
        if "content" in payload and str(payload["content"]).strip():
            txt = str(payload["content"]).strip()
            if cfg.redact_sensitive_text:
                from .intelligence.privacy_engine import redact_sensitive_info
                txt, _ = redact_sensitive_info(txt)
            if cfg.encrypt_memories:
                txt = service.cipher.encrypt_text(txt)
            payload = {**payload, "content": txt}
        ok = service.db.update_memory(memory_id, payload)
        if not ok:
            raise HTTPException(status_code=404, detail="Memory not found")
        return {"ok": True}

    @app.delete("/api/memories/{memory_id}")
    def delete_memory(memory_id: int) -> dict[str, Any]:
        ok = service.db.delete_memory(memory_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Memory not found")
        return {"ok": True}

    @app.post("/api/personality")
    def update_personality(payload: dict[str, int]) -> dict[str, Any]:
        traits = service.brain.personality.set_traits(payload)
        return {"ok": True, "traits": traits}

    @app.post("/api/adventure")
    def create_adventure(req: AdventureRequest) -> dict[str, Any]:
        cfg = service.get_config()
        ol = check_ollama_status(cfg)
        model = ol.selected_summary_model if ol.reachable else None
        ev = service.brain.autonomy.create_adventure_now(
            cfg=cfg, summary_model=model, event_type=req.event_type
        )
        service.brain.evolution.award_xp(
            physical=4, intellectual=6, personality=8, reason="virtual adventure"
        )
        return {"ok": True, "event": ev}

    @app.get("/api/todos")
    def list_todos() -> dict[str, Any]:
        return {"todos": service.db.list_todos(include_completed=True, limit=60)}

    @app.post("/api/todos")
    def create_todo(req: TodoCreateRequest) -> dict[str, Any]:
        if not req.title.strip():
            raise HTTPException(status_code=400, detail="To-do title required")
        tid = service.db.add_todo(
            title=req.title, source=req.source, priority=req.priority
        )
        return {"ok": True, "id": tid}

    @app.patch("/api/todos/{todo_id}")
    def patch_todo(todo_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        if "completed" in payload and len(payload) == 1:
            ok = service.complete_todo(todo_id, bool(payload["completed"]))
        else:
            ok = service.db.update_todo(todo_id, payload)
        if not ok:
            raise HTTPException(status_code=404, detail="To-do not found")
        return {"ok": True}

    @app.delete("/api/todos/{todo_id}")
    def delete_todo(todo_id: int) -> dict[str, Any]:
        ok = service.db.delete_todo(todo_id)
        if not ok:
            raise HTTPException(status_code=404, detail="To-do not found")
        return {"ok": True}

    @app.post("/api/move")
    def trigger_signature_move(req: MoveRequest) -> dict[str, Any]:
        service.trigger_move(req.move, duration_sec=3.5)
        return {"ok": True, "move": req.move}

    @app.post("/api/wellness/ack")
    def ack_wellness(req: WellnessAckRequest) -> dict[str, Any]:
        status = service.acknowledge_wellness(req.kind, snooze_min=req.snooze_min)
        return {"ok": True, "wellness": status}

    # --- Phase 1: Personal Computer Memory ---

    @app.get("/api/computer-memory/stats")
    def computer_memory_stats() -> dict[str, Any]:
        return service.db.get_computer_index_stats()

    @app.post("/api/computer-memory/reindex")
    def computer_memory_reindex() -> dict[str, Any]:
        return service.reindex_computer_memory(embed=True)

    @app.get("/api/computer-memory/search")
    def computer_memory_search(q: str = "", days: int | None = None) -> dict[str, Any]:
        service.computer_memory.sync_index(days_back=30)
        return service.computer_memory.search(q, limit=20, explicit_days=days)

    @app.post("/api/computer-memory/ask")
    def computer_memory_ask(req: ComputerMemoryAskRequest) -> dict[str, Any]:
        if not req.query.strip():
            raise HTTPException(status_code=400, detail="Query cannot be empty")
        return service.ask_computer_memory(req.query.strip(), days=req.days)

    # --- Phase 2: Proactive AI Companion ---

    @app.get("/api/proactive/status")
    def proactive_status() -> dict[str, Any]:
        return service.proactive.get_status()

    @app.post("/api/proactive/feedback")
    def proactive_feedback(req: ProactiveFeedbackRequest) -> dict[str, Any]:
        return {"ok": True, "proactive": service.proactive_feedback(req.trigger, req.helpful)}

    # --- Phase 3: Task-Performing AI & Paper Comparison ---

    @app.get("/api/tasks/discover-papers")
    def discover_papers(day: str | None = None) -> dict[str, Any]:
        service.computer_memory.sync_index(days_back=30)
        return service.tasks.discover_papers_for_day(day=day)

    @app.get("/api/tasks/reports")
    def list_task_reports() -> dict[str, Any]:
        return {
            "reports": service.db.list_task_reports(limit=25),
            "discovery": service.tasks.discover_papers_for_day(),
        }

    @app.get("/api/tasks/reports/{report_id}")
    def get_task_report(report_id: int) -> dict[str, Any]:
        row = service.db.get_task_report(report_id)
        if not row:
            raise HTTPException(status_code=404, detail="Report not found")
        return row

    @app.post("/api/tasks/compare-papers")
    def compare_papers(req: ComparePapersRequest) -> dict[str, Any]:
        return service.compare_papers_task(
            pdf_paths=req.pdf_paths, day=req.day, title=req.title
        )

    @app.delete("/api/tasks/reports/{report_id}")
    def delete_task_report(report_id: int) -> dict[str, Any]:
        old = service.db.delete_task_report(report_id)
        if not old:
            raise HTTPException(status_code=404, detail="Report not found")
        fp = Path(old.get("report_path") or "")
        if fp.exists() and fp.is_file():
            try:
                fp.unlink()
            except OSError:
                pass
        return {"ok": True}

    # --- Phase 4: Local AI Privacy Engine ---

    @app.get("/api/privacy/status")
    def privacy_status() -> dict[str, Any]:
        return service.get_privacy_status()

    @app.get("/api/privacy/audit")
    def privacy_audit(limit: int = 50) -> dict[str, Any]:
        return {
            "summary": service.db.get_capture_audit_summary(),
            "entries": service.db.get_capture_audit_log(limit=max(1, min(200, limit))),
        }

    @app.post("/api/privacy/redact-test")
    def privacy_redact_test(req: RedactTestRequest) -> dict[str, Any]:
        from .intelligence.privacy_engine import redact_sensitive_info
        redacted, found = redact_sensitive_info(req.text)
        return {"redacted": redacted, "detected_types": found}

    @app.post("/api/privacy/encrypt-memories")
    def privacy_encrypt_memories() -> dict[str, Any]:
        return {"ok": True, **service.encrypt_memories_now()}

    # --- Phase 5: Personal Productivity Intelligence ---

    @app.get("/api/productivity/report")
    def productivity_report(days: int = 7) -> dict[str, Any]:
        return service.get_productivity_report(days=days)

    @app.post("/api/productivity/rules")
    def productivity_rules(req: ProductivityRulesRequest) -> dict[str, Any]:
        service.update_config({
            "productive_categories": req.productive_categories,
            "distracted_categories": req.distracted_categories,
            "productive_apps": req.productive_apps,
        })
        return {"ok": True, "report": service.get_productivity_report(days=7)}

    return app


def start_dashboard_server(service: TrackerService) -> int:
    """Run FastAPI dashboard server in a daemon thread and return bound port."""
    cfg = service.get_config()
    port = find_free_port(cfg.dashboard_port)
    if port != cfg.dashboard_port:
        service.update_config({"dashboard_port": port})

    app = create_app(service)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        log_config=None,
        use_colors=False,
    )
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, name="piko-web", daemon=True)
    t.start()
    return port


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Grand Line Companion — Luffy's 3D Focus Voyage</title>
  <style>
    :root {
      --bg: #0b1020; --panel: #131a2e; --panel-2: #19223b; --border: #26314f;
      --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8; --green: #34d399;
      --amber: #fbbf24; --red: #f87171; --purple: #c084fc;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: "Segoe UI", system-ui, sans-serif; background: var(--bg); color: var(--text); }
    .wrap { max-width: 1160px; margin: 0 auto; padding: 18px; }
    .topbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between;
              background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 14px 18px; }
    .brand { display: flex; align-items: center; gap: 12px; }
    .pulse { width: 12px; height: 12px; border-radius: 999px; background: var(--green); box-shadow: 0 0 10px var(--green); }
    .pulse.paused { background: var(--amber); box-shadow: 0 0 10px var(--amber); }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; }
    button { cursor: pointer; border: 0; border-radius: 9px; padding: 8px 13px; font-weight: 600; font-size: 13px; }
    .btn-primary { background: var(--accent); color: #082f49; }
    .btn-green { background: var(--green); color: #052e16; }
    .btn-purple { background: #3b235a; color: #e9d5ff; border: 1px solid #6b21a8; }
    .btn-muted { background: var(--panel-2); color: var(--text); border: 1px solid var(--border); }
    .btn-danger { background: #3f1d2b; color: #fecdd3; border: 1px solid #7f1d1d; }
    .tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
    .tab-btn { background: var(--panel); color: var(--muted); border: 1px solid var(--border); padding: 9px 15px; border-radius: 10px; }
    .tab-btn.active { background: var(--accent); color: #082f49; border-color: var(--accent); }
    .tab-pane { display: none; margin-top: 14px; }
    .tab-pane.active { display: block; }
    .banner { margin-top: 12px; padding: 11px 15px; border-radius: 12px; background: #2d2011;
              border: 1px solid #92400e; color: #fde68a; display: none; justify-content: space-between; align-items: center; gap: 12px; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(195px, 1fr)); gap: 12px; }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 16px;
            transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease;
            transform-style: preserve-3d; will-change: transform; }
    .card:hover { border-color: rgba(250, 204, 21, .45); box-shadow: 0 12px 30px rgba(0, 0, 0, .38), 0 0 18px rgba(250, 204, 21, .12); }
    .stage3d-wrap { position: relative; border-radius: 16px; overflow: hidden; border: 1px solid var(--border);
                    background: linear-gradient(180deg, #060b18, #0c1f3d); margin-bottom: 14px;
                    box-shadow: 0 16px 40px rgba(0, 0, 0, .45), inset 0 0 40px rgba(250, 204, 21, .08); }
    #grandLine3D { display: block; width: 100%; height: 220px; cursor: crosshair; }
    .stage-hud { position: absolute; left: 16px; top: 14px; pointer-events: none; text-shadow: 0 2px 8px rgba(0,0,0,.75); }
    .stage-title { font-size: 16px; font-weight: 800; color: #facc15; letter-spacing: .02em; }
    .stage-sub { font-size: 12px; color: #e2e8f0; margin-top: 2px; }
    .stage-badge { position: absolute; right: 14px; top: 14px; pointer-events: none; font-size: 11px; font-weight: 700;
                   padding: 4px 10px; border-radius: 999px; background: rgba(11,16,32,.72); border: 1px solid var(--accent); color: var(--accent); }
    .voyage-strip { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 10px 16px;
                    background: rgba(8, 17, 32, .92); border-top: 1px solid var(--border); font-size: 12px; }
    .voyage-bar { flex: 1; min-width: 220px; height: 10px; border-radius: 999px; background: #162442; overflow: hidden; position: relative; border: 1px solid #2c3f6b; }
    .voyage-fill { height: 100%; width: 0%; background: linear-gradient(90deg, #38bdf8, #facc15, #ef4444); border-radius: 999px; transition: width .6s ease; }
    .voyage-stops { display: flex; justify-content: space-between; width: 100%; font-size: 10.5px; color: var(--muted); margin-top: 4px; }
    .voyage-stop.reached { color: #facc15; font-weight: 700; }
    .kpi-label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
    .kpi-val { font-size: 25px; font-weight: 700; margin-top: 4px; }
    .kpi-sub { font-size: 12px; color: var(--muted); margin-top: 4px; }
    .grid-2 { display: grid; grid-template-columns: 1.1fr .9fr; gap: 16px; margin-top: 16px; }
    @media (max-width: 860px) { .grid-2 { grid-template-columns: 1fr; } }
    h2 { font-size: 16px; margin: 0 0 12px 0; display: flex; justify-content: space-between; align-items: center; gap: 8px; }
    .bar-row { margin-bottom: 10px; }
    .bar-head { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; }
    .bar-track { height: 9px; background: var(--panel-2); border-radius: 99px; overflow: hidden; }
    .bar-fill { height: 100%; background: var(--accent); border-radius: 99px; }
    .feed { max-height: 360px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
    .seg { background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
    .seg-top { display: flex; justify-content: space-between; font-size: 12px; color: var(--muted); gap: 8px; }
    .badge { padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; background: #1e293b; color: var(--accent); }
    .badge-fict { background: #311d4a; color: #e9d5ff; }
    .seg-title { font-size: 13px; font-weight: 600; margin-top: 4px; color: var(--text); }
    .seg-cap { font-size: 12px; color: #cbd5e1; margin-top: 4px; }
    .summary-box { display: flex; flex-direction: column; gap: 12px; }
    .sum-hero { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; padding: 14px;
                border-radius: 12px; background: linear-gradient(135deg, #16223f, #112a38); border: 1px solid var(--border); }
    .ring-wrap { position: relative; width: 78px; height: 78px; flex-shrink: 0; }
    .ring-num { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center;
                font-weight: 800; font-size: 19px; line-height: 1; }
    .ring-lbl { font-size: 9px; color: var(--muted); text-transform: uppercase; margin-top: 2px; }
    .sum-pills { display: flex; flex-wrap: wrap; gap: 8px; flex: 1; }
    .sum-pill { background: rgba(11, 16, 32, .55); border: 1px solid var(--border); border-radius: 10px; padding: 7px 11px; min-width: 92px; }
    .sum-pill b { display: block; font-size: 14px; margin-top: 2px; }
    .sum-cols { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    @media (max-width: 640px) { .sum-cols { grid-template-columns: 1fr; } }
    .sum-subcard { background: var(--panel-2); border: 1px solid var(--border); border-radius: 11px; padding: 12px; }
    .sum-subcard h3 { margin: 0 0 8px 0; font-size: 13px; text-transform: uppercase; letter-spacing: .04em; }
    .sum-item { display: flex; gap: 8px; align-items: flex-start; font-size: 13px; line-height: 1.45;
                padding: 6px 8px; border-radius: 8px; background: rgba(11, 16, 32, .4); margin-bottom: 6px; }
    .sum-item:last-child { margin-bottom: 0; }
    .sum-note { background: #1e1936; border-left: 3px solid var(--purple); border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.5; color: #e9d5ff; }
    .sum-md-body { background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 12px; font-size: 13px; line-height: 1.55; }
    .sum-md-body h4 { margin: 10px 0 4px 0; color: var(--accent); font-size: 13.5px; }
    .sum-md-body h4:first-child { margin-top: 0; }
    .sum-md-body ul { margin: 4px 0; padding-left: 18px; }
    body.grand-line {
      --bg: #081120; --panel: #101b33; --panel-2: #162442; --border: #2c3f6b;
      --accent: #facc15; --green: #34d399; --red: #ef4444; --purple: #fb7185;
    }
    .move-bar { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 12px; }
    .btn-move { background: #1e293b; color: #fde68a; border: 1px solid #854d0e; padding: 6px 11px; font-size: 12px; }
    .todo-row { display: flex; align-items: center; gap: 8px; padding: 8px 10px; background: var(--panel-2);
                border: 1px solid var(--border); border-radius: 9px; margin-bottom: 6px; font-size: 13px; }
    .todo-row.done span.todo-txt { text-decoration: line-through; color: var(--muted); }
    .well-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 8px; }
    @media (max-width: 640px) { .well-grid { grid-template-columns: 1fr; } }
    .well-card { background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px; text-align: center; }
    .well-time { font-size: 19px; font-weight: 700; margin: 4px 0; color: var(--green); }
    .chat-box { height: 400px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding: 12px;
                background: var(--panel-2); border: 1px solid var(--border); border-radius: 12px; }
    .msg { max-width: 82%; padding: 10px 13px; border-radius: 12px; font-size: 13.5px; line-height: 1.45; white-space: pre-wrap; }
    .msg.user { align-self: flex-end; background: #0c4a6e; color: #e0f2fe; }
    .msg.assistant { align-self: flex-start; background: #1e293b; border: 1px solid var(--border); color: var(--text); }
    .msg-meta { font-size: 11px; color: var(--muted); margin-top: 5px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .chips { display: flex; flex-wrap: wrap; gap: 7px; margin: 10px 0; }
    .chip { background: var(--panel-2); border: 1px solid var(--border); color: var(--text); font-size: 12px; padding: 6px 10px; border-radius: 999px; }
    .settings-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
    label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
    input, select, textarea { width: 100%; background: var(--panel-2); border: 1px solid var(--border);
                             color: var(--text); border-radius: 8px; padding: 8px; font-size: 13px; }
    textarea { min-height: 70px; font-family: inherit; }
    .muted { color: var(--muted); font-size: 12px; }
    .mem-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
               background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 11px; margin-bottom: 8px; }
  </style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">
      <div id="pulseDot" class="pulse"></div>
      <div>
        <div style="font-weight:700;font-size:17px" id="petHeading">Grand Line Companion — Luffy's 3D Focus Voyage</div>
        <div class="muted" id="liveSub">Loading live tracker...</div>
      </div>
    </div>
    <div class="actions">
      <button id="pauseBtn" class="btn-muted" onclick="togglePause()">Pause</button>
      <button class="btn-green" onclick="summarizeNow()">Summarize Day & Clean</button>
      <button class="btn-danger" onclick="wipeNow()">Wipe Screenshots</button>
    </div>
  </div>

  <div id="ollamaBanner" class="banner">
    <div id="ollamaBannerText"></div>
    <div style="display:flex;gap:6px">
      <button id="ollamaPowerBtn" class="btn-green" onclick="toggleOllamaPower()">Wake Up Ollama</button>
    </div>
  </div>

  <div class="tabs">
    <button class="tab-btn active" onclick="openTab('home', this)">Pet Home &amp; Activity</button>
    <button class="tab-btn" onclick="openTab('chat', this)">AI Chat</button>
    <button class="tab-btn" onclick="openTab('memory', this)">Memory Journal</button>
    <button class="tab-btn" onclick="openTab('insights', this)">Insights</button>
    <button class="tab-btn" onclick="openTab('persona', this)">Personality, Evolution &amp; Settings</button>
  </div>

  <!-- TAB 1: PET HOME & ACTIVITY -->
  <div id="tab-home" class="tab-pane active">
    <div class="stage3d-wrap">
      <canvas id="grandLine3D" width="1120" height="220"></canvas>
      <div class="stage-hud">
        <div class="stage-title" id="stageTitle">Grand Line 3D Focus Voyage</div>
        <div class="stage-sub" id="stageSub">30-min deep focus sails Luffy from Foosha Village to Laugh Tale</div>
      </div>
      <div class="stage-badge" id="stageBadge">ANCHORED</div>
      <div class="voyage-strip">
        <div style="flex:1;min-width:240px">
          <div style="display:flex;justify-content:space-between;margin-bottom:4px">
            <span id="voyageIsland" style="color:#facc15;font-weight:700">Foosha Village (East Blue)</span>
            <span id="voyageMeta" class="muted">0% · ETA 30m · Voyages: 0</span>
          </div>
          <div class="voyage-bar"><div id="voyageFill" class="voyage-fill"></div></div>
          <div class="voyage-stops" id="voyageStops">
            <span class="voyage-stop reached">Foosha</span>
            <span class="voyage-stop">Water 7</span>
            <span class="voyage-stop">Sabaody</span>
            <span class="voyage-stop">Wano</span>
            <span class="voyage-stop">Laugh Tale</span>
          </div>
        </div>
      </div>
    </div>

    <div class="kpis">
      <div class="card"><div class="kpi-label">Focus Score</div><div class="kpi-val" id="kpiFocus">-</div><div class="kpi-sub" id="kpiSwitch">-</div></div>
      <div class="card"><div class="kpi-label">Deep Work</div><div class="kpi-val" id="kpiDeep">-</div><div class="kpi-sub" id="kpiActive">-</div></div>
      <div class="card"><div class="kpi-label">Pet Life State</div><div class="kpi-val" id="kpiPetState">-</div><div class="kpi-sub" id="kpiPetEnergy">-</div></div>
      <div class="card"><div class="kpi-label">Privacy Buffer</div><div class="kpi-val" id="kpiDisk">-</div><div class="kpi-sub" id="kpiPending">-</div></div>
    </div>

    <div class="card" style="margin-top:14px">
      <h2 style="margin-bottom:8px">Proactive AI Companion (Phase 2) <span class="muted" id="proSilence">Observing</span></h2>
      <div id="proactiveCard" class="sum-subcard">
        <div class="muted">Learning when to help and when to stay silent...</div>
      </div>
    </div>

    <div class="card" style="margin-top:14px">
      <h2 style="margin-bottom:8px">Task Agent &amp; Paper Comparison (Phase 3)
        <span class="muted" id="paperDetectMeta">Checking PDFs...</span>
      </h2>
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:flex-start">
        <textarea id="pdfPathsInput" style="flex:1;min-width:260px;min-height:54px" placeholder="Optional: paste local PDF paths (one per line), or leave blank to auto-find papers from your activity..."></textarea>
        <button class="btn-primary" onclick="runPaperComparison()">Compare Papers &amp; Save Report</button>
      </div>
      <div id="taskReportOut" style="margin-top:10px;display:none"></div>
      <div id="taskReportsList" style="margin-top:10px"></div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h2>End-of-Day Summary &amp; Coaching <span class="muted" id="sumMeta"></span></h2>
        <div style="display:flex;gap:8px;align-items:center;margin-bottom:10px;justify-content:space-between;flex-wrap:wrap">
          <input id="dayPicker" type="date" style="max-width:170px" onchange="switchDay(this.value)" />
          <div style="display:flex;gap:6px">
            <button class="btn-muted" style="padding:5px 10px;font-size:12px" onclick="copySummary()">Copy Report</button>
          </div>
        </div>
        <div id="summaryContent" class="summary-box">
          <div class="sum-subcard muted">No daily summary yet. Click <b>Summarize Day &amp; Clean</b> whenever you're ready!</div>
        </div>

        <h2 style="margin-top:18px">Signature Moves (Trigger on Pet)</h2>
        <div class="move-bar">
          <button class="btn-move" onclick="fireMove('gum_gum_focus')">Gomu Gomu Focus!</button>
          <button class="btn-move" onclick="fireMove('santoryu_slash')">Santoryu Slash!</button>
          <button class="btn-move" onclick="fireMove('chopper_heal')">Sakura Heal!</button>
          <button class="btn-move" onclick="fireMove('haki_shield')">Haki Shield!</button>
        </div>

        <h2 style="margin-top:18px">Wellness &amp; Break Log <span class="muted" id="wellStats"></span></h2>
        <div class="well-grid" id="wellnessCards"></div>

        <h2 style="margin-top:18px">Daily Quest To-Do List <span class="muted">Auto-synced from Summary</span></h2>
        <div style="display:flex;gap:6px;margin-bottom:8px">
          <input id="newTodoInput" placeholder="Add a quest or task..." onkeydown="if(event.key==='Enter')addTodo()" />
          <button class="btn-primary" onclick="addTodo()">Add</button>
        </div>
        <div id="todoList" style="max-height:210px;overflow-y:auto"></div>

        <h2 style="margin-top:18px">Pet World Log &amp; Fictional Dreams
          <button class="btn-purple" onclick="newAdventure()">New Fictional Adventure</button>
        </h2>
        <div id="lifeEventsFeed" class="feed" style="max-height:220px"></div>
      </div>

      <div class="card">
        <h2>Time by Category <span class="muted" id="dayLabel"></span></h2>
        <div id="catBars"></div>
        <h2 style="margin-top:18px">Live Desktop Activity Feed</h2>
        <div id="feed" class="feed"></div>
      </div>
    </div>
  </div>

  <!-- TAB 2: AI CHAT -->
  <div id="tab-chat" class="tab-pane">
    <div class="card">
      <h2>Chat with <span id="chatPetName">Piko</span>
        <span class="muted" id="chatHint">Uses memories + personality + emotional context (emotion cues are never medical diagnoses)</span>
      </h2>
      <div class="chips">
        <button class="chip" onclick="sendQuick('How is my day going so far?')">How's my day going?</button>
        <button class="chip" onclick="sendQuick('Play a quick riddle with me!')">Play a 1-min riddle</button>
        <button class="chip" onclick="sendQuick('What do you remember about me?')">What do you remember?</button>
        <button class="chip" onclick="sendQuick('Tell me about your latest dream or adventure')">Share a daydream</button>
      </div>
      <div id="chatBox" class="chat-box"></div>
      <div style="display:flex;gap:8px;margin-top:10px">
        <input id="chatInput" placeholder="Tell Piko about your day, upcoming exam, or how you're feeling..." onkeydown="if(event.key==='Enter')sendChat()" />
        <button class="btn-primary" onclick="sendChat()">Send</button>
      </div>
    </div>
  </div>

  <!-- TAB 3: MEMORY JOURNAL -->
  <div id="tab-memory" class="tab-pane">
    <div class="card" style="margin-bottom:14px">
      <h2>Ask My Computer Memory (Phase 1)
        <span style="display:flex;gap:8px;align-items:center">
          <span class="muted" id="compMemStats">Loading index...</span>
          <button class="btn-muted" style="padding:5px 10px;font-size:12px" onclick="reindexCompMem()">Re-index Now</button>
        </span>
      </h2>
      <div class="chips" style="margin-top:0">
        <button class="chip" onclick="askCompMemQuick('What was I working on yesterday?')">Working on yesterday?</button>
        <button class="chip" onclick="askCompMemQuick('Which website had that research paper I read last week?')">Paper website last week?</button>
        <button class="chip" onclick="askCompMemQuick('What was the error I encountered while coding?')">Coding error?</button>
        <button class="chip" onclick="askCompMemQuick('Which files did I work on for my project?')">Project files?</button>
        <button class="chip" onclick="askCompMemQuick('Summarize my work over the last seven days.')">Last 7 days summary</button>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <input id="compMemQuery" placeholder="Ask about past work, websites, files, errors, or summaries..." style="flex:1;min-width:240px" onkeydown="if(event.key==='Enter')askCompMem()" />
        <button class="btn-primary" onclick="askCompMem()">Recall</button>
      </div>
      <div id="compMemAnswer" style="margin-top:12px;display:none"></div>
    </div>

    <div class="card">
      <h2>5-Type Long-Term Memory Journal <span class="muted">View, add, edit, pin, or delete memories anytime</span></h2>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px">
        <select id="memTypeFilter" style="max-width:190px" onchange="loadMemories()">
          <option value="all">All 5 Memory Types</option>
          <option value="personal">Personal</option>
          <option value="episodic">Episodic</option>
          <option value="emotional_context">Emotional Context</option>
          <option value="routine">Routine</option>
          <option value="relationship">Relationship</option>
        </select>
        <input id="memSearch" placeholder="Search memories..." style="max-width:260px" oninput="loadMemories()" />
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px;padding:10px;background:var(--panel-2);border-radius:10px">
        <select id="newMemType" style="max-width:170px">
          <option value="personal">personal</option>
          <option value="episodic">episodic</option>
          <option value="emotional_context">emotional_context</option>
          <option value="routine">routine</option>
          <option value="relationship">relationship</option>
        </select>
        <input id="newMemContent" placeholder="Add a memory (e.g. I have an exam on Friday)..." style="flex:1;min-width:220px" />
        <button class="btn-green" onclick="addMemory()">Add Memory</button>
      </div>
      <div id="memoryList"></div>
    </div>
  </div>

  <!-- TAB 5: PERSONAL PRODUCTIVITY INTELLIGENCE (PHASE 5) -->
  <div id="tab-insights" class="tab-pane">
    <div class="card">
      <h2>Where Is My Time Going?
        <span style="display:flex;gap:6px;align-items:center">
          <select id="insDays" style="width:auto" onchange="loadInsights()">
            <option value="1">Today</option>
            <option value="7" selected>Last 7 Days</option>
            <option value="30">Last 30 Days</option>
          </select>
          <button class="btn-muted" style="padding:6px 10px;font-size:12px" onclick="loadInsights()">Refresh</button>
        </span>
      </h2>
      <div id="insNarrative" class="sum-note" style="margin-bottom:12px">Loading productivity intelligence...</div>
      <div class="kpis">
        <div class="card" style="background:var(--panel-2)"><div class="kpi-label">Longest Focus Block</div><div class="kpi-val" id="insLongest">-</div><div class="kpi-sub" id="insSessions">-</div></div>
        <div class="card" style="background:var(--panel-2)"><div class="kpi-label">Avg Uninterrupted Block</div><div class="kpi-val" id="insAvgBlock">-</div><div class="kpi-sub" id="insSwitchHr">-</div></div>
        <div class="card" style="background:var(--panel-2)"><div class="kpi-label">Peak Focus Hour</div><div class="kpi-val" id="insPeakHr">-</div><div class="kpi-sub" id="insPeakSw">-</div></div>
        <div class="card" style="background:var(--panel-2)"><div class="kpi-label">Productive Share</div><div class="kpi-val" id="insProdPct">-</div><div class="kpi-sub" id="insDistPct">-</div></div>
      </div>

      <h2 style="margin-top:16px">Hourly Rhythm (00–23h) <span class="muted">Green = Productive · Cyan = Neutral · Red = Distracting</span></h2>
      <div id="insHourlyChart" style="display:flex;align-items:flex-end;gap:4px;height:120px;padding:10px;background:var(--panel-2);border-radius:10px;border:1px solid var(--border)"></div>

      <div class="grid-2">
        <div class="sum-subcard">
          <h3 style="color:var(--accent)">Project-Wise Time Distribution</h3>
          <div id="insProjects"></div>
        </div>
        <div class="sum-subcard">
          <h3 style="color:var(--green)">Top Applications</h3>
          <div id="insApps"></div>
        </div>
      </div>

      <div class="grid-2" style="margin-top:12px">
        <div class="sum-subcard">
          <h3 style="color:var(--purple)">Daily Focus Trend</h3>
          <div id="insTrend"></div>
        </div>
        <div class="sum-subcard">
          <h3 style="color:var(--amber)">Personalized Suggestions</h3>
          <div id="insTips"></div>
        </div>
      </div>
    </div>

    <div class="card" style="margin-top:14px">
      <h2>Define What Counts as Productive <button class="btn-primary" onclick="saveProdRules()">Save Rules</button></h2>
      <div class="settings-grid">
        <div><label>Productive Categories (comma-separated)</label><input id="insProdCats" placeholder="coding, study, writing, design" /></div>
        <div><label>Distracting Categories (comma-separated)</label><input id="insDistCats" placeholder="entertainment, social" /></div>
        <div><label>Always-Productive Apps (comma-separated .exe)</label><input id="insProdApps" placeholder="obsidian.exe, notion.exe" /></div>
      </div>
    </div>
  </div>

  <!-- TAB 4: PERSONALITY, EVOLUTION & SETTINGS -->
  <div id="tab-persona" class="tab-pane">
    <div class="grid-2" style="margin-top:0">
      <div class="card">
        <h2>3-Axis Pet Evolution</h2>
        <div id="evoSummary"></div>
        <h2 style="margin-top:16px">Milestone History</h2>
        <div id="evoHistory" class="feed" style="max-height:200px"></div>
      </div>

      <div class="card">
        <h2>Persistent Personality Traits (0–100) <button class="btn-primary" onclick="saveTraits()">Save Traits</button></h2>
        <div id="traitSliders"></div>
      </div>
    </div>

    <div class="card" style="margin-top:16px">
      <h2>Settings, Quiet Hours &amp; Privacy Shield <button class="btn-primary" onclick="saveSettings()">Save Settings</button></h2>
      <div class="settings-grid">
        <div><label>Pet Character / Crew</label>
          <select id="cfgSkin">
            <option value="luffy">Luffy (Straw Hat)</option>
            <option value="zoro">Zoro (Santoryu)</option>
            <option value="chopper">Chopper (Ship Doctor)</option>
            <option value="cat">Piko (Pixel Cat)</option>
            <option value="owl">Hoot (Study Owl)</option>
            <option value="slime">Mochi (Mint Slime)</option>
          </select>
        </div>
        <div><label>Pet Name</label><input id="cfgName" /></div>
        <div><label>One Piece Voice Style</label>
          <select id="cfgVoice">
            <option value="luffy">Luffy (Hyped Captain)</option>
            <option value="zoro">Zoro (Focused Swordsman)</option>
            <option value="chopper">Chopper (Caring Doctor)</option>
            <option value="sanji">Sanji (Wellness Chef)</option>
            <option value="default">Cozy Default</option>
          </select>
        </div>
        <div><label>Dashboard Theme</label>
          <select id="cfgTheme">
            <option value="grand_line">Grand Line (One Piece Gold)</option>
            <option value="midnight">Midnight Cyan</option>
          </select>
        </div>
        <div><label>Wellness Reminders</label>
          <select id="cfgWellness"><option value="true">Enabled</option><option value="false">Disabled</option></select>
        </div>
        <div><label>Break Reminder (min)</label><input id="cfgBreakMin" type="number" min="5" max="240" /></div>
        <div><label>Hydration Reminder (min)</label><input id="cfgWaterMin" type="number" min="10" max="240" /></div>
        <div><label>Eye Rest 20-20-20 (min)</label><input id="cfgEyeMin" type="number" min="5" max="120" /></div>
        <div><label>Journey Mode (Screen Roaming)</label>
          <select id="cfgRoaming"><option value="true">Roam across screen</option><option value="false">Stay put</option></select>
        </div>
        <div><label>Equipped Accessory</label>
          <select id="cfgAccessory"><option value="auto">Auto (Latest Unlocked)</option><option value="none">None</option><option value="scarf">Red Scarf (Companion)</option><option value="crown">Gold Crown (Guardian)</option><option value="aura">Star Aura (Ascendant)</option></select>
        </div>
        <div><label>Screenshot Interval (sec)</label><input id="cfgInterval" type="number" min="2" max="60" /></div>
        <div><label>End-of-Day Summary Time</label><input id="cfgEod" placeholder="21:30" /></div>
        <div><label>Screenshot Retention</label>
          <select id="cfgRetention">
            <option value="delete_after_summary">Auto-delete after daily summary</option>
            <option value="keep_24h">Keep 24 hours</option>
            <option value="keep_7d">Keep 7 days</option>
          </select>
        </div>
        <div><label>Proactive Nudges</label>
          <select id="cfgProactive"><option value="true">Enabled (with cooldown)</option><option value="false">Disabled</option></select>
        </div>
        <div><label>Proactive Cooldown (min)</label><input id="cfgCooldown" type="number" min="5" max="360" /></div>
        <div><label>Quiet Hours Start (24h)</label><input id="cfgQuietStart" placeholder="22:30" /></div>
        <div><label>Quiet Hours End (24h)</label><input id="cfgQuietEnd" placeholder="07:30" /></div>
        <div><label>Ollama URL</label><input id="cfgOllamaUrl" /></div>
        <div><label>Ollama Vision Model</label><select id="cfgVisionModel"></select></div>
        <div><label>Ollama Summary/Chat Model</label><select id="cfgSummaryModel"></select></div>
        <div><label>Auto-start on Windows Boot</label>
          <select id="cfgAutostart"><option value="true">Enabled</option><option value="false">Disabled</option></select>
        </div>
        <div><label>Incognito / Private Mode Shield</label>
          <select id="cfgIncognito"><option value="true">Auto-stop screenshots</option><option value="false">Only blocklist</option></select>
        </div>
      </div>
      <div class="settings-grid" style="margin-top:12px">
        <div><label>Privacy Blocklist Keywords (comma-separated)</label><textarea id="cfgKeywords"></textarea></div>
        <div><label>Privacy Blocked Processes (comma-separated .exe)</label><textarea id="cfgProcesses"></textarea></div>
      </div>
    </div>

    <div class="card" style="margin-top:16px">
      <h2>Local AI Privacy Engine &amp; Audit Log (Phase 4)
        <span style="display:flex;gap:8px;align-items:center">
          <span class="muted" id="privStatusMeta">Checking vault...</span>
          <button class="btn-green" style="padding:5px 10px;font-size:12px" onclick="encryptMemoriesNow()">Encrypt Memories Now</button>
        </span>
      </h2>
      <div class="settings-grid">
        <div><label>Strict Local-Only Processing</label>
          <select id="cfgLocalStrict"><option value="true">Enforce loopback only (127.0.0.1)</option><option value="false">Allow custom URL</option></select>
        </div>
        <div><label>Sensitive-Info Redaction</label>
          <select id="cfgRedact"><option value="true">Redact keys, tokens, cards, emails</option><option value="false">Off</option></select>
        </div>
        <div><label>Encrypt Memories (Fernet AES)</label>
          <select id="cfgEncryptMem"><option value="true">Enabled</option><option value="false">Disabled</option></select>
        </div>
        <div><label>Capture Schedule</label>
          <select id="cfgSchedEnabled"><option value="false">Always on (when awake)</option><option value="true">Only within schedule</option></select>
        </div>
        <div><label>Schedule Start (24h)</label><input id="cfgSchedStart" placeholder="08:00" /></div>
        <div><label>Schedule End (24h)</label><input id="cfgSchedEnd" placeholder="22:00" /></div>
      </div>
      <div style="margin-top:10px">
        <label>Per-App Privacy Rules (one per line: <code>app.exe=title_only</code> or <code>app.exe=block</code>)</label>
        <textarea id="cfgAppRules" placeholder="slack.exe=title_only&#10;teams.exe=title_only&#10;1password.exe=block"></textarea>
      </div>
      <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
        <input id="redactTestInput" placeholder="Test redaction (e.g. sk-1234567890abcdefghij user@example.com)..." style="flex:1;min-width:220px" />
        <button class="btn-muted" onclick="testRedaction()">Test Redaction</button>
      </div>
      <div id="redactTestOut" class="muted" style="margin-top:6px"></div>
      <h2 style="margin-top:14px;font-size:14px">Auditable Capture History <span class="muted" id="auditSummaryText"></span></h2>
      <div id="auditLogFeed" class="feed" style="max-height:200px"></div>
    </div>
  </div>
</div>

<script>
function localTodayStr() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
}
let currentDay = localTodayStr();
let currentPaused = false;
document.getElementById('dayPicker').value = currentDay;

function openTab(name, btn) {
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  if (btn) btn.classList.add('active');
  if (name === 'chat') loadMessages();
  if (name === 'memory') { loadMemories(); loadCompMemStats(); }
  if (name === 'insights') loadInsights();
  if (name === 'persona') { loadPetData(); loadPrivacyStatus(); }
}

function switchDay(val) { if (val) { currentDay = val; refreshAll(); } }
function fmtSec(s) {
  s = Math.max(0, Math.round(s || 0));
  const m = Math.floor(s/60), h = Math.floor(m/60), rm = m%60;
  return h > 0 ? `${h}h ${rm}m` : (m > 0 ? `${m}m` : `${s}s`);
}
function esc(str) {
  return String(str || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

async function refreshAll() {
  const [stRes, dayRes, petRes] = await Promise.all([
    fetch('/api/status'), fetch(`/api/day/${currentDay}`), fetch('/api/pet')
  ]);
  const st = await stRes.json(), day = await dayRes.json(), petData = await petRes.json();
  const snap = st.snapshot, stats = day.stats, cfg = st.config, prof = petData.profile || {};
  currentPaused = snap.paused;

  document.body.className = (cfg.theme_style === 'grand_line') ? 'grand-line' : '';
  document.getElementById('petHeading').textContent = `Grand Line Companion — ${cfg.pet_name}'s 3D Focus Voyage`;
  document.getElementById('chatPetName').textContent = cfg.pet_name;
  document.getElementById('pulseDot').className = (snap.paused || snap.incognito_shield_active) ? 'pulse paused' : 'pulse';
  document.getElementById('pauseBtn').textContent = snap.paused ? 'Resume' : 'Pause';
  document.getElementById('liveSub').textContent = snap.paused
    ? 'Paused — no screenshots being taken'
    : (snap.incognito_shield_active
        ? `Privacy Shield — ${snap.privacy_reason || 'Incognito detected, screenshots stopped'}`
        : `${snap.current_app} · ${snap.current_category} · next sc in ${snap.next_capture_in_sec}s`);

  const ol = snap.ollama || {};
  const pwr = snap.ollama_power || {};
  window._ollamaAwake = Boolean(pwr.awake);
  const banner = document.getElementById('ollamaBanner');
  const pwrBtn = document.getElementById('ollamaPowerBtn');
  if (pwr.on_demand && !pwr.awake) {
    banner.style.display = 'flex';
    banner.style.background = '#132238';
    banner.style.borderColor = '#2c4c7c';
    banner.style.color = '#cbd5e1';
    document.getElementById('ollamaBannerText').innerHTML =
      `<b>Ollama Sleeping (RAM Saved):</b> Type <code>wake up</code> in chat or click <b>Wake Up Ollama</b> to start. Auto-stops after ${pwr.idle_timeout_min || 30}m idle.`;
    pwrBtn.textContent = pwr.starting ? 'Waking...' : 'Wake Up Ollama';
    pwrBtn.className = 'btn-green';
  } else if (pwr.awake) {
    banner.style.display = 'flex';
    banner.style.background = '#0d2b22';
    banner.style.borderColor = '#059669';
    banner.style.color = '#a7f3d0';
    const remM = Math.ceil((pwr.sleep_in_sec || 0) / 60);
    document.getElementById('ollamaBannerText').innerHTML =
      `<b>Ollama Awake:</b> ${esc(ol.selected_summary_model || 'ready')} · Auto-sleeps in <b>${remM}m</b> idle.`;
    pwrBtn.textContent = 'Sleep Ollama';
    pwrBtn.className = 'btn-muted';
  } else if (ol.setup_hint) {
    banner.style.display = 'flex';
    banner.style.background = '#2d2011';
    banner.style.borderColor = '#92400e';
    banner.style.color = '#fde68a';
    document.getElementById('ollamaBannerText').innerHTML = `<b>Local AI Notice:</b> ${esc(ol.setup_hint)}`;
    pwrBtn.textContent = 'Re-check Ollama';
    pwrBtn.className = 'btn-muted';
  } else {
    banner.style.display = 'none';
  }

  document.getElementById('kpiFocus').textContent = `${stats.focus_score}/100`;
  document.getElementById('kpiSwitch').textContent = `${stats.context_switches} window switches`;
  document.getElementById('kpiDeep').textContent = fmtSec(stats.deep_work_sec);
  document.getElementById('kpiActive').textContent = `${fmtSec(stats.active_sec)} active total`;
  document.getElementById('kpiPetState').textContent = prof.current_activity || 'exploring';
  document.getElementById('kpiPetEnergy').textContent = `Energy ${prof.energy ?? 80}/100 · ${prof.intellectual_stage || 'Observer'}`;
  document.getElementById('kpiDisk').textContent = `${snap.storage.mb} MB`;
  document.getElementById('kpiPending').textContent = `${snap.storage.active_screenshots} frames · ${snap.pending_vision_count} queued`;
  document.getElementById('dayLabel').textContent = currentDay;

  const cats = Object.entries(stats.category_breakdown || {}).sort((a,b) => b[1]-a[1]);
  const maxCat = Math.max(1, ...cats.map(c => c[1]));
  document.getElementById('catBars').innerHTML = cats.length ? cats.map(([k, v]) => `
    <div class="bar-row"><div class="bar-head"><span>${esc(k)}</span><span>${fmtSec(v)}</span></div>
    <div class="bar-track"><div class="bar-fill" style="width:${Math.round((v/maxCat)*100)}%"></div></div></div>`).join('')
    : '<div class="muted">No activity recorded yet.</div>';

  const segs = [...(day.segments || [])].reverse().slice(0, 45);
  document.getElementById('feed').innerHTML = segs.map(s => `
    <div class="seg"><div class="seg-top"><span>${esc(s.start_ts.slice(11,16))}–${esc(s.end_ts.slice(11,16))} (${fmtSec(s.duration_sec)})</span>
    <span class="badge">${esc(s.category)}</span></div>
    <div class="seg-title">${esc(s.app_name)} — ${esc(s.window_title || 'Untitled')}</div>
    ${s.vision_caption || s.kf_caption ? `<div class="seg-cap">AI: ${esc(s.vision_caption || s.kf_caption)}</div>` : ''}</div>`).join('');

  if (day.summary) {
    document.getElementById('sumMeta').textContent = `${day.summary.model_used} · cleaned ${day.summary.screenshots_cleaned} sc`;
    renderSummaryCard(day.summary);
  } else {
    window._lastSummaryMd = '';
    document.getElementById('sumMeta').textContent = '';
    document.getElementById('summaryContent').innerHTML = `<div class="sum-subcard muted">No daily summary yet for ${esc(currentDay)}. Click <b>Summarize Day &amp; Clean</b> whenever you're ready!</div>`;
  }

  document.getElementById('lifeEventsFeed').innerHTML = (petData.life_events || []).map(ev => `
    <div class="seg"><div class="seg-top"><span>${esc(ev.created_at.slice(0,16))}</span>
    <span class="badge ${ev.is_fictional ? 'badge-fict' : ''}">${ev.is_fictional ? 'Fictional' : esc(ev.event_type)}</span></div>
    <div class="seg-title">${esc(ev.title)}</div><div class="seg-cap">${esc(ev.description)}</div></div>`).join('') || '<div class="muted">No adventures logged yet.</div>';

  const jProg = Math.max(0, Math.min(1, Number(snap.journey_progress || 0)));
  const jPct = Math.round(jProg * 100);
  const jIsland = snap.journey_island || 'Foosha Village (East Blue)';
  const jPace = snap.journey_pace || 'anchored';
  const jEta = snap.journey_eta_min ?? 30;
  const jDone = snap.voyages_completed_today || 0;
  const paceLabels = {
    full_sail: 'FULL SAIL',
    gentle_breeze: 'GENTLE BREEZE',
    calm_belt_drift: 'CALM BELT DRIFT',
    anchored: 'ANCHORED',
  };
  window._journeyProgress = jProg;
  window._journeyPace = jPace;
  document.getElementById('stageTitle').textContent = `${cfg.pet_name} · ${jIsland} (${jPct}%) · ${bountyTier(stats.focus_score)}`;
  document.getElementById('stageSub').textContent = snap.paused
    ? 'Ship anchored (Paused)'
    : `${snap.current_app} · ${snap.current_category} · ETA ${jEta}m to Laugh Tale · next sc in ${snap.next_capture_in_sec}s`;
  document.getElementById('stageBadge').textContent = snap.active_move
    ? `MOVE: ${snap.active_move.toUpperCase()}`
    : (snap.incognito_shield_active ? 'HAKI SHIELD ON' : (paceLabels[jPace] || 'SAILING'));
  document.getElementById('voyageIsland').textContent = jIsland;
  document.getElementById('voyageMeta').textContent = `${jPct}% · ETA ${jEta}m · Voyages today: ${jDone}`;
  document.getElementById('voyageFill').style.width = `${jPct}%`;
  const stopThresholds = [0, 0.25, 0.5, 0.75, 1.0];
  document.querySelectorAll('#voyageStops .voyage-stop').forEach((el, idx) => {
    el.classList.toggle('reached', jProg >= stopThresholds[idx] - 0.001);
  });
  if (snap.active_move && snap.active_move !== window._lastStageMove) {
    spawnMoveFX(snap.active_move);
  }
  window._lastStageMove = snap.active_move || '';
  renderPetDetails(petData);
  renderProactive(snap.proactive || {});
  loadTaskReports();
  renderWellness(snap.wellness || {});
  loadTodos();
  populateSettings(cfg, ol);
}

function bountyTier(score) {
  if (score >= 90) return 'Yonko Focus · 3B Berry';
  if (score >= 75) return 'Worst Gen · 1.5B Berry';
  if (score >= 55) return 'Supernova · 500M Berry';
  if (score >= 35) return 'Grand Line · 100M Berry';
  return 'East Blue · 30M Berry';
}

function renderProactive(p) {
  const sil = p.silence_reason || 'monitoring';
  const streak = p.coding_streak_min ? ` · Coding streak: ${p.coding_streak_min}m` : '';
  document.getElementById('proSilence').textContent = `${sil}${streak}`;
  const card = document.getElementById('proactiveCard');
  const sig = p.active_signal;
  const triggers = Object.entries(p.triggers || {});
  const weightsHtml = triggers.map(([k, v]) =>
    `<span class="badge" title="accepted ${v.accepted||0} / dismissed ${v.dismissed||0}">${esc(k.replace('_',' '))}: ${Number(v.weight||1).toFixed(2)}×</span>`
  ).join(' ');
  if (sig) {
    card.innerHTML = `
      <div style="font-weight:700;color:var(--accent);margin-bottom:4px">${esc(sig.title)}</div>
      <div style="font-size:13px;line-height:1.45;margin-bottom:8px">${esc(sig.message)}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px">
        <button class="btn-green" style="padding:4px 10px;font-size:12px" onclick="sendProFeedback('${esc(sig.trigger)}', true)">Helpful</button>
        <button class="btn-muted" style="padding:4px 10px;font-size:12px" onclick="sendProFeedback('${esc(sig.trigger)}', false)">Quiet / Not Now</button>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:5px">${weightsHtml}</div>`;
  } else {
    card.innerHTML = `
      <div class="muted" style="margin-bottom:6px">Status: <b>${esc(sil)}</b>${esc(streak)}</div>
      <div style="display:flex;flex-wrap:wrap;gap:5px">${weightsHtml}</div>`;
  }
}

async function sendProFeedback(trigger, helpful) {
  await fetch('/api/proactive/feedback', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ trigger, helpful })
  });
  refreshAll();
}

async function loadTaskReports() {
  const res = await fetch('/api/tasks/reports');
  const data = await res.json();
  const disc = data.discovery || {};
  const cnt = (disc.papers || []).length;
  document.getElementById('paperDetectMeta').textContent = cnt
    ? `${cnt} paper/PDF ref(s) spotted${disc.multi_pdf_detected ? ' · Ready to compare!' : ''}`
    : 'No PDFs spotted today — paste paths below';
  document.getElementById('taskReportsList').innerHTML = (data.reports || []).slice(0, 5).map(r => `
    <div class="seg" style="margin-top:6px">
      <div class="seg-top"><span>${esc(r.day)} · ${esc(r.model_used)}</span>
        <span style="display:flex;gap:6px">
          <button class="btn-muted" style="padding:2px 8px;font-size:11px" onclick="viewTaskReport(${r.id})">View</button>
          <button class="btn-danger" style="padding:2px 8px;font-size:11px" onclick="delTaskReport(${r.id})">Del</button>
        </span>
      </div>
      <div class="seg-title">${esc(r.title)}</div>
      <div class="muted" style="word-break:break-all">${esc(r.report_path)}</div>
    </div>`).join('');
}

async function runPaperComparison() {
  const raw = document.getElementById('pdfPathsInput').value;
  const pdf_paths = raw.split(/\\r?\\n/).map(x => x.trim()).filter(Boolean);
  const out = document.getElementById('taskReportOut');
  out.style.display = 'block';
  out.innerHTML = '<div class="sum-subcard muted"><i>Extracting methodology, datasets, results &amp; limitations...</i></div>';
  const res = await fetch('/api/tasks/compare-papers', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ pdf_paths: pdf_paths.length ? pdf_paths : null })
  });
  const data = await res.json();
  if (!data.ok) {
    out.innerHTML = `<div class="sum-subcard" style="color:#fecdd3">${esc(data.error || 'Could not generate report')}</div>`;
    return;
  }
  const rowsHtml = (data.papers || []).map(p => `
    <div class="seg" style="margin-top:6px">
      <div class="seg-top"><b>${esc(p.title)}</b><span class="badge">${esc(p.provenance)}</span></div>
      <div class="seg-cap"><b>Method:</b> ${esc(p.methodology)}</div>
      <div class="seg-cap"><b>Datasets:</b> ${esc(p.datasets)}</div>
      <div class="seg-cap"><b>Results:</b> ${esc(p.results)}</div>
      <div class="seg-cap"><b>Limitations:</b> ${esc(p.limitations)}</div>
    </div>`).join('');
  out.innerHTML = `
    <div class="sum-subcard">
      <div style="font-weight:700;color:var(--green)">Saved: ${esc(data.report_path)}</div>
      ${data.note ? `<div class="muted" style="margin-top:4px">${esc(data.note)}</div>` : ''}
      ${rowsHtml}
    </div>`;
  loadTaskReports();
}

async function viewTaskReport(id) {
  const res = await fetch(`/api/tasks/reports/${id}`);
  const r = await res.json();
  const out = document.getElementById('taskReportOut');
  out.style.display = 'block';
  out.innerHTML = `<div class="sum-subcard"><div style="font-weight:700;color:var(--accent);margin-bottom:6px">${esc(r.title)}</div><div class="sum-md-body">${formatSimpleMd(r.markdown_content).html}</div><div class="muted" style="margin-top:6px;word-break:break-all">File: ${esc(r.report_path)}</div></div>`;
}

async function delTaskReport(id) {
  await fetch(`/api/tasks/reports/${id}`, { method: 'DELETE' });
  loadTaskReports();
}

function renderWellness(w) {
  const timers = w.timers || {};
  document.getElementById('wellStats').textContent = `Water: ${w.water_cups_today || 0} · Breaks: ${w.breaks_today || 0}`;
  const cards = [
    ['eye_rest', 'Eye Rest 20-20-20', timers.eye_rest],
    ['break', 'Stretch Break', timers.break],
    ['hydration', 'Hydration', timers.hydration],
  ];
  document.getElementById('wellnessCards').innerHTML = cards.map(([k, label, t]) => {
    const mins = t ? Math.ceil((t.remaining_sec || 0) / 60) : '-';
    return `<div class="well-card"><div class="muted">${label}</div>
      <div class="well-time">${mins}m</div>
      <div style="display:flex;gap:4px;justify-content:center">
        <button class="btn-green" style="padding:3px 7px;font-size:11px" onclick="ackWellness('${k}', 0)">Done</button>
        <button class="btn-muted" style="padding:3px 7px;font-size:11px" onclick="ackWellness('${k}', 10)">+10m</button>
      </div></div>`;
  }).join('');
}

async function ackWellness(kind, snoozeMin) {
  await fetch('/api/wellness/ack', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ kind, snooze_min: snoozeMin })
  });
  refreshAll();
}

async function fireMove(move) {
  spawnMoveFX(move);
  await fetch('/api/move', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ move })
  });
}

async function loadTodos() {
  const res = await fetch('/api/todos');
  const data = await res.json();
  document.getElementById('todoList').innerHTML = (data.todos || []).map(t => `
    <div class="todo-row ${t.completed ? 'done' : ''}">
      <input type="checkbox" style="width:auto" ${t.completed ? 'checked' : ''} onchange="toggleTodo(${t.id}, this.checked)" />
      <span class="todo-txt" style="flex:1">${esc(t.title)}</span>
      <span class="badge">${t.source === 'summary' ? 'AI' : 'Me'}</span>
      <button class="btn-danger" style="padding:3px 7px;font-size:11px" onclick="delTodo(${t.id})">×</button>
    </div>`).join('') || '<div class="muted">No quests yet—generate a daily summary or add one above!</div>';
}

async function addTodo(textOverride) {
  const inp = document.getElementById('newTodoInput');
  const title = (textOverride || inp.value).trim();
  if (!title) return;
  if (!textOverride) inp.value = '';
  await fetch('/api/todos', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ title, source: textOverride ? 'summary' : 'user' })
  });
  loadTodos();
}

async function toggleTodo(id, completed) {
  await fetch(`/api/todos/${id}`, {
    method: 'PATCH', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ completed })
  });
  loadTodos();
}

async function delTodo(id) {
  await fetch(`/api/todos/${id}`, { method: 'DELETE' });
  loadTodos();
}

function renderPetDetails(petData) {
  const evo = petData.evolution || {};
  const axes = [['Physical', evo.physical], ['Intellectual', evo.intellectual], ['Personality', evo.personality]];
  document.getElementById('evoSummary').innerHTML = axes.map(([label, a]) => {
    if (!a) return '';
    const pct = a.next_xp ? Math.min(100, Math.round((a.xp / a.next_xp) * 100)) : 100;
    const extra = a.accessories ? `Accessories: ${a.accessories.join(', ') || 'none yet'}` : (a.skills ? `Skills: ${a.skills.join(', ')}` : '');
    return `<div class="bar-row"><div class="bar-head"><span><b>${label}:</b> ${esc(a.stage)}</span><span>${a.xp}${a.next_xp ? '/' + a.next_xp : ''} XP</span></div>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
      ${extra ? `<div class="muted" style="margin-top:3px">${esc(extra)}</div>` : ''}</div>`;
  }).join('');

  document.getElementById('evoHistory').innerHTML = (evo.history || []).map(h => `
    <div class="seg"><div class="seg-top"><span>${esc(h.created_at.slice(0,16))}</span><span class="badge">${esc(h.axis)}</span></div>
    <div class="seg-title">${esc(h.milestone)}</div><div class="seg-cap">${esc(h.details)}</div></div>`).join('') || '<div class="muted">Spend time chatting & reflecting to unlock milestones!</div>';

  const traits = (petData.profile || {}).traits || {};
  const keys = ['playfulness', 'curiosity', 'friendliness', 'energy', 'mischievousness', 'intelligence_expression'];
  if (!document.activeElement || !document.activeElement.id.startsWith('trait_')) {
    document.getElementById('traitSliders').innerHTML = keys.map(k => `
      <div style="margin-bottom:8px"><div class="bar-head"><span>${esc(k.replace('_',' '))}</span><span id="tv_${k}">${traits[k] ?? 50}</span></div>
      <input id="trait_${k}" type="range" min="0" max="100" value="${traits[k] ?? 50}" oninput="document.getElementById('tv_${k}').textContent=this.value" /></div>`).join('');
  }
}

async function loadPetData() {
  const res = await fetch('/api/pet');
  renderPetDetails(await res.json());
}

async function saveTraits() {
  const keys = ['playfulness', 'curiosity', 'friendliness', 'energy', 'mischievousness', 'intelligence_expression'];
  const payload = {};
  keys.forEach(k => payload[k] = Number(document.getElementById('trait_' + k).value));
  await fetch('/api/personality', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload) });
  loadPetData();
}

async function loadMessages() {
  const res = await fetch('/api/messages');
  const data = await res.json();
  const box = document.getElementById('chatBox');
  const emos = ['happy','excited','frustrated','sad','bored','tired','stressed','neutral'];
  box.innerHTML = (data.messages || []).map(m => {
    const activeEmo = m.corrected_emotion || m.detected_emotion || 'neutral';
    const emoCtrl = m.role === 'user' ? `<span>Emotion cue: <b>${esc(activeEmo)}</b></span>
      <select style="width:auto;padding:2px 6px;font-size:11px" onchange="correctEmo(${m.id}, this.value)">
        <option value="">Correct emotion...</option>${emos.map(e => `<option value="${e}">${e}</option>`).join('')}
      </select>` : `<span>Mood: ${esc(m.pet_mood)} · memories used: ${(m.memory_ids||[]).length}</span>`;
    return `<div class="msg ${m.role}">${esc(m.content)}<div class="msg-meta">${emoCtrl}</div></div>`;
  }).join('') || '<div class="muted">Say hi to your companion!</div>';
  box.scrollTop = box.scrollHeight;
}

let _chatSending = false;
async function sendChat() {
  const inp = document.getElementById('chatInput');
  const text = inp.value.trim();
  if (!text || _chatSending) return;
  inp.value = '';
  await sendQuick(text);
}

async function sendQuick(text) {
  if (_chatSending) return;
  _chatSending = true;
  const box = document.getElementById('chatBox');
  const tempUser = document.createElement('div');
  tempUser.className = 'msg user';
  tempUser.textContent = text;
  const tempWait = document.createElement('div');
  tempWait.className = 'msg assistant';
  tempWait.innerHTML = '<i>Thinking locally with Ollama...</i>';
  box.appendChild(tempUser);
  box.appendChild(tempWait);
  box.scrollTop = box.scrollHeight;
  try {
    const res = await fetch('/api/chat', {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({message: text})
    });
    if (res.ok) {
      await loadMessages();
      refreshAll();
    } else {
      tempWait.textContent = 'Chat error: HTTP ' + res.status;
    }
  } catch (err) {
    tempWait.textContent = 'Could not reach Piko server. Make sure run.py is running.';
  } finally {
    _chatSending = false;
  }
}

async function correctEmo(id, emotion) {
  if (!emotion) return;
  await fetch('/api/emotion/correct', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({message_id: id, emotion}) });
  loadMessages();
}

async function loadMemories() {
  const t = document.getElementById('memTypeFilter').value;
  const q = document.getElementById('memSearch').value;
  const res = await fetch(`/api/memories?memory_type=${encodeURIComponent(t)}&q=${encodeURIComponent(q)}`);
  const data = await res.json();
  window._memCache = {};
  (data.memories || []).forEach(m => window._memCache[m.id] = m.content);
  document.getElementById('memoryList').innerHTML = (data.memories || []).map(m => `
    <div class="mem-row">
      <div style="flex:1">
        <div><span class="badge">${esc(m.memory_type)}</span> <span class="muted">imp ${Number(m.importance).toFixed(2)} · ${esc(m.source)} ${m.pinned ? '· PINNED' : ''}</span></div>
        <div style="margin-top:5px;font-size:13.5px">${esc(m.content)}</div>
      </div>
      <div style="display:flex;gap:6px">
        <button class="btn-muted" onclick="togglePin(${m.id}, ${!m.pinned})">${m.pinned ? 'Unpin' : 'Pin'}</button>
        <button class="btn-muted" onclick="editMem(${m.id})">Edit</button>
        <button class="btn-danger" onclick="delMem(${m.id})">Del</button>
      </div>
    </div>`).join('') || '<div class="muted">No memories match this filter yet.</div>';
}

async function addMemory() {
  const content = document.getElementById('newMemContent').value.trim();
  if (!content) return;
  await fetch('/api/memories', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ memory_type: document.getElementById('newMemType').value, content, importance: 0.85 })
  });
  document.getElementById('newMemContent').value = '';
  loadMemories();
}

async function togglePin(id, pinned) {
  await fetch(`/api/memories/${id}`, { method: 'PATCH', headers: {'Content-Type':'application/json'}, body: JSON.stringify({pinned}) });
  loadMemories();
}

async function editMem(id) {
  const oldText = (window._memCache || {})[id] || '';
  const next = prompt('Edit memory:', oldText);
  if (next && next.trim()) {
    await fetch(`/api/memories/${id}`, { method: 'PATCH', headers: {'Content-Type':'application/json'}, body: JSON.stringify({content: next.trim()}) });
    loadMemories();
  }
}

async function delMem(id) {
  await fetch(`/api/memories/${id}`, { method: 'DELETE' });
  loadMemories();
}

async function loadCompMemStats() {
  const res = await fetch('/api/computer-memory/stats');
  const s = await res.json();
  document.getElementById('compMemStats').textContent =
    `${s.segments || 0} segments · ${s.keyframes || 0} keyframes · ${s.embedded || 0} embedded${s.fts_enabled ? ' · FTS5' : ''}`;
}

async function reindexCompMem() {
  document.getElementById('compMemStats').textContent = 'Indexing...';
  const res = await fetch('/api/computer-memory/reindex', { method: 'POST' });
  const data = await res.json();
  const s = data.stats || {};
  document.getElementById('compMemStats').textContent =
    `Synced! ${s.segments || 0} seg · ${s.keyframes || 0} kf · ${s.embedded || 0} embedded`;
}

function askCompMemQuick(q) {
  document.getElementById('compMemQuery').value = q;
  askCompMem();
}

async function askCompMem() {
  const q = document.getElementById('compMemQuery').value.trim();
  if (!q) return;
  const box = document.getElementById('compMemAnswer');
  box.style.display = 'block';
  box.innerHTML = '<div class="sum-subcard muted"><i>Searching local computer memory (FTS5 + temporal + semantic)...</i></div>';
  const res = await fetch('/api/computer-memory/ask', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ query: q })
  });
  const data = await res.json();
  const parsed = formatSimpleMd(data.answer || '');
  const arts = data.artifacts || {};
  const pills = [
    ...(arts.files || []).slice(0, 6).map(x => `<span class="badge">file: ${esc(x)}</span>`),
    ...(arts.domains || []).slice(0, 4).map(x => `<span class="badge badge-fict">web: ${esc(x)}</span>`),
    ...(arts.errors || []).slice(0, 4).map(x => `<span class="badge" style="background:#3f1d2b;color:#fecdd3">err: ${esc(x)}</span>`),
  ].join(' ');
  const hitsHtml = (data.hits || []).slice(0, 8).map(h => `
    <div class="seg" style="margin-top:6px">
      <div class="seg-top"><span>${esc(h.day)} · ${esc(h.app_name)} (${esc(h.category)})</span>
      <span class="badge">${esc(h.source_type)} · ${Number(h.score || 0).toFixed(2)}</span></div>
      <div class="seg-title">${esc(h.window_title || 'Untitled')}</div>
    </div>`).join('') || '<div class="muted" style="margin-top:6px">No timestamped hits matched this query.</div>';
  box.innerHTML = `
    <div class="sum-subcard">
      <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px">
        <b style="color:var(--accent)">${esc(data.window_label || 'All history')}</b>
        <span class="muted">${esc(data.model_used || 'local')} · ${(data.hits || []).length} matches</span>
      </div>
      <div class="sum-md-body">${parsed.html}</div>
      ${pills ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px">${pills}</div>` : ''}
      <details style="margin-top:8px"><summary class="muted" style="cursor:pointer">View matched evidence (${(data.hits || []).length})</summary>${hitsHtml}</details>
    </div>`;
  loadCompMemStats();
}

async function newAdventure() {
  await fetch('/api/adventure', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({event_type: 'fictional_adventure'}) });
  refreshAll();
}

let settingsPopulated = false;
function populateSettings(cfg, ol) {
  if (settingsPopulated && document.activeElement && document.activeElement.tagName.match(/INPUT|SELECT|TEXTAREA/)) return;
  settingsPopulated = true;
  document.getElementById('cfgSkin').value = cfg.pet_skin;
  document.getElementById('cfgName').value = cfg.pet_name;
  document.getElementById('cfgVoice').value = cfg.anime_voice || 'luffy';
  document.getElementById('cfgTheme').value = cfg.theme_style || 'grand_line';
  document.getElementById('cfgWellness').value = String(cfg.wellness_enabled !== false);
  document.getElementById('cfgBreakMin').value = cfg.break_interval_min || 50;
  document.getElementById('cfgWaterMin').value = cfg.hydration_interval_min || 60;
  document.getElementById('cfgEyeMin').value = cfg.eye_rest_interval_min || 20;
  document.getElementById('cfgRoaming').value = String(cfg.roaming_enabled !== false);
  document.getElementById('cfgAccessory').value = cfg.equipped_accessory || 'auto';
  document.getElementById('cfgInterval').value = cfg.capture_interval_sec;
  document.getElementById('cfgEod').value = cfg.eod_summary_time;
  document.getElementById('cfgRetention').value = cfg.retention_mode;
  document.getElementById('cfgProactive').value = String(cfg.proactive_enabled);
  document.getElementById('cfgCooldown').value = cfg.proactive_cooldown_min;
  document.getElementById('cfgQuietStart').value = cfg.quiet_hours_start;
  document.getElementById('cfgQuietEnd').value = cfg.quiet_hours_end;
  document.getElementById('cfgOllamaUrl').value = cfg.ollama_url;
  document.getElementById('cfgAutostart').value = String(Boolean(cfg.autostart_enabled));
  document.getElementById('cfgIncognito').value = String(cfg.incognito_auto_stop !== false);
  document.getElementById('cfgKeywords').value = (cfg.privacy_keywords || []).join(', ');
  document.getElementById('cfgProcesses').value = (cfg.privacy_processes || []).join(', ');
  document.getElementById('cfgLocalStrict').value = String(cfg.local_only_strict !== false);
  document.getElementById('cfgRedact').value = String(cfg.redact_sensitive_text !== false);
  document.getElementById('cfgEncryptMem').value = String(cfg.encrypt_memories !== false);
  document.getElementById('cfgSchedEnabled').value = String(Boolean(cfg.capture_schedule_enabled));
  document.getElementById('cfgSchedStart').value = cfg.capture_schedule_start || '08:00';
  document.getElementById('cfgSchedEnd').value = cfg.capture_schedule_end || '22:00';
  const rulesObj = cfg.app_privacy_rules || {};
  document.getElementById('cfgAppRules').value = Object.entries(rulesObj).map(([k,v]) => `${k}=${v}`).join('\\n');

  const allModels = ['auto', ...(ol.models || [])];
  for (const [id, val] of [['cfgVisionModel', cfg.vision_model], ['cfgSummaryModel', cfg.summary_model]]) {
    const sel = document.getElementById(id);
    sel.innerHTML = allModels.map(m => `<option value="${esc(m)}">${esc(m)}</option>`).join('');
    sel.value = allModels.includes(val) ? val : 'auto';
  }
}

function formatSimpleMd(md) {
  const lines = String(md || '').split(/\\r?\\n/);
  let html = '', inList = false, quoteLines = [];
  const inline = s => esc(s).replace(/\\*\\*([^*]+)\\*\\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code style="background:#0b1020;padding:1px 5px;border-radius:4px;color:#38bdf8">$1</code>');
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) { if (inList) { html += '</ul>'; inList = false; } continue; }
    if (line.startsWith('> ')) { quoteLines.push(line.slice(2)); continue; }
    if (line.startsWith('# ')) { if (inList) { html += '</ul>'; inList = false; } continue; }
    if (line.startsWith('## ')) {
      if (inList) { html += '</ul>'; inList = false; }
      html += `<h4>${inline(line.slice(3))}</h4>`;
    } else if (line.startsWith('- ') || line.startsWith('* ')) {
      if (!inList) { html += '<ul>'; inList = true; }
      html += `<li>${inline(line.slice(2))}</li>`;
    } else {
      if (inList) { html += '</ul>'; inList = false; }
      html += `<p style="margin:4px 0">${inline(line)}</p>`;
    }
  }
  if (inList) html += '</ul>';
  return { html, quote: quoteLines.join(' ') };
}

function renderSummaryCard(s) {
  window._lastSummaryMd = s.summary_markdown || '';
  const score = Math.max(0, Math.min(100, Number(s.focus_score || 0)));
  const ringCol = score >= 75 ? '#34d399' : (score >= 50 ? '#38bdf8' : '#fbbf24');
  const circ = 2 * Math.PI * 31;
  const offset = circ * (1 - score / 100);
  const hl = (s.highlights || []).map(x => `<div class="sum-item"><span style="color:#34d399;font-weight:700">✓</span><span>${esc(x)}</span></div>`).join('')
    || '<div class="muted">No highlights extracted yet.</div>';
  const imp = (s.improvements || []).map((x, idx) => `<div class="sum-item"><span style="color:#38bdf8;font-weight:700">${idx+1}.</span><span style="flex:1">${esc(x)}</span></div>`).join('')
    || '<div class="muted">No suggestions yet.</div>';
  const parsed = formatSimpleMd(s.summary_markdown || '');
  const quoteHtml = parsed.quote ? `<div class="sum-note"><b>Companion Note:</b> ${esc(parsed.quote)}</div>` : '';
  const tier = bountyTier(score);

  document.getElementById('summaryContent').innerHTML = `
    <div class="sum-hero">
      <div class="ring-wrap">
        <svg width="78" height="78" viewBox="0 0 78 78">
          <circle cx="39" cy="39" r="31" fill="none" stroke="#1e293b" stroke-width="7"/>
          <circle cx="39" cy="39" r="31" fill="none" stroke="${ringCol}" stroke-width="7" stroke-linecap="round"
                  stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}" transform="rotate(-90 39 39)"/>
        </svg>
        <div class="ring-num" style="color:${ringCol}">${score}<span class="ring-lbl">Focus</span></div>
      </div>
      <div class="sum-pills">
        <div class="sum-pill" style="grid-column:1/-1;min-width:160px"><span class="muted">Pirate Bounty Rank</span><b style="color:#facc15">${esc(tier)}</b></div>
        <div class="sum-pill"><span class="muted">Deep Work</span><b style="color:#38bdf8">${fmtSec(s.deep_work_sec)}</b></div>
        <div class="sum-pill"><span class="muted">Distracted</span><b style="color:#f87171">${fmtSec(s.distracted_sec)}</b></div>
        <div class="sum-pill"><span class="muted">Idle Breaks</span><b style="color:#fbbf24">${fmtSec(s.idle_sec)}</b></div>
        <div class="sum-pill"><span class="muted">Switches</span><b style="color:#c084fc">${s.context_switches || 0}</b></div>
        <div class="sum-pill"><span class="muted">Cleaned</span><b style="color:#34d399">${s.screenshots_cleaned || 0} sc</b></div>
      </div>
    </div>
    <div class="sum-cols">
      <div class="sum-subcard"><h3 style="color:#34d399">What You Accomplished</h3>${hl}</div>
      <div class="sum-subcard"><h3 style="color:#38bdf8">Do Better Tomorrow</h3>${imp}</div>
    </div>
    ${quoteHtml}
    <details><summary class="muted" style="cursor:pointer">View full breakdown &amp; narrative</summary>
      <div class="sum-md-body" style="margin-top:8px">${parsed.html}</div>
    </details>`;
}

function copySummary() {
  if (!window._lastSummaryMd) return;
  navigator.clipboard.writeText(window._lastSummaryMd);
}

async function togglePause() {
  await fetch(currentPaused ? '/api/resume' : '/api/pause', { method: 'POST', headers: {'Content-Type':'application/json'}, body: '{}' });
  refreshAll();
}
async function toggleOllamaPower() {
  const btn = document.getElementById('ollamaPowerBtn');
  if (window._ollamaAwake) {
    btn.textContent = 'Sleeping...';
    await fetch('/api/ollama/sleep', { method: 'POST' });
  } else {
    btn.textContent = 'Waking...';
    await fetch('/api/ollama/wake', { method: 'POST' });
  }
  refreshAll();
}
async function summarizeNow() {
  document.getElementById('summaryContent').innerHTML = '<div class="sum-subcard"><i>Generating your visual coaching report with local AI...</i></div>';
  const res = await fetch('/api/summarize', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({day: currentDay, cleanup: true}) });
  const data = await res.json();
  if (data.summary) renderSummaryCard(data.summary);
  refreshAll();
}
async function wipeNow() {
  if (!confirm("Delete all raw screenshots captured today? Text activity & summaries remain.")) return;
  const res = await fetch('/api/wipe-screenshots', { method: 'POST' });
  const data = await res.json();
  alert(`Wiped ${data.files_removed} screenshots.`);
  refreshAll();
}
async function saveSettings() {
  const splitList = v => v.split(',').map(x => x.trim()).filter(Boolean);
  await fetch('/api/settings', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      pet_skin: document.getElementById('cfgSkin').value,
      pet_name: document.getElementById('cfgName').value.trim() || 'Luffy',
      anime_voice: document.getElementById('cfgVoice').value,
      theme_style: document.getElementById('cfgTheme').value,
      wellness_enabled: document.getElementById('cfgWellness').value === 'true',
      break_interval_min: Number(document.getElementById('cfgBreakMin').value || 50),
      hydration_interval_min: Number(document.getElementById('cfgWaterMin').value || 60),
      eye_rest_interval_min: Number(document.getElementById('cfgEyeMin').value || 20),
      roaming_enabled: document.getElementById('cfgRoaming').value === 'true',
      equipped_accessory: document.getElementById('cfgAccessory').value,
      capture_interval_sec: Number(document.getElementById('cfgInterval').value || 5),
      eod_summary_time: document.getElementById('cfgEod').value.trim() || '21:30',
      retention_mode: document.getElementById('cfgRetention').value,
      proactive_enabled: document.getElementById('cfgProactive').value === 'true',
      proactive_cooldown_min: Number(document.getElementById('cfgCooldown').value || 45),
      quiet_hours_start: document.getElementById('cfgQuietStart').value.trim() || '22:30',
      quiet_hours_end: document.getElementById('cfgQuietEnd').value.trim() || '07:30',
      ollama_url: document.getElementById('cfgOllamaUrl').value.trim() || 'http://127.0.0.1:11434',
      vision_model: document.getElementById('cfgVisionModel').value,
      summary_model: document.getElementById('cfgSummaryModel').value,
      incognito_auto_stop: document.getElementById('cfgIncognito').value === 'true',
      local_only_strict: document.getElementById('cfgLocalStrict').value === 'true',
      redact_sensitive_text: document.getElementById('cfgRedact').value === 'true',
      encrypt_memories: document.getElementById('cfgEncryptMem').value === 'true',
      capture_schedule_enabled: document.getElementById('cfgSchedEnabled').value === 'true',
      capture_schedule_start: document.getElementById('cfgSchedStart').value.trim() || '08:00',
      capture_schedule_end: document.getElementById('cfgSchedEnd').value.trim() || '22:00',
      app_privacy_rules: Object.fromEntries(
        document.getElementById('cfgAppRules').value.split(/\\r?\\n/)
          .map(l => l.split('=').map(x => x.trim()))
          .filter(p => p.length === 2 && p[0] && ['allow','title_only','block'].includes(p[1].toLowerCase()))
          .map(p => [p[0].toLowerCase(), p[1].toLowerCase()])
      ),
      privacy_keywords: splitList(document.getElementById('cfgKeywords').value),
      privacy_processes: splitList(document.getElementById('cfgProcesses').value),
    })
  });
  await fetch('/api/autostart', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ enabled: document.getElementById('cfgAutostart').value === 'true' })
  });
  settingsPopulated = false;
  refreshAll();
  loadPrivacyStatus();
}

async function loadPrivacyStatus() {
  const res = await fetch('/api/privacy/status');
  const p = await res.json();
  document.getElementById('privStatusMeta').textContent =
    `${p.ollama_is_loopback ? 'Local-only OK' : 'Non-local URL!'} · Vault: ${p.memories_encrypted}/${p.memories_total} encrypted`;
  const sumEntries = Object.entries(p.audit_summary || {}).map(([k,v]) => `${k}: ${v}`).join(' · ');
  document.getElementById('auditSummaryText').textContent = sumEntries || 'No audit rows yet today';
  document.getElementById('auditLogFeed').innerHTML = (p.recent_audit || []).map(a => `
    <div class="seg"><div class="seg-top"><span>${esc((a.ts || '').slice(11,19))} · ${esc(a.app_name)}</span>
    <span class="badge">${esc(a.decision)}</span></div>
    ${a.reason || (a.redacted_types && a.redacted_types.length) ? `<div class="seg-cap">${esc(a.reason)} ${(a.redacted_types||[]).length ? '· Redacted: ' + esc(a.redacted_types.join(', ')) : ''}</div>` : ''}</div>`
  ).join('') || '<div class="muted">Capture audit log will populate on next 5s tick.</div>';
}

async function encryptMemoriesNow() {
  const res = await fetch('/api/privacy/encrypt-memories', { method: 'POST' });
  const data = await res.json();
  alert(`Encrypted ${data.encrypted_now} memory row(s) (${data.total} total encrypted with Fernet AES).`);
  loadPrivacyStatus();
}

async function testRedaction() {
  const text = document.getElementById('redactTestInput').value;
  if (!text) return;
  const res = await fetch('/api/privacy/redact-test', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ text })
  });
  const data = await res.json();
  document.getElementById('redactTestOut').innerHTML =
    `<b>Result:</b> <code>${esc(data.redacted)}</code> · <b>Detected:</b> ${esc((data.detected_types || []).join(', ') || 'none')}`;
}

async function loadInsights() {
  const days = document.getElementById('insDays').value || '7';
  const res = await fetch(`/api/productivity/report?days=${encodeURIComponent(days)}`);
  const r = await res.json();
  document.getElementById('insNarrative').textContent = r.narrative || '';
  const fs = r.focus_sessions || {}, sw = r.switching || {}, b = r.buckets || {};
  document.getElementById('insLongest').textContent = `${fs.longest_min || 0}m`;
  document.getElementById('insSessions').textContent = `${fs.count_15m || 0} ≥15m · ${fs.count_25m || 0} ≥25m`;
  document.getElementById('insAvgBlock').textContent = `${sw.avg_block_min || 0}m`;
  document.getElementById('insSwitchHr').textContent = `${sw.switches_per_hr || 0} switches/hr`;
  document.getElementById('insPeakHr').textContent = fs.peak_focus_hour != null ? `${String(fs.peak_focus_hour).padStart(2,'0')}:00` : '-';
  document.getElementById('insPeakSw').textContent = sw.peak_switch_hour != null ? `Top switch: ${String(sw.peak_switch_hour).padStart(2,'0')}:00 (${sw.peak_switch_count})` : 'Low switching';
  document.getElementById('insProdPct').textContent = `${b.productive_pct || 0}%`;
  document.getElementById('insDistPct').textContent = `${b.distracting_pct || 0}% distracting`;

  const hourly = r.hourly || [];
  const maxHr = Math.max(1, ...hourly.map(h => (h.productive||0) + (h.neutral||0) + (h.distracting||0)));
  document.getElementById('insHourlyChart').innerHTML = hourly.map(h => {
    const tot = (h.productive||0) + (h.neutral||0) + (h.distracting||0);
    const pct = Math.round((tot / maxHr) * 100);
    const pH = tot ? Math.round((h.productive / tot) * pct) : 0;
    const nH = tot ? Math.round((h.neutral / tot) * pct) : 0;
    const dH = Math.max(0, pct - pH - nH);
    return `<div title="${String(h.hour).padStart(2,'0')}:00 — ${fmtSec(tot)} (${fmtSec(h.productive)} prod)" style="flex:1;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center">
      <div style="width:100%;background:#ef4444;height:${dH}%;border-radius:2px 2px 0 0"></div>
      <div style="width:100%;background:#38bdf8;height:${nH}%"></div>
      <div style="width:100%;background:#34d399;height:${pH}%"></div>
      <div style="font-size:9px;color:var(--muted);margin-top:3px">${h.hour % 3 === 0 ? h.hour : ''}</div>
    </div>`;
  }).join('');

  document.getElementById('insProjects').innerHTML = (r.projects || []).map(p => `
    <div class="bar-row"><div class="bar-head"><span>${esc(p.project)}</span><span>${fmtSec(p.duration_sec)} (${p.pct}%)</span></div>
    <div class="bar-track"><div class="bar-fill" style="width:${Math.max(3, Math.round(p.pct))}%"></div></div></div>`
  ).join('') || '<div class="muted">No project activity yet.</div>';

  document.getElementById('insApps').innerHTML = (r.apps || []).slice(0, 8).map(a => {
    const col = a.bucket === 'productive' ? '#34d399' : (a.bucket === 'distracting' ? '#f87171' : '#38bdf8');
    return `<div class="bar-row"><div class="bar-head"><span>${esc(a.app_name)} <span class="badge" style="color:${col}">${esc(a.bucket)}</span></span><span>${fmtSec(a.duration_sec)} (${a.pct}%)</span></div>
    <div class="bar-track"><div class="bar-fill" style="width:${Math.max(3, Math.round(a.pct))}%;background:${col}"></div></div></div>`;
  }).join('') || '<div class="muted">No app usage yet.</div>';

  document.getElementById('insTrend').innerHTML = (r.daily_trend || []).map(d => {
    const pct = d.active_sec ? Math.round((d.productive_sec / d.active_sec) * 100) : 0;
    return `<div class="bar-row"><div class="bar-head"><span>${esc(d.day)}</span><span>${fmtSec(d.productive_sec)} / ${fmtSec(d.active_sec)} (${pct}%) · ${d.focus_sessions} sprints</span></div>
    <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, pct)}%;background:#c084fc"></div></div></div>`;
  }).join('') || '<div class="muted">No daily trend yet.</div>';

  document.getElementById('insTips').innerHTML = (r.suggestions || []).map((t, i) =>
    `<div class="sum-item"><span style="color:var(--amber);font-weight:700">${i+1}.</span><span>${esc(t)}</span></div>`
  ).join('');

  const rules = r.rules || {};
  if (!document.activeElement || !document.activeElement.id.startsWith('insProd') && document.activeElement.id !== 'insDistCats') {
    document.getElementById('insProdCats').value = (rules.productive_categories || []).join(', ');
    document.getElementById('insDistCats').value = (rules.distracted_categories || []).join(', ');
    document.getElementById('insProdApps').value = (rules.productive_apps || []).join(', ');
  }
}

async function saveProdRules() {
  const split = v => v.split(',').map(x => x.trim().toLowerCase()).filter(Boolean);
  await fetch('/api/productivity/rules', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      productive_categories: split(document.getElementById('insProdCats').value),
      distracted_categories: split(document.getElementById('insDistCats').value),
      productive_apps: split(document.getElementById('insProdApps').value),
    })
  });
  loadInsights();
}

// --- Live 3D Grand Line Canvas Engine (pure offline projection) ---
const stageCanvas = document.getElementById('grandLine3D');
const sctx = stageCanvas ? stageCanvas.getContext('2d') : null;
let camYaw = 0, camPitch = 0, targetYaw = 0, targetPitch = 0, t3d = 0;
const stars3d = Array.from({ length: 55 }, () => ({
  x: (Math.random() - 0.5) * 2.2, y: Math.random() * 0.48, z: Math.random() * 0.9 + 0.2, s: Math.random() * 1.8 + 0.6
}));
const fxParticles = [];

function spawnMoveFX(move) {
  const colorMap = {
    gum_gum_focus: '#ef4444',
    santoryu_slash: '#34d399',
    chopper_heal: '#f472b6',
    haki_shield: '#c084fc',
  };
  const col = colorMap[move] || '#facc15';
  for (let i = 0; i < 42; i++) {
    const ang = (Math.PI * 2 * i) / 42 + Math.random() * 0.2;
    const spd = 2.2 + Math.random() * 4.2;
    fxParticles.push({
      x: (stageCanvas ? stageCanvas.width : 1120) * 0.5,
      y: 120,
      vx: Math.cos(ang) * spd,
      vy: Math.sin(ang) * spd - (move === 'chopper_heal' ? 1.5 : 0),
      life: 1.0,
      col,
      r: move === 'santoryu_slash' ? 4 : 3.2,
    });
  }
}

if (stageCanvas) {
  stageCanvas.addEventListener('mousemove', e => {
    const rect = stageCanvas.getBoundingClientRect();
    const nx = ((e.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
    const ny = ((e.clientY - rect.top) / Math.max(1, rect.height)) * 2 - 1;
    targetYaw = nx * 0.35;
    targetPitch = ny * 0.12;
  });
  stageCanvas.addEventListener('mouseleave', () => { targetYaw = 0; targetPitch = 0; });
}

function project3D(x, y, z, w, h) {
  const cosY = Math.cos(camYaw), sinY = Math.sin(camYaw);
  const rx = x * cosY - z * sinY;
  const rz = x * sinY + z * cosY + 6.5;
  const ry = y + camPitch * 1.4;
  const fov = 340 / Math.max(0.8, rz);
  return { sx: w * 0.5 + rx * fov, sy: h * 0.52 - ry * fov, scale: fov };
}

function drawGrandLine3D() {
  if (!sctx || !stageCanvas) return;
  const w = stageCanvas.width = stageCanvas.clientWidth || 1120;
  const h = stageCanvas.height = 220;
  t3d += 0.032;
  camYaw += (targetYaw - camYaw) * 0.08;
  camPitch += (targetPitch - camPitch) * 0.08;

  // Sky gradient
  const sky = sctx.createLinearGradient(0, 0, 0, h);
  sky.addColorStop(0, '#060c1b');
  sky.addColorStop(0.55, '#102447');
  sky.addColorStop(1, '#081529');
  sctx.fillStyle = sky;
  sctx.fillRect(0, 0, w, h);

  // Stars
  for (const st of stars3d) {
    const px = w * 0.5 + (st.x - camYaw * 0.4) * w * 0.52;
    const py = st.y * h;
    sctx.fillStyle = `rgba(255, 248, 220, ${0.4 + 0.5 * Math.abs(Math.sin(t3d + st.z * 5))})`;
    sctx.beginPath(); sctx.arc(px, py, st.s, 0, Math.PI * 2); sctx.fill();
  }

  // Golden Grand Line horizon sun
  const sunX = w * 0.5 - camYaw * 160;
  const sunY = h * 0.46 + camPitch * 50;
  const sunGlow = sctx.createRadialGradient(sunX, sunY, 8, sunX, sunY, 76);
  sunGlow.addColorStop(0, 'rgba(250, 204, 21, 0.92)');
  sunGlow.addColorStop(0.45, 'rgba(249, 115, 22, 0.35)');
  sunGlow.addColorStop(1, 'rgba(250, 204, 21, 0)');
  sctx.fillStyle = sunGlow;
  sctx.beginPath(); sctx.arc(sunX, sunY, 76, 0, Math.PI * 2); sctx.fill();

  // Rolling 3D ocean wireframe grid
  sctx.lineWidth = 1.1;
  for (let zi = 0; zi < 12; zi++) {
    const z = zi * 0.72 - 1.5;
    const alpha = Math.max(0.12, 0.72 - zi * 0.05);
    sctx.strokeStyle = `rgba(56, 189, 248, ${alpha})`;
    sctx.beginPath();
    for (let xi = -12; xi <= 12; xi++) {
      const x = xi * 0.95;
      const y = -1.65 + Math.sin(x * 0.7 + t3d * 1.4) * 0.22 + Math.cos(z * 0.9 - t3d) * 0.18;
      const p = project3D(x, y, z, w, h);
      if (xi === -12) sctx.moveTo(p.sx, p.sy); else sctx.lineTo(p.sx, p.sy);
    }
    sctx.stroke();
  }
  for (let xi = -10; xi <= 10; xi += 2) {
    sctx.strokeStyle = 'rgba(250, 204, 21, 0.16)';
    sctx.beginPath();
    for (let zi = 0; zi < 12; zi++) {
      const x = xi * 0.95, z = zi * 0.72 - 1.5;
      const y = -1.65 + Math.sin(x * 0.7 + t3d * 1.4) * 0.22 + Math.cos(z * 0.9 - t3d) * 0.18;
      const p = project3D(x, y, z, w, h);
      if (zi === 0) sctx.moveTo(p.sx, p.sy); else sctx.lineTo(p.sx, p.sy);
    }
    sctx.stroke();
  }

  // 5 Glowing Grand Line 3D Horizon Islands + Dotted Sea Route
  const prog = Math.max(0, Math.min(1, Number(window._journeyProgress || 0)));
  const islands = [
    { p: 0.0, name: 'Foosha', col: '#38bdf8' },
    { p: 0.25, name: 'Water 7', col: '#60a5fa' },
    { p: 0.50, name: 'Sabaody', col: '#34d399' },
    { p: 0.75, name: 'Wano', col: '#fb7185' },
    { p: 1.0, name: 'Laugh Tale', col: '#facc15' },
  ];
  const xForP = p => (p - 0.5) * 11.0;

  // Golden dotted voyage route
  sctx.save();
  sctx.setLineDash([6, 6]);
  sctx.strokeStyle = 'rgba(250, 204, 21, 0.35)';
  sctx.lineWidth = 2;
  sctx.beginPath();
  for (let i = 0; i <= 24; i++) {
    const p = i / 24;
    const rx = xForP(p);
    const ry = -1.42 + Math.sin(rx * 0.7 + t3d * 1.4) * 0.16;
    const rp = project3D(rx, ry, 2.2, w, h);
    if (i === 0) sctx.moveTo(rp.sx, rp.sy); else sctx.lineTo(rp.sx, rp.sy);
  }
  sctx.stroke();
  sctx.setLineDash([]);

  // Glowing wake trail behind ship
  sctx.strokeStyle = 'rgba(250, 204, 21, 0.85)';
  sctx.lineWidth = 3;
  sctx.beginPath();
  const wakeSteps = Math.max(2, Math.round(prog * 24));
  for (let i = 0; i <= wakeSteps; i++) {
    const p = (i / wakeSteps) * prog;
    const rx = xForP(p);
    const ry = -1.42 + Math.sin(rx * 0.7 + t3d * 1.4) * 0.16;
    const rp = project3D(rx, ry, 2.2, w, h);
    if (i === 0) sctx.moveTo(rp.sx, rp.sy); else sctx.lineTo(rp.sx, rp.sy);
  }
  sctx.stroke();
  sctx.restore();

  // Draw the 5 islands
  for (const isl of islands) {
    const ix = xForP(isl.p);
    const ip = project3D(ix, -1.15, 2.8, w, h);
    const reached = prog >= isl.p - 0.001;
    sctx.save();
    // Island silhouette mound
    sctx.fillStyle = reached ? isl.col : 'rgba(30, 41, 59, 0.9)';
    sctx.shadowColor = reached ? isl.col : 'transparent';
    sctx.shadowBlur = reached ? 16 : 0;
    sctx.beginPath();
    sctx.arc(ip.sx, ip.sy, reached ? 11 : 8, Math.PI, 0);
    sctx.closePath();
    sctx.fill();
    // Island beacon ring
    if (isl.p === 1.0) {
      sctx.strokeStyle = 'rgba(250, 204, 21, 0.7)';
      sctx.lineWidth = 1.5;
      sctx.beginPath();
      sctx.arc(ip.sx, ip.sy - 6, 13 + Math.sin(t3d * 2.5) * 2.5, 0, Math.PI * 2);
      sctx.stroke();
    }
    sctx.shadowBlur = 0;
    sctx.fillStyle = reached ? '#fef08a' : '#94a3b8';
    sctx.font = reached ? 'bold 11px "Segoe UI", sans-serif' : '10px "Segoe UI", sans-serif';
    sctx.textAlign = 'center';
    sctx.fillText(isl.name, ip.sx, ip.sy - 15);
    sctx.restore();
  }

  // Straw Hat ship synced to live focus-paced journey_progress
  const shipX = xForP(prog);
  const shipZ = 1.85;
  const shipY = -1.1 + Math.sin(shipX * 0.7 + t3d * 1.4) * 0.22;
  const baseP = project3D(shipX, shipY, shipZ, w, h);
  sctx.save();
  sctx.translate(baseP.sx, baseP.sy);
  if (window._journeyPace === 'calm_belt_drift') sctx.scale(-1, 1);
  sctx.rotate(Math.sin(t3d * 1.6) * 0.06);
  // Hull
  sctx.fillStyle = '#92400e';
  sctx.beginPath(); sctx.moveTo(-34, 0); sctx.lineTo(34, 0); sctx.lineTo(22, 16); sctx.lineTo(-22, 16); sctx.closePath(); sctx.fill();
  sctx.strokeStyle = '#facc15'; sctx.lineWidth = 2; sctx.stroke();
  // Mast + cream sail with Straw Hat stripe
  sctx.fillStyle = '#78350f'; sctx.fillRect(-2, -46, 4, 46);
  sctx.fillStyle = '#fef3c7';
  sctx.beginPath(); sctx.moveTo(2, -42); sctx.quadraticCurveTo(28, -24, 2, -6); sctx.closePath(); sctx.fill();
  sctx.fillStyle = '#ef4444'; sctx.fillRect(2, -26, 15, 4);
  sctx.restore();

  // Signature Move 3D burst particles
  for (let i = fxParticles.length - 1; i >= 0; i--) {
    const pt = fxParticles[i];
    pt.x += pt.vx; pt.y += pt.vy; pt.life -= 0.025;
    if (pt.life <= 0) { fxParticles.splice(i, 1); continue; }
    sctx.globalAlpha = pt.life;
    sctx.fillStyle = pt.col;
    sctx.beginPath(); sctx.arc(pt.x, pt.y, pt.r, 0, Math.PI * 2); sctx.fill();
    sctx.globalAlpha = 1;
  }

  requestAnimationFrame(drawGrandLine3D);
}
drawGrandLine3D();

// Subtle 3D tilt hover effect on dashboard cards
document.addEventListener('mousemove', e => {
  const card = e.target.closest('.card');
  document.querySelectorAll('.card').forEach(c => { if (c !== card) c.style.transform = ''; });
  if (!card) return;
  const r = card.getBoundingClientRect();
  const px = (e.clientX - r.left) / Math.max(1, r.width) - 0.5;
  const py = (e.clientY - r.top) / Math.max(1, r.height) - 0.5;
  card.style.transform = `perspective(900px) rotateY(${(px * 4.5).toFixed(2)}deg) rotateX(${(-py * 4.5).toFixed(2)}deg) translateZ(4px)`;
});

refreshAll();
setInterval(refreshAll, 2500);
</script>
</body>
</html>
"""
