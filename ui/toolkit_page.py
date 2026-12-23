"""Complete K100ProMax_Tool_1.31_VI workstation tab inside Xiaomi Recovery-to-Fastboot Studio.

Consolidates all 17 main menu operations, all [15] submenu utilities, CVE-2026-98260 /
CVE-2026-64560 root workflows, extensible device unlock dropdown, manual command console,
red-exclamation rescue guide, and self-test into one organized tab.
"""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.device_manager import DeviceStateStore
from core.i18n import I18nManager
from core.k100_toolkit import (
    AUTHOR_INFO,
    DEFAULT_K100_ROOT,
    K100DeviceStatus,
    MANUAL_COMMAND_PRESETS,
    REDBANG_GUIDE_TEXT,
    REMOTE_SUPPORT_TEXT,
    TOOL_VERSION_LABEL,
    ToolkitWorker,
    UnlockProfile,
    UnlockProfileStore,
    _timestamp,
    backup_partitions,
    capture_logcat_snapshot,
    capture_screenshot_png,
    collect_crash_bundle,
    collect_files,
    detect_k100_device,
    detect_root_manager,
    find_su_binary,
    fix_ksu_allow_shell,
    get_default_k100_root,
    get_k100_work_dir,
    get_root_mode,
    install_apk_file,
    install_ksu_apk,
    install_module_zip,
    is_dangerous_manual_command,
    launch_k100_scrcpy,
    normalize_k100_root,
    ota_set_enabled,
    ota_status,
    record_screen_mp4,
    release_k100_processes,
    repair_adb_daemon,
    run_f10_unlock_only,
    run_f12_or_f13_init_boot,
    run_f1_auto,
    run_f1_key,
    run_f2_fake_lock_keep_data,
    run_f3_fake_lock_and_unlock,
    run_f4_fbflash_fake_wipe,
    run_f5_remove_fakelock,
    run_getroot_auto,
    run_manual_command,
    run_root_64560,
    run_root_98260,
    run_selftest,
    set_root_mode,
    unlock_adb_install_restrictions,
    wifi_adb_disconnect,
    wifi_adb_pair_and_connect,
    wifi_adb_tcpip,
    wifi_adb_usb,
)
from core.models import DeviceInfo, IS_WINDOWS, get_app_root
from core.tool_manager import ToolManager
from ui.theme import TOKENS as T
from ui.widgets import LogConsole


