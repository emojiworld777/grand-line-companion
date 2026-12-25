"""Phase 3: Task-Performing AI — multi-PDF discovery, structured paper extraction, comparison & local report generation."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from ..ai_ollama import ollama_chat_json, ollama_chat_text
from ..config import AppConfig, DATA_DIR
from ..db import ActivityDB, today_str

REPORTS_DIR = DATA_DIR / "reports"

KNOWN_DATASETS = (
    "ImageNet", "CIFAR-10", "CIFAR-100", "MNIST", "COCO", "VOC",
    "GLUE", "SuperGLUE", "SQuAD", "MMLU", "GSM8K", "HumanEval",
    "WikiText", "WMT", "PubMed", "MIMIC", "UCI", "Kaggle", "LIBSVM",
    "MS MARCO", "BEIR", "HotpotQA", "Natural Questions", "ARC",
)

TASK_HINTS = (
    "compare the papers",
    "comparison of the papers",
    "compare papers",
    "compare pdfs",
    "compare the pdfs",
    "papers i read today",
    "research papers comparison",
)

SEARCH_FOLDERS = (
    Path.home() / "Downloads",
    Path.home() / "Documents",
    Path.home() / "Desktop",
)


@dataclass
class PaperProfile:
    """Structured extraction for a single research paper."""

    title: str
    source: str  # local file path or window-title reference
    provenance: str  # full_pdf | metadata_only
    methodology: str
    datasets: str
    results: str
    limitations: str
    pages: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_task_command(text: str) -> bool:
    """Return True if a user chat message asks to run the paper comparison task."""
    low = text.lower().strip()
    return any(h in low for h in TASK_HINTS)


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return s[:40] or "report"


def _md_cell(text: str, limit: int = 160) -> str:
    clean = re.sub(r"\s+", " ", str(text or "Not stated")).replace("|", "/").strip()
    return clean if len(clean) <= limit else clean[: limit - 3] + "..."


def _extract_sentences_matching(text: str, patterns: tuple[str, ...], limit: int = 2) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+|\n{2,}", text)
    hits: list[str] = []
    for raw in sentences:
        s = re.sub(r"\s+", " ", raw).strip()
        if len(s) < 14 or len(s) > 360:
            continue
        low = s.lower()
        if any(p in low for p in patterns):
            hits.append(s)
        if len(hits) >= limit:
            break
    return hits


def _extract_section_snippet(full_text: str, headers: tuple[str, ...], max_chars: int = 360) -> str:
    for h in headers:
        m = re.search(rf"(?im)^\s*(?:\d+\.?\s*)?{h}[^\n]{{0,24}}\n(.{{30,{max_chars + 160}}})", full_text)
        if m:
            snippet = re.sub(r"\s+", " ", m.group(1)).strip()
            return snippet[:max_chars]
    return ""


def read_pdf_text(path: Path, max_pages: int = 12) -> tuple[str, int]:
    """Read text from the first N pages of a local PDF using pypdf."""
    reader = PdfReader(str(path))
    total_pages = len(reader.pages)
    chunks: list[str] = []
    for page in reader.pages[:max_pages]:
        try:
            txt = page.extract_text() or ""
            if txt.strip():
                chunks.append(txt)
        except Exception:
            continue
    return "\n\n".join(chunks), total_pages


def extract_paper_profile_from_text(
    *,
    title: str,
    source: str,
    text: str,
    pages: int = 0,
    cfg: AppConfig | None = None,
    model: str | None = None,
) -> PaperProfile:
    """Extract methodology, datasets, key results, and limitations from paper text."""
    compact_text = text[:12000]

    # Try Ollama JSON extraction first when available
    if cfg and model and len(compact_text) >= 120:
        prompt = (
            "Extract a concise structured summary of this research paper.\n"
            "Use ONLY facts stated in the text. If missing, write 'Not stated in excerpt'.\n\n"
            f"Paper Title Hint: {title}\n"
            f"Excerpt:\n{compact_text[:4500]}\n\n"
            "Reply with ONLY valid JSON:\n"
            '{"title":"...","methodology":"...","datasets":"...","results":"...","limitations":"..."}'
        )
        data = ollama_chat_json(
            ollama_url=cfg.ollama_url,
            model=model,
            prompt=prompt,
            temperature=0.1,
            num_predict=320,
        )
        if data and any(data.get(k) for k in ("methodology", "datasets", "results", "limitations")):
            return PaperProfile(
                title=str(data.get("title") or title)[:120],
                source=source,
                provenance="full_pdf",
                methodology=str(data.get("methodology") or "Not stated in excerpt")[:320],
                datasets=str(data.get("datasets") or "Not stated in excerpt")[:240],
                results=str(data.get("results") or "Not stated in excerpt")[:280],
                limitations=str(data.get("limitations") or "Not stated in excerpt")[:280],
                pages=pages,
            )

    # Deterministic offline rule-based extractor
    method = _extract_section_snippet(compact_text, ("method", "methodology", "proposed approach", "architecture", "approach"))
    if not method:
        hits = _extract_sentences_matching(
            compact_text,
            ("we propose", "our method", "methodology", "architecture", "framework", "model uses", "trained using"),
            limit=2,
        )
        method = " ".join(hits) or "Not clearly stated in excerpt"

    ds_found = [d for d in KNOWN_DATASETS if re.search(rf"\b{re.escape(d)}\b", compact_text, re.I)]
    ds_hits = _extract_sentences_matching(
        compact_text,
        ("dataset", "benchmark", "corpus", "evaluated on", "experiments on"),
        limit=1,
    )
    if ds_found and ds_hits:
        datasets = f"{', '.join(ds_found[:6])} — {ds_hits[0][:140]}"
    elif ds_found:
        datasets = ", ".join(ds_found[:8])
    else:
        datasets = ds_hits[0][:220] if ds_hits else "Not explicitly identified in excerpt"

    res_sec = _extract_section_snippet(compact_text, ("results", "experiments", "evaluation", "experimental results"), max_chars=280)
    res_hits = _extract_sentences_matching(
        compact_text,
        ("accuracy", "f1", "bleu", "rouge", "outperform", "achieves", "improved", "error rate", "latency", "%"),
        limit=2,
    )
    results = " ".join(res_hits)[:280] if res_hits else (res_sec[:280] or "No quantitative results found in excerpt")

    lim_sec = _extract_section_snippet(compact_text, ("limitations?", "threats to validity", "future work", "challenges"), max_chars=260)
    lim_hits = _extract_sentences_matching(
        compact_text,
        ("limitation", "drawback", "shortcoming", "future work", "does not handle", "struggles with", "constraint", "expensive", "memory overhead"),
        limit=2,
    )
    limitations = " ".join(lim_hits)[:260] if lim_hits else (lim_sec[:260] or "No explicit limitations stated in excerpt")

    return PaperProfile(
        title=title[:120],
        source=source,
        provenance="full_pdf",
        methodology=method[:320],
        datasets=datasets[:240],
        results=results[:280],
        limitations=limitations[:260],
        pages=pages,
    )


class TaskEngine:
    """Performs multi-step local tasks and saves structured Markdown artifacts."""

    def __init__(self, db: ActivityDB, reports_dir: Path = REPORTS_DIR) -> None:
        self.db = db
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def discover_papers_for_day(self, day: str | None = None) -> dict[str, Any]:
        """Find PDF filenames, arXiv links, and matching local PDFs referenced on a day."""
        target_day = day or today_str()
        rows = self.db.list_computer_index(start_day=target_day, end_day=target_day, limit=300)
        refs = self._collect_paper_refs(rows)
        used_day = target_day
        note = ""

        # If target day has zero paper refs, check most recent prior indexed day that does
        if not refs:
            for d in self.db.get_indexed_days(limit=14):
                if d == target_day:
                    continue
                alt_rows = self.db.list_computer_index(start_day=d, end_day=d, limit=250)
                alt_refs = self._collect_paper_refs(alt_rows)
                if alt_refs:
                    refs = alt_refs
                    used_day = d
                    note = f"No PDFs/papers detected on {target_day}; showing papers spotted on {d}."
                    break

        local_matches: list[str] = []
        for ref in refs:
            found = self._locate_local_pdf(ref["label"])
            if found:
                ref["local_path"] = str(found)
                local_matches.append(str(found))
            else:
                ref["local_path"] = ""

        return {
            "requested_day": target_day,
            "day": used_day,
            "note": note,
            "papers": refs[:10],
            "local_matches": list(dict.fromkeys(local_matches))[:10],
            "multi_pdf_detected": len(refs) >= 2,
        }

    @staticmethod
    def _collect_paper_refs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        for r in rows:
            files = [f for f in (r.get("files") or []) if f.lower().endswith(".pdf")]
            title_low = str(r.get("window_title") or "").lower()
            is_arxiv = "arxiv" in title_low or any("arxiv.org" in d.lower() for d in (r.get("domains") or []))
            is_pdf_title = ".pdf" in title_low or "research paper" in title_low or "paper" in title_low
            if not files and not is_arxiv and not is_pdf_title:
                continue
            for f in files:
                key = f.lower()
                if key not in seen:
                    seen[key] = {
                        "label": f,
                        "source_type": "pdf_file",
                        "window_title": r["window_title"][:120],
                        "app_name": r["app_name"],
                        "day": r["day"],
                    }
            if not files and (is_arxiv or is_pdf_title):
                clean = re.sub(r"\s*-\s*(Google Chrome|Microsoft Edge|Mozilla Firefox|Brave|Adobe Acrobat.*)$", "", r["window_title"]).strip()
                key = clean.lower()[:70]
                if len(clean) >= 8 and key not in seen:
                    seen[key] = {
                        "label": clean[:90],
                        "source_type": "web_paper" if is_arxiv else "paper_title",
                        "window_title": r["window_title"][:120],
                        "app_name": r["app_name"],
                        "day": r["day"],
                    }
        return list(seen.values())

    @staticmethod
    def _locate_local_pdf(filename_hint: str) -> Path | None:
        if not filename_hint.lower().endswith(".pdf"):
            return None
        direct = Path(filename_hint)
        if direct.is_absolute() and direct.exists() and direct.is_file():
            return direct
        basename = Path(filename_hint).name.lower()
        for folder in SEARCH_FOLDERS:
            if not folder.exists():
                continue
            candidate = folder / Path(filename_hint).name
            if candidate.exists() and candidate.is_file():
                return candidate
            try:
                for p in folder.glob("*.pdf"):
                    if p.name.lower() == basename:
                        return p
            except OSError:
                continue
        return None

    def compare_papers(
        self,
        *,
        pdf_paths: list[str] | None = None,
        day: str | None = None,
        title: str | None = None,
        cfg: AppConfig | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Run the 6-step research paper comparison pipeline and save a Markdown report locally."""
        target_day = day or today_str()
        profiles: list[PaperProfile] = []
        source_files: list[str] = []
        discovery_note = ""

        explicit_paths = [Path(p.strip().strip('"')) for p in (pdf_paths or []) if p.strip()]
        if explicit_paths:
            for p in explicit_paths[:8]:
                if not p.exists() or p.suffix.lower() != ".pdf":
                    continue
                text, pages = read_pdf_text(p)
                if not text.strip():
                    profiles.append(
                        PaperProfile(
                            title=p.stem,
                            source=str(p),
                            provenance="metadata_only",
                            methodology="No extractable text layer found (may be a scanned PDF).",
                            datasets="Unknown",
                            results="Unknown",
                            limitations="Requires OCR for scanned PDFs.",
                            pages=pages,
                        )
                    )
                else:
                    profiles.append(
                        extract_paper_profile_from_text(
                            title=p.stem.replace("_", " ").replace("-", " "),
                            source=str(p),
                            text=text,
                            pages=pages,
                            cfg=cfg,
                            model=model,
                        )
                    )
                source_files.append(str(p))
        else:
            disc = self.discover_papers_for_day(day=target_day)
            target_day = disc["day"]
            discovery_note = disc.get("note") or ""
            for ref in disc["papers"][:6]:
                if ref.get("local_path"):
                    lp = Path(ref["local_path"])
                    text, pages = read_pdf_text(lp)
                    profiles.append(
                        extract_paper_profile_from_text(
                            title=lp.stem.replace("_", " ").replace("-", " "),
                            source=str(lp),
                            text=text,
                            pages=pages,
                            cfg=cfg,
                            model=model,
                        )
                    )
                    source_files.append(str(lp))
                else:
                    profiles.append(
                        PaperProfile(
                            title=ref["label"],
                            source=f"{ref['app_name']} ({ref['day']})",
                            provenance="metadata_only",
                            methodology="Metadata only — paste the local PDF path to extract full methodology.",
                            datasets="Metadata only (local PDF not found in Downloads/Documents/Desktop)",
                            results="Metadata only — local PDF required",
                            limitations="Metadata only — local PDF required",
                        )
                    )
                    source_files.append(ref["label"])

        if not profiles:
            return {
                "ok": False,
                "error": (
                    "No research PDFs found in your activity log or provided paths. "
                    "Paste 1+ local PDF file paths (e.g. C:\\Users\\you\\Downloads\\paper.pdf) and try again."
                ),
            }

        report_title = title or f"Research Paper Comparison ({target_day})"
        md = self._build_comparison_markdown(
            title=report_title,
            day=target_day,
            profiles=profiles,
            note=discovery_note,
            cfg=cfg,
            model=model,
        )

        stamp = datetime.now().strftime("%H%M%S")
        out_path = self.reports_dir / f"{target_day}_paper_comparison_{_slugify(report_title)}_{stamp}.md"
        out_path.write_text(md, encoding="utf-8")

        report_id = self.db.save_task_report(
            task_type="paper_comparison",
            title=report_title,
            day=target_day,
            source_files=source_files,
            report_path=str(out_path),
            markdown_content=md,
            model_used=model or "local-task-engine",
        )

        return {
            "ok": True,
            "report_id": report_id,
            "title": report_title,
            "day": target_day,
            "report_path": str(out_path),
            "papers_count": len(profiles),
            "papers": [p.to_dict() for p in profiles],
            "markdown_content": md,
            "model_used": model or "local-task-engine",
            "note": discovery_note,
        }

    @staticmethod
    def _build_comparison_markdown(
        *,
        title: str,
        day: str,
        profiles: list[PaperProfile],
        note: str,
        cfg: AppConfig | None,
        model: str | None,
    ) -> str:
        lines = [f"# {title}", "", f"**Date:** {day} · **Papers Compared:** {len(profiles)}", ""]
        if note:
            lines.extend([f"> {note}", ""])

        lines.extend([
            "## Side-by-Side Comparison",
            "",
            "| Paper | Source | Methodology | Datasets | Key Results | Limitations |",
            "|---|---|---|---|---|---|",
        ])
        for p in profiles:
            src_tag = "Full PDF" if p.provenance == "full_pdf" else "Window Title Only"
            lines.append(
                f"| **{_md_cell(p.title, 60)}** | {src_tag} | {_md_cell(p.methodology, 140)} | "
                f"{_md_cell(p.datasets, 110)} | {_md_cell(p.results, 130)} | {_md_cell(p.limitations, 130)} |"
            )

        synthesis = ""
        if cfg and model and len(profiles) >= 2 and any(p.provenance == "full_pdf" for p in profiles):
            brief = "\n".join(
                f"- {p.title}: method={p.methodology}; datasets={p.datasets}; results={p.results}; limitations={p.limitations}"
                for p in profiles
            )
            synthesis = ollama_chat_text(
                ollama_url=cfg.ollama_url,
                model=model,
                messages=[{
                    "role": "user",
                    "content": (
                        "Write 3 concise comparative takeaways comparing the strengths, tradeoffs, "
                        f"and best use-cases of these papers:\n\n{brief}"
                    ),
                }],
                temperature=0.25,
                num_predict=220,
                timeout_sec=60.0,
            )

        lines.extend(["", "## Key Takeaways"])
        if synthesis:
            lines.append(synthesis)
        else:
            full_cnt = sum(1 for p in profiles if p.provenance == "full_pdf")
            lines.append(f"- Extracted full text from **{full_cnt}/{len(profiles)}** paper(s).")
            if len(profiles) >= 2:
                lines.append(
                    "- Compare methodology tradeoffs and dataset coverage above before selecting a baseline."
                )
            if full_cnt < len(profiles):
                lines.append(
                    "- Some entries had window-title metadata only — provide their local `.pdf` paths for deep extraction."
                )

        lines.extend(["", "## Per-Paper Details"])
        for i, p in enumerate(profiles, start=1):
            lines.extend([
                "",
                f"### {i}. {p.title}",
                f"- **Source:** `{p.source}` ({p.provenance}{f', {p.pages} pages' if p.pages else ''})",
                f"- **Methodology:** {p.methodology}",
                f"- **Datasets:** {p.datasets}",
                f"- **Results:** {p.results}",
                f"- **Limitations:** {p.limitations}",
            ])
        return "\n".join(lines).strip() + "\n"
