"""Windows foreground window, idle time, and rule-based activity classification."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass, field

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
    """Snapshot of a desktop window, process cmdline (for browsers), and idle duration."""

    app_name: str
    window_title: str
    idle_sec: float
    cmdline: tuple[str, ...] = field(default_factory=tuple)
    hwnd: int = 0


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


_BROWSER_NAMES = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
    "librewolf.exe",
    "waterfox.exe",
    "zen.exe",
    "tor.exe",
}


def _read_process_info(pid_val: int) -> tuple[str, tuple[str, ...]]:
    """Return process name and (for browsers only) command-line flags."""
    if not pid_val:
        return "Unknown", ()
    try:
        proc = psutil.Process(pid_val)
        name = proc.name()
        cmdline: tuple[str, ...] = ()
        if name.lower() in _BROWSER_NAMES:
            try:
                cmdline = tuple(str(a).lower() for a in proc.cmdline())
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                cmdline = ()
        return name, cmdline
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return "Unknown", ()


def _is_window_cloaked(hwnd: int) -> bool:
    """Return True if DWM marks a window hidden on another virtual desktop or cloaked."""
    try:
        cloaked = wintypes.DWORD(0)
        res = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        return res == 0 and cloaked.value != 0
    except Exception:
        return False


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
        app_name, cmdline = _read_process_info(pid.value)

        return ActiveWindowInfo(
            app_name=app_name,
            window_title=title,
            idle_sec=idle_sec,
            cmdline=cmdline,
            hwnd=int(hwnd),
        )
    except Exception:
        return ActiveWindowInfo(app_name="Unknown", window_title="", idle_sec=idle_sec)


def get_visible_windows() -> list[ActiveWindowInfo]:
    """Enumerate visible, non-minimized, non-cloaked top-level desktop windows."""
    if sys.platform != "win32":
        return []
    windows: list[ActiveWindowInfo] = []
    try:
        user32 = ctypes.windll.user32
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            if _is_window_cloaked(hwnd):
                return True
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            if (rect.right - rect.left) < 80 or (rect.bottom - rect.top) < 60:
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title:
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            app_name, cmdline = _read_process_info(pid.value)
            windows.append(
                ActiveWindowInfo(
                    app_name=app_name,
                    window_title=title,
                    idle_sec=0.0,
                    cmdline=cmdline,
                    hwnd=int(hwnd),
                )
            )
            return True

        user32.EnumWindows(enum_proc(_callback), 0)
    except Exception:
        return []
    return windows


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
