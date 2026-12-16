"""Local Ollama vision captioning, model auto-detection, and daily summary coaching."""

from __future__ import annotations

import base64
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from .config import AppConfig

VISION_MODEL_HINTS = (
    "qwen2.5vl",
    "qwen3-vl",
    "qwen2-vl",
    "moondream",
    "llama3.2-vision",
    "gemma3",
    "minicpm-v",
    "llava",
    "bakllava",
    "granite3.2-vision",
    "pixtral",
    "vision",
    "-vl",
)

PREFERRED_VISION_ORDER = (
    "qwen2.5vl:3b",
    "qwen2.5vl",
    "moondream",
    "gemma3:4b",
    "llama3.2-vision",
    "minicpm-v",
    "llava-phi3",
    "llava",
)

VALID_CATEGORIES = {
    "coding",
    "study",
    "writing",
    "design",
    "communication",
    "browsing",
    "entertainment",
    "system",
    "other",
}


@dataclass
class OllamaStatus:
    """Live health and available model inventory for local Ollama."""

    reachable: bool
    models: list[str]
    vision_models: list[str]
    selected_vision_model: str | None
    selected_summary_model: str | None
    setup_hint: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "reachable": self.reachable,
            "models": self.models,
            "vision_models": self.vision_models,
            "selected_vision_model": self.selected_vision_model,
            "selected_summary_model": self.selected_summary_model,
            "setup_hint": self.setup_hint,
        }


def is_vision_model_name(name: str) -> bool:
    """Return True if an Ollama model tag looks vision-capable."""
    lower = name.lower()
    # gemma3:1b is text-only; 4b+ is multimodal
    if lower.startswith("gemma3:1b"):
        return False
    return any(hint in lower for hint in VISION_MODEL_HINTS)


def _pick_preferred(candidates: list[str], preferred_prefixes: tuple[str, ...]) -> str | None:
    if not candidates:
        return None
    for prefix in preferred_prefixes:
        for cand in candidates:
            if cand.lower().startswith(prefix):
                return cand
    return candidates[0]


def _is_local_url(url: str) -> bool:
    lower = url.lower()
    return "127.0.0.1" in lower or "localhost" in lower or "[::1]" in lower


def check_ollama_status(cfg: AppConfig, timeout_sec: float = 2.5) -> OllamaStatus:
    """Inspect local Ollama server and pick vision/summary models."""
    base_url = cfg.ollama_url.rstrip("/")
    try:
        with httpx.Client(timeout=timeout_sec, trust_env=not _is_local_url(base_url)) as client:
            resp = client.get(f"{base_url}/api/tags")
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        return OllamaStatus(
            reachable=False,
            models=[],
            vision_models=[],
            selected_vision_model=None,
            selected_summary_model=None,
            setup_hint=(
                "Ollama is not running on "
                f"{base_url}. Start Ollama, then run: ollama pull moondream"
            ),
        )

    models = [m["name"] for m in data.get("models", []) if m.get("name")]
    vision_models = [m for m in models if is_vision_model_name(m)]

    selected_vision: str | None = None
    if cfg.vision_model != "auto" and cfg.vision_model in models:
        selected_vision = cfg.vision_model
    else:
        selected_vision = _pick_preferred(vision_models, PREFERRED_VISION_ORDER)

    selected_summary: str | None = None
    if cfg.summary_model != "auto" and cfg.summary_model in models:
        selected_summary = cfg.summary_model
    else:
        text_first = [m for m in models if m not in vision_models]
        selected_summary = (
            _pick_preferred(
                text_first or models,
                ("qwen2.5", "llama3.2", "gemma3", "mistral", "phi", "qwen3"),
            )
            or selected_vision
        )

    hint = ""
    if not models:
        hint = "Ollama is running with 0 models. Run: ollama pull qwen2.5vl:3b"
    elif not selected_vision:
        hint = (
            "No vision model found for screenshots. "
            "Run: ollama pull moondream  (or: ollama pull qwen2.5vl:3b)"
        )

    return OllamaStatus(
        reachable=True,
        models=models,
        vision_models=vision_models,
        selected_vision_model=selected_vision,
        selected_summary_model=selected_summary,
        setup_hint=hint,
    )


