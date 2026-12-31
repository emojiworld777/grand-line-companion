"""Phase 4: Local AI Privacy Engine — sensitive-info redaction, Fernet encryption, schedule & app policies."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken

from ..config import AppConfig, DATA_DIR
from ..db import ActivityDB

KEY_PATH = DATA_DIR / ".memory.key"
ENC_PREFIX = "enc::"

SECRET_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"), "[REDACTED_API_KEY]"),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{25,}\b"), "[REDACTED_GOOGLE_KEY]"),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
    ("bearer_jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), "[REDACTED_JWT]"),
    ("secret_assign", re.compile(r"(?i)\b(password|passwd|api_key|apikey|secret|access_token)\s*[:=]\s*['\"]?([^\s'\",;]{4,})"), r"\1=[REDACTED]"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
]

CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ \-]?){13,19}\b")


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def redact_sensitive_info(text: str) -> tuple[str, list[str]]:
    """Redact API keys, tokens, passwords, emails, and Luhn-valid card numbers from text."""
    if not text:
        return "", []
    out = str(text)
    found: list[str] = []

    for label, pattern, repl in SECRET_PATTERNS:
        new_out, count = pattern.subn(repl, out)
        if count > 0:
            found.append(label)
            out = new_out

    def _card_sub(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if _luhn_valid(digits):
            if "credit_card" not in found:
                found.append("credit_card")
            return "[REDACTED_CARD]"
        return match.group(0)

    out = CARD_CANDIDATE_RE.sub(_card_sub, out)
    return out, found


def is_loopback_url(url: str) -> bool:
    """Return True strictly when URL resolves to local loopback (127.0.0.1, localhost, ::1)."""
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "::1"}
    except Exception:
        return False


def is_within_capture_schedule(now: datetime, cfg: AppConfig) -> bool:
    """Return True when capture is allowed under configured schedule (or schedule disabled)."""
    if not cfg.capture_schedule_enabled:
        return True
    curr = now.strftime("%H:%M")
    start = cfg.capture_schedule_start or "00:00"
    end = cfg.capture_schedule_end or "23:59"
    if start <= end:
        return start <= curr < end
    # Overnight window e.g. 20:00 -> 06:00
    return curr >= start or curr < end


def get_app_policy(app_name: str, cfg: AppConfig) -> str:
    """Resolve per-app privacy rule: allow | title_only | block."""
    key = (app_name or "").strip().lower()
    rules = cfg.app_privacy_rules or {}
    if key in rules:
        return rules[key]
    for pat, mode in rules.items():
        if pat and pat in key:
            return mode
    return "allow"


class MemoryCipher:
    """Fernet (AES-128-CBC + HMAC-SHA256) authenticated encryption for local stored memories."""

    def __init__(self, key_path: Path = KEY_PATH) -> None:
        self.key_path = Path(key_path)
        self._fernet: Fernet | None = None

    def _ensure_fernet(self) -> Fernet:
        if self._fernet is not None:
            return self._fernet
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        if self.key_path.exists():
            key = self.key_path.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            self.key_path.write_bytes(key)
        self._fernet = Fernet(key)
        return self._fernet

    def is_ready(self) -> bool:
        return self.key_path.exists()

    def encrypt_text(self, plaintext: str) -> str:
        if not plaintext or plaintext.startswith(ENC_PREFIX):
            return plaintext
        tok = self._ensure_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
        return ENC_PREFIX + tok

    def decrypt_text(self, value: str) -> str:
        if not value or not value.startswith(ENC_PREFIX):
            return value
        raw = value[len(ENC_PREFIX):].encode("ascii")
        try:
            return self._ensure_fernet().decrypt(raw).decode("utf-8")
        except (InvalidToken, ValueError):
            return "[Encrypted memory — key mismatch]"

    def encrypt_existing_memories(self, db: ActivityDB) -> dict[str, int]:
        """Encrypt any plaintext rows currently stored in the memories table."""
        encrypted_now = 0
        already_encrypted = 0
        with db._lock:
            rows = db._conn.execute("SELECT id, content FROM memories").fetchall()
            for r in rows:
                content = str(r["content"] or "")
                if content.startswith(ENC_PREFIX):
                    already_encrypted += 1
                    continue
                enc = self.encrypt_text(content)
                db._conn.execute(
                    "UPDATE memories SET content = ? WHERE id = ?",
                    (enc, int(r["id"])),
                )
                encrypted_now += 1
            db._conn.commit()
        return {
            "encrypted_now": encrypted_now,
            "already_encrypted": already_encrypted,
            "total": encrypted_now + already_encrypted,
        }


def get_privacy_report(db: ActivityDB, cfg: AppConfig, cipher: MemoryCipher) -> dict[str, Any]:
    """Summarize active Phase 4 privacy guarantees and audit counts."""
    with db._lock:
        total_mem = int(db._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0] or 0)
        enc_mem = int(
            db._conn.execute(
                "SELECT COUNT(*) FROM memories WHERE content LIKE ?", (f"{ENC_PREFIX}%",)
            ).fetchone()[0]
            or 0
        )
    return {
        "local_only_strict": cfg.local_only_strict,
        "ollama_is_loopback": is_loopback_url(cfg.ollama_url),
        "redact_sensitive_text": cfg.redact_sensitive_text,
        "encrypt_memories": cfg.encrypt_memories,
        "cipher_ready": cipher.is_ready(),
        "memories_total": total_mem,
        "memories_encrypted": enc_mem,
        "capture_schedule_enabled": cfg.capture_schedule_enabled,
        "capture_schedule_window": f"{cfg.capture_schedule_start}–{cfg.capture_schedule_end}",
        "within_schedule_now": is_within_capture_schedule(datetime.now(), cfg),
        "incognito_auto_stop": cfg.incognito_auto_stop,
        "retention_mode": cfg.retention_mode,
        "app_rules_count": len(cfg.app_privacy_rules or {}),
        "audit_summary": db.get_capture_audit_summary(),
        "recent_audit": db.get_capture_audit_log(limit=25),
    }
