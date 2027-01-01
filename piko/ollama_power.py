"""On-demand Ollama power manager: start only on 'wake up', auto-stop after 30 min idle."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .ai_ollama import check_ollama_status
from .config import AppConfig

WAKE_PHRASES = (
    "wake up",
    "wakeup",
    "wake ollama",
    "start ollama",
    "turn on ollama",
    "boot ollama",
)

SLEEP_PHRASES = (
    "sleep ollama",
    "turn off ollama",
    "stop ollama",
    "shut down ollama",
    "shutdown ollama",
    "kill ollama",
)


def is_wake_command(text: str) -> bool:
    """Return True when the user asks to wake up / start local Ollama."""
    low = " ".join(text.lower().strip().split()).strip("!.?")
    return any(low == p or p in low for p in WAKE_PHRASES)


def is_sleep_command(text: str) -> bool:
    """Return True when the user asks to turn off / sleep local Ollama."""
    low = " ".join(text.lower().strip().split()).strip("!.?")
    return any(low == p or p in low for p in SLEEP_PHRASES)


def find_ollama_binary() -> str | None:
    """Locate the installed ollama executable on PATH or standard Windows install path."""
    found = shutil.which("ollama")
    if found:
        return found
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "")
        cand = Path(local_app) / "Programs" / "Ollama" / "ollama.exe"
        if cand.exists():
            return str(cand)
    return None


class OllamaPowerManager:
    """Starts Ollama strictly on user request and stops it after idle timeout (default 30m)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._awake: bool = False
        self._proc: subprocess.Popen[bytes] | None = None
        self._last_activity_mono: float = 0.0
        self._last_event: str = "sleeping (waiting for 'wake up')"
        self._starting: bool = False

    def is_awake(self) -> bool:
        with self._lock:
            return self._awake

    def touch(self) -> None:
        """Reset the 30-minute idle auto-shutdown timer."""
        with self._lock:
            if self._awake:
                self._last_activity_mono = time.monotonic()

    def sync_if_ready(self, cfg: AppConfig) -> bool:
        """If we spawned Ollama and it finished loading in the background, mark awake."""
        with self._lock:
            if self._awake or self._proc is None:
                return self._awake
            if self._proc.poll() is not None:
                self._proc = None
                return False
        st = check_ollama_status(cfg, timeout_sec=1.0)
        if st.reachable:
            with self._lock:
                self._awake = True
                self._starting = False
                self._last_activity_mono = time.monotonic()
                self._last_event = f"awake · auto-stops after {cfg.ollama_idle_timeout_min}m idle"
            return True
        return False

    def get_status(self, cfg: AppConfig) -> dict[str, Any]:
        """Return current power state and remaining seconds before auto-sleep."""
        if not self._awake and self._proc is not None:
            self.sync_if_ready(cfg)
        timeout_sec = max(60, int(cfg.ollama_idle_timeout_min) * 60)
        with self._lock:
            awake = self._awake
            starting = self._starting
            last_act = self._last_activity_mono
            last_event = self._last_event
        idle_sec = max(0.0, time.monotonic() - last_act) if (awake and last_act > 0) else 0.0
        rem_sec = max(0, round(timeout_sec - idle_sec)) if awake else 0
        return {
            "on_demand": bool(cfg.ollama_on_demand),
            "awake": awake,
            "starting": starting,
            "idle_timeout_min": int(cfg.ollama_idle_timeout_min),
            "sleep_in_sec": rem_sec,
            "last_event": last_event,
        }

    def wake_up(self, cfg: AppConfig, wait_sec: float = 25.0) -> dict[str, Any]:
        """Start local Ollama silently if not already reachable and arm the idle timer."""
        with self._lock:
            self._starting = True
            self._last_event = "waking up Ollama..."

        try:
            st = check_ollama_status(cfg, timeout_sec=1.5)
            if not st.reachable:
                exe = find_ollama_binary()
                if not exe:
                    with self._lock:
                        self._awake = False
                        self._starting = False
                        self._last_event = "ollama executable not found"
                    return {
                        "ok": False,
                        "message": "Could not find ollama.exe. Install Ollama first.",
                        "power": self.get_status(cfg),
                    }
                creationflags = 0
                if sys.platform == "win32":
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                        subprocess, "DETACHED_PROCESS", 0
                    )
                proc = subprocess.Popen(
                    [exe, "serve"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
                with self._lock:
                    self._proc = proc

                deadline = time.monotonic() + max(1.0, wait_sec)
                while time.monotonic() < deadline:
                    time.sleep(0.6)
                    st = check_ollama_status(cfg, timeout_sec=1.5)
                    if st.reachable:
                        break

            now_mono = time.monotonic()
            with self._lock:
                self._awake = st.reachable
                self._starting = False
                if st.reachable:
                    self._last_activity_mono = now_mono
                    self._last_event = (
                        f"awake · auto-stops after {cfg.ollama_idle_timeout_min}m idle"
                    )
                else:
                    self._last_event = "started process, still loading..."

            msg = (
                f"Ollama is awake! Ready ({st.selected_summary_model or 'model loading'}). "
                f"Auto-shuts down after {cfg.ollama_idle_timeout_min} min idle."
                if st.reachable
                else "Ollama is still starting up — send your message again in a few seconds."
            )
            return {"ok": st.reachable, "message": msg, "power": self.get_status(cfg), "ollama": st.to_dict()}
        except Exception as exc:
            with self._lock:
                self._starting = False
                self._last_event = f"wake error: {str(exc)[:80]}"
            return {"ok": False, "message": f"Failed to wake Ollama: {exc}", "power": self.get_status(cfg)}

    def sleep(self, cfg: AppConfig, reason: str = "manual sleep") -> dict[str, Any]:
        """Stop Ollama processes cleanly to free RAM and CPU."""
        with self._lock:
            proc = self._proc
            self._proc = None
            self._awake = False
            self._starting = False
            self._last_activity_mono = 0.0
            self._last_event = f"sleeping ({reason})"

        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            for img_name in ("ollama app.exe", "ollama.exe"):
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/IM", img_name],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=flags,
                        timeout=5,
                    )
                except Exception:
                    pass

        return {
            "ok": True,
            "message": f"Ollama turned off ({reason}). Type 'wake up' anytime to turn it back on.",
            "power": self.get_status(cfg),
        }

    def check_idle_shutdown(self, cfg: AppConfig, *, is_busy: bool = False) -> bool:
        """Stop Ollama automatically if on-demand mode is enabled and idle >= timeout."""
        if not cfg.ollama_on_demand or is_busy:
            return False
        timeout_sec = max(60, int(cfg.ollama_idle_timeout_min) * 60)
        with self._lock:
            if not self._awake or self._starting or self._last_activity_mono <= 0:
                return False
            idle_sec = time.monotonic() - self._last_activity_mono
        if idle_sec >= timeout_sec:
            self.sleep(cfg, reason=f"auto-stopped after {cfg.ollama_idle_timeout_min}m idle")
            return True
        return False
