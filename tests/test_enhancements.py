"""Comprehensive unit & Qt UI tests covering all 7 enhancements + bilingual parity."""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core.config_store import ConfigStore
from core.converter import ConversionError, ConversionWorker
from core.device_manager import DeviceStateStore
from core.driver_manager import (
    DRIVER_UPDATE_URL,
    DriverCheckResult,
    discover_local_driver_packages,
    parse_pnputil_enum_drivers,
)
from core.flasher import inspect_fastboot_rom_folder
from core.i18n import I18nManager
from core.log_sanitizer import (
    IncrementalLineDecoder,
    process_log_line,
    sanitize_log_line,
    should_suppress_log_line,
)
from core.models import (
    ConversionConfig,
    ConversionMode,
    DeviceInfo,
    FlashMode,
    PartitionInfo,
    PartitionType,
    RomInfo,
    SuperBuildConfig,
    is_boot_partition,
    is_modem_partition,
    parse_strict_super_size,
)
from core.tool_manager import (
    LPMAKE_BIN,
    PAYLOAD_DUMPER_BIN,
    REQUIRED_PLATFORM_TOOLS_FILES,
    ToolManager,
)
from core.models import IS_WINDOWS

_FAKE_BIN_HEADER = b"MZ" if IS_WINDOWS else b"\x7fELF"
from ui.convert_page import ConvertPage
from ui.flash_page import FlashPage
from ui.widgets import LogConsole


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def _make_sample_rom_info(tmp_path: Path) -> RomInfo:
    dummy_zip = tmp_path / "miui_COROT_OS2.0.zip"
    dummy_zip.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    parts = [
        PartitionInfo("boot", 100 * 1024 * 1024, PartitionType.PHYSICAL),
        PartitionInfo("init_boot", 8 * 1024 * 1024, PartitionType.PHYSICAL),
        PartitionInfo("vendor_boot", 96 * 1024 * 1024, PartitionType.PHYSICAL),
        PartitionInfo("modem", 200 * 1024 * 1024, PartitionType.PHYSICAL),
        PartitionInfo("modemfirmware", 50 * 1024 * 1024, PartitionType.PHYSICAL),
        PartitionInfo("vbmeta", 8192, PartitionType.PHYSICAL),
        PartitionInfo("system", 3 * 1024**3, PartitionType.LOGICAL),
        PartitionInfo("vendor", 1 * 1024**3, PartitionType.LOGICAL),
    ]
    return RomInfo(
        zip_path=dummy_zip,
        zip_size_bytes=2 * 1024**3,
        codename="corot",
        allowed_codenames=["corot"],
        miui_or_hyperos_version="OS2.0.10.0.UMLMIXM",
        android_version="15",
        sdk_level="35",
        partitions=parts,
    )


# ================= REQ #1 & REQ #4: MASTER CHECKBOX, SELECT ALL/NONE & SKIP SYNC =================
def test_partition_matching_helpers_exact_modem_and_boot_only() -> None:
    for p in ("modem", "modem_a", "modem_b", "modemfirmware", "modemfirmware_a", "modem.img"):
        assert is_modem_partition(p) is True
    assert is_modem_partition("modemst1") is False
    assert is_modem_partition("boot") is False

    for p in ("boot", "boot.img", "boot_a", "boot_b", "boot_ab", "BOOT_A"):
        assert is_boot_partition(p) is True
    for non_boot in ("init_boot", "init_boot_a", "vendor_boot", "vendor_boot_b", "vendor_kernel_boot", "bootloader"):
        assert is_boot_partition(non_boot) is False


