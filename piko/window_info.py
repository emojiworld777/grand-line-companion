"""Windows foreground window, idle time, and rule-based activity classification."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass

import psutil

CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "coding",
        (
            "code.exe",
            "cursor.exe",
            "pycharm",
            "webstorm",
            "idea64",
            "windsurf",
            "antigravity",
            "devenv.exe",
            "windowsterminal.exe",
            "powershell.exe",
            "pwsh.exe",
            "cmd.exe",
            "git",
            "github",
            "gitlab",
            "stackoverflow",
            "localhost:",
            "127.0.0.1",
            "visual studio",
        ),
    ),
    (
        "study",
        (
            "obsidian",
            "notion",
            "onenote",
            "anki",
            "zotero",
            "acrobat",
            "sumatrapdf",
            "foxit",
            "word",
            "winword.exe",
            "excel.exe",
            "powerpnt.exe",
            "docs.google",
            "coursera",
            "edx",
            "udemy",
            "arxiv",
            "scholar",
            "wikipedia",
            "lecture",
            "pdf",
        ),
    ),
    (
        "design",
        (
            "figma",
            "blender",
            "photoshop",
            "illustrator",
            "canva",
            "gimp",
            "inkscape",
        ),
    ),
    (
        "communication",
        (
            "slack",
            "discord",
            "teams",
            "zoom",
            "whatsapp",
            "telegram",
            "gmail",
            "outlook",
            "mail",
            "meet.google",
        ),
    ),
    (
        "entertainment",
        (
            "youtube",
            "netflix",
            "primevideo",
            "hotstar",
            "twitch",
            "spotify",
            "vlc.exe",
            "steam",
            "epicgames",
            "reddit",
            "instagram",
            "x.com",
            "twitter",
            "tiktok",
            "shorts",
            "reels",
        ),
    ),
    (
        "browsing",
        (
            "chrome.exe",
            "msedge.exe",
            "firefox.exe",
            "brave.exe",
            "opera.exe",
            "arc.exe",
        ),
    ),
]


@dataclass
class ActiveWindowInfo:
    """Snapshot of the currently focused desktop window and user idle duration."""

    app_name: str
    window_title: str
    idle_sec: float


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness on Windows for sharp screenshots and UI."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_idle_seconds() -> float:
    """Return seconds elapsed since the last keyboard or mouse input."""
    if sys.platform != "win32":
        return 0.0
    try:
        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        tick_now = ctypes.windll.kernel32.GetTickCount()
        elapsed_ms = (tick_now - lii.dwTime) & 0xFFFFFFFF
        return elapsed_ms / 1000.0
    except Exception:
        return 0.0


def get_active_window() -> ActiveWindowInfo:
    """Return the active foreground process name, window title, and idle time."""
    idle_sec = get_idle_seconds()
    if sys.platform != "win32":
        return ActiveWindowInfo(app_name="Desktop", window_title="", idle_sec=idle_sec)

    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ActiveWindowInfo(app_name="Desktop", window_title="", idle_sec=idle_sec)

        length = user32.GetWindowTextLengthW(hwnd)
        title_buf = ctypes.create_unicode_buffer(max(1, length + 1))
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value.strip()

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app_name = "Unknown"
        if pid.value:
            try:
                app_name = psutil.Process(pid.value).name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                app_name = "Unknown"

        return ActiveWindowInfo(app_name=app_name, window_title=title, idle_sec=idle_sec)
    except Exception:
        return ActiveWindowInfo(app_name="Unknown", window_title="", idle_sec=idle_sec)


def classify_activity(app_name: str, window_title: str) -> str:
    """Classify app and window title into an activity category."""
    haystack = f"{app_name} {window_title}".lower()
    # Check specific content clues in title before generic browser fallback
    for category, tokens in CATEGORY_RULES:
        if category == "browsing":
            continue
        if any(tok in haystack for tok in tokens):
            return category
    for tok in CATEGORY_RULES[-1][1]:
        if tok in haystack:
            return "browsing"
    if "explorer.exe" in haystack:
        return "system"
    return "other"
