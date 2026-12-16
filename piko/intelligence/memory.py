"""Structured 5-type long-term memory with extraction, ranking, and user management."""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

from ..ai_ollama import ollama_chat_json, ollama_embed
from ..config import AppConfig
from ..db import ActivityDB

MEMORY_TYPES = (
    "personal",
    "episodic",
    "emotional_context",
    "routine",
    "relationship",
)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "have", "from", "your",
    "about", "what", "when", "will", "just", "into", "been", "they", "them",
    "then", "than", "some", "more", "very", "here", "there", "are", "was",
}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{3,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def _cosine_sim(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, dot / (na * nb))


def _recency_score(iso_ts: str, now: datetime | None = None) -> float:
    now = now or datetime.now()
    try:
        dt = datetime.fromisoformat(iso_ts)
        days = max(0.0, (now - dt).total_seconds() / 86400.0)
        return math.exp(-0.12 * days)
    except ValueError:
        return 0.5


class MemoryEngine:
    """Manages 5-type long-term memories with semantic/lexical + importance + recency ranking."""

    def __init__(self, db: ActivityDB, pet_id: str = "default") -> None:
        self.db = db
        self.pet_id = pet_id

    def remember(
        self,
        *,
        memory_type: str,
        content: str,
        importance: float = 0.65,
        confidence: float = 0.85,
        source: str = "conversation",
        pinned: bool = False,
        cfg: AppConfig | None = None,
        embed_model: str | None = None,
    ) -> int:
        """Persist a validated long-term memory with optional local embedding."""
        mtype = memory_type if memory_type in MEMORY_TYPES else "episodic"
        emb: list[float] | None = None
        if cfg and embed_model:
            emb = ollama_embed(ollama_url=cfg.ollama_url, model=embed_model, text=content)
        return self.db.add_memory(
            pet_id=self.pet_id,
            memory_type=mtype,
            content=content,
            importance=max(0.1, min(1.0, importance)),
            confidence=max(0.1, min(1.0, confidence)),
            source=source,
            embedding=emb,
            pinned=pinned,
        )

    def retrieve_relevant(
        self,
        query: str,
        *,
        limit: int = 6,
        cfg: AppConfig | None = None,
        embed_model: str | None = None,
    ) -> list[dict[str, Any]]:
        """Rank memories by relevance, importance, recency, and pin status."""
        all_mems = self.db.list_memories(pet_id=self.pet_id, limit=250)
        if not all_mems:
            return []

        q_tokens = _tokens(query)
        q_emb: list[float] | None = None
        if cfg and embed_model and any(m.get("embedding") for m in all_mems):
            q_emb = ollama_embed(ollama_url=cfg.ollama_url, model=embed_model, text=query)

        now = datetime.now()
        scored: list[tuple[float, dict[str, Any]]] = []
        for mem in all_mems:
            m_tokens = _tokens(mem["content"])
            lex = (
                len(q_tokens & m_tokens) / max(1, len(q_tokens | m_tokens))
                if q_tokens and m_tokens
                else 0.0
            )
            vec = _cosine_sim(q_emb, mem["embedding"]) if q_emb and mem.get("embedding") else 0.0
            similarity = max(lex, vec)
            recency = _recency_score(mem["updated_at"], now=now)
            imp = float(mem["importance"])
            pin_bonus = 0.25 if mem["pinned"] else 0.0
            # Even if query is generic ("hello"), high-importance/pinned personal & episodic memories surface cleanly
            score = (0.45 * similarity) + (0.30 * imp) + (0.20 * recency) + pin_bonus
            scored.append((score, mem))

        scored.sort(key=lambda x: x[0], reverse=True)
        chosen = [m for _, m in scored[:limit]]
        self.db.touch_memories([int(m["id"]) for m in chosen])
        return chosen

    def extract_and_store_from_message(
        self,
        user_message: str,
        *,
        cfg: AppConfig | None = None,
        model: str | None = None,
    ) -> list[int]:
        """Extract durable facts/events/feelings from a user message using LLM or rules."""
        extracted: list[dict[str, Any]] = []
        if cfg and model:
            prompt = (
                "Extract up to 3 durable long-term memories from the user message below.\n"
                "Only extract facts worth remembering tomorrow (personal info/preferences, upcoming exams/events, emotional stressors, routines, or shared milestones).\n"
                "Ignore trivial greetings.\n\n"
                f"User message: {user_message}\n\n"
                "Reply with ONLY valid JSON:\n"
                '{"memories": [{"memory_type": "personal|episodic|emotional_context|routine|relationship", "content": "short factual sentence", "importance": 0.1_to_1.0, "confidence": 0.1_to_1.0}]}'
            )
            data = ollama_chat_json(
                ollama_url=cfg.ollama_url,
                model=model,
                prompt=prompt,
                temperature=0.1,
                num_predict=240,
            )
            for item in data.get("memories", []) or []:
                if isinstance(item, dict) and str(item.get("content", "")).strip():
                    extracted.append(item)

        if not extracted:
            extracted = self._rule_extract(user_message)

        created_ids: list[int] = []
        for item in extracted[:3]:
            mid = self.remember(
                memory_type=str(item.get("memory_type", "episodic")),
                content=str(item["content"]),
                importance=float(item.get("importance", 0.7)),
                confidence=float(item.get("confidence", 0.85)),
                source="conversation",
                cfg=cfg,
                embed_model=model,
            )
            created_ids.append(mid)
        return created_ids

    @staticmethod
    def _rule_extract(text: str) -> list[dict[str, Any]]:
        """Deterministic offline extractor for key facts when LLM is unavailable."""
        cleaned = text.strip()
        lower = cleaned.lower()
        out: list[dict[str, Any]] = []

        name_m = re.search(r"\bmy name is ([A-Za-z][A-Za-z0-9_-]{1,24})\b", cleaned, re.I)
        if name_m:
            out.append(
                {
                    "memory_type": "personal",
                    "content": f"Owner's name is {name_m.group(1)}",
                    "importance": 0.95,
                    "confidence": 0.96,
                }
            )

        pref_m = re.search(r"\bi (?:really )?(?:like|love|prefer) ([^.!?]{3,60})", cleaned, re.I)
        if pref_m:
            out.append(
                {
                    "memory_type": "personal",
                    "content": f"User prefers/likes {pref_m.group(1).strip()}",
                    "importance": 0.75,
                    "confidence": 0.85,
                }
            )

        event_kw = ("exam", "examination", "interview", "deadline", "presentation", "test", "project", "trip")
        if any(k in lower for k in event_kw) and len(cleaned) >= 12:
            out.append(
                {
                    "memory_type": "episodic",
                    "content": cleaned[:160],
                    "importance": 0.9,
                    "confidence": 0.9,
                }
            )

        stress_kw = ("stressed", "anxious", "overwhelmed", "burned out", "exhausted", "sad", "worried")
        if any(k in lower for k in stress_kw):
            out.append(
                {
                    "memory_type": "emotional_context",
                    "content": f"User mentioned feeling {next(k for k in stress_kw if k in lower)}: {cleaned[:110]}",
                    "importance": 0.82,
                    "confidence": 0.8,
                }
            )

        routine_kw = ("every morning", "every night", "usually work", "usually study", "in the evening")
        if any(k in lower for k in routine_kw):
            out.append(
                {
                    "memory_type": "routine",
                    "content": cleaned[:140],
                    "importance": 0.78,
                    "confidence": 0.85,
                }
            )
        return out
