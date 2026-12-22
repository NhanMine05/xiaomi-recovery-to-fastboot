"""Unit & Qt UI tests for core/scrcpy_manager.py, ToolManager scrcpy detection, and ui/scrcpy_page.py."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from core.config_store import ConfigStore
from core.device_manager import DeviceStateStore
from core.i18n import I18nManager
from core.models import DeviceInfo, IS_WINDOWS
from core.scrcpy_manager import (
    ScrcpyError,
    ScrcpyOptions,
    build_scrcpy_args,
    format_scrcpy_preview,
)
from core.tool_manager import REQUIRED_SCRCPY_FILES, SCRCPY_BIN, ToolManager
from ui.scrcpy_page import ScrcpyPage

_FAKE_BIN_HEADER = b"MZ" if IS_WINDOWS else b"\x7fELF"


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_build_scrcpy_args_standard_options_and_extra_flags() -> None:
    opts = ScrcpyOptions(
        serial="42256ab7",
        max_size=1280,
        max_fps=60,
        video_bitrate="12M",
        video_codec="h265",
        audio_enabled=False,
        stay_awake=True,
        turn_screen_off=True,
        always_on_top=True,
        show_touches=True,
        fullscreen=True,
        record_path="C:/captures/my video.mp4",
        window_title="myron — Xiaomi Studio",
        extra_args='--window-borderless --crop "1080:1920:0:0"',
    )
    args = build_scrcpy_args(opts)
    assert args == [
        "-s", "42256ab7",
        "-m", "1280",
        "--max-fps=60",
        "-b", "12M",
        "--video-codec=h265",
        "--no-audio",
        "--stay-awake",
        "--turn-screen-off",
        "--always-on-top",
        "--show-touches",
        "--fullscreen",
        "--record=C:/captures/my video.mp4",
        "--window-title=myron — Xiaomi Studio",
        "--window-borderless",
        "--crop",
        "1080:1920:0:0",
    ]
    preview = format_scrcpy_preview(Path("scrcpy.exe"), opts)
    assert '"--record=C:/captures/my video.mp4"' in preview


def test_build_scrcpy_args_read_only_omits_incompatible_control_flags() -> None:
    opts = ScrcpyOptions(
        serial="adb1",
        stay_awake=True,
        turn_screen_off=True,
        show_touches=True,
        read_only=True,
    )
    args = build_scrcpy_args(opts)
    assert "--no-control" in args
    assert "--stay-awake" not in args
    assert "--turn-screen-off" not in args
    assert "--show-touches" not in args


def test_build_scrcpy_args_rejects_unclosed_quote_in_extra_args() -> None:
    opts = ScrcpyOptions(extra_args='--window-title "unterminated')
    with pytest.raises(ScrcpyError):
        build_scrcpy_args(opts)
    preview = format_scrcpy_preview(None, opts)
    assert preview.startswith("!")


def test_tool_manager_detects_scrcpy_in_bin_and_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: None)
    cfg_store = ConfigStore(tmp_path / "config.json")
    bin_dir = tmp_path / "bin"
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=bin_dir)

    statuses = tool_mgr.get_all_statuses()
    assert statuses["scrcpy"].found is False
    assert statuses["scrcpy"].missing_files == list(REQUIRED_SCRCPY_FILES)

    sc_dir = bin_dir / "scrcpy"
    sc_dir.mkdir(parents=True)
    (sc_dir / SCRCPY_BIN).write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)
    (sc_dir / "scrcpy-server").write_bytes(b"PK" + b"\x00" * 64)

    statuses = tool_mgr.get_all_statuses()
    assert statuses["scrcpy"].found is True
    assert statuses["scrcpy"].path == sc_dir
    assert tool_mgr.resolve_scrcpy_exe() == sc_dir / SCRCPY_BIN

    # Custom override pointing directly at scrcpy binary resolves its folder cleanly
    custom_dir = tmp_path / "custom_scrcpy"
    custom_dir.mkdir()
    custom_exe = custom_dir / SCRCPY_BIN
    custom_exe.write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)
    (custom_dir / "scrcpy-server").write_bytes(b"PK" + b"\x00" * 64)
    cfg_store.settings.scrcpy_override = str(custom_exe)

    statuses = tool_mgr.get_all_statuses()
    assert statuses["scrcpy"].found is True
    assert statuses["scrcpy"].is_custom_override is True
    assert statuses["scrcpy"].path == custom_dir


def test_scrcpy_page_ui_states_and_read_only_toggle(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: None)
    cfg_store = ConfigStore(tmp_path / "config.json")
    i18n = I18nManager("vi")
    bin_dir = tmp_path / "bin"
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=bin_dir)
    store = DeviceStateStore()

    page = ScrcpyPage(i18n, tool_mgr, device_store=store)

    # Missing scrcpy + disconnected -> shows Download button, Start disabled
    assert not page._dl_scrcpy_btn.isHidden()
    assert not page._start_btn.isEnabled()

    # Fastboot device -> shows Reboot to System helper button, Start disabled
    store.set_device_info(
        DeviceInfo(serial="fb1", connection_mode="fastboot", product="myron", transport="fastboot")
    )
    assert not page._reboot_sys_btn.isHidden()
    assert not page._start_btn.isEnabled()

    # Unauthorized ADB device -> shows warning banner, Start disabled
    store.set_device_info(
        DeviceInfo(
            serial="adb1",
            connection_mode="adb",
            transport="adb",
            adb_state="unauthorized",
        )
    )
    assert not page._notice_banner.isHidden()
    assert not page._start_btn.isEnabled()

    # Authorized ADB device without scrcpy -> still disabled until binary exists
    store.set_device_info(
        DeviceInfo(
            serial="adb1",
            connection_mode="adb",
            product="myron",
            model="25102RKBEC",
            android_version="16",
            transport="adb",
            adb_state="device",
        )
    )
    assert page._notice_banner.isHidden()
    assert not page._start_btn.isEnabled()

    # Install fake scrcpy in ./bin/scrcpy -> Download button hides, Start enables!
    sc_dir = bin_dir / "scrcpy"
    sc_dir.mkdir(parents=True)
    (sc_dir / SCRCPY_BIN).write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)
    (sc_dir / "scrcpy-server").write_bytes(b"PK" + b"\x00" * 64)
    page.refresh_tool_status()

    assert page._dl_scrcpy_btn.isHidden()
    assert page._start_btn.isEnabled()
    assert "-s adb1" in page._preview_val.text()

    # Read-only toggle disables control-only checkboxes and adds --no-control to preview
    page._chk_read_only.setChecked(True)
    assert not page._chk_stay_awake.isEnabled()
    assert not page._chk_screen_off.isEnabled()
    assert not page._chk_show_touches.isEnabled()
    assert "--no-control" in page._preview_val.text()
    assert "--stay-awake" not in page._preview_val.text()