def _encode_image_b64(image_path: Path, max_width: int = 768) -> str:
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        if rgb.width > max_width:
            h = max(1, round(rgb.height * (max_width / rgb.width)))
            rgb = rgb.resize((max_width, h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=75)
        return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace:
            cleaned = brace.group(0)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def ollama_chat_text(
    *,
    ollama_url: str,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float = 0.5,
    num_predict: int = 350,
    timeout_sec: float = 90.0,
    json_mode: bool = False,
) -> str | None:
    """Send a chat request to local Ollama; return assistant content or None on failure."""
    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "options": {"temperature": temperature, "num_predict": num_predict},
        "messages": messages,
    }
    if json_mode:
        payload["format"] = "json"
    try:
        with httpx.Client(
            timeout=timeout_sec, trust_env=not _is_local_url(ollama_url)
        ) as client:
            resp = client.post(f"{ollama_url.rstrip('/')}/api/chat", json=payload)
            resp.raise_for_status()
            return str(resp.json().get("message", {}).get("content", "")).strip()
    except Exception:
        return None


def ollama_chat_json(
    *,
    ollama_url: str,
    model: str,
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    num_predict: int = 300,
    timeout_sec: float = 35.0,
) -> dict[str, Any]:
    """Send a prompt expecting a JSON object response from local Ollama."""
    msgs: list[dict[str, Any]] = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    raw = ollama_chat_text(
        ollama_url=ollama_url,
        model=model,
        messages=msgs,
        temperature=temperature,
        num_predict=num_predict,
        timeout_sec=timeout_sec,
        json_mode=True,
    )
    return _extract_json_object(raw or "")


def ollama_embed(
    *, ollama_url: str, model: str, text: str, timeout_sec: float = 5.0
) -> list[float] | None:
    """Compute a normalized vector embedding via Ollama /api/embed for embedding models."""
    lower = model.lower()
    if not any(tag in lower for tag in ("embed", "bge", "minilm")):
        return None
    try:
        with httpx.Client(
            timeout=timeout_sec, trust_env=not _is_local_url(ollama_url)
        ) as client:
            resp = client.post(
                f"{ollama_url.rstrip('/')}/api/embed",
                json={"model": model, "input": text[:800]},
            )
            resp.raise_for_status()
            embs = resp.json().get("embeddings") or []
            if embs and isinstance(embs[0], list):
                return [float(x) for x in embs[0][:256]]
    except Exception:
        return None
    return None


def analyze_keyframe_with_ollama(
    *,
    image_path: Path,
    app_name: str,
    window_title: str,
    ollama_url: str,
    model: str,
    timeout_sec: float = 90.0,
) -> dict[str, str]:
    """Analyze a single screenshot via Ollama vision chat endpoint."""
    b64 = _encode_image_b64(image_path, max_width=512)
    prompt = (
        f"Active desktop app: {app_name}\n"
        f"Window title: {window_title or 'Unknown'}\n\n"
        "Look at this screenshot and reply with ONLY valid JSON containing:\n"
        '- "caption": concise 1-sentence summary (<= 20 words) of what the user is working on or viewing.\n'
        '- "category": one of [coding, study, writing, design, communication, browsing, entertainment, system, other].\n'
        '- "focus_quality": one of [deep_work, neutral, distracted].'
    )

    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_predict": 110},
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [b64],
            }
        ],
    }

    with httpx.Client(timeout=timeout_sec, trust_env=not _is_local_url(ollama_url)) as client:
        resp = client.post(f"{ollama_url.rstrip('/')}/api/chat", json=payload)
        resp.raise_for_status()
        content = resp.json().get("message", {}).get("content", "")

    parsed = _extract_json_object(content)
    caption = str(parsed.get("caption") or content.strip()[:140]).strip()
    category = str(parsed.get("category") or "other").strip().lower()
    if category not in VALID_CATEGORIES:
        category = "other"
    focus_quality = str(parsed.get("focus_quality") or "neutral").strip().lower()
    if focus_quality not in {"deep_work", "neutral", "distracted"}:
        focus_quality = "neutral"

    return {
        "caption": caption,
        "category": category,
        "focus_quality": focus_quality,
    }


def _format_duration(seconds: int) -> str:
    mins = round(seconds / 60)
    if mins < 60:
        return f"{mins}m"
    hrs, rem = divmod(mins, 60)
    return f"{hrs}h {rem}m" if rem else f"{hrs}h"