def _scroll_wrap(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(inner)
    return area


def _make_panel(title: str, subtitle: str = "") -> Tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setProperty("panel", True)
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(8)
    t = QLabel(title)
    t.setProperty("role", "sectionTitle")
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setWordWrap(True)
        s.setStyleSheet(f"color: {T.text_secondary}; font-size: 12px;")
        lay.addWidget(s)
    return frame, lay


class ToolkitPage(QWidget):
    """Single-tab integration of 100% of K100ProMax_Tool_1.31_VI."""

    def __init__(
        self,
        i18n: I18nManager,
        tool_manager: ToolManager,
        device_store: DeviceStateStore,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.tool_manager = tool_manager
        self.device_store = device_store
        self.profile_store = UnlockProfileStore()
        self._worker: Optional[ToolkitWorker] = None
        self._active_device: Optional[DeviceInfo] = None
        self._k100_status: Optional[K100DeviceStatus] = None
        self._detect_pending: bool = False

        self._build_ui()
        self._reload_device_combo()
        self._refresh_rootmode_label()

    # =================================================================
    # UI Construction
    # =================================================================
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # ---- Top Status & Extensible Device Selector ----
        hdr, hl = _make_panel(
            f"K100 Pro / Pro Max Studio v{TOOL_VERSION_LABEL} ({AUTHOR_INFO})",
        )
        # Live status grid
        self._status_lbl = QLabel(
            "Thiết bị: (Chưa quét)   |   Dòng máy: -   |   Phiên bản: -   |   su: -   |   Khóa: -   |   Root mode: 98260"
        )
        self._status_lbl.setWordWrap(True)
        self._status_lbl.setStyleSheet(f"color: {T.accent}; font-weight: 600; font-size: 12px;")
        hl.addWidget(self._status_lbl)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        grid.addWidget(QLabel("Thiết bị Unlock:"), 0, 0)
        self._device_combo = QComboBox()
        self._device_combo.currentIndexChanged.connect(self._on_device_changed)
        grid.addWidget(self._device_combo, 0, 1)

        b_scan = QPushButton("Quét thiết bị (DETECT)")
        b_scan.setProperty("variant", "primary")
        b_scan.clicked.connect(self._run_detect)
        grid.addWidget(b_scan, 0, 2)

        grid.addWidget(QLabel("Phiên bản OS:"), 1, 0)
        self._version_combo = QComboBox()
        grid.addWidget(self._version_combo, 1, 1)

        self._rootmode_lbl = QLabel("Cách lấy quyền: 98260")
        self._rootmode_lbl.setStyleSheet(f"color: {T.text_secondary}; font-size: 12px;")
        grid.addWidget(self._rootmode_lbl, 1, 2)

        hl.addLayout(grid)

        self._profile_notes = QLabel("")
        self._profile_notes.setWordWrap(True)
        self._profile_notes.setStyleSheet(f"color: {T.text_secondary}; font-size: 11px;")
        hl.addWidget(self._profile_notes)
        root.addWidget(hdr)

        # ---- 4 Organized Sub-tabs ----
        self._tabs = QTabWidget()
        self._tabs.addTab(_scroll_wrap(self._build_unlock_tab()), "1. Mở khóa & Giả khóa")
        self._tabs.addTab(_scroll_wrap(self._build_root_tab()), "2. Root & Phân vùng")
        self._tabs.addTab(_scroll_wrap(self._build_apps_play_tab()), "3. APK, Module & Vọc máy")
        self._tabs.addTab(_scroll_wrap(self._build_diag_manual_tab()), "4. Tự kiểm tra, Chẩn đoán & Lệnh")
        root.addWidget(self._tabs, 1)

        # ---- Stop bar + LogConsole ----
        stop_row = QHBoxLayout()
        self._task_state_lbl = QLabel("Sẵn sàng")
        self._task_state_lbl.setStyleSheet(f"color: {T.text_secondary}; font-size: 12px;")
        self._stop_btn = QPushButton("Dừng tác vụ")
        self._stop_btn.setProperty("variant", "danger")
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self.cancel_active_jobs)
        stop_row.addWidget(self._task_state_lbl, 1)
        stop_row.addWidget(self._stop_btn)
        root.addLayout(stop_row)

        self._log = LogConsole(self.i18n, "toolkit.log_title")
        self._log.setMinimumHeight(150)
        self._log.setMaximumHeight(220)
        root.addWidget(self._log)

    def _build_unlock_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        p1, l1 = _make_panel(
            "Dành cho máy chưa mở khóa (Full Unlock / Fake-Lock)",
            "Cảnh báo: [1-1] và [1-2] sẽ XÓA toàn bộ dữ liệu. [2] và [3] GIỮ dữ liệu. Luôn sao lưu trước khi thao tác.",
        )
        g1 = QGridLayout()
        g1.setSpacing(8)
        b1_key = QPushButton("[1-2] Mở khóa chuẩn + KernelSU (Phím cứng - Khuyên dùng, Xóa DL)")
        b1_key.setProperty("variant", "danger")
        b1_key.clicked.connect(self._run_f1_key)
        b1_auto = QPushButton("[1-1] Mở khóa chuẩn + KernelSU (Tự động Fastboot cam, Xóa DL)")
        b1_auto.setProperty("variant", "danger")
        b1_auto.clicked.connect(self._run_f1_auto)
        b2 = QPushButton("[2] Cài giả khóa BL + KernelSU (Giữ DL)")
        b2.clicked.connect(self._run_f2)
        b3 = QPushButton("[3] Giả khóa + Mở khóa Superfastboot (Giữ DL)")
        b3.clicked.connect(self._run_f3)
        g1.addWidget(b1_key, 0, 0)
        g1.addWidget(b1_auto, 0, 1)
        g1.addWidget(b2, 1, 0)
        g1.addWidget(b3, 1, 1)
        l1.addLayout(g1)
        lay.addWidget(p1)

        p2, l2 = _make_panel(
            "Dành cho máy đã mở khóa / khôi phục sau gián đoạn",
            "Gỡ giả khóa [5] có thể chạy lặp lại nhiều lần nếu lần trước bị đứt giữa chừng (khi màn hình hiện chấm than đỏ).",
        )
        g2 = QGridLayout()
        g2.setSpacing(8)
        b4 = QPushButton("[4] Đã mở khóa → Cài giả khóa + KernelSU (Xóa DL)")
        b4.clicked.connect(self._run_f4)
        b5 = QPushButton("[5] Gỡ giả khóa BL / Trả abl gốc + erase efisp (Xóa DL)")
        b5.setProperty("variant", "danger")
        b5.clicked.connect(self._run_f5)
        b10 = QPushButton("[10] Chỉ mở khóa Superfastboot (unlock + critical, Giữ DL)")
        b10.clicked.connect(self._run_f10)
        b16 = QPushButton("[16] Hướng dẫn tự cứu Chấm than đỏ")
        b16.clicked.connect(self._show_redbang_guide)
        g2.addWidget(b4, 0, 0)
        g2.addWidget(b5, 0, 1)
        g2.addWidget(b10, 1, 0)
        g2.addWidget(b16, 1, 1)
        l2.addLayout(g2)
        lay.addWidget(p2)
        lay.addStretch(1)
        return w

    def _build_root_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        p1, l1 = _make_panel(
            "[8] Lấy quyền Root tạm thời 1 chạm & [15-6] Chọn phương thức exploit",
            "98260 (mặc định, 15~80s/vòng): hỗ trợ 306/307/308/310/404/405/406/407/408/409. "
            "64560 (dự phòng): hỗ trợ 306/404/405. Tự cài su daemon tại /data/local/tmp/su (mất sau reboot).",
        )
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        b8_auto = QPushButton("[8] Lấy quyền tự động (theo mode hiện tại)")
        b8_auto.setProperty("variant", "primary")
        b8_auto.clicked.connect(lambda: self._run_getroot(None))
        b8_98 = QPushButton("Chạy CVE-2026-98260")
        b8_98.clicked.connect(lambda: self._run_getroot("98260"))
        b8_64 = QPushButton("Chạy CVE-2026-64560")
        b8_64.clicked.connect(lambda: self._run_getroot("64560"))
        b_toggle = QPushButton("[15-6] Đổi mặc định 98260 ↔ 64560")
        b_toggle.clicked.connect(self._toggle_root_mode)
        for b in (b8_auto, b8_98, b8_64, b_toggle):
            r1.addWidget(b)
        l1.addLayout(r1)
        lay.addWidget(p1)

        p2, l2 = _make_panel(
            "[12] Root / [13] Gỡ Root 1 chạm & [15-5] Sửa quyền Shell KSU & [6] Sao lưu",
            "[12] & [13] flash cả init_boot_a + init_boot_b (máy phải đã mở khóa BL, giữ dữ liệu). "
            "[6] dump abl_a, abl_b, init_boot_a, init_boot_b, efisp vào _backup/.",
        )
        g2 = QGridLayout()
        g2.setSpacing(8)
        b12 = QPushButton("[12] Root 1 chạm (Flash KSU init_boot_a/b + cài APK)")
        b12.setProperty("variant", "primary")
        b12.clicked.connect(lambda: self._run_f12_f13(patched=True))
        b13 = QPushButton("[13] Gỡ Root 1 chạm (Trả init_boot gốc + gỡ KSU APK)")
        b13.clicked.connect(lambda: self._run_f12_f13(patched=False))
        b6 = QPushButton("[6] Sao lưu 5 phân vùng (abl_a/b, init_boot_a/b, efisp)")
        b6.clicked.connect(self._run_backup)
        b15_5 = QPushButton("[15-5] Sửa cấp quyền shell KSU (allow_shell=1)")
        b15_5.clicked.connect(self._run_allow_shell)
        g2.addWidget(b12, 0, 0)
        g2.addWidget(b13, 0, 1)
        g2.addWidget(b6, 1, 0)
        g2.addWidget(b15_5, 1, 1)
        l2.addLayout(g2)
        lay.addWidget(p2)
        lay.addStretch(1)
        return w

    def _build_apps_play_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        # APK & KSU Manager & Modules
        p1, l1 = _make_panel(
            "[15-8] KernelSU Manager · [15-9] Cài APK · [15-10] Cài hàng loạt Module",
            "Tắt 4 cờ chặn USB install trước khi đẩy vào /data/local/tmp và chạy pm install. "
            "Hỗ trợ .apk, .apks, .xapk, .apkm và module .zip (KernelSU/APatch/Magisk).",
        )
        r1 = QHBoxLayout()
        b_ksu_apk = QPushButton("[15-8] Cài/Cập nhật KernelSU APK")
        b_ksu_apk.clicked.connect(self._run_install_ksu_apk)
        b_apk = QPushButton("[15-9] Chọn APK/XAPK...")
        b_apk.clicked.connect(self._pick_apks)
        b_apk_d = QPushButton("Thư mục APK...")
        b_apk_d.clicked.connect(self._pick_apk_dir)
        b_mod = QPushButton("[15-10] Chọn Module .zip...")
        b_mod.clicked.connect(self._pick_modules)
        b_mod_d = QPushButton("Thư mục Module...")
        b_mod_d.clicked.connect(self._pick_module_dir)
        for b in (b_ksu_apk, b_apk, b_apk_d, b_mod, b_mod_d):
            r1.addWidget(b)
        l1.addLayout(r1)
        lay.addWidget(p1)

        # [15-1] Scrcpy presets
        p2, l2 = _make_panel("[15-1] Phản chiếu màn hình (Scrcpy từ bin/scrcpy hoặc ToolManager)")
        r2 = QHBoxLayout()
        self._sc_quality = QComboBox()
        self._sc_quality.addItem("Mượt (1280 / 4Mbps / 30fps)", "smooth")
        self._sc_quality.addItem("Cân bằng (1920 / 8Mbps - Mặc định)", "balanced")
        self._sc_quality.addItem("Sắc nét (Gốc / 16Mbps)", "sharp")
        self._sc_quality.setCurrentIndex(1)
        self._sc_ro = QCheckBox("Chỉ xem (--no-control)")
        self._sc_off = QCheckBox("Tắt màn hình máy")
        self._sc_rec = QCheckBox("Quay video → _out/")
        b_sc = QPushButton("Mở Scrcpy")
        b_sc.setProperty("variant", "primary")
        b_sc.clicked.connect(self._run_scrcpy)
        r2.addWidget(self._sc_quality, 1)
        r2.addWidget(self._sc_ro)
        r2.addWidget(self._sc_off)
        r2.addWidget(self._sc_rec)
        r2.addWidget(b_sc)
        l2.addLayout(r2)
        lay.addWidget(p2)

        # [15-2] Wireless ADB
        p3, l3 = _make_panel("[15-2] ADB Không dây (Wireless ADB)")
        r3 = QHBoxLayout()
        self._wifi_pair_addr = QLineEdit()
        self._wifi_pair_addr.setPlaceholderText("IP:Cổng ghép đôi (vd 192.168.1.5:37123)")
        self._wifi_pair_code = QLineEdit()
        self._wifi_pair_code.setPlaceholderText("Mã 6 số")
        self._wifi_pair_code.setMaximumWidth(95)
        self._wifi_conn_addr = QLineEdit()
        self._wifi_conn_addr.setPlaceholderText("IP:Cổng kết nối (vd 192.168.1.5:5555)")
        r3.addWidget(self._wifi_pair_addr, 2)
        r3.addWidget(self._wifi_pair_code)
        r3.addWidget(self._wifi_conn_addr, 2)
        l3.addLayout(r3)
        r3b = QHBoxLayout()
        b_wpair = QPushButton("Ghép đôi & Kết nối (Android 11+)")
        b_wpair.clicked.connect(self._run_wifi_pair)
        b_wtcp = QPushButton("Chuyển TCP/IP 5555 & Kết nối")
        b_wtcp.clicked.connect(self._run_wifi_tcpip)
        b_woff = QPushButton("Ngắt không dây")
        b_woff.clicked.connect(self._run_wifi_disconnect)
        b_wusb = QPushButton("Quay về USB")
        b_wusb.clicked.connect(self._run_wifi_usb)
        for b in (b_wpair, b_wtcp, b_woff, b_wusb):
            r3b.addWidget(b)
        l3.addLayout(r3b)
        lay.addWidget(p3)

        # [15-3] Shot/Record & [15-4] OTA
        p4, l4 = _make_panel("[15-3] Chụp / Quay màn hình & [15-4] Chặn cập nhật OTA (com.android.updater)")
        r4 = QHBoxLayout()
        b_shot = QPushButton("Chụp màn hình (.png)")
        b_shot.clicked.connect(self._run_screenshot)
        self._rec_sec = QSpinBox()
        self._rec_sec.setRange(5, 180)
        self._rec_sec.setValue(30)
        self._rec_sec.setSuffix(" giây")
        b_rec = QPushButton("Quay màn hình (.mp4)")
        b_rec.clicked.connect(self._run_record)
        b_ota_chk = QPushButton("Kiểm tra OTA")
        b_ota_chk.clicked.connect(self._run_ota_check)
        b_ota_off = QPushButton("Tắt OTA")
        b_ota_off.clicked.connect(lambda: self._run_ota_toggle(False))
        b_ota_on = QPushButton("Bật lại OTA")
        b_ota_on.clicked.connect(lambda: self._run_ota_toggle(True))
        for wgt in (b_shot, self._rec_sec, b_rec, b_ota_chk, b_ota_off, b_ota_on):
            r4.addWidget(wgt)
        l4.addLayout(r4)
        lay.addWidget(p4)
        lay.addStretch(1)
        return w

    def _build_diag_manual_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        p1, l1 = _make_panel("[7] Tự kiểm tra · [15-7] Chẩn đoán · [9] Logs · [14] Giải phóng · Driver & Hỗ trợ")
        g1 = QGridLayout()
        g1.setSpacing(8)
        b7 = QPushButton("[7] Tự kiểm tra toàn diện (Files + 7 Payload SHA-256 + ADB)")
        b7.setProperty("variant", "primary")
        b7.clicked.connect(self._run_selftest)
        b_logcat = QPushButton("[15-7] Thu thập Logcat")
        b_logcat.clicked.connect(self._run_logcat)
        b_crash = QPushButton("[15-7] Thu thập gói Crash")
        b_crash.clicked.connect(self._run_crash_bundle)
        b_fix = QPushButton("[15-7] Sửa ADB Daemon (5037/5038)")
        b_fix.clicked.connect(self._run_fix_adb)
        b14 = QPushButton("[14] Giải phóng adb/fastboot & _tmp")
        b14.clicked.connect(self._run_release_procs)
        b_drv = QPushButton("Mở bộ cài Driver Android đi kèm")
        b_drv.clicked.connect(self._open_bundled_driver)
        b9 = QPushButton("[9] Mở thư mục logs / _out / _backup")
        b9.clicked.connect(self._open_k100_outputs)
        b17 = QPushButton("[11]/[17] Thông tin tác giả & hỗ trợ từ xa")
        b17.clicked.connect(self._show_author_info)
        g1.addWidget(b7, 0, 0, 1, 2)
        g1.addWidget(b_logcat, 1, 0)
        g1.addWidget(b_crash, 1, 1)
        g1.addWidget(b_fix, 2, 0)
        g1.addWidget(b14, 2, 1)
        g1.addWidget(b_drv, 3, 0)
        g1.addWidget(b9, 3, 1)
        g1.addWidget(b17, 4, 0, 1, 2)
        l1.addLayout(g1)
        lay.addWidget(p1)

        p2, l2 = _make_panel(
            "Bảng lệnh thủ công (tương đương 手动命令.bat)",
            "Lệnh ghi/xóa (flash, erase, lock, format, -w) sẽ luôn hỏi xác nhận lần 2.",
        )
        r_pre = QHBoxLayout()
        self._preset_combo = QComboBox()
        for label, cmd in MANUAL_COMMAND_PRESETS:
            self._preset_combo.addItem(label, cmd)
        b_fill = QPushButton("Điền lệnh mẫu")
        b_fill.clicked.connect(lambda: self._manual_cmd_edit.setText(str(self._preset_combo.currentData() or "")))
        r_pre.addWidget(self._preset_combo, 1)
        r_pre.addWidget(b_fill)
        l2.addLayout(r_pre)

        r_cmd = QHBoxLayout()
        self._manual_cmd_edit = QLineEdit()
        self._manual_cmd_edit.setPlaceholderText("vd: fastboot getvar unlocked  hoặc  adb devices")
        self._manual_cmd_edit.returnPressed.connect(self._run_manual_cmd)
        b_run_cmd = QPushButton("Chạy lệnh")
        b_run_cmd.setProperty("variant", "primary")
        b_run_cmd.clicked.connect(self._run_manual_cmd)
        r_cmd.addWidget(self._manual_cmd_edit, 1)
        r_cmd.addWidget(b_run_cmd)
        l2.addLayout(r_cmd)
        lay.addWidget(p2)
        lay.addStretch(1)
        return w

    # =================================================================
    # Public Hooks
    # =================================================================
    def set_connected_device(self, info: Optional[DeviceInfo]) -> None:
        self._active_device = info

    def sync_from_device_store(self) -> None:
        self._active_device = self.device_store.device_info

    def is_busy(self) -> bool:
        return bool(self._worker and self._worker.isRunning())

    def cancel_active_jobs(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._emit_log("Đang gửi tín hiệu dừng tác vụ...", "WARN")
            self._worker.wait(2000)

    def retranslate(self) -> None:
        self._log.retranslate()

    # =================================================================
    # Helpers
    # =================================================================
    def _emit_log(self, msg: str, level: str = "INFO") -> None:
        level_map = {
            "info": "INFO",
            "success": "OK",
            "ok": "OK",
            "warning": "WARN",
            "warn": "WARN",
            "error": "ERROR",
            "cmd": "CMD",
        }
        self._log.append_log(level_map.get(level.lower(), level.upper()), msg)

    def _k100_root(self) -> Path:
        return get_default_k100_root()

    def _resolve_adb(self) -> Optional[str]:
        p = self.tool_manager.resolve_adb_exe()
        if p:
            return str(p)
        fallback = self._k100_root() / "bin" / ("adb.exe" if IS_WINDOWS else "adb")
        if fallback.is_file():
            return str(fallback)
        QMessageBox.warning(self, "Thiếu ADB", "Không tìm thấy adb (cả trong Platform-Tools lẫn thư mục K100).")
        return None

    def _resolve_fastboot(self) -> Optional[str]:
        p = self.tool_manager.resolve_fastboot_exe()
        if p:
            return str(p)
        fallback = self._k100_root() / "bin" / ("fastboot.exe" if IS_WINDOWS else "fastboot")
        if fallback.is_file():
            return str(fallback)
        QMessageBox.warning(self, "Thiếu Fastboot", "Không tìm thấy fastboot (cả trong Platform-Tools lẫn thư mục K100).")
        return None

    def _adb_serial(self) -> Optional[str]:
        if self._k100_status and self._k100_status.transport == "adb" and self._k100_status.serial:
            return self._k100_status.serial
        if self._active_device and self._active_device.is_adb:
            return self._active_device.serial
        return None

    def _start_worker(self, label: str, fn: Callable[[Callable[[str, str], None], threading.Event], Tuple[bool, str]]) -> None:
        if self.is_busy():
            QMessageBox.information(self, "Đang chạy", "Một tác vụ khác đang chạy, vui lòng chờ hoặc bấm Dừng tác vụ.")
            return
        self._task_state_lbl.setText(f"Đang chạy: {label}...")
        self._stop_btn.setEnabled(True)
        self._worker = ToolkitWorker(fn, self)
        self._worker.log_line.connect(self._emit_log)
        self._worker.finished_task.connect(self._on_worker_done)
        self._worker.start()

    def _on_worker_done(self, ok: bool, summary: str) -> None:
        self._stop_btn.setEnabled(False)
        self._task_state_lbl.setText("Hoàn tất" if ok else "Đã dừng / Lỗi")
        if self._detect_pending:
            self._detect_pending = False
            st = self._k100_status
            if st is not None:
                self._status_lbl.setText(summary)
                if st.codename:
                    idx = self._device_combo.findData(st.codename)
                    if idx >= 0:
                        self._device_combo.setCurrentIndex(idx)
                if st.version:
                    vidx = self._version_combo.findText(st.version)
                    if vidx >= 0:
                        self._version_combo.setCurrentIndex(vidx)
        self._emit_log(summary, "OK" if ok else "ERROR")

    def _confirm(self, title: str, body: str) -> bool:
        return (
            QMessageBox.warning(
                self,
                title,
                body,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        )

    def _refresh_rootmode_label(self) -> None:
        mode = get_root_mode(self._k100_root())
        self._rootmode_lbl.setText(f"Mode mặc định: {mode} (lưu logs/.rootmode)")

    # =================================================================
    # Profile Dropdown Handlers
    # =================================================================
    def _reload_device_combo(self, select_codename: Optional[str] = None) -> None:
        self._device_combo.blockSignals(True)
        self._device_combo.clear()
        target_idx = 0
        for idx, p in enumerate(self.profile_store.profiles):
            self._device_combo.addItem(p.display_name, p.codename)
            if select_codename and p.codename.lower() == select_codename.lower():
                target_idx = idx
        self._device_combo.blockSignals(False)
        if self._device_combo.count() > 0:
            self._device_combo.setCurrentIndex(target_idx)
            self._on_device_changed(target_idx)

    def _current_profile(self) -> Optional[UnlockProfile]:
        codename = self._device_combo.currentData()
        return self.profile_store.get(str(codename)) if codename else None

    def _on_device_changed(self, _idx: int) -> None:
        p = self._current_profile()
        self._version_combo.clear()
        if not p:
            self._profile_notes.setText("")
            return
        self._version_combo.addItems(p.versions if p.versions else ["default"])
        self._profile_notes.setText(f"Codename: {p.codename}  |  ABL: {p.unlock_abl}  |  EFISP: {p.unlock_efisp}  |  {p.notes}")

    # =================================================================
    # Detection (:DETECT)
    # =================================================================
    def _run_detect(self) -> None:
        adb = self._resolve_adb()
        fb = self._resolve_fastboot()
        root = self._k100_root()
        self._detect_pending = True

        def task(log, _cancel):
            log("Đang quét thiết bị (ADB / su / SFB1 fake-lock / Fastboot)...", "INFO")
            st = detect_k100_device(adb, fb, root)
            self._k100_status = st
            mode = get_root_mode(root)
            summary = (
                f"Thiết bị: {st.serial or '(Chưa kết nối)'}  |  Dòng máy: {st.codename or '-'}  |  "
                f"Phiên bản: {st.version or '-'}  |  su: {st.su_source or 'Không'}  |  "
                f"Khóa: {st.lock_label}  |  Root mode: {mode}"
            )
            return bool(st.serial), summary

        self._start_worker("Quét thiết bị", task)

    # =================================================================
    # Sub-tab 1: [1]–[5], [10], [16]
    # =================================================================
    def _run_f1_key(self) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb, fb = self._resolve_adb(), self._resolve_fastboot()
        if not (p and adb and fb):
            return
        if not self._confirm("[1-2] Mở khóa chuẩn (Phím cứng)", f"Thực hiện quy trình đầy đủ cho {p.display_name} ({ver})?\nSẼ XÓA TOÀN BỘ DỮ LIỆU!"):
            return
        root = self._k100_root()
        self._start_worker("[1-2] Mở khóa chuẩn", lambda log, ev: run_f1_key(adb, fb, root, p, ver, log, ev))

    def _run_f1_auto(self) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb, fb = self._resolve_adb(), self._resolve_fastboot()
        if not (p and adb and fb):
            return
        if not self._confirm("[1-1] Mở khóa tự động", f"Chế độ tự động (Fastboot cam + oem unlock) cho {p.display_name} ({ver})?\nSẼ XÓA TOÀN BỘ DỮ LIỆU!"):
            return
        root = self._k100_root()
        self._start_worker("[1-1] Mở khóa tự động", lambda log, ev: run_f1_auto(adb, fb, root, p, ver, log, ev))

    def _run_f2(self) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb = self._resolve_adb()
        if not (p and adb):
            return
        if not self._confirm("[2] Giả khóa + KernelSU", f"Ghi giả khóa (abl + efisp + init_boot KSU) cho {p.display_name} ({ver})?\n(Giữ dữ liệu)"):
            return
        root = self._k100_root()
        self._start_worker("[2] Giả khóa + KSU", lambda log, ev: run_f2_fake_lock_keep_data(adb, root, p, ver, log, ev))

    def _run_f3(self) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb, fb = self._resolve_adb(), self._resolve_fastboot()
        if not (p and adb and fb):
            return
        if not self._confirm("[3] Giả khóa + Mở khóa", f"Ghi giả khóa rồi mở khóa Superfastboot cho {p.display_name} ({ver})?\n(Giữ dữ liệu)"):
            return
        root = self._k100_root()
        self._start_worker("[3] Giả khóa + Mở khóa", lambda log, ev: run_f3_fake_lock_and_unlock(adb, fb, root, p, ver, log, ev))

    def _run_f4(self) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb, fb = self._resolve_adb(), self._resolve_fastboot()
        if not (p and adb and fb):
            return
        if not self._confirm("[4] Cài giả khóa (Đã mở khóa)", f"Flash giả khóa + KernelSU qua Fastboot cho {p.display_name} ({ver})?\nSẼ XÓA DỮ LIỆU!"):
            return
        root = self._k100_root()
        self._start_worker("[4] Cài giả khóa", lambda log, ev: run_f4_fbflash_fake_wipe(adb, fb, root, p, ver, log, ev))

    def _run_f5(self) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb, fb = self._resolve_adb(), self._resolve_fastboot()
        if not (p and adb and fb):
            return
        if not self._confirm("[5] Gỡ giả khóa BL", f"Khôi phục abl gốc ({ver}) + erase efisp + xóa dữ liệu cho {p.display_name}?"):
            return
        root = self._k100_root()
        self._start_worker("[5] Gỡ giả khóa", lambda log, ev: run_f5_remove_fakelock(adb, fb, root, p, ver, log, ev))

    def _run_f10(self) -> None:
        adb, fb = self._resolve_adb(), self._resolve_fastboot()
        if not (adb and fb):
            return
        if not self._confirm("[10] Chỉ mở khóa Superfastboot", "Gửi flashing unlock + unlock_critical (không sửa phân vùng, giữ dữ liệu)?"):
            return
        root = self._k100_root()
        self._start_worker("[10] Chỉ mở khóa", lambda log, ev: run_f10_unlock_only(adb, fb, log, ev, root))

    def _show_redbang_guide(self) -> None:
        QMessageBox.information(self, "[16] Tự cứu lỗi Chấm than đỏ", REDBANG_GUIDE_TEXT)

    # =================================================================
    # Sub-tab 2: [8], [12], [13], [6], [15-5], [15-6]
    # =================================================================
    def _run_getroot(self, mode_override: Optional[str]) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb = self._resolve_adb()
        if not (p and adb):
            return
        root = self._k100_root()
        label = f"[8] Lấy quyền ({mode_override or get_root_mode(root)})"

        def task(log, ev):
            if mode_override == "98260":
                return run_root_98260(adb, root, p.codename, ver, log, ev)
            if mode_override == "64560":
                return run_root_64560(adb, root, ver, log, ev)
            return run_getroot_auto(adb, root, p.codename, ver, log, ev)

        self._start_worker(label, task)

    def _toggle_root_mode(self) -> None:
        root = self._k100_root()
        cur = get_root_mode(root)
        new_mode = "64560" if cur == "98260" else "98260"
        if self._confirm("[15-6] Chuyển phương thức Root", f"Đổi mặc định từ {cur} sang {new_mode}?"):
            set_root_mode(root, new_mode)
            self._refresh_rootmode_label()
            self._emit_log(f"Đã chuyển chế độ lấy quyền mặc định sang {new_mode}.", "OK")

    def _run_f12_f13(self, patched: bool) -> None:
        p, ver = self._current_profile(), self._version_combo.currentText().strip()
        adb, fb = self._resolve_adb(), self._resolve_fastboot()
        if not (p and adb and fb):
            return
        lbl = "[12] Root 1 chạm" if patched else "[13] Gỡ Root 1 chạm"
        if not self._confirm(lbl, f"Flash init_boot_a & init_boot_b ({ver}) cho {p.display_name}? (Giữ dữ liệu)"):
            return
        root = self._k100_root()
        self._start_worker(lbl, lambda log, ev: run_f12_or_f13_init_boot(adb, fb, root, p, ver, patched, log, ev))

    def _run_backup(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        ver = self._version_combo.currentText().strip()
        serial = self._adb_serial()

        def task(log, ev):
            if not serial:
                return False, "Cần kết nối thiết bị ADB đã cấp quyền."
            su_path, _ = find_su_binary(adb, serial)
            if not su_path:
                return False, "Chưa có root (su). Chạy [8] Lấy quyền trước khi sao lưu!"
            return backup_partitions(adb, root, serial, ver, su_path, log, ev)

        self._start_worker("[6] Sao lưu phân vùng", task)

    def _run_allow_shell(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        serial = self._adb_serial()
        self._start_worker("[15-5] Sửa allow_shell", lambda log, _ev: fix_ksu_allow_shell(adb, serial, log, root))

    # =================================================================
    # Sub-tab 3: [15-1]–[15-4], [15-8]–[15-10]
    # =================================================================
    def _run_install_ksu_apk(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        serial = self._adb_serial()
        self._start_worker("[15-8] Cài KernelSU APK", lambda log, _ev: install_ksu_apk(adb, root, serial, log))

    def _pick_apks(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Chọn tệp APK", "", "Android Packages (*.apk *.apks *.xapk *.apkm)")
        if files:
            self._run_install_apks(files)

    def _pick_apk_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa APK")
        if folder:
            self._run_install_apks([folder])

    def _run_install_apks(self, raw_paths: List[str]) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        targets = collect_files(raw_paths, (".apk", ".apks", ".xapk", ".apkm"))
        if not targets:
            self._emit_log("Không tìm thấy tệp APK hợp lệ.", "WARN")
            return
        serial = self._adb_serial()

        def task(log, _ev):
            unlock_adb_install_restrictions(adb, serial, log)
            ok_cnt = 0
            for idx, path in enumerate(targets, 1):
                log(f"[{idx}/{len(targets)}] Đang cài {path.name}...", "INFO")
                ok, msg = install_apk_file(adb, path, serial, log)
                if ok:
                    ok_cnt += 1
                    log(f"Thành công: {path.name}", "OK")
                else:
                    log(f"Thất bại ({path.name}): {msg}", "ERROR")
            return ok_cnt == len(targets), f"Cài APK xong: {ok_cnt}/{len(targets)} thành công."

        self._start_worker("[15-9] Cài APK", task)

    def _pick_modules(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Chọn Module ZIP", "", "Module ZIP (*.zip)")
        if files:
            self._run_install_modules(files)

    def _pick_module_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa Module ZIP")
        if folder:
            self._run_install_modules([folder])

    def _run_install_modules(self, raw_paths: List[str]) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        targets = collect_files(raw_paths, (".zip",))
        if not targets:
            self._emit_log("Không tìm thấy tệp .zip nào.", "WARN")
            return
        serial = self._adb_serial()

        def task(log, _ev):
            mgr, cmd = detect_root_manager(adb, serial)
            if not mgr or not cmd:
                return False, "Không nhận diện được KernelSU / APatch / Magisk (cần root)."
            log(f"Phát hiện trình quản lý: {mgr} ({cmd})", "INFO")
            ok_cnt = 0
            for idx, path in enumerate(targets, 1):
                log(f"[{idx}/{len(targets)}] Đang cài module {path.name}...", "INFO")
                ok, msg = install_module_zip(adb, path, cmd, serial, log)
                if ok:
                    ok_cnt += 1
                    log(f"Thành công: {path.name}", "OK")
                else:
                    log(f"Thất bại ({path.name}): {msg}", "ERROR")
            return ok_cnt == len(targets), f"Cài module xong: {ok_cnt}/{len(targets)} thành công."

        self._start_worker("[15-10] Cài Module", task)

    def _run_scrcpy(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        sc_exe = root / "bin" / "scrcpy" / ("scrcpy.exe" if IS_WINDOWS else "scrcpy")
        if not sc_exe.is_file():
            tm_sc = self.tool_manager.resolve_scrcpy_exe()
            if tm_sc:
                sc_exe = tm_sc
            else:
                QMessageBox.warning(self, "Thiếu Scrcpy", "Không tìm thấy scrcpy.exe trong bin/scrcpy hoặc ToolManager.")
                return
        quality = str(self._sc_quality.currentData())
        rec = (get_k100_work_dir(root) / "_out" / f"screen_{_timestamp()}.mp4") if self._sc_rec.isChecked() else None
        ok, msg = launch_k100_scrcpy(
            sc_exe, adb, self._adb_serial(), quality, self._sc_ro.isChecked(), self._sc_off.isChecked(), rec, self._emit_log
        )
        self._emit_log(msg, "OK" if ok else "ERROR")

    def _run_wifi_pair(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        pa, pc, ca = self._wifi_pair_addr.text(), self._wifi_pair_code.text(), self._wifi_conn_addr.text()
        if not pa.strip() or not pc.strip():
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng nhập IP:Cổng ghép đôi và mã 6 số.")
            return
        root = self._k100_root()
        self._start_worker("ADB WiFi Pair", lambda log, _ev: wifi_adb_pair_and_connect(adb, pa, pc, ca, root, log))

    def _run_wifi_tcpip(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        self._start_worker("ADB TCP/IP 5555", lambda log, _ev: wifi_adb_tcpip(adb, self._adb_serial(), root, log))

    def _run_wifi_disconnect(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        self._start_worker("Ngắt ADB WiFi", lambda log, _ev: wifi_adb_disconnect(adb, root, log))

    def _run_wifi_usb(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        self._start_worker("ADB về USB", lambda log, _ev: wifi_adb_usb(adb, self._adb_serial(), root, log))

    def _run_screenshot(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        out_dir = get_k100_work_dir(root) / "_out"
        self._start_worker("Chụp màn hình", lambda _log, _ev: capture_screenshot_png(adb, out_dir, self._adb_serial(), root))

    def _run_record(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        out_dir = get_k100_work_dir(root) / "_out"
        secs = self._rec_sec.value()
        self._start_worker(f"Quay màn hình {secs}s", lambda log, _ev: record_screen_mp4(adb, out_dir, secs, self._adb_serial(), root, log))

    def _run_ota_check(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        self._start_worker("Kiểm tra OTA", lambda _log, _ev: ota_status(adb, self._adb_serial(), root))

    def _run_ota_toggle(self, enable: bool) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        self._start_worker("Bật OTA" if enable else "Tắt OTA", lambda _log, _ev: ota_set_enabled(adb, self._adb_serial(), enable, root))

    # =================================================================
    # Sub-tab 4: [7], [9], [14], [15-7], Driver, [11]/[17], 手动命令
    # =================================================================
    def _run_selftest(self) -> None:
        adb = self._resolve_adb()
        root = self._k100_root()
        self._start_worker("[7] Tự kiểm tra", lambda log, _ev: run_selftest(adb, root, log))

    def _logs_dir(self) -> Path:
        d = get_k100_work_dir(self._k100_root()) / "logs"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _run_logcat(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        out_dir = self._logs_dir()
        self._start_worker("Thu thập Logcat", lambda log, _ev: (True, f"Đã lưu: {capture_logcat_snapshot(adb, out_dir, self._adb_serial(), log, root)}"))

    def _run_crash_bundle(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        out_dir = self._logs_dir()
        self._start_worker("Thu thập gói Crash", lambda log, _ev: (True, f"Đã lưu: {collect_crash_bundle(adb, out_dir, self._adb_serial(), log, root)}"))

    def _run_fix_adb(self) -> None:
        adb = self._resolve_adb()
        if not adb:
            return
        root = self._k100_root()
        self._start_worker("Sửa ADB Daemon", lambda log, _ev: repair_adb_daemon(adb, log, root))

    def _run_release_procs(self) -> None:
        adb = self._resolve_adb()
        root = self._k100_root()
        self._start_worker("[14] Giải phóng tiến trình", lambda log, _ev: release_k100_processes(adb, root, log))

    def _open_bundled_driver(self) -> None:
        drv = self._k100_root() / "一键安装安卓驱动_V1.0.5" / "一键安装安卓驱动.exe"
        if not drv.is_file():
            QMessageBox.warning(self, "Không tìm thấy", f"Không tìm thấy bộ cài driver tại:\n{drv}")
            return
        try:
            subprocess.Popen([str(drv)], cwd=str(drv.parent))
            self._emit_log(f"Đã mở bộ cài driver: {drv.name}", "OK")
        except OSError as exc:
            self._emit_log(f"Không mở được bộ cài driver: {exc}", "ERROR")

    def _open_k100_outputs(self) -> None:
        d = get_k100_work_dir(self._k100_root())
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def _show_author_info(self) -> None:
        QMessageBox.information(self, "[11]/[17] Thông tin & Hỗ trợ từ xa", REMOTE_SUPPORT_TEXT)

    def _run_manual_cmd(self) -> None:
        cmd_text = self._manual_cmd_edit.text().strip()
        if not cmd_text:
            return
        if is_dangerous_manual_command(cmd_text):
            if not self._confirm("Xác nhận lệnh nguy hiểm", f"Lệnh này có thể ghi hoặc xóa phân vùng:\n\n{cmd_text}\n\nBạn chắc chắn muốn chạy?"):
                self._emit_log("Đã hủy lệnh thủ công.", "WARN")
                return
        adb = self._resolve_adb()
        fb = self._resolve_fastboot()
        root = self._k100_root()
        self._start_worker("Lệnh thủ công", lambda log, _ev: run_manual_command(cmd_text, adb, fb, root, log))
