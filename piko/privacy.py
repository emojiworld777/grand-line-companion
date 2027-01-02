"""Privacy blocklist checking and screenshot retention cleanup."""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from .config import AppConfig
from .db import ActivityDB
from .window_info import ActiveWindowInfo

# Cache UI Automation Incognito checks briefly per (hwnd, title) to keep 5s ticks snappy
_UIA_CACHE: dict[tuple[int, str], tuple[float, bool]] = {}
_UIA_TTL_SEC = 2.0

_UIA_BUTTON_SCRIPT = r"""
$ptr = [IntPtr]__HWND__
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
try {
  $el = [System.Windows.Automation.AutomationElement]::FromHandle($ptr)
  if ($null -eq $el) { Write-Output 'NO'; exit 0 }
  $wname = $el.Current.Name
  if ($wname -match '(?i)(incognito|inprivate|private browsing|private window|new private tab|\(private\)|\[private\])') {
    Write-Output 'YES'; exit 0
  }
  $btnCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button
  )
  $btns = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)
  foreach ($b in $btns) {
    $bn = ($b.Current.Name | Out-String).Trim()
    if ($bn -match '^(?i)(incognito|inprivate|private|you''?ve gone incognito|close incognito|incognito \(.*\)|private browsing|private window)$' -or
        $bn -match '(?i)(incognito window|inprivate browsing|private window indicator|you are incognito)') {
      Write-Output 'YES'; exit 0
    }
  }
  Write-Output 'NO'
} catch {
  Write-Output 'NO'
}
"""


def detect_incognito_via_uia(hwnd: int, app_name: str, window_title: str = "") -> bool:
    """Use Windows UI Automation to detect Incognito/InPrivate/Private toolbar badges even when Win32 titles omit them."""
    if sys.platform != "win32" or not hwnd:
        return False
    if (app_name or "").strip().lower() not in BROWSER_PROCESSES:
        return False
    key = (int(hwnd), window_title or "")
    now_m = time.monotonic()
    cached = _UIA_CACHE.get(key)
    if cached and (now_m - cached[0]) < _UIA_TTL_SEC:
        return cached[1]
    result = False
    try:
        script = _UIA_BUTTON_SCRIPT.replace("__HWND__", str(int(hwnd)))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=flags,
        )
        result = proc.stdout.strip().endswith("YES")
    except Exception:
        result = False
    if len(_UIA_CACHE) > 64:
        _UIA_CACHE.clear()
    _UIA_CACHE[key] = (now_m, result)
    return result

INCOGNITO_TITLE_MARKERS = (
    "incognito",
    "inprivate",
    "private browsing",
    "private window",
    "new private tab",
    "(private)",
    "[private]",
    "private with tor",
    "tor browser",
    "fire window",
)

INCOGNITO_CMDLINE_FLAGS = (
    "--incognito",
    "-inprivate",
    "--inprivate",
    "--private-window",
    "-private-window",
)

