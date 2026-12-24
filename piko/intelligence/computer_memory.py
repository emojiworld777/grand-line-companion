"""Phase 1: Personal Computer Memory — multimodal activity indexing, FTS5/vector search, temporal recall & compression."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta
from typing import Any

from ..ai_ollama import ollama_chat_text, ollama_embed
from ..config import AppConfig
from ..db import ActivityDB

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "have", "from", "your", "about",
    "what", "when", "where", "which", "were", "was", "are", "did", "does", "had",
    "over", "last", "past", "day", "days", "week", "yesterday", "today", "my", "me",
    "summarize", "summary", "show", "find", "tell", "read", "work", "worked", "working",
}

FILE_RE = re.compile(
    r"\b([A-Za-z0-9_\-./\\]+\.(?:py|js|ts|tsx|jsx|json|md|pdf|docx|doc|pptx|xlsx|csv|html|css|sql|svg|png|jpg|jpeg|txt|yaml|yml|toml|rs|go|java|cpp|c|h))\b",
    re.I,
)
DOMAIN_RE = re.compile(
    r"\b((?:https?://)?(?:[a-z0-9-]+\.)+(?:com|org|edu|gov|io|ai|dev|net|co|app)(?:/[^\s|—]*)?)\b",
    re.I,
)
ERROR_RE = re.compile(
    r"\b((?:[A-Z][a-zA-Z]+Error|[A-Z][a-zA-Z]+Exception|Traceback|HTTP\s*[45]\d{2}|ERR_[A-Z_]+|fatal:[^\n,]{3,60}|SyntaxError[^\n,]{0,50}|failed to [^\n,]{3,40}))",
)

RECALL_HINTS = (
    "yesterday",
    "last week",
    "last seven days",
    "last 7 days",
    "this week",
    "past week",
    "which website",
    "which file",
    "which files",
    "what was i working",
    "what did i work",
    "what was the error",
    "error i encountered",
    "research paper",
    "papers i read",
    "summarize my work",
    "files did i work",
)

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "fourteen": 14, "thirty": 30,
}


def _clean_tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9_.\-]{2,}", text.lower())
    return [w for w in words if w not in STOPWORDS and len(w) >= 2]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, dot / (na * nb))


def _fmt_dur(sec: int) -> str:
    sec = max(0, int(sec))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m"
    return f"{m}m" if m else f"{s}s"


def extract_artifacts(text: str) -> dict[str, list[str]]:
    """Extract code/doc filenames, website/domain hints, and error snippets."""
    files = list(dict.fromkeys(m.group(1).strip(".,;()[]") for m in FILE_RE.finditer(text)))[:12]
    domains_raw = [m.group(1).strip(".,;()[]") for m in DOMAIN_RE.finditer(text)]
    # Exclude obvious source filenames caught by domain regex (e.g. app.py won't match TLD list, guard anyway)
    domains = list(dict.fromkeys(d for d in domains_raw if not d.lower().endswith((".py", ".md", ".js", ".ts"))))[:10]
    errors = list(dict.fromkeys(m.group(1).strip() for m in ERROR_RE.finditer(text)))[:8]
    return {"files": files, "domains": domains, "errors": errors}


def parse_temporal_window(
    query: str, *, now: datetime | None = None, explicit_days: int | None = None
) -> tuple[str | None, str | None, str]:
    """Parse natural-language time expressions into (start_day, end_day, human_label)."""
    ref = now or datetime.now()
    today = ref.strftime("%Y-%m-%d")
    q = query.lower()

    if explicit_days and explicit_days > 0:
        start = (ref - timedelta(days=explicit_days - 1)).strftime("%Y-%m-%d")
        label = "today" if explicit_days == 1 else f"last {explicit_days} days"
        return start, today, label

    iso_m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", q)
    if iso_m:
        day = iso_m.group(1)
        return day, day, day

    if "yesterday" in q:
        y = (ref - timedelta(days=1)).strftime("%Y-%m-%d")
        return y, y, f"yesterday ({y})"

    if "today" in q or "this morning" in q or "tonight" in q:
        return today, today, f"today ({today})"

    # e.g., "last seven days", "past 14 days"
    n_days_m = re.search(r"\b(?:last|past)\s+(\d+|one|two|three|four|five|six|seven|fourteen|thirty)\s+days?\b", q)
    if n_days_m:
        raw_n = n_days_m.group(1)
        n = int(raw_n) if raw_n.isdigit() else NUMBER_WORDS.get(raw_n, 7)
        n = max(1, min(90, n))
        start = (ref - timedelta(days=n - 1)).strftime("%Y-%m-%d")
        return start, today, f"last {n} days ({start} to {today})"

    if "last week" in q or "past week" in q or "this week" in q:
        start = (ref - timedelta(days=6)).strftime("%Y-%m-%d")
        return start, today, f"last 7 days ({start} to {today})"

    if "last month" in q or "past month" in q:
        start = (ref - timedelta(days=29)).strftime("%Y-%m-%d")
        return start, today, f"last 30 days ({start} to {today})"

    return None, None, "all indexed history"


def detect_query_intent(query: str) -> set[str]:
    """Identify recall intent (error, file, web_paper, summary, project)."""
    q = query.lower()
    intents: set[str] = set()
    if any(w in q for w in ("error", "exception", "traceback", "bug", "crash", "fail")):
        intents.add("error")
    if any(w in q for w in ("file", "files", "code", "script", "module", "document")):
        intents.add("file")
    if any(w in q for w in ("website", "site", "url", "browser", "paper", "arxiv", "article", "pdf", "research", "read")):
        intents.add("web_paper")
    if any(w in q for w in ("summarize", "summary", "recap", "overview", "working on", "work on")):
        intents.add("summary")
    return intents


def is_computer_memory_query(text: str) -> bool:
    """Return True if a chat message is asking about past computer activity history."""
    q = text.lower().strip()
    return any(h in q for h in RECALL_HINTS)


def _to_fts_query(tokens: list[str]) -> str:
    safe = [re.sub(r"[^a-z0-9]", "", t) for t in tokens]
    safe = [t for t in safe if len(t) >= 2]
    if not safe:
        return ""
    return " OR ".join(f'"{t}"*' for t in safe[:10])


class ComputerMemoryEngine:
    """Indexes non-private desktop activity + vision captions for fast semantic/temporal recall."""

    def __init__(self, db: ActivityDB) -> None:
        self.db = db

    def sync_index(self, days_back: int = 30) -> dict[str, int]:
        """Incrementally index non-private activity segments, analyzed keyframes, and daily summaries."""
        raw = self.db.fetch_activity_for_indexing(days_back=days_back)
        seg_count = 0
        kf_count = 0
        sum_count = 0

        for seg in raw["segments"]:
            text = " | ".join(
                p for p in [
                    seg["app_name"],
                    seg["window_title"],
                    seg["category"],
                    seg.get("vision_caption") or "",
                ] if p
            )
            arts = extract_artifacts(text)
            self.db.upsert_computer_index(
                source_type="segment",
                source_id=str(seg["id"]),
                day=seg["day"],
                start_ts=seg["start_ts"],
                end_ts=seg["end_ts"],
                duration_sec=int(seg["duration_sec"] or 0),
                app_name=seg["app_name"],
                window_title=seg["window_title"],
                category=seg["category"],
                text_content=text,
                files=arts["files"],
                domains=arts["domains"],
                errors=arts["errors"],
                commit=False,
            )
            seg_count += 1

        for kf in raw["keyframes"]:
            text = " | ".join(
                p for p in [
                    kf["app_name"],
                    kf["window_title"],
                    kf.get("category") or "",
                    kf.get("caption") or "",
                ] if p
            )
            arts = extract_artifacts(text)
            self.db.upsert_computer_index(
                source_type="keyframe",
                source_id=str(kf["id"]),
                day=kf["day"],
                start_ts=kf["ts"],
                end_ts=kf["ts"],
                duration_sec=5,
                app_name=kf["app_name"],
                window_title=kf["window_title"],
                category=kf.get("category") or "other",
                text_content=text,
                files=arts["files"],
                domains=arts["domains"],
                errors=arts["errors"],
                commit=False,
            )
            kf_count += 1

        for s in raw["summaries"]:
            try:
                hl = json.loads(s.get("highlights_json") or "[]")
            except (json.JSONDecodeError, TypeError):
                hl = []
            try:
                imp = json.loads(s.get("improvements_json") or "[]")
            except (json.JSONDecodeError, TypeError):
                imp = []
            text = " | ".join(
                [
                    f"Daily Summary {s['day']} Focus {s['focus_score']}/100",
                    "; ".join(str(x) for x in hl[:4]),
                    "; ".join(str(x) for x in imp[:3]),
                    str(s.get("summary_markdown") or "")[:450],
                ]
            )
            arts = extract_artifacts(text)
            self.db.upsert_computer_index(
                source_type="summary",
                source_id=s["day"],
                day=s["day"],
                start_ts=s["created_at"],
                end_ts=s["created_at"],
                duration_sec=int(s.get("deep_work_sec") or 0),
                app_name="DailySummary",
                window_title=f"Daily Summary ({s['day']} · Focus {s['focus_score']}/100)",
                category="summary",
                text_content=text,
                files=arts["files"],
                domains=arts["domains"],
                errors=arts["errors"],
                commit=False,
            )
            sum_count += 1

        self.db.commit()
        return {"segments_indexed": seg_count, "keyframes_indexed": kf_count, "summaries_indexed": sum_count}

    def embed_pending(self, cfg: AppConfig, model: str, limit: int = 10) -> int:
        """Compute local Ollama embeddings for newest unembedded index entries."""
        if not model:
            return 0
        pending = self.db.get_unembedded_computer_index(limit=limit)
        done = 0
        for row in pending:
            emb = ollama_embed(
                ollama_url=cfg.ollama_url,
                model=model,
                text=row["text_content"][:800],
            )
            if emb:
                self.db.update_computer_index_embedding(int(row["id"]), emb)
                done += 1
        return done

    def search(
        self,
        query: str,
        *,
        limit: int = 15,
        explicit_days: int | None = None,
        cfg: AppConfig | None = None,
        embed_model: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Hybrid temporal + FTS5/lexical + vector cosine retrieval over computer memory."""
        start_day, end_day, window_label = parse_temporal_window(
            query, now=now, explicit_days=explicit_days
        )
        intents = detect_query_intent(query)
        q_tokens = _clean_tokens(query)
        q_tok_set = set(q_tokens)

        pool_by_id: dict[int, dict[str, Any]] = {}
        fts_ids: set[int] = set()
        fts_q = _to_fts_query(q_tokens)
        if fts_q:
            for row in self.db.search_computer_index_fts(
                fts_q, start_day=start_day, end_day=end_day, limit=60
            ):
                rid = int(row["id"])
                pool_by_id[rid] = row
                fts_ids.add(rid)

        for row in self.db.list_computer_index(
            start_day=start_day, end_day=end_day, limit=300
        ):
            pool_by_id.setdefault(int(row["id"]), row)

        candidates = list(pool_by_id.values())
        q_emb: list[float] | None = None
        if cfg and embed_model and any(c.get("embedding") for c in candidates):
            q_emb = ollama_embed(ollama_url=cfg.ollama_url, model=embed_model, text=query)

        ref = now or datetime.now()
        scored: list[tuple[float, dict[str, Any]]] = []
        for c in candidates:
            cid = int(c["id"])
            hay_tokens = set(_clean_tokens(c["text_content"]))
            lex = (len(q_tok_set & hay_tokens) / max(1, len(q_tok_set))) if q_tok_set else 0.0
            fts_bonus = 0.35 if cid in fts_ids else 0.0
            vec = _cosine(q_emb, c["embedding"]) if q_emb and c.get("embedding") else 0.0
            dur_weight = min(1.0, math.log1p(max(0, int(c["duration_sec"]))) / 8.0)

            try:
                days_ago = max(0.0, (ref - datetime.fromisoformat(c["start_ts"])).total_seconds() / 86400.0)
                recency = math.exp(-0.10 * days_ago)
            except ValueError:
                recency = 0.4

            intent_boost = 0.0
            if "error" in intents and c.get("errors"):
                intent_boost += 0.55
            if "file" in intents and c.get("files"):
                intent_boost += 0.40
            if "web_paper" in intents:
                low_t = c["text_content"].lower()
                if c.get("domains") or "pdf" in low_t or "arxiv" in low_t or "paper" in low_t or "chrome" in low_t or "edge" in low_t:
                    intent_boost += 0.42
            if "summary" in intents and c["source_type"] == "summary":
                intent_boost += 0.35

            score = (
                (0.45 * max(lex, vec))
                + fts_bonus
                + intent_boost
                + (0.18 * dur_weight)
                + (0.12 * recency)
            )
            # If user asked an intent/temporal question with no matching keywords, keep meaningful items
            if q_tok_set and lex == 0.0 and vec < 0.25 and fts_bonus == 0.0 and intent_boost == 0.0 and "summary" not in intents:
                continue
            item = {k: v for k, v in c.items() if k != "embedding"}
            item["score"] = round(score, 3)
            scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        hits = [item for _, item in scored[:limit]]

        # Aggregate unique extracted artifacts across matched hits
        files_agg: list[str] = []
        domains_agg: list[str] = []
        errors_agg: list[str] = []
        for h in hits:
            files_agg.extend(h.get("files") or [])
            domains_agg.extend(h.get("domains") or [])
            errors_agg.extend(h.get("errors") or [])

        return {
            "query": query,
            "window_label": window_label,
            "start_day": start_day or "",
            "end_day": end_day or "",
            "intents": sorted(intents),
            "hits": hits,
            "artifacts": {
                "files": list(dict.fromkeys(files_agg))[:15],
                "domains": list(dict.fromkeys(domains_agg))[:12],
                "errors": list(dict.fromkeys(errors_agg))[:10],
            },
        }

    @staticmethod
    def compress_results(hits: list[dict[str, Any]], max_chars: int = 1800) -> str:
        """Deduplicate repeated windows and aggregate durations into a compact LLM brief."""
        if not hits:
            return "No matching activity records found in local computer memory."
        grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for h in hits:
            key = (h["day"], h["app_name"], h["window_title"][:90])
            entry = grouped.setdefault(
                key,
                {
                    "day": h["day"],
                    "app": h["app_name"],
                    "title": h["window_title"][:90],
                    "cat": h["category"],
                    "dur": 0,
                    "sample": "",
                },
            )
            entry["dur"] += int(h.get("duration_sec") or 0)
            if h["source_type"] == "keyframe" and len(h["text_content"]) > len(entry["sample"]):
                entry["sample"] = h["text_content"][:160]

        lines: list[str] = []
        total_len = 0
        for g in sorted(grouped.values(), key=lambda x: (x["day"], x["dur"]), reverse=True):
            line = f"- [{g['day']}] {g['app']} ({g['cat']}, {_fmt_dur(g['dur'])}): {g['title']}"
            if g["sample"] and g["title"].lower() not in g["sample"].lower():
                line += f" | Visual: {g['sample'][:100]}"
            if total_len + len(line) > max_chars:
                break
            lines.append(line)
            total_len += len(line) + 1
        return "\n".join(lines)

    def answer_query(
        self,
        query: str,
        *,
        cfg: AppConfig | None = None,
        model: str | None = None,
        explicit_days: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Retrieve relevant activity + synthesize a grounded answer (Ollama or offline rules)."""
        self.sync_index()
        res = self.search(
            query,
            limit=20,
            explicit_days=explicit_days,
            cfg=cfg,
            embed_model=model,
            now=now,
        )
        compressed = self.compress_results(res["hits"])
        res["compressed_context"] = compressed
        res["fallback_note"] = ""

        # If a specific past day (like "yesterday") has zero recordings because the tracker wasn't running,
        # transparently surface the most recent prior active day instead of a dead end.
        if not res["hits"] and res.get("start_day") and res["start_day"] == res["end_day"]:
            target_day = res["start_day"]
            prev_days = [d for d in self.db.get_indexed_days(limit=30) if d < target_day]
            if prev_days:
                fb_day = prev_days[0]
                fb = self.search(
                    query,
                    limit=20,
                    explicit_days=None,
                    cfg=cfg,
                    embed_model=model,
                    now=now,
                )
                fb_hits = [h for h in fb["hits"] if h["day"] == fb_day]
                if not fb_hits:
                    fb_hits = [
                        {k: v for k, v in r.items() if k != "embedding"}
                        | {"score": 0.5}
                        for r in self.db.list_computer_index(
                            start_day=fb_day, end_day=fb_day, limit=20
                        )
                    ]
                if fb_hits:
                    files_agg: list[str] = []
                    domains_agg: list[str] = []
                    errors_agg: list[str] = []
                    for h in fb_hits:
                        files_agg.extend(h.get("files") or [])
                        domains_agg.extend(h.get("domains") or [])
                        errors_agg.extend(h.get("errors") or [])
                    res["hits"] = fb_hits
                    res["artifacts"] = {
                        "files": list(dict.fromkeys(files_agg))[:15],
                        "domains": list(dict.fromkeys(domains_agg))[:12],
                        "errors": list(dict.fromkeys(errors_agg))[:10],
                    }
                    res["compressed_context"] = self.compress_results(fb_hits)
                    res["fallback_note"] = (
                        f"No activity was recorded on {target_day} (companion wasn't running). "
                        f"Showing your most recent prior active day: {fb_day}."
                    )
                    res["window_label"] = f"{target_day} empty → showing {fb_day}"

        if cfg and model and res["hits"]:
            note_line = f"Note: {res['fallback_note']}\n" if res.get("fallback_note") else ""
            prompt = (
                "You are a local Personal Computer Memory assistant.\n"
                "Answer the user's question strictly using ONLY the retrieved desktop activity log below. "
                "Cite specific days, apps, files, websites, or errors when present. "
                "Do NOT claim there is no activity when rows are listed below.\n\n"
                f"{note_line}"
                f"Showing data for: {res['window_label']}\n"
                f"Retrieved Activity Brief:\n{res['compressed_context']}\n\n"
                f"Extracted Artifacts: files={res['artifacts']['files'][:8]}, "
                f"domains={res['artifacts']['domains'][:6]}, "
                f"errors={res['artifacts']['errors'][:6]}\n\n"
                f"Question: {query}\n"
                "Give a concise, structured answer (max 6 short bullets)."
            )
            llm_answer = ollama_chat_text(
                ollama_url=cfg.ollama_url,
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                num_predict=240,
                timeout_sec=60.0,
            )
            if llm_answer:
                if res.get("fallback_note"):
                    llm_answer = f"{res['fallback_note']}\n\n{llm_answer}"
                res["answer"] = llm_answer
                res["model_used"] = model
                return res

        res["answer"] = self._offline_answer(res)
        res["model_used"] = "local-memory-engine"
        return res

    @staticmethod
    def _offline_answer(res: dict[str, Any]) -> str:
        hits = res["hits"]
        arts = res["artifacts"]
        window = res["window_label"]
        if not hits:
            return f"No matching non-private activity found for {window}. Keep tracking or click Re-index Now."

        intents = set(res.get("intents") or [])
        lines: list[str] = []
        if res.get("fallback_note"):
            lines.append(res["fallback_note"])
        lines.append(f"Memory recall for **{window}** ({len(hits)} matched entries):")

        if "error" in intents:
            if arts["errors"]:
                lines.append("Errors spotted: " + ", ".join(arts["errors"][:5]))
            else:
                lines.append("No explicit error names were captured in window titles or vision captions during this window.")
        if "file" in intents:
            if arts["files"]:
                lines.append("Files worked on: " + ", ".join(arts["files"][:8]))
            else:
                lines.append("No specific filenames were detected in titles during this window.")
        if "web_paper" in intents:
            if arts["domains"]:
                lines.append("Websites / domains: " + ", ".join(arts["domains"][:6]))

        # Top apps / time rollup
        by_app: dict[str, int] = {}
        for h in hits:
            if h["source_type"] == "segment":
                by_app[h["app_name"]] = by_app.get(h["app_name"], 0) + int(h["duration_sec"] or 0)
        if by_app:
            top = sorted(by_app.items(), key=lambda x: x[1], reverse=True)[:4]
            lines.append("Top apps: " + ", ".join(f"{a} ({_fmt_dur(s)})" for a, s in top))

        # Representative titles
        seen_t: set[str] = set()
        for h in hits:
            t = f"[{h['day']}] {h['app_name']}: {h['window_title'][:85]}"
            if t not in seen_t:
                seen_t.add(t)
                lines.append(f"- {t}")
            if len(seen_t) >= 4:
                break

        return "\n".join(lines)
