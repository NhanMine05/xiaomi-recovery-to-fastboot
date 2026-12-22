"""Unit & Qt UI tests for ADB detection, multi-mode Quick Reboot, and Quick .img Flasher."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from core.config_store import ConfigStore
from core.device_manager import (
    DeviceQueryError,
    DeviceStateStore,
    build_reboot_command,
    parse_adb_devices_long,
)
from core.flasher import (
    FlashPlanError,
    build_quick_flash_commands,
    evaluate_preflight_checks,
    guess_partition_from_filename,
)
from core.i18n import I18nManager
from core.models import (
    ConversionMode,
    DeviceInfo,
    FlashMode,
    FlashPlan,
    RebootTarget,
    SlotTarget,
)
from core.tool_manager import ToolManager
from ui.quick_tools_page import QuickToolsPage


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_parse_adb_devices_long_all_states() -> None:
    sample = """
* daemon not running; starting now at tcp:5037
* daemon started successfully
List of devices attached
8a9c4f21               device product:myron model:25102RKBEC device:myron transport_id:2
12345678               recovery product:corot model:23078PND5G device:corot
abcdef01               unauthorized usb:1-2
fedcba98               sideload
"""
    parsed = parse_adb_devices_long(sample)
    assert len(parsed) == 4
    assert parsed[0]["serial"] == "8a9c4f21"
    assert parsed[0]["state"] == "device"
    assert parsed[0]["device"] == "myron"
    assert parsed[0]["model"] == "25102RKBEC"
    assert parsed[1]["state"] == "recovery"
    assert parsed[2]["state"] == "unauthorized"
    assert parsed[3]["state"] == "sideload"


def test_build_reboot_commands_all_modes_for_adb_and_fastboot(tmp_path: Path) -> None:
    fb_exe = tmp_path / "fastboot.exe"
    adb_exe = tmp_path / "adb.exe"
    fb_exe.write_bytes(b"MZ")
    adb_exe.write_bytes(b"MZ")

    adb_dev = DeviceInfo(
        serial="adb123",
        connection_mode="adb",
        product="myron",
        transport="adb",
        adb_state="device",
    )
    assert build_reboot_command(adb_dev, RebootTarget.SYSTEM, fb_exe, adb_exe) == (
        adb_exe,
        ["-s", "adb123", "reboot"],
    )
    assert build_reboot_command(adb_dev, RebootTarget.BOOTLOADER, fb_exe, adb_exe) == (
        adb_exe,
        ["-s", "adb123", "reboot", "bootloader"],
    )
    assert build_reboot_command(adb_dev, RebootTarget.FASTBOOTD, fb_exe, adb_exe) == (
        adb_exe,
        ["-s", "adb123", "reboot", "fastboot"],
    )
    assert build_reboot_command(adb_dev, RebootTarget.RECOVERY, fb_exe, adb_exe) == (
        adb_exe,
        ["-s", "adb123", "reboot", "recovery"],
    )
    assert build_reboot_command(adb_dev, RebootTarget.EDL, fb_exe, adb_exe) == (
        adb_exe,
        ["-s", "adb123", "reboot", "edl"],
    )

    unauth_dev = DeviceInfo(
        serial="adb123",
        connection_mode="adb_unauthorized",
        transport="adb",
        adb_state="unauthorized",
    )
    with pytest.raises(DeviceQueryError, match="unauthorized"):
        build_reboot_command(unauth_dev, RebootTarget.BOOTLOADER, fb_exe, adb_exe)

    fb_dev = DeviceInfo(
        serial="fb999",
        connection_mode="fastboot",
        product="myron",
        transport="fastboot",
        unlocked=True,
    )
    assert build_reboot_command(fb_dev, RebootTarget.SYSTEM, fb_exe, adb_exe) == (
        fb_exe,
        ["-s", "fb999", "reboot"],
    )
    assert build_reboot_command(fb_dev, RebootTarget.BOOTLOADER, fb_exe, adb_exe) == (
        fb_exe,
        ["-s", "fb999", "reboot", "bootloader"],
    )
    assert build_reboot_command(fb_dev, RebootTarget.FASTBOOTD, fb_exe, adb_exe) == (
        fb_exe,
        ["-s", "fb999", "reboot", "fastboot"],
    )
    assert build_reboot_command(fb_dev, RebootTarget.RECOVERY, fb_exe, adb_exe) == (
        fb_exe,
        ["-s", "fb999", "reboot", "recovery"],
    )
    assert build_reboot_command(fb_dev, RebootTarget.EDL, fb_exe, adb_exe) == (
        fb_exe,
        ["-s", "fb999", "oem", "edl"],
    )


def test_preflight_checks_reject_adb_device_for_fastboot_rom_flash(tmp_path: Path) -> None:
    adb_dev = DeviceInfo(
        serial="adb123",
        connection_mode="adb",
        product="myron",
        transport="adb",
        adb_state="device",
    )
    plan = FlashPlan(
        rom_dir=tmp_path,
        codename="myron",
        allowed_codenames=["myron"],
        conversion_mode=ConversionMode.HYBRID_FASTBOOTD,
        flash_mode=FlashMode.UPDATE_KEEP_DATA,
    )
    assert evaluate_preflight_checks(adb_dev, plan) == (False, False, False)


def test_guess_partition_from_filename_and_build_quick_flash_commands(tmp_path: Path) -> None:
    assert guess_partition_from_filename(Path("vendor_boot_noavb.img")) == "vendor_boot"
    assert guess_partition_from_filename(Path("vendor_boot_avb_bypass.img")) == "vendor_boot"
    assert guess_partition_from_filename(Path("init_boot_magisk_patched.img")) == "init_boot"
    assert guess_partition_from_filename(Path("boot_kernelsu.img")) == "boot"
    assert guess_partition_from_filename(Path("twrp-3.7-myron.img")) == "recovery"
    assert guess_partition_from_filename(Path("vbmeta_system.img")) == "vbmeta_system"
    assert guess_partition_from_filename(Path("super.img")) == "super"

    img = tmp_path / "vendor_boot_noavb.img"
    img.write_bytes(b"\x00" * 64)

    cmds_default = build_quick_flash_commands(
        "vendor_boot", img, SlotTarget.DEFAULT, auto_reboot=False, serial="fb1"
    )
    assert cmds_default == [("Flash vendor_boot", ["-s", "fb1", "flash", "vendor_boot", str(img)])]

    cmds_both = build_quick_flash_commands(
        "vendor_boot_a", img, SlotTarget.BOTH, auto_reboot=True, serial="fb1"
    )
    assert cmds_both == [
        ("Flash vendor_boot_a", ["-s", "fb1", "flash", "vendor_boot_a", str(img)]),
        ("Flash vendor_boot_b", ["-s", "fb1", "flash", "vendor_boot_b", str(img)]),
        ("Reboot system", ["-s", "fb1", "reboot"]),
    ]

    with pytest.raises(FlashPlanError):
        build_quick_flash_commands("bad part; rm", img)

    with pytest.raises(FlashPlanError):
        build_quick_flash_commands("boot", tmp_path / "nonexistent.img")


def test_quick_tools_page_ui_adb_and_fastboot_states(qapp: QApplication, tmp_path: Path) -> None:
    cfg_store = ConfigStore(tmp_path / "config.json")
    i18n = I18nManager("vi")
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=tmp_path / "bin")
    store = DeviceStateStore()

    page = QuickToolsPage(i18n, tool_mgr, device_store=store)
    img = tmp_path / "vendor_boot_noavb.img"
    img.write_bytes(b"\x00" * 128)

    # Disconnected: all reboot buttons and flash button disabled
    assert all(not btn.isEnabled() for btn in page._reboot_buttons.values())
    assert not page._flash_btn.isEnabled()

    # Load .img -> auto-guesses 'vendor_boot'
    page.load_image_file(str(img))
    assert page._part_combo.currentText() == "vendor_boot"
    assert "fastboot flash vendor_boot" in page._preview_val_lbl.text()

    # Connect ADB device -> all 5 reboot buttons enabled, .img flash still blocked with ADB hint
    store.set_device_info(
        DeviceInfo(
            serial="adb123",
            connection_mode="adb",
            product="myron",
            model="25102RKBEC",
            android_version="15",
            transport="adb",
            adb_state="device",
        )
    )
    assert all(btn.isEnabled() for btn in page._reboot_buttons.values())
    assert not page._flash_btn.isEnabled()
    assert not page._flash_warn_banner.isHidden()

    # Switch to Fastboot device -> reboot buttons & .img flash button both enabled!
    store.set_device_info(
        DeviceInfo(
            serial="fb999",
            connection_mode="fastboot",
            product="myron",
            current_slot="a",
            unlocked=True,
            unlocked_raw="yes",
            transport="fastboot",
        )
    )
    assert all(btn.isEnabled() for btn in page._reboot_buttons.values())
    assert page._flash_btn.isEnabled() is True
    assert page._flash_warn_banner.isHidden()
