"""Unit & Qt UI tests for core/debloater.py and ui/debloat_page.py (ADB Xiaomi Debloater)."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core.config_store import ConfigStore
from core.debloater import (
    AppCategory,
    KNOWN_PACKAGES,
    build_app_inventory,
    classify_package,
    parse_pm_list_packages,
)
from core.device_manager import DeviceStateStore
from core.i18n import I18nManager
from core.models import DeviceInfo
from core.tool_manager import ToolManager
from ui.debloat_page import DebloatPage


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_parse_pm_list_packages_standard_and_path_formats() -> None:
    raw = """
package:com.miui.msa.global
package:com.miui.analytics
package:/system/app/MiBrowser/MiBrowser.apk=com.mi.globalbrowser
package:com.miui.analytics
"""
    assert parse_pm_list_packages(raw) == [
        "com.mi.globalbrowser",
        "com.miui.analytics",
        "com.miui.msa.global",
    ]


def test_critical_bootloop_packages_are_never_marked_safe_bloat() -> None:
    must_be_critical = (
        "android",
        "com.android.systemui",
        "com.android.settings",
        "com.miui.home",
        "com.miui.securitycenter",
        "com.miui.securitycore",
        "com.xiaomi.finddevice",
        "com.xiaomi.account",
        "com.miui.powerkeeper",
    )
    for pkg in must_be_critical:
        assert pkg in KNOWN_PACKAGES
        assert KNOWN_PACKAGES[pkg][2] == AppCategory.CRITICAL

    safe_samples = (
        "com.miui.msa.global",
        "com.miui.analytics",
        "com.miui.daemon",
        "com.facebook.services",
        "com.xiaomi.mipicks",
    )
    for pkg in safe_samples:
        assert KNOWN_PACKAGES[pkg][2] == AppCategory.SAFE_BLOAT


def test_build_app_inventory_classifies_and_sorts_installed_and_restorable() -> None:
    sys_installed = [
        "com.android.systemui",
        "com.miui.securitycenter",
        "com.miui.msa.global",
        "com.miui.notes",
        "com.vendor.unknown_sys",
    ]
    user_installed = ["com.spotify.music", "com.facebook.services"]
    all_sys_u = sys_installed + ["com.miui.analytics"]  # com.miui.analytics was uninstalled earlier!

    inventory = build_app_inventory(sys_installed, user_installed, all_sys_u)
    by_pkg = {a.package_name: a for a in inventory}

    assert by_pkg["com.miui.msa.global"].category == AppCategory.SAFE_BLOAT
    assert by_pkg["com.facebook.services"].category == AppCategory.SAFE_BLOAT
    assert by_pkg["com.miui.notes"].category == AppCategory.OPTIONAL_MIUI
    assert by_pkg["com.spotify.music"].category == AppCategory.USER_APP
    assert by_pkg["com.vendor.unknown_sys"].category == AppCategory.SYSTEM_OTHER
    assert by_pkg["com.miui.securitycenter"].category == AppCategory.CRITICAL
    assert by_pkg["com.miui.analytics"].is_uninstalled is True

    # Safe bloat appears first; uninstalled restorable appears last
    assert inventory[0].category == AppCategory.SAFE_BLOAT
    assert inventory[-1].package_name == "com.miui.analytics"
    assert inventory[-1].is_uninstalled is True


def test_debloat_page_ui_auto_select_critical_guard_and_restore_mode(
    qapp: QApplication, tmp_path: Path
) -> None:
    cfg_store = ConfigStore(tmp_path / "config.json")
    i18n = I18nManager("vi")
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=tmp_path / "bin")
    store = DeviceStateStore()

    page = DebloatPage(i18n, tool_mgr, device_store=store)

    # Disconnected -> Scan & Auto-Debloat disabled
    assert not page._scan_btn.isEnabled()
    assert not page._auto_debloat_btn.isEnabled()

    # Fastboot device -> shows Reboot to System helper button, Scan disabled
    store.set_device_info(
        DeviceInfo(serial="fb1", connection_mode="fastboot", product="myron", transport="fastboot")
    )
    assert not page._reboot_sys_btn.isHidden()
    assert not page._scan_btn.isEnabled()

    # Authorized ADB device -> Scan enabled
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
    assert page._reboot_sys_btn.isHidden()
    assert page._scan_btn.isEnabled()

    # Feed scanned packages
    apps = build_app_inventory(
        system_installed=[
            "com.miui.msa.global",
            "com.miui.daemon",
            "com.miui.notes",
            "com.miui.securitycenter",
            "com.android.systemui",
        ],
        user_installed=["com.spotify.music"],
        all_including_uninstalled=[
            "com.miui.msa.global",
            "com.miui.daemon",
            "com.miui.notes",
            "com.miui.securitycenter",
            "com.android.systemui",
            "com.miui.analytics",
        ],
    )
    page._on_scan_ok(apps)

    # Auto-debloat button enabled since 2 safe bloat apps were detected
    assert page._auto_debloat_btn.isEnabled()

    # Clicking "Select Safe Bloat" checks ONLY safe bloat packages (zero critical!)
    page._select_safe_bloat_only()
    assert page._selected_pkgs["com.miui.msa.global"] is True
    assert page._selected_pkgs["com.miui.daemon"] is True
    assert page._selected_pkgs["com.miui.notes"] is False
    assert page._selected_pkgs["com.miui.securitycenter"] is False
    assert page._uninstall_btn.isEnabled()

    # Switch back to "all" and click Select All -> NEVER auto-checks CRITICAL packages!
    page._set_filter_mode("all")
    page._set_visible_checked(True)
    assert page._selected_pkgs["com.miui.msa.global"] is True
    assert page._selected_pkgs["com.spotify.music"] is True
    assert page._selected_pkgs["com.miui.securitycenter"] is False
    assert page._selected_pkgs["com.android.systemui"] is False
    assert page._header_view.check_state == Qt.CheckState.Checked

    # Search filter hides non-matching rows
    page._search_input.setText("spotify")
    visible_pkgs = [
        page._apps[r].package_name
        for r in range(page._table.rowCount())
        if not page._table.isRowHidden(r)
    ]
    assert visible_pkgs == ["com.spotify.music"]
    page._search_input.setText("")

    # Switch to Uninstalled / Restore tab -> Uninstall button hidden, Restore button shown!
    page._set_filter_mode("uninstalled")
    assert page._uninstall_btn.isHidden()
    assert not page._restore_btn.isHidden()
    page._set_visible_checked(True)
    assert page._selected_pkgs["com.miui.analytics"] is True
    assert page._restore_btn.isEnabled()


def test_uninstall_and_restore_adb_commands_and_pkg_validation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import core.debloater as debloater

    recorded: list[tuple[str, list[str]]] = []

    def fake_run_adb(adb_exe: Path, serial: str, args, timeout: float = 20.0):
        recorded.append((serial, list(args)))
        if "uninstall" in args:
            return 0, "Success\n"
        return 0, f"Package {args[-1]} installed for user: 0\n"

    monkeypatch.setattr(debloater, "_run_adb", fake_run_adb)
    adb_exe = tmp_path / "adb.exe"

    ok, detail = debloater.uninstall_package_for_user0(adb_exe, "ser1", "com.miui.msa.global")
    assert ok is True
    assert "Success" in detail
    assert recorded[-1] == ("ser1", ["shell", "pm", "uninstall", "--user", "0", "com.miui.msa.global"])

    ok, detail = debloater.restore_package_existing(adb_exe, "ser1", "com.miui.msa.global")
    assert ok is True
    assert recorded[-1] == (
        "ser1",
        ["shell", "cmd", "package", "install-existing", "--user", "0", "com.miui.msa.global"],
    )

    # Injection / invalid package name must be rejected before invoking adb
    ok_bad, _ = debloater.uninstall_package_for_user0(adb_exe, "ser1", "com.foo; rm -rf /")
    assert ok_bad is False
    assert len(recorded) == 2


def test_debloat_worker_handles_timeout_gracefully_and_continues(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import subprocess
    import core.debloater as debloater

    def fake_run_adb(adb_exe: Path, serial: str, args, timeout: float = 45.0, cancel_event=None):
        pkg = args[-1]
        if pkg == "cn.wps.xiaomi.abroad.lite":
            raise subprocess.TimeoutExpired(cmd=["adb"], timeout=timeout)
        return 0, "Success\n"

    monkeypatch.setattr(debloater, "_run_adb", fake_run_adb)
    worker = debloater.AdbDebloatWorker(
        tmp_path / "adb.exe",
        "42256ab7",
        ["cn.wps.xiaomi.abroad.lite", "com.miui.msa.global"],
        action="uninstall",
    )
    summaries: list[tuple[int, int, str]] = []
    logs: list[tuple[str, str]] = []
    worker.finished_summary.connect(lambda ok, fail, act: summaries.append((ok, fail, act)))
    worker.log_message.connect(lambda lvl, msg: logs.append((lvl, msg)))

    # Execute synchronously in test thread (exercises full try/except/finally without crashing)
    worker.run()
    assert summaries == [(1, 1, "uninstall")]
    assert any("Timed out" in msg and lvl == "ERROR" for lvl, msg in logs)
    assert any("com.miui.msa.global" in msg and lvl == "OK" for lvl, msg in logs)


def test_debloat_worker_stops_immediately_on_adb_disconnect(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import core.debloater as debloater

    called: list[str] = []

    def fake_run_adb(adb_exe: Path, serial: str, args, timeout: float = 45.0, cancel_event=None):
        called.append(args[-1])
        return 1, "adb.exe: device '42256ab7' not found\n"

    monkeypatch.setattr(debloater, "_run_adb", fake_run_adb)
    worker = debloater.AdbDebloatWorker(
        tmp_path / "adb.exe",
        "42256ab7",
        ["com.miui.msa.global", "com.miui.daemon", "com.miui.analytics"],
        action="uninstall",
    )
    summaries: list[tuple[int, int, str]] = []
    worker.finished_summary.connect(lambda ok, fail, act: summaries.append((ok, fail, act)))
    worker.run()
    assert called == ["com.miui.msa.global"]
    assert summaries == [(0, 1, "uninstall")]


def test_run_adb_real_subprocess_timeout_returns_clean_error_no_exception(tmp_path: Path) -> None:
    import sys
    import core.debloater as debloater

    rc, out = debloater._run_adb(
        Path(sys.executable),
        "",
        ["-c", "import time; time.sleep(5)"],
        timeout=0.6,
    )
    assert rc == -1
    assert "Timed out" in out