def test_convert_page_master_header_checkbox_select_all_deselect_all(
    qapp: QApplication, tmp_path: Path
) -> None:
    cfg_store = ConfigStore(tmp_path / "config.json")
    i18n = I18nManager("en")
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=tmp_path / "bin")
    dev_store = DeviceStateStore()

    page = ConvertPage(i18n, cfg_store, tool_mgr, device_store=dev_store)
    rom = _make_sample_rom_info(tmp_path)
    page._on_inspect_ok(rom)

    # Initially all 8 partitions selected -> master header checkbox Checked
    assert page._header_view.check_state == Qt.CheckState.Checked
    assert "8/8" in page._storage_summary_lbl.text()

    # Uncheck 'boot' directly in table -> header becomes PartiallyChecked
    for row in range(page._table.rowCount()):
        item = page._table.item(row, 0)
        if item and item.data(Qt.ItemDataRole.UserRole) == "boot":
            item.setCheckState(Qt.CheckState.Unchecked)
            break
    assert page._selection_map["boot"] is False
    assert page._selection_map["init_boot"] is True
    assert page._selection_map["vendor_boot"] is True
    assert page._header_view.check_state == Qt.CheckState.PartiallyChecked
    assert "7/8" in page._storage_summary_lbl.text()

    # Deselect All button -> 0/8 selected, master Unchecked, totals reset to 0 B
    page._sel_none_btn.click()
    assert page._header_view.check_state == Qt.CheckState.Unchecked
    assert "0/8" in page._storage_summary_lbl.text()
    assert "Physical: 0 B" in page._storage_summary_lbl.text()
    assert "Logical: 0 B" in page._storage_summary_lbl.text()

    # Master header toggle (Unchecked -> Checked) selects all 8/8
    page._header_view.toggled_all.emit(True)
    assert page._header_view.check_state == Qt.CheckState.Checked
    assert "8/8" in page._storage_summary_lbl.text()


# ================= REQ #2: STRICT SUPER SIZE VALIDATION (UI + BACKEND) =================
def test_parse_strict_super_size_rules() -> None:
    assert parse_strict_super_size("9126805504") == 9126805504
    assert parse_strict_super_size("0x220000000") == 9126805504
    assert parse_strict_super_size("0X220000000") == 9126805504

    for invalid in ("", "   ", "0", "0x0", "-1024", "9GB", "100 MB", "abc", "220000000a", "0x", "12.5"):
        with pytest.raises(ValueError):
            parse_strict_super_size(invalid)


def test_convert_page_miflash_super_size_validation_ui_and_backend_guard(
    qapp: QApplication, tmp_path: Path
) -> None:
    cfg_store = ConfigStore(tmp_path / "config.json")
    i18n = I18nManager("en")
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=tmp_path / "bin")
    dev_store = DeviceStateStore()
    page = ConvertPage(i18n, cfg_store, tool_mgr, device_store=dev_store)

    # Hybrid mode -> Start enabled, no invalid state
    assert page._start_btn.isEnabled() is True
    assert not page._super_size_input.property("invalid")

    # Switch to MiFlash super.img mode with empty super size -> Start disabled + red border + inline error
    page._radio_super.setChecked(True)
    assert page._start_btn.isEnabled() is False
    assert page._super_size_input.property("invalid") is True
    assert not page._super_size_err_lbl.isHidden()

    # Invalid value ("9GB" or plain hex without 0x) keeps Start disabled
    page._super_size_input.setText("9GB")
    assert page._start_btn.isEnabled() is False
    assert page._super_size_input.property("invalid") is True

    # Valid 0x hex clears error & re-enables Start
    page._super_size_input.setText("0x220000000")
    assert page._start_btn.isEnabled() is True
    assert page._super_size_input.property("invalid") is False
    assert page._super_size_err_lbl.isHidden()

    # Clear again -> invalid; switching back to Hybrid clears error immediately
    page._super_size_input.setText("")
    assert page._start_btn.isEnabled() is False
    page._radio_hybrid.setChecked(True)
    assert page._start_btn.isEnabled() is True
    assert page._super_size_input.property("invalid") is False
    assert page._super_size_err_lbl.isHidden()

    # Backend ConversionWorker guard rejects missing/invalid super size even if called directly
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / PAYLOAD_DUMPER_BIN).write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)
    (bin_dir / LPMAKE_BIN).write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)
    pt = bin_dir / "platform-tools"
    pt.mkdir(exist_ok=True)
    for f in REQUIRED_PLATFORM_TOOLS_FILES:
        (pt / f).write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)

    rom = _make_sample_rom_info(tmp_path)
    bad_cfg = ConversionConfig(
        rom_info=rom,
        output_dir=tmp_path / "out",
        mode=ConversionMode.MIFLASH_SUPER,
        selected_partitions=["boot", "system"],
        super_config=SuperBuildConfig(super_size_bytes=0, super_size_raw="not-valid"),
        skip_disk_check=True,
    )
    worker = ConversionWorker(bad_cfg, tool_mgr)
    with pytest.raises(ConversionError, match="Invalid super partition size"):
        worker._execute_pipeline()