BROWSER_PROCESSES = {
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

REMOTE_SESSION_PROCESSES = {
    "mstsc.exe",
    "anydesk.exe",
    "teamviewer.exe",
    "rustdesk.exe",
    "vncviewer.exe",
}


def is_remote_session_window(app_name: str, window_title: str) -> bool:
    """Return True when a remote-desktop viewer window is open/visible."""
    app_l = (app_name or "").strip().lower()
    title_l = (window_title or "").strip().lower()
    if app_l in REMOTE_SESSION_PROCESSES:
        return True
    if "remote desktop connection" in title_l or "chrome remote desktop" in title_l:
        return True
    return False


def is_incognito_window(
    app_name: str,
    window_title: str,
    cmdline: tuple[str, ...] | list[str] = (),
) -> bool:
    """Return True when a browser window is running in Incognito / InPrivate / Private mode."""
    app_l = (app_name or "").strip().lower()
    title_l = (window_title or "").strip().lower()

    if app_l == "tor.exe":
        return True
    if any(marker in title_l for marker in INCOGNITO_TITLE_MARKERS):
        return True
    if app_l in BROWSER_PROCESSES and cmdline:
        cmd_l = " ".join(str(x).lower() for x in cmdline)
        if any(flag in cmd_l for flag in INCOGNITO_CMDLINE_FLAGS):
            return True
    return False


def is_private_context(app_name: str, window_title: str, cfg: AppConfig) -> bool:
    """Return True if the active app or window title matches the privacy blocklist."""
    app_l = (app_name or "").strip().lower()
    title_l = (window_title or "").strip().lower()

    for proc in cfg.privacy_processes:
        proc_l = proc.strip().lower()
        if proc_l and (app_l == proc_l or proc_l in app_l):
            return True

    for kw in cfg.privacy_keywords:
        kw_l = kw.strip().lower()
        if kw_l and (kw_l in title_l or kw_l in app_l):
            return True

    return False


def find_active_privacy_reason(
    foreground: ActiveWindowInfo,
    visible_windows: list[ActiveWindowInfo],
    cfg: AppConfig,
) -> str | None:
    """Return a non-empty reason string if foreground or any visible window requires stopping capture."""
    if cfg.incognito_auto_stop and is_incognito_window(
        foreground.app_name, foreground.window_title, foreground.cmdline
    ):
        return "Incognito / Private browser window active — screenshots stopped"

    if is_private_context(foreground.app_name, foreground.window_title, cfg):
        return "Privacy blocklist matched — screenshots stopped"

    if is_remote_session_window(foreground.app_name, foreground.window_title):
        return "Remote desktop session active — screenshots stopped"

    if cfg.incognito_auto_stop and detect_incognito_via_uia(
        foreground.hwnd, foreground.app_name, foreground.window_title
    ):
        return "Incognito / Private browser badge detected — screenshots stopped"

    checked_hwnds = {foreground.hwnd} if foreground.hwnd else set()
    for win in visible_windows:
        if cfg.incognito_auto_stop and is_incognito_window(
            win.app_name, win.window_title, win.cmdline
        ):
            return "Visible Incognito / Private window on screen — screenshots stopped"
        if is_private_context(win.app_name, win.window_title, cfg):
            return "Visible privacy-blocked window on screen — screenshots stopped"
        if is_remote_session_window(win.app_name, win.window_title):
            return "Visible remote desktop session on screen — screenshots stopped"
        if (
            cfg.incognito_auto_stop
            and win.hwnd
            and win.hwnd not in checked_hwnds
            and detect_incognito_via_uia(win.hwnd, win.app_name, win.window_title)
        ):
            checked_hwnds.add(win.hwnd)
            return "Visible Incognito / Private browser badge on screen — screenshots stopped"

    return None


def delete_screenshots_for_day(
    db: ActivityDB, screenshots_root: Path, day: str
) -> dict[str, int]:
    """Delete raw screenshot files for a day while preserving text summaries."""
    keyframes = db.get_keyframes_for_day(day, include_deleted=False)
    deleted_ids: list[int] = []
    files_removed = 0
    bytes_freed = 0

    for kf in keyframes:
        fp = Path(kf["file_path"])
        if fp.exists() and fp.is_file():
            try:
                bytes_freed += fp.stat().st_size
                fp.unlink()
                files_removed += 1
            except OSError:
                continue
        deleted_ids.append(int(kf["id"]))

    db.mark_keyframes_deleted(deleted_ids)

    day_dir = Path(screenshots_root) / day
    if day_dir.exists() and day_dir.is_dir():
        try:
            shutil.rmtree(day_dir, ignore_errors=True)
        except OSError:
            pass

    return {"files_removed": files_removed, "bytes_freed": bytes_freed}


def enforce_retention(
    db: ActivityDB, screenshots_root: Path, cfg: AppConfig, now: datetime | None = None
) -> dict[str, int]:
    """Enforce retention age limits and max disk cap across screenshot folders."""
    now = now or datetime.now()
    files_removed = 0
    bytes_freed = 0

    if not Path(screenshots_root).exists():
        return {"files_removed": 0, "bytes_freed": 0}

    max_age_days = 7 if cfg.retention_mode == "keep_7d" else 1
    cutoff_day = (now - timedelta(days=max_age_days)).strftime("%Y-%m-%d")

    for sub in sorted(Path(screenshots_root).iterdir()):
        if not sub.is_dir():
            continue
        day_name = sub.name
        if day_name < cutoff_day:
            res = delete_screenshots_for_day(db, screenshots_root, day_name)
            files_removed += res["files_removed"]
            bytes_freed += res["bytes_freed"]

    # Enforce hard max_storage_mb cap oldest-first while keeping SQLite synced
    max_bytes = cfg.max_storage_mb * 1024 * 1024
    usage = db.get_storage_usage()
    current_bytes = usage["bytes"]
    while current_bytes > max_bytes:
        batch = db.get_oldest_active_keyframes(limit=100)
        if not batch:
            break
        pruned_ids: list[int] = []
        for kf in batch:
            if current_bytes <= max_bytes:
                break
            fp = Path(kf["file_path"])
            sz = int(kf["file_size_bytes"])
            if fp.exists() and fp.is_file():
                try:
                    sz = fp.stat().st_size
                    fp.unlink()
                    files_removed += 1
                    bytes_freed += sz
                except OSError:
                    continue
            current_bytes = max(0, current_bytes - sz)
            pruned_ids.append(int(kf["id"]))
        db.mark_keyframes_deleted(pruned_ids)
        if not pruned_ids:
            break

    return {"files_removed": files_removed, "bytes_freed": bytes_freed}
