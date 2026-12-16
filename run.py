"""Main entrypoint for Piko AI Desktop Pet."""

from __future__ import annotations

import argparse
import ctypes
import signal
import sys
import webbrowser

from piko.config import DB_PATH, SCREENSHOTS_DIR, SUMMARIES_DIR, ensure_data_dirs
from piko.dashboard import start_dashboard_server
from piko.db import ActivityDB
from piko.pet_ui import PetWindow
from piko.tracker_service import TrackerService
from piko.window_info import enable_dpi_awareness

_SINGLE_INSTANCE_MUTEX = None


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

    enable_dpi_awareness()
    ensure_data_dirs()

    if not args.allow_multiple and not args.headless and not _acquire_single_instance_lock():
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
        return

    pet = PetWindow(service)
    try:
        pet.run()
    finally:
        service.stop()
        db.close()


def threading_wait() -> None:
    import time

    while True:
        time.sleep(1.0)


if __name__ == "__main__":
    sys.exit(main() or 0)