# ================= REQ #3: VBMETA AVB TOGGLE REMOVED, VENDOR_BOOT PATCH INTACT =================
def test_vbmeta_avb_toggle_removed_and_legacy_manifest_backward_compatible(
    qapp: QApplication, tmp_path: Path
) -> None:
    cfg_store = ConfigStore(tmp_path / "config.json")
    i18n = I18nManager("vi")
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=tmp_path / "bin")
    page = ConvertPage(i18n, cfg_store, tool_mgr)

    assert not hasattr(page, "_avb_chk")
    assert not hasattr(page, "_skip_modem_chk")
    assert not hasattr(page, "_skip_boot_chk")
    assert not hasattr(page, "_patch_vb_chk")
    assert not hasattr(page, "_patch_vb_file_btn")

    # Legacy rom_manifest.json with "disable_avb": true loads cleanly & never injects verity flags
    images = tmp_path / "legacy_rom" / "images"
    images.mkdir(parents=True)
    for name in ("boot", "vbmeta", "vbmeta_system", "system"):
        (images / f"{name}.img").write_bytes(b"\x00" * 16)
    legacy_manifest = {
        "schema_version": 1,
        "codename": "corot",
        "allowed_codenames": ["corot"],
        "conversion_mode": "hybrid_fastbootd",
        "disable_avb": True,
        "physical_partitions": ["boot", "vbmeta", "vbmeta_system"],
        "logical_partitions": ["system"],
    }
    (tmp_path / "legacy_rom" / "rom_manifest.json").write_text(
        json.dumps(legacy_manifest), encoding="utf-8"
    )
    plan = inspect_fastboot_rom_folder(tmp_path / "legacy_rom", flash_mode=FlashMode.UPDATE_KEEP_DATA)
    all_cmds = [" ".join(s.args) for s in plan.steps]
    assert any("flash vbmeta_ab " in c for c in all_cmds)
    assert not any("--disable-verity" in c or "--disable-verification" in c for c in all_cmds)


# ================= REQ #4: BACKEND SKIP MODEM & SKIP BOOT IN EXTRACTION & SCRIPTS =================
def test_converter_skip_modem_and_boot_excludes_extraction_and_scripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / PAYLOAD_DUMPER_BIN).write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)
    pt = bin_dir / "platform-tools"
    pt.mkdir()
    for f in REQUIRED_PLATFORM_TOOLS_FILES:
        (pt / f).write_bytes(_FAKE_BIN_HEADER + b"\x00" * 128)

    cfg_store = ConfigStore(tmp_path / "config.json")
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=bin_dir)
    rom = _make_sample_rom_info(tmp_path)
    out_dir = tmp_path / "out_rom"

    cfg = ConversionConfig(
        rom_info=rom,
        output_dir=out_dir,
        mode=ConversionMode.HYBRID_FASTBOOTD,
        selected_partitions=[p.name for p in rom.partitions],
        skip_modem=True,
        skip_boot=True,
        skip_disk_check=True,
    )
    worker = ConversionWorker(cfg, tool_mgr)
    captured_cmds: list[list[str]] = []

    def fake_run_subprocess(cmd: list[str], on_line=None) -> int:
        captured_cmds.append(cmd)
        # Create only the extracted images requested by -p
        p_idx = cmd.index("-p")
        req_parts = cmd[p_idx + 1].split(",")
        images_dir = out_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        for name in req_parts:
            (images_dir / f"{name}.img").write_bytes(b"\x00" * 16)
        return 0

    monkeypatch.setattr(worker, "_run_subprocess", fake_run_subprocess)
    worker._execute_pipeline()

    assert len(captured_cmds) == 1
    p_arg = captured_cmds[0][captured_cmds[0].index("-p") + 1].split(",")
    assert "modem" not in p_arg
    assert "modemfirmware" not in p_arg
    assert "boot" not in p_arg
    assert "init_boot" in p_arg
    assert "vendor_boot" in p_arg

    bat_all = (out_dir / "flash_all.bat").read_text(encoding="utf-8")
    bat_keep = (out_dir / "flash_all_except_data.bat").read_text(encoding="utf-8")
    for bat in (bat_all, bat_keep):
        assert "flash modem" not in bat
        assert "flash modemfirmware" not in bat
        assert "flash boot" not in bat
        assert "flash init_boot_ab " in bat
        assert "flash vendor_boot_ab " in bat