def _build_timeline_digest(segments: list[dict[str, Any]], max_items: int = 35) -> str:
    """Compress raw segments into a readable chronological digest for the summary LLM."""
    merged: list[dict[str, Any]] = []
    for seg in segments:
        if seg["is_idle"] and seg["duration_sec"] < 60:
            continue
        label = (
            "Private window (redacted)"
            if seg["is_private"]
            else ("Idle / Break" if seg["is_idle"] else seg["app_name"])
        )
        caption = seg.get("vision_caption") or seg.get("kf_caption") or seg["window_title"]
        if (
            merged
            and merged[-1]["label"] == label
            and merged[-1]["category"] == seg["category"]
        ):
            merged[-1]["duration_sec"] += int(seg["duration_sec"])
            merged[-1]["end_ts"] = seg["end_ts"]
            if caption and caption not in merged[-1]["notes"]:
                merged[-1]["notes"].append(caption)
        else:
            merged.append(
                {
                    "start_ts": seg["start_ts"][11:16],
                    "end_ts": seg["end_ts"][11:16],
                    "label": label,
                    "category": seg["category"],
                    "duration_sec": int(seg["duration_sec"]),
                    "notes": [caption] if caption else [],
                }
            )

    if len(merged) > max_items:
        # Keep longest blocks chronologically
        top_ids = {
            idx
            for idx, _ in sorted(
                enumerate(merged), key=lambda x: x[1]["duration_sec"], reverse=True
            )[:max_items]
        }
        merged = [m for idx, m in enumerate(merged) if idx in top_ids]

    lines = []
    for m in merged:
        note = "; ".join(m["notes"][:2])[:120]
        dur = _format_duration(m["duration_sec"])
        lines.append(
            f"- {m['start_ts']}..{m['end_ts']} ({dur}) [{m['category']}] {m['label']}"
            + (f" — {note}" if note else "")
        )
    return "\n".join(lines) or "- No tracked activity yet."


def _rule_based_summary(
    day: str, stats: dict[str, Any], segments: list[dict[str, Any]], pet_name: str
) -> dict[str, Any]:
    """Generate a clean fallback summary when Ollama is offline or has no model."""
    top_apps = stats.get("top_apps", [])
    cat_items = sorted(
        stats.get("category_breakdown", {}).items(), key=lambda x: x[1], reverse=True
    )

    highlights: list[str] = []
    if stats["deep_work_sec"] > 0:
        highlights.append(
            f"Logged {_format_duration(stats['deep_work_sec'])} of focused work today."
        )
    for app_info in top_apps[:3]:
        highlights.append(
            f"Spent {_format_duration(app_info['seconds'])} in {app_info['app']}."
        )
    if not highlights:
        highlights.append("Started tracking your desktop rhythm today.")

    improvements: list[str] = []
    if stats["context_switches"] >= 25:
        improvements.append(
            f"Recorded {stats['context_switches']} window switches — try a 20-minute single-window sprint tomorrow."
        )
    if stats["distracted_sec"] >= 900:
        improvements.append(
            f"Spent {_format_duration(stats['distracted_sec'])} on entertainment/social — schedule a clear break timer instead of quick tab checks."
        )
    if stats["idle_sec"] < 300 and stats["active_sec"] > 3600:
        improvements.append(
            "Few idle breaks detected — step away for 5 minutes every hour to reset."
        )
    if not improvements:
        improvements.append(
            "Pull a local Ollama model (e.g. `ollama pull qwen2.5vl:3b`) so I can read screen context and give sharper coaching."
        )

    cat_lines = "\n".join(
        f"- **{cat.title()}**: {_format_duration(sec)}" for cat, sec in cat_items[:5]
    ) or "- No categories recorded yet."

    md = (
        f"# {pet_name}'s Daily Report — {day}\n\n"
        f"**Focus Score:** {stats['focus_score']}/100  \n"
        f"**Active Time:** {_format_duration(stats['active_sec'])} · "
        f"**Deep Work:** {_format_duration(stats['deep_work_sec'])} · "
        f"**Context Switches:** {stats['context_switches']}\n\n"
        f"## Time Breakdown\n{cat_lines}\n\n"
        f"## What You Did\n"
        + "\n".join(f"- {h}" for h in highlights[:5])
        + "\n\n## What You Can Do Better Tomorrow\n"
        + "\n".join(f"- {imp}" for imp in improvements[:5])
        + "\n\n*Generated locally via activity rules (start Ollama with a model for deep AI reflection).*"
    )

    return {
        "model_used": "local-rules-fallback",
        "highlights": highlights[:5],
        "improvements": improvements[:5],
        "summary_markdown": md,
    }


