"""Tests for Windows Startup shortcut management and console-less pythonw safety."""

import sys
from pathlib import Path
from unittest.mock import patch

import uvicorn

from piko.autostart import (
    disable_autostart,
    enable_autostart,
    get_shortcut_path,
    is_autostart_enabled,
)
from piko.dashboard import create_app
from piko.db import ActivityDB
from piko.tracker_service import TrackerService


def test_enable_and_disable_autostart_in_temp_dir(tmp_path: Path) -> None:
    assert is_autostart_enabled(tmp_path) is False
    lnk = enable_autostart(tmp_path)
    assert lnk == get_shortcut_path(tmp_path)
    assert lnk.exists()
    assert is_autostart_enabled(tmp_path) is True

    assert disable_autostart(tmp_path) is True
    assert is_autostart_enabled(tmp_path) is False
    assert disable_autostart(tmp_path) is False


def test_uvicorn_config_safe_when_stdio_is_none(tmp_path: Path) -> None:
    db = ActivityDB(tmp_path / "piko.db")
    svc = TrackerService(db, tmp_path / "sc", tmp_path / "sum")
    app = create_app(svc)
    with patch.object(sys, "stdout", None), patch.object(sys, "stderr", None):
        cfg = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=18769,
            log_level="warning",
            log_config=None,
            use_colors=False,
        )
        assert cfg.port == 18769
    db.close()
