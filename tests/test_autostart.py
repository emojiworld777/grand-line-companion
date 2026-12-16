"""Tests for Windows Startup shortcut management."""

from pathlib import Path

from piko.autostart import (
    disable_autostart,
    enable_autostart,
    get_shortcut_path,
    is_autostart_enabled,
)


def test_enable_and_disable_autostart_in_temp_dir(tmp_path: Path) -> None:
    assert is_autostart_enabled(tmp_path) is False
    lnk = enable_autostart(tmp_path)
    assert lnk == get_shortcut_path(tmp_path)
    assert lnk.exists()
    assert is_autostart_enabled(tmp_path) is True

    assert disable_autostart(tmp_path) is True
    assert is_autostart_enabled(tmp_path) is False
    assert disable_autostart(tmp_path) is False