def generate_daily_summary(
    *,
    day: str,
    stats: dict[str, Any],
    segments: list[dict[str, Any]],
    cfg: AppConfig,
    timeout_sec: float = 90.0,
) -> dict[str, Any]:
    """Generate an end-of-day summary and coaching advice via Ollama, with rule fallback."""
    status = check_ollama_status(cfg)
    model = status.selected_summary_model
    if not status.reachable or not model:
        return _rule_based_summary(day, stats, segments, cfg.pet_name)

    digest = _build_timeline_digest(segments)
    cat_summary = ", ".join(
        f"{k}: {_format_duration(v)}"
        for k, v in sorted(
            stats["category_breakdown"].items(), key=lambda x: x[1], reverse=True
        )
    )
    prompt = (
        f"You are {cfg.pet_name}, a warm, concise, honest AI desktop pet companion.\n"
        f"Summarize the user's day ({day}) and give concrete, non-judgmental improvements.\n"
        "Keep every bullet crisp and actionable (great for an ADHD reader: concrete numbers, <5 min tweaks).\n\n"
        f"Stats:\n"
        f"- Active time: {_format_duration(stats['active_sec'])}\n"
        f"- Deep work: {_format_duration(stats['deep_work_sec'])}\n"
        f"- Entertainment/distracted: {_format_duration(stats['distracted_sec'])}\n"
        f"- Idle breaks: {_format_duration(stats['idle_sec'])}\n"
        f"- Window switches: {stats['context_switches']}\n"
        f"- Focus score: {stats['focus_score']}/100\n"
        f"- Categories: {cat_summary or 'none'}\n\n"
        f"Timeline:\n{digest}\n\n"
        "Reply with ONLY valid JSON:\n"
        "{\n"
        '  "highlights": ["3 to 5 concise bullets on what the user accomplished today"],\n'
        '  "improvements": ["3 to 5 concrete, tiny improvements for tomorrow"],\n'
        '  "pet_note": "1-2 encouraging sentences in character as the pet",\n'
        '  "summary_markdown": "Clean markdown summary with sections: What You Did, Patterns Noticed, Do Better Tomorrow, and Pet Note"\n'
        "}"
    )

    try:
        with httpx.Client(timeout=timeout_sec, trust_env=not _is_local_url(cfg.ollama_url)) as client:
            resp = client.post(
                f"{cfg.ollama_url.rstrip('/')}/api/chat",
                json={
                    "model": model,
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.3, "num_predict": 700},
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            resp.raise_for_status()
            content = resp.json().get("message", {}).get("content", "")
        parsed = _extract_json_object(content)
        highlights = [str(x).strip() for x in parsed.get("highlights", []) if str(x).strip()]
        improvements = [
            str(x).strip() for x in parsed.get("improvements", []) if str(x).strip()
        ]
        md = str(parsed.get("summary_markdown") or "").strip()
        pet_note = str(parsed.get("pet_note") or "").strip()

        if not md:
            if not highlights and not improvements:
                return _rule_based_summary(day, stats, segments, cfg.pet_name)
            md = (
                f"# {cfg.pet_name}'s Daily Report — {day}\n\n"
                f"## What You Did\n"
                + "\n".join(f"- {h}" for h in highlights)
                + "\n\n## What Can Be Better Tomorrow\n"
                + "\n".join(f"- {i}" for i in improvements)
                + (f"\n\n> **{cfg.pet_name}:** {pet_note}" if pet_note else "")
            )
        elif pet_note and pet_note not in md:
            md += f"\n\n> **{cfg.pet_name}:** {pet_note}"

        return {
            "model_used": model,
            "highlights": highlights[:5],
            "improvements": improvements[:5],
            "summary_markdown": md,
        }
    except Exception:
        return _rule_based_summary(day, stats, segments, cfg.pet_name)
