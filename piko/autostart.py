"""Windows Startup folder shortcut management for automatic Piko launch on login."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .config import BASE_DIR

SHORTCUT_NAME = "PikoAICompanion.lnk"


def get_startup_dir() -> Path:
    """Return the current user's Windows Startup Programs folder."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def get_shortcut_path(startup_dir: Path | None = None) -> Path:
    """Return full path to Piko's Windows Startup .lnk shortcut."""
    return (startup_dir or get_startup_dir()) / SHORTCUT_NAME


def is_autostart_enabled(startup_dir: Path | None = None) -> bool:
    """Return True if Piko's Windows Startup shortcut exists."""
    try:
        return get_shortcut_path(startup_dir).exists()
    except OSError:
        return False


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def enable_autostart(startup_dir: Path | None = None) -> Path:
    """Create a Windows Startup shortcut launching Piko quietly via pythonw.exe."""
    if sys.platform != "win32":
        raise RuntimeError("Windows auto-startup is only supported on Windows.")

    target_dir = startup_dir or get_startup_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    lnk_path = get_shortcut_path(target_dir)

    py_exe = Path(sys.executable)
    pythonw = py_exe.with_name("pythonw.exe")
    runner_exe = pythonw if pythonw.exists() else py_exe
    run_script = BASE_DIR / "run.py"

    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut({_ps_quote(str(lnk_path))}); "
        f"$sc.TargetPath = {_ps_quote(str(runner_exe))}; "
        f"$sc.Arguments = {_ps_quote(chr(34) + str(run_script) + chr(34))}; "
        f"$sc.WorkingDirectory = {_ps_quote(str(BASE_DIR))}; "
        "$sc.Description = 'Piko AI Companion'; "
        "$sc.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=True,
        capture_output=True,
        text=True,
    )
    return lnk_path


def disable_autostart(startup_dir: Path | None = None) -> bool:
    """Remove Piko's Windows Startup shortcut if present."""
    lnk_path = get_shortcut_path(startup_dir)
    if lnk_path.exists():
        lnk_path.unlink()
        return True
    return False
