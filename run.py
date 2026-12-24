"""Main entrypoint for Piko AI Desktop Pet."""

from __future__ import annotations

import argparse
import ctypes
import signal
import sys
import traceback
import webbrowser
from datetime import datetime

from piko.config import DATA_DIR, DB_PATH, SCREENSHOTS_DIR, SUMMARIES_DIR, ensure_data_dirs
from piko.dashboard import start_dashboard_server
from piko.db import ActivityDB
from piko.pet_ui import PetWindow
from piko.tracker_service import TrackerService
from piko.window_info import enable_dpi_awareness

_SINGLE_INSTANCE_MUTEX = None
_LOG_HANDLE = None


def _log_boot(msg: str) -> None:
    """Append a timestamped diagnostic line to data/piko_boot.log."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_file = DATA_DIR / "piko_boot.log"
        if log_file.exists() and log_file.stat().st_size > 512 * 1024:
            log_file.unlink(missing_ok=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except Exception:
        pass


def _ensure_stdio_for_pythonw() -> None:
    """Redirect None stdout/stderr under pythonw.exe so libraries never fail on .isatty()."""
    global _LOG_HANDLE
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_file = DATA_DIR / "piko_boot.log"
        if log_file.exists() and log_file.stat().st_size > 512 * 1024:
            log_file.unlink(missing_ok=True)
        _LOG_HANDLE = open(log_file, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _LOG_HANDLE
        if sys.stderr is None:
            sys.stderr = _LOG_HANDLE
    except Exception:
        pass


def _acquire_single_instance_lock() -> bool:
    """Prevent duplicate desktop pets when auto-start and manual launch overlap."""
    global _SINGLE_INSTANCE_MUTEX
    if sys.platform != "win32":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\PikoAICompanionSingleton")
        if not handle:
            return True
        already_exists = kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
        _SINGLE_INSTANCE_MUTEX = handle
        return not already_exists
    except Exception:
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Piko — Local AI Activity Pet")
    parser.add_argument(
        "--open-dashboard",
        action="store_true",
        help="Open the web companion dashboard on launch",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run tracker + web dashboard without the floating Tkinter pet",
    )
    parser.add_argument(
        "--allow-multiple",
        action="store_true",
        help="Allow launching even if another Piko instance is already active",
    )
    args = parser.parse_args()

    _ensure_stdio_for_pythonw()
    _log_boot(f"launch args={vars(args)} exe={sys.executable}")
    enable_dpi_awareness()
    ensure_data_dirs()

    if not args.allow_multiple and not args.headless and not _acquire_single_instance_lock():
        _log_boot("already running (mutex held); exiting duplicate launch")
        if args.open_dashboard:
            db = ActivityDB(DB_PATH)
            port = db.load_config().dashboard_port
            db.close()
            webbrowser.open(f"http://127.0.0.1:{port}")
        return

    db = ActivityDB(DB_PATH)
    service = TrackerService(db, SCREENSHOTS_DIR, SUMMARIES_DIR)
    service.start()
    port = start_dashboard_server(service)
    _log_boot(f"running dashboard=http://127.0.0.1:{port} headless={args.headless}")

    if args.open_dashboard:
        webbrowser.open(f"http://127.0.0.1:{port}")

    if args.headless:
        print(f"Piko running headless at http://127.0.0.1:{port}")
        try:
            signal.pause() if hasattr(signal, "pause") else threading_wait()
        except KeyboardInterrupt:
            pass
        finally:
            service.stop()
            db.close()
            _log_boot("headless stopped cleanly")
        return

    pet = PetWindow(service)
    try:
        pet.run()
    finally:
        service.stop()
        db.close()
        _log_boot("pet exited cleanly")


def threading_wait() -> None:
    import time

    while True:
        time.sleep(1.0)


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except Exception:
        _log_boot("FATAL:\n" + traceback.format_exc())
        raise