# ================= REQ #5: SHARED DEVICE STATE PERSISTENCE ACROSS TABS =================
def test_device_state_store_persists_across_flash_page_and_deduplicates_autoread(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_store = ConfigStore(tmp_path / "config.json")
    i18n = I18nManager("en")
    tool_mgr = ToolManager(cfg_store.settings, bin_dir=tmp_path / "bin")
    store = DeviceStateStore()

    sample_dev = DeviceInfo(
        serial="deadbeef",
        connection_mode="fastboot",
        product="corot",
        super_size_bytes=9126805504,
        super_size_raw="0x220000000",
        slot_count=2,
        current_slot="a",
        unlocked=True,
        unlocked_raw="yes",
    )

    flash_page = FlashPage(i18n, tool_mgr, device_store=store)
    store.set_device_info(sample_dev)

    # Switching/syncing FlashPage preserves device info immediately with no re-click
    flash_page.sync_from_device_store()
    assert flash_page._dev_vals["product"].text() == "corot"
    assert flash_page._dev_vals["serial"].text() == "deadbeef"
    assert store.ensure_loaded(None) is False  # Already connected -> no redundant probe!

    # Fresh empty store triggers ensure_loaded once, then deduplicates subsequent calls
    empty_store = DeviceStateStore()
    calls: list[bool] = []

    def fake_refresh(fastboot_exe, silent=False, adb_exe=None):
        calls.append(silent)
        empty_store._has_queried = True
        return True

    monkeypatch.setattr(empty_store, "refresh", fake_refresh)
    assert empty_store.ensure_loaded(None) is True
    assert empty_store.ensure_loaded(None) is False
    assert calls == [True]


# ================= REQ #6: UNKNOWN COMMAND SUPPRESSION & LOG ENCODING SANITIZATION =================
def test_log_sanitizer_filters_unknown_command_and_fixes_garbled_encoding(qapp: QApplication) -> None:
    # Suppresses benign "unknown command" variations
    assert should_suppress_log_line("FAILED (remote: 'unknown command')") is True
    assert should_suppress_log_line("getvar:anti FAILED (remote: 'Unknown Command')") is True
    assert process_log_line("FAILED (remote: 'unknown command')") is None

    # Preserves genuine errors and warnings
    real_errors = [
        "FAILED (remote: 'No such partition.')",
        "FAILED (remote: 'Flashing is not allowed in Lock State')",
        "fastboot: error: cannot load 'boot.img': No such file or directory",
        "Permission denied",
        "Timed out waiting for device",
        "I/O error while reading super.img",
    ]
    for err in real_errors:
        assert should_suppress_log_line(err) is False
        assert process_log_line(err) == err

    # Strips ANSI codes, control chars, carriage return spinner overwrites, and garbage-only lines
    assert sanitize_log_line("\x1b[32mboot.img extracted\x1b[0m\x00") == "boot.img extracted"
    assert sanitize_log_line("boot 25%\rboot 50%\rboot 100%") == "boot 100%"
    assert sanitize_log_line("欽") is None
    assert sanitize_log_line("\ufffd\ufffd") is None
    assert sanitize_log_line("   ⠋  ") is None
    assert sanitize_log_line("\x1b[1A\x1b[J…  ") is None
    assert sanitize_log_line("...") is None
    assert sanitize_log_line("aop_config:100") == "aop_config:100"
    # Keeps legitimate Vietnamese text!
    assert sanitize_log_line("Đã hoàn tất trích xuất 12 phân vùng.") == "Đã hoàn tất trích xuất 12 phân vùng."

    # IncrementalLineDecoder handles UTF-8 split across arbitrary chunk boundaries cleanly
    dec = IncrementalLineDecoder(filter_unknown_command=True)
    full_payload = (
        "Sending 'boot_a' (65536 KB)\r\n"
        "FAILED (remote: 'unknown command')\r\n"
        "Đã ghi thành công phân vùng\n"
        "欽\n"
        "FAILED (remote: 'No such partition')\n"
    ).encode("utf-8")
    # Feed 2 bytes at a time to stress-test multi-byte UTF-8 boundary splitting!
    collected: list[str] = []
    for i in range(0, len(full_payload), 2):
        collected.extend(dec.feed(full_payload[i : i + 2]))
    collected.extend(dec.flush())

    assert collected == [
        "Sending 'boot_a' (65536 KB)",
        "Đã ghi thành công phân vùng",
        "FAILED (remote: 'No such partition')",
    ]

    # LogConsole defense-in-depth gate also filters unknown command & mojibake while Copy/Clear work
    console = LogConsole(I18nManager("en"), "convert.log_section")
    console.append_log("ERROR", "FAILED (remote: 'unknown command')")
    console.append_log("INFO", "欽")
    console.append_log("ERROR", "FAILED (remote: 'Partition size invalid')")
    text = console._editor.toPlainText()
    assert "unknown command" not in text.lower()
    assert "欽" not in text
    assert "Partition size invalid" in text
    console.clear()
    assert console._editor.toPlainText() == ""


# ================= REQ #7: QUALCOMM & MEDIATEK USB DRIVER CHECK & LOCAL DISCOVERY =================
def test_driver_manager_pnputil_parsing_and_local_discovery(tmp_path: Path) -> None:
    assert DRIVER_UPDATE_URL == "https://www.gsmofficial.com/oppo-qcom-mtk-driver/"

    sample_pnputil = """
Microsoft PnP Utility

Published Name:     oem12.inf
Original Name:      qcusbser.inf
Provider Name:      Qualcomm Incorporated
Class Name:         Ports
Class GUID:         {4d36e978-e325-11ce-bfc1-08002be10318}

Published Name:     oem27.inf
Original Name:      usb2ser.inf
Provider Name:      MediaTek Inc.
Class Name:         Ports
Class GUID:         {4d36e978-e325-11ce-bfc1-08002be10318}

Published Name:     oem31.inf
Original Name:      android_winusb.inf
Provider Name:      Google, Inc.
Class Name:         AndroidUsbDeviceClass
"""
    qcom, mtk, google = parse_pnputil_enum_drivers(sample_pnputil)
    assert qcom == ["qcusbser.inf"]
    assert mtk == ["usb2ser.inf"]
    assert google == ["android_winusb.inf"]

    # Empty output -> detects both missing
    q2, m2, g2 = parse_pnputil_enum_drivers("Microsoft PnP Utility\n")
    assert q2 == [] and m2 == [] and g2 == []
    res_missing = DriverCheckResult(qualcomm_installed=False, mediatek_installed=False)
    assert res_missing.all_required_installed is False
    assert len(res_missing.missing_drivers) == 2

    # Local drivers/ discovery
    drv_dir = tmp_path / "drivers"
    (drv_dir / "qcom").mkdir(parents=True)
    inf = drv_dir / "qcom" / "qcusbser.inf"
    inf.write_text("[Version]\nSignature=$Windows NT$\n", encoding="utf-8")
    found_dir, infs, installers = discover_local_driver_packages(drv_dir)
    assert found_dir == drv_dir
    assert infs == [inf]
    assert installers == []


# ================= REQ #8: BILINGUAL LOCALE PARITY (VI & EN) =================
def test_vi_and_en_locales_have_complete_key_parity_and_no_removed_avb_keys() -> None:
    root = Path(__file__).resolve().parent.parent
    vi = json.loads((root / "locales" / "vi.json").read_text(encoding="utf-8"))
    en = json.loads((root / "locales" / "en.json").read_text(encoding="utf-8"))

    def flatten(d: dict, prefix: str = "") -> set[str]:
        keys: set[str] = set()
        for k, v in d.items():
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                keys |= flatten(v, full)
            else:
                assert isinstance(v, str) and v.strip(), f"Empty translation value for {full}"
                keys.add(full)
        return keys

    vi_keys = flatten(vi)
    en_keys = flatten(en)
    assert vi_keys == en_keys, f"Locale key mismatch: only_vi={vi_keys - en_keys}, only_en={en_keys - vi_keys}"
    assert "convert.avb_checkbox" not in vi_keys
    assert "convert.avb_hint" not in vi_keys
    assert "nav.vendor_boot" in vi_keys
    assert "vendor_boot.patch_btn" in vi_keys
    assert "drivers.install_btn" in vi_keys


def test_main_window_tab_switches_device_persistence_and_driver_banner_dismiss(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import config_store as cs_mod
    from ui.main_window import MainWindow

    # Isolate config.json to tmp_path & avoid spawning real background threads during test
    orig_init = cs_mod.ConfigStore.__init__

    def isolated_init(self, config_path=None):
        orig_init(self, config_path=config_path or (tmp_path / "test_config.json"))

    monkeypatch.setattr(cs_mod.ConfigStore, "__init__", isolated_init)
    monkeypatch.setattr(MainWindow, "_run_driver_check", lambda self: None)
    win = MainWindow()
    try:
        # 10 pages: Convert, Flash, Quick Flash & Reboot, ADB Debloater, Scrcpy, Vendor Boot No-AVB, K100 Tool, CMD/Terminal, Tools, Settings
        assert win._stack.count() == 10
        assert len(win._nav_buttons) == len(win.NAV_DEFS)
        from ui.widgets import escape_btn_text

        for idx, (_icon, key) in enumerate(win.NAV_DEFS):
            expected = escape_btn_text(win.i18n.t(key))
            assert win._nav_buttons[idx].text().startswith(expected), (
                f"Nav button {idx} expected prefix {expected!r}, got {win._nav_buttons[idx].text()!r}"
            )

        # Missing drivers banner shows, and once dismissed does not re-show on empty device read
        missing = DriverCheckResult(qualcomm_installed=False, mediatek_installed=False)
        win._on_driver_checked(missing)
        assert not win._driver_banner_wrap.isHidden()

        win._dismiss_driver_banner()
        assert win._driver_banner_wrap.isHidden()
        win._on_device_changed(None)
        assert win._driver_banner_wrap.isHidden()

        # Persisted device state survives switching to Flash ROM tab without resetting or re-querying
        refresh_calls: list[bool] = []
        monkeypatch.setattr(
            win.device_store,
            "refresh",
            lambda fb, silent=False, adb_exe=None: refresh_calls.append(silent) or True,
        )
        dev = DeviceInfo(
            serial="xyz123",
            connection_mode="fastboot",
            product="myron",
            super_size_bytes=9126805504,
            super_size_raw="0x220000000",
            slot_count=2,
            current_slot="a",
            unlocked=True,
            unlocked_raw="yes",
        )
        win.device_store.set_device_info(dev)
        win.switch_page(win.PAGE_FLASH)
        assert win._flash_page._dev_vals["product"].text() == "myron"
        assert refresh_calls == []

        # Switch through Quick Tools, Debloater, Scrcpy, Vendor Boot No-AVB, Tools, Settings, and toggle VI <-> EN cleanly
        win.switch_page(win.PAGE_QUICK_TOOLS)
        win.switch_page(win.PAGE_DEBLOAT)
        win.switch_page(win.PAGE_SCRCPY)
        win.switch_page(win.PAGE_VENDOR_BOOT)
        win.switch_page(win.PAGE_TOOLKIT)
        win.switch_page(win.PAGE_TERMINAL)
        win.switch_page(win.PAGE_TOOLS)
        win.switch_page(win.PAGE_SETTINGS)
        win._set_language("en")
        win._set_language("vi")
    finally:
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_flash_page_rom_folder_drag_and_drop_resolution(qapp: QApplication, tmp_path: Path) -> None:
    from ui.flash_page import resolve_dropped_rom_folder

    rom_dir = tmp_path / "myron_fastboot"
    images_dir = rom_dir / "images"
    images_dir.mkdir(parents=True)
    boot_img = images_dir / "boot.img"
    boot_img.write_bytes(b"\x00" * 16)
    bat_file = rom_dir / "flash_all.bat"
    bat_file.write_text('if /i "%ACTUAL_DEVICE%"=="myron" set "CODENAME_MATCH=1"\n', encoding="utf-8")

    # Dropping the ROM folder directly, its inner images/ folder, flash_all.bat, or an .img resolves to rom_dir
    assert resolve_dropped_rom_folder(rom_dir) == rom_dir
    assert resolve_dropped_rom_folder(images_dir) == rom_dir
    assert resolve_dropped_rom_folder(bat_file) == rom_dir
    assert resolve_dropped_rom_folder(boot_img) == rom_dir

    # Signal loads the ROM folder cleanly in FlashPage
    cfg_store = ConfigStore(tmp_path / "config.json")
    page = FlashPage(I18nManager("vi"), ToolManager(cfg_store.settings, bin_dir=tmp_path / "bin"))
    page._rom_panel.folder_dropped.emit(str(rom_dir))
    assert page._plan is not None
    assert page._plan.codename == "myron"
    assert page._rom_path_input.text() == str(rom_dir)


