"""Main application window with sidebar navigation rail, top status strip, driver banner, and stacked pages."""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.config_store import ConfigStore
from core.device_manager import DeviceStateStore
from core.driver_manager import (
    DRIVER_UPDATE_URL,
    DriverCheckResult,
    DriverCheckWorker,
    DriverInstallResult,
    DriverInstallStatus,
    DriverInstallWorker,
    discover_local_driver_packages,
)
from core.i18n import I18nManager
from core.models import APP_NAME, DeviceInfo, IS_WINDOWS, RebootTarget, ToolStatus
from core.tool_manager import ToolManager
from ui.convert_page import ConvertPage
from ui.debloat_page import DebloatPage
from ui.flash_page import FlashPage
from ui.icons import svg_icon, svg_pixmap
from ui.quick_tools_page import QuickToolsPage
from ui.scrcpy_page import ScrcpyPage
from ui.settings_page import SettingsPage
from ui.terminal_page import TerminalPage
from ui.theme import TOKENS as T
from ui.toolkit_page import ToolkitPage
from ui.tools_page import ToolsPage
from ui.vendor_boot_page import VendorBootPage
from ui.widgets import BlockWheelOnInputsFilter, DriverAlertBanner, StatusPill, escape_btn_text, set_dynamic_prop


class MainWindow(QMainWindow):
    """App Shell for Xiaomi Recovery-to-Fastboot Studio."""

    PAGE_CONVERT = 0
    PAGE_FLASH = 1
    PAGE_QUICK_TOOLS = 2
    PAGE_DEBLOAT = 3
    PAGE_SCRCPY = 4
    PAGE_VENDOR_BOOT = 5
    PAGE_TOOLKIT = 6
    PAGE_TERMINAL = 7
    PAGE_TOOLS = 8
    PAGE_SETTINGS = 9

    PAGE_TITLES = (
        "convert.page_title",
        "flash.page_title",
        "quick.page_title",
        "debloat.page_title",
        "scrcpy.page_title",
        "vendor_boot.page_title",
        "toolkit.page_title",
        "terminal.page_title",
        "tools.page_title",
        "settings.page_title",
    )

    NAV_DEFS = (
        ("convert", "nav.convert"),
        ("flash", "nav.flash"),
        ("power", "nav.quick_tools"),
        ("sparkles", "nav.debloat"),
        ("monitor", "nav.scrcpy"),
        ("shield_off", "nav.vendor_boot"),
        ("key", "nav.toolkit"),
        ("terminal", "nav.terminal"),
        ("tools", "nav.tools"),
        ("settings", "nav.settings"),
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config_store = ConfigStore()
        self.i18n = I18nManager(initial_lang=self.config_store.settings.language)
        self.tool_manager = ToolManager(self.config_store.settings)
        self.device_store = DeviceStateStore(self)

        self._active_page_idx: int = 0
        self._missing_core_tools: bool = False
        self._driver_status: Optional[DriverCheckResult] = None
        self._driver_check_worker: Optional[DriverCheckWorker] = None
        self._driver_install_worker: Optional[DriverInstallWorker] = None
        self._driver_banner_dismissed: bool = False

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(svg_icon("brand", T.accent, size=24))
        self.resize(1340, 840)
        self.setMinimumSize(1080, 680)

        self._build_ui()
        self._wheel_filter = BlockWheelOnInputsFilter(self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._wheel_filter)
        self._wire_device_store()
        self.i18n.subscribe(self._on_language_switched)
        self._retranslate_all()
        self._tools_page.refresh_statuses(probe_versions=False)

        # Run non-blocking Qualcomm & MediaTek USB driver check shortly after startup (Windows only)
        self._startup_driver_timer = QTimer(self)
        self._startup_driver_timer.setSingleShot(True)
        self._startup_driver_timer.setInterval(350)
        self._startup_driver_timer.timeout.connect(self._run_driver_check)
        if IS_WINDOWS:
            self._startup_driver_timer.start()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ================= LEFT NAVIGATION RAIL =================
        rail = QFrame()
        rail.setObjectName("NavRail")
        rail.setFixedWidth(228)
        rail_lay = QVBoxLayout(rail)
        rail_lay.setContentsMargins(14, 16, 14, 14)
        rail_lay.setSpacing(6)

        # Brand Header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_icon = QLabel()
        brand_icon.setFixedSize(36, 36)
        brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_icon.setPixmap(svg_pixmap("brand", T.accent, size=22))
        brand_icon.setStyleSheet(
            f"background-color: {T.accent_soft_bg}; border: 1px solid {T.accent_soft_border}; "
            f"border-radius: 8px;"
        )
        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        self._brand_title = QLabel()
        self._brand_title.setObjectName("BrandTitle")
        self._brand_subtitle = QLabel()
        self._brand_subtitle.setObjectName("BrandSubtitle")
        brand_text.addWidget(self._brand_title)
        brand_text.addWidget(self._brand_subtitle)
        brand_row.addWidget(brand_icon)
        brand_row.addLayout(brand_text, 1)
        rail_lay.addLayout(brand_row)
        rail_lay.addSpacing(14)

        # Primary Navigation Items
        self._nav_buttons: list[QPushButton] = []
        for idx, (icon_name, _key) in enumerate(self.NAV_DEFS):
            btn = QPushButton()
            btn.setProperty("navItem", True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(svg_icon(icon_name, T.text_secondary, size=17))
            btn.clicked.connect(lambda _=False, i=idx: self.switch_page(i))
            rail_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        self._nav_icon_names = [d[0] for d in self.NAV_DEFS]

        rail_lay.addStretch(1)

        # Bottom Anti-Brick Policy Indicator
        safety_card = QFrame()
        safety_card.setObjectName("SafetyRailCard")
        sc_lay = QVBoxLayout(safety_card)
        sc_lay.setContentsMargins(11, 10, 11, 10)
        sc_lay.setSpacing(4)

        sc_hdr = QHBoxLayout()
        sc_hdr.setSpacing(6)
        sc_ic = QLabel()
        sc_ic.setPixmap(svg_pixmap("shield_check", T.success_fg, size=15))
        self._rail_safe_title = QLabel()
        self._rail_safe_title.setStyleSheet(
            f"background: transparent; border: none; color: {T.success_fg}; font-size: 12px; font-weight: 600;"
        )
        sc_hdr.addWidget(sc_ic)
        sc_hdr.addWidget(self._rail_safe_title, 1)

        self._rail_safe_desc = QLabel()
        self._rail_safe_desc.setWordWrap(True)
        self._rail_safe_desc.setStyleSheet(
            f"background: transparent; border: none; color: {T.text_secondary}; font-size: 11px;"
        )
        sc_lay.addLayout(sc_hdr)
        sc_lay.addWidget(self._rail_safe_desc)
        rail_lay.addWidget(safety_card)

        root.addWidget(rail)

        # ================= RIGHT CONTENT COLUMN =================
        content_col = QVBoxLayout()
        content_col.setContentsMargins(0, 0, 0, 0)
        content_col.setSpacing(0)

        # Top Bar
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(56)
        tb_lay = QHBoxLayout(topbar)
        tb_lay.setContentsMargins(18, 8, 18, 8)
        tb_lay.setSpacing(10)

        self._page_title_lbl = QLabel()
        self._page_title_lbl.setObjectName("PageTitle")
        tb_lay.addWidget(self._page_title_lbl, 1)

        # Live Device Status Pill
        self._device_pill = StatusPill("", "neutral", "smartphone")
        tb_lay.addWidget(self._device_pill)

        # Quick Read Connected Device button
        self._read_device_btn = QPushButton()
        self._read_device_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._read_device_btn.setIcon(svg_icon("refresh", T.text_primary, size=14))
        self._read_device_btn.clicked.connect(self.read_connected_device)
        tb_lay.addWidget(self._read_device_btn)

        # Segmented VI / EN Language Switcher
        lang_switch = QFrame()
        lang_switch.setObjectName("LangSwitch")
        ls_lay = QHBoxLayout(lang_switch)
        ls_lay.setContentsMargins(3, 3, 3, 3)
        ls_lay.setSpacing(2)

        self._btn_vi = QPushButton("VI")
        self._btn_vi.setProperty("langBtn", True)
        self._btn_vi.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_vi.clicked.connect(lambda: self._set_language("vi"))

        self._btn_en = QPushButton("EN")
        self._btn_en.setProperty("langBtn", True)
        self._btn_en.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_en.clicked.connect(lambda: self._set_language("en"))

        ls_lay.addWidget(self._btn_vi)
        ls_lay.addWidget(self._btn_en)
        tb_lay.addWidget(lang_switch)

        content_col.addWidget(topbar)

        # Non-intrusive dismissible Qualcomm & MediaTek USB driver prompt banner
        self._driver_banner_wrap = QWidget()
        banner_wrap_lay = QVBoxLayout(self._driver_banner_wrap)
        banner_wrap_lay.setContentsMargins(16, 10, 16, 0)
        banner_wrap_lay.setSpacing(0)
        self._driver_banner = DriverAlertBanner(self.i18n)
        self._driver_banner.install_clicked.connect(self._on_install_drivers_requested)
        self._driver_banner.update_link_clicked.connect(self._open_driver_update_url)
        self._driver_banner.dismiss_clicked.connect(self._dismiss_driver_banner)
        banner_wrap_lay.addWidget(self._driver_banner)
        self._driver_banner_wrap.setVisible(False)
        content_col.addWidget(self._driver_banner_wrap)

        # Stacked Workspace Pages
        self._stack = QStackedWidget()

        self._convert_page = ConvertPage(
            self.i18n, self.config_store, self.tool_manager, device_store=self.device_store
        )
        self._flash_page = FlashPage(
            self.i18n, self.tool_manager, device_store=self.device_store
        )
        self._quick_tools_page = QuickToolsPage(
            self.i18n, self.tool_manager, device_store=self.device_store
        )
        self._debloat_page = DebloatPage(
            self.i18n, self.tool_manager, device_store=self.device_store
        )
        self._scrcpy_page = ScrcpyPage(
            self.i18n, self.tool_manager, device_store=self.device_store
        )
        self._vendor_boot_page = VendorBootPage(self.i18n)
        self._toolkit_page = ToolkitPage(
            self.i18n, self.tool_manager, device_store=self.device_store
        )
        self._terminal_page = TerminalPage(self.i18n, self.tool_manager)
        self._tools_page = ToolsPage(self.i18n, self.config_store, self.tool_manager)
        self._settings_page = SettingsPage(self.i18n, self.config_store)

        self._stack.addWidget(self._convert_page)
        self._stack.addWidget(self._flash_page)
        self._stack.addWidget(self._quick_tools_page)
        self._stack.addWidget(self._debloat_page)
        self._stack.addWidget(self._scrcpy_page)
        self._stack.addWidget(self._vendor_boot_page)
        self._stack.addWidget(self._toolkit_page)
        self._stack.addWidget(self._terminal_page)
        self._stack.addWidget(self._tools_page)
        self._stack.addWidget(self._settings_page)

        # Wire cross-page signals
        self._convert_page.open_in_flash_requested.connect(self._open_converted_in_flash)
        self._convert_page.open_tools_requested.connect(
            lambda: self.switch_page(self.PAGE_TOOLS)
        )
        self._convert_page.request_device_read.connect(self.read_connected_device)
        self._flash_page.request_device_read.connect(self.read_connected_device)
        self._flash_page.request_reboot_to_fastboot.connect(
            lambda: self._quick_tools_page.trigger_reboot(RebootTarget.BOOTLOADER)
        )
        self._quick_tools_page.request_device_read.connect(self.read_connected_device)
        self._debloat_page.request_device_read.connect(self.read_connected_device)
        self._debloat_page.request_reboot_to_system.connect(
            lambda: self._quick_tools_page.trigger_reboot(RebootTarget.SYSTEM)
        )
        self._scrcpy_page.request_device_read.connect(self.read_connected_device)
        self._scrcpy_page.request_reboot_to_system.connect(
            lambda: self._quick_tools_page.trigger_reboot(RebootTarget.SYSTEM)
        )
        self._scrcpy_page.scrcpy_downloaded.connect(
            lambda: self._tools_page.refresh_statuses(probe_versions=True)
        )
        self._tools_page.tools_updated.connect(self._on_tools_updated)
        self._tools_page.check_drivers_requested.connect(self._run_driver_check)
        self._tools_page.install_drivers_requested.connect(self._on_install_drivers_requested)
        self._tools_page.open_driver_url_requested.connect(self._open_driver_update_url)
        self._settings_page.language_changed.connect(self._set_language)
        self._settings_page.settings_saved.connect(self._tools_page.sync_urls_from_settings)

        content_col.addWidget(self._stack, 1)
        root.addLayout(content_col, 1)

        self.switch_page(self.PAGE_CONVERT)

    def _wire_device_store(self) -> None:
        self.device_store.device_changed.connect(self._on_device_changed)
        self.device_store.reading_changed.connect(self._on_device_reading_changed)
        self.device_store.read_failed.connect(self._on_device_read_failed)

    def switch_page(self, index: int) -> None:
        self._active_page_idx = index
        self._stack.setCurrentIndex(index)
        for idx, btn in enumerate(self._nav_buttons):
            active = idx == index
            set_dynamic_prop(btn, "active", active)
            color = T.accent if active else T.text_secondary
            btn.setIcon(svg_icon(self._nav_icon_names[idx], color, size=17))
        self._nav_buttons[index].setFocus(Qt.FocusReason.OtherFocusReason)
        self._page_title_lbl.setText(self.i18n.t(self.PAGE_TITLES[index]))

        if index == self.PAGE_FLASH:
            # Always preserve & render cached device state immediately; auto-read if empty or missing slot.
            self._flash_page.sync_from_device_store()
            dev = self.device_store.device_info
            if dev and dev.is_fastboot and not dev.current_slot and not self.device_store.is_reading:
                self.device_store.refresh(
                    self.tool_manager.resolve_fastboot_exe(),
                    silent=True,
                    adb_exe=self.tool_manager.resolve_adb_exe(),
                )
            else:
                self.device_store.ensure_loaded(
                    self.tool_manager.resolve_fastboot_exe(),
                    adb_exe=self.tool_manager.resolve_adb_exe(),
                )
        elif index == self.PAGE_QUICK_TOOLS:
            self._quick_tools_page.sync_from_device_store()
            self.device_store.ensure_loaded(
                self.tool_manager.resolve_fastboot_exe(),
                adb_exe=self.tool_manager.resolve_adb_exe(),
            )
        elif index == self.PAGE_DEBLOAT:
            self._debloat_page.sync_from_device_store(auto_scan_if_empty=True)
            self.device_store.ensure_loaded(
                self.tool_manager.resolve_fastboot_exe(),
                adb_exe=self.tool_manager.resolve_adb_exe(),
            )
        elif index == self.PAGE_SCRCPY:
            self._scrcpy_page.sync_from_device_store()
            self.device_store.ensure_loaded(
                self.tool_manager.resolve_fastboot_exe(),
                adb_exe=self.tool_manager.resolve_adb_exe(),
            )
        elif index == self.PAGE_TOOLKIT:
            self._toolkit_page.sync_from_device_store()
            self.device_store.ensure_loaded(
                self.tool_manager.resolve_fastboot_exe(),
                adb_exe=self.tool_manager.resolve_adb_exe(),
            )
        elif index == self.PAGE_TERMINAL:
            self._terminal_page.ensure_started()

    def _set_language(self, lang: str) -> None:
        self.config_store.settings.language = lang
        self.config_store.save()
        self.i18n.set_language(lang)

    def _on_language_switched(self, lang: str) -> None:
        self._settings_page.sync_language_combo(lang)
        self._retranslate_all()

    def _retranslate_all(self) -> None:
        t = self.i18n.t
        self._brand_title.setText(t("app.short_title"))
        self._brand_subtitle.setText(t("app.subtitle"))
        self._rail_safe_title.setText(t("app.safety_rail_title"))
        self._rail_safe_desc.setText(t("app.safety_rail_desc"))

        for idx, (_icon, key) in enumerate(self.NAV_DEFS):
            label = escape_btn_text(t(key))
            if idx == self.PAGE_TOOLS and self._missing_core_tools:
                label = f"{label}  •"
            self._nav_buttons[idx].setText(label)

        self._page_title_lbl.setText(t(self.PAGE_TITLES[self._active_page_idx]))
        self._read_device_btn.setText(
            t("topbar.reading_device")
            if self.device_store.is_reading
            else t("topbar.read_device")
        )

        is_vi = self.i18n.language == "vi"
        set_dynamic_prop(self._btn_vi, "active", is_vi)
        set_dynamic_prop(self._btn_en, "active", not is_vi)

        self._refresh_device_pill()
        self._driver_banner.retranslate()
        self._convert_page.retranslate()
        self._flash_page.retranslate()
        self._quick_tools_page.retranslate()
        self._debloat_page.retranslate()
        self._scrcpy_page.retranslate()
        self._vendor_boot_page.retranslate()
        self._toolkit_page.retranslate()
        self._terminal_page.retranslate()
        self._tools_page.retranslate()
        self._settings_page.retranslate()

    def _on_tools_updated(self, statuses: Dict[str, ToolStatus]) -> None:
        core_ok = (
            statuses.get("payload_dumper", ToolStatus("payload_dumper", "", False)).found
            and statuses.get("platform_tools", ToolStatus("platform_tools", "", False)).found
        )
        self._missing_core_tools = not core_ok
        tools_label = escape_btn_text(self.i18n.t("nav.tools"))
        if self._missing_core_tools:
            tools_label = f"{tools_label}  •"
        self._nav_buttons[self.PAGE_TOOLS].setText(tools_label)
        self._scrcpy_page.refresh_tool_status()
        self._settings_page.sync_urls_from_settings()

    def _open_converted_in_flash(self, output_dir: str) -> None:
        self._flash_page.load_rom_folder(output_dir)
        self.switch_page(self.PAGE_FLASH)

    # ================= SHARED DEVICE STATE =================
    def read_connected_device(self) -> None:
        fastboot_exe = self.tool_manager.resolve_fastboot_exe()
        adb_exe = self.tool_manager.resolve_adb_exe()
        self.device_store.refresh(fastboot_exe, silent=False, adb_exe=adb_exe)

    def _on_device_reading_changed(self, reading: bool) -> None:
        t = self.i18n.t
        self._read_device_btn.setEnabled(not reading)
        self._read_device_btn.setText(
            t("topbar.reading_device") if reading else t("topbar.read_device")
        )

    def _on_device_changed(self, info: Optional[DeviceInfo]) -> None:
        self._refresh_device_pill()
        self._toolkit_page.set_connected_device(info)
        # On Windows: if no device was detected and driver status hasn't confirmed all installed,
        # trigger a lightweight background driver check (respecting session dismissal).
        if IS_WINDOWS and (info is None or not info.is_connected) and not self._driver_banner_dismissed:
            if self._driver_status is None:
                self._run_driver_check()
            elif not self._driver_status.all_required_installed:
                self._driver_banner.set_missing_drivers(self._driver_status.missing_drivers)
                self._driver_banner_wrap.setVisible(True)

    def _on_device_read_failed(self, msg: str, is_silent: bool) -> None:
        self._device_pill.set_state(
            self.i18n.t("topbar.no_device"), "warning", "alert_triangle"
        )
        if not is_silent:
            QMessageBox.warning(self, self.i18n.t("common.warning"), msg)

    def _refresh_device_pill(self) -> None:
        t = self.i18n.t
        dev = self.device_store.device_info
        if not dev or not dev.is_connected:
            self._device_pill.set_state(t("topbar.no_device"), "neutral", "smartphone")
            return

        if dev.is_adb:
            state_key_map = {
                "device": "topbar.adb_state_device",
                "recovery": "topbar.adb_state_recovery",
                "sideload": "topbar.adb_state_sideload",
                "unauthorized": "topbar.adb_state_unauthorized",
                "offline": "topbar.adb_state_offline",
            }
            state_lbl = t(state_key_map.get(dev.adb_state, "topbar.adb_state_device"))
            unauth = dev.adb_state in ("unauthorized", "offline")
            self._device_pill.set_state(
                t(
                    "topbar.adb_connected",
                    product=dev.product or dev.model or dev.serial,
                    state=state_lbl,
                ),
                "warning" if unauth else "info",
                "alert_triangle" if unauth else "smartphone",
            )
            return

        if dev.unlocked is True:
            lock_state = t("topbar.unlocked")
            variant = "success"
        elif dev.unlocked is False:
            lock_state = t("topbar.locked")
            variant = "danger"
        else:
            lock_state = t("topbar.lock_unknown")
            variant = "info"

        self._device_pill.set_state(
            t(
                "topbar.device_connected",
                product=dev.product or dev.serial,
                slot=(dev.current_slot or "—").upper(),
                lock_state=lock_state,
            ),
            variant,
            "smartphone",
        )

    # ================= QUALCOMM & MEDIATEK USB DRIVERS =================
    def _run_driver_check(self) -> None:
        if self._driver_check_worker and self._driver_check_worker.isRunning():
            return
        self._tools_page.set_driver_status(None)
        worker = DriverCheckWorker(parent=self)
        worker.checked.connect(self._on_driver_checked)
        self._driver_check_worker = worker
        worker.start()

    def _on_driver_checked(self, result: DriverCheckResult) -> None:
        self._driver_status = result
        self._tools_page.set_driver_status(result)
        if result.all_required_installed:
            self._driver_banner_wrap.setVisible(False)
            self._tools_page.append_log("OK", self.i18n.t("drivers.status_already"))
        else:
            missing_str = ", ".join(result.missing_drivers)
            self._tools_page.append_log("WARN", f"Missing USB drivers: {missing_str}")
            self._driver_banner.set_missing_drivers(result.missing_drivers)
            if not self._driver_banner_dismissed:
                self._driver_banner_wrap.setVisible(True)

    def _dismiss_driver_banner(self) -> None:
        self._driver_banner_dismissed = True
        self._driver_banner_wrap.setVisible(False)

    def _open_driver_update_url(self) -> None:
        QDesktopServices.openUrl(QUrl(DRIVER_UPDATE_URL))
        self._tools_page.append_log("INFO", f"Opened driver download/update link: {DRIVER_UPDATE_URL}")

    def _on_install_drivers_requested(self) -> None:
        if self._driver_install_worker and self._driver_install_worker.isRunning():
            return
        t = self.i18n.t

        # Refresh local package check before prompting UAC
        drv_dir, inf_files, installers = discover_local_driver_packages()
        if self._driver_status and self._driver_status.all_required_installed:
            self._tools_page.append_log("OK", t("drivers.status_already"))
            QMessageBox.information(self, t("common.success"), t("drivers.status_already"))
            return

        if not inf_files and not installers:
            msg = t("drivers.status_not_found")
            self._tools_page.append_log("WARN", msg)
            ans = QMessageBox.question(
                self,
                t("drivers.section_title"),
                f"{msg}\n\n{t('drivers.open_link_prompt')}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ans == QMessageBox.StandardButton.Yes:
                self._open_driver_update_url()
            return

        confirm = QMessageBox.question(
            self,
            t("drivers.confirm_title"),
            t("drivers.confirm_body", path=str(drv_dir)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            self._tools_page.append_log("WARN", t("drivers.status_cancelled"))
            return

        self._tools_page.set_driver_busy(True)
        self._driver_banner.set_busy(True)

        worker = DriverInstallWorker(drivers_dir=drv_dir, parent=self)
        worker.log_message.connect(self._tools_page.append_log)
        worker.finished_result.connect(self._on_driver_install_finished)
        self._driver_install_worker = worker
        worker.start()

    def _on_driver_install_finished(self, res: DriverInstallResult) -> None:
        self._tools_page.set_driver_busy(False)
        self._driver_banner.set_busy(False)
        t = self.i18n.t

        if res.status == DriverInstallStatus.ALREADY_INSTALLED:
            QMessageBox.information(self, t("common.success"), t("drivers.status_already"))
        elif res.status == DriverInstallStatus.INSTALLED:
            QMessageBox.information(self, t("common.success"), t("drivers.status_installed"))
            self._run_driver_check()
        elif res.status == DriverInstallStatus.CANCELLED:
            QMessageBox.warning(self, t("common.warning"), t("drivers.status_cancelled"))
        elif res.status == DriverInstallStatus.PACKAGE_NOT_FOUND:
            QMessageBox.warning(self, t("common.warning"), t("drivers.status_not_found"))
        else:
            QMessageBox.critical(
                self,
                t("common.error"),
                t("drivers.status_failed", code=res.exit_code),
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        self._startup_driver_timer.stop()
        busy = (
            self._convert_page.is_busy()
            or self._flash_page.is_busy()
            or self._quick_tools_page.is_busy()
            or self._debloat_page.is_busy()
            or self._scrcpy_page.is_busy()
            or self._vendor_boot_page.is_busy()
            or self._toolkit_page.is_busy()
            or self._tools_page.is_busy()
        )
        if busy:
            ans = QMessageBox.warning(
                self,
                APP_NAME,
                "A background operation is currently running. Stop active tasks and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._convert_page.cancel_active_jobs()
            self._debloat_page.cancel_active_jobs()
            self._scrcpy_page.cancel_active_jobs()
            self._toolkit_page.cancel_active_jobs()
            self._tools_page.cancel_active_jobs()
        self._terminal_page.shutdown()
        if self._driver_check_worker and self._driver_check_worker.isRunning():
            self._driver_check_worker.wait(1500)
        event.accept()
