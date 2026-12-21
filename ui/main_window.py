"""Main application window with sidebar navigation rail, top status strip, and stacked pages."""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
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
from core.device_manager import DeviceReadWorker
from core.i18n import I18nManager
from core.models import APP_NAME, DeviceInfo, ToolStatus
from core.tool_manager import ToolManager
from ui.convert_page import ConvertPage
from ui.flash_page import FlashPage
from ui.icons import svg_icon, svg_pixmap
from ui.settings_page import SettingsPage
from ui.theme import TOKENS as T
from ui.tools_page import ToolsPage
from ui.widgets import StatusPill, escape_btn_text, set_dynamic_prop


class MainWindow(QMainWindow):
    """App Shell for Xiaomi Recovery-to-Fastboot Studio."""

    PAGE_TITLES = (
        "convert.page_title",
        "flash.page_title",
        "tools.page_title",
        "settings.page_title",
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config_store = ConfigStore()
        self.i18n = I18nManager(initial_lang=self.config_store.settings.language)
        self.tool_manager = ToolManager(self.config_store.settings)

        self._device_info: Optional[DeviceInfo] = None
        self._device_worker: Optional[DeviceReadWorker] = None
        self._active_page_idx: int = 0
        self._missing_core_tools: bool = False

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(svg_icon("brand", T.accent, size=24))
        self.resize(1340, 840)
        self.setMinimumSize(1080, 680)

        self._build_ui()
        self.i18n.subscribe(self._on_language_switched)
        self._retranslate_all()
        self._tools_page.refresh_statuses(probe_versions=False)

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
        nav_defs = [
            ("convert", "nav.convert"),
            ("flash", "nav.flash"),
            ("tools", "nav.tools"),
            ("settings", "nav.settings"),
        ]
        for idx, (icon_name, _key) in enumerate(nav_defs):
            btn = QPushButton()
            btn.setProperty("navItem", True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(svg_icon(icon_name, T.text_secondary, size=17))
            btn.clicked.connect(lambda _=False, i=idx: self.switch_page(i))
            rail_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        self._nav_icon_names = [d[0] for d in nav_defs]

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

        # Stacked Workspace Pages
        self._stack = QStackedWidget()

        self._convert_page = ConvertPage(self.i18n, self.config_store, self.tool_manager)
        self._flash_page = FlashPage(self.i18n, self.tool_manager)
        self._tools_page = ToolsPage(self.i18n, self.config_store, self.tool_manager)
        self._settings_page = SettingsPage(self.i18n, self.config_store)

        self._stack.addWidget(self._convert_page)
        self._stack.addWidget(self._flash_page)
        self._stack.addWidget(self._tools_page)
        self._stack.addWidget(self._settings_page)

        # Wire cross-page signals
        self._convert_page.open_in_flash_requested.connect(self._open_converted_in_flash)
        self._convert_page.open_tools_requested.connect(lambda: self.switch_page(2))
        self._convert_page.request_device_read.connect(self.read_connected_device)
        self._flash_page.request_device_read.connect(self.read_connected_device)
        self._tools_page.tools_updated.connect(self._on_tools_updated)
        self._settings_page.language_changed.connect(self._set_language)
        self._settings_page.settings_saved.connect(self._tools_page.sync_urls_from_settings)

        content_col.addWidget(self._stack, 1)
        root.addLayout(content_col, 1)

        self.switch_page(0)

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

        nav_keys = ("nav.convert", "nav.flash", "nav.tools", "nav.settings")
        for idx, key in enumerate(nav_keys):
            label = escape_btn_text(t(key))
            if idx == 2 and self._missing_core_tools:
                label = f"{label}  •"
            self._nav_buttons[idx].setText(label)

        self._page_title_lbl.setText(t(self.PAGE_TITLES[self._active_page_idx]))
        self._read_device_btn.setText(t("topbar.read_device"))

        is_vi = self.i18n.language == "vi"
        set_dynamic_prop(self._btn_vi, "active", is_vi)
        set_dynamic_prop(self._btn_en, "active", not is_vi)

        self._refresh_device_pill()
        self._convert_page.retranslate()
        self._flash_page.retranslate()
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
        self._nav_buttons[2].setText(tools_label)
        self._settings_page.sync_urls_from_settings()

    def _open_converted_in_flash(self, output_dir: str) -> None:
        self._flash_page.load_rom_folder(output_dir)
        self.switch_page(1)

    def read_connected_device(self) -> None:
        if self._device_worker and self._device_worker.isRunning():
            return
        fastboot_exe = self.tool_manager.resolve_fastboot_exe()
        self._read_device_btn.setEnabled(False)
        self._read_device_btn.setText(self.i18n.t("topbar.reading_device"))

        worker = DeviceReadWorker(fastboot_exe, self)
        worker.device_read.connect(self._on_device_read)
        worker.failed.connect(self._on_device_read_failed)
        self._device_worker = worker
        worker.start()

    def _on_device_read(self, info: Optional[DeviceInfo]) -> None:
        self._read_device_btn.setEnabled(True)
        self._read_device_btn.setText(self.i18n.t("topbar.read_device"))
        self._device_info = info
        self._refresh_device_pill()
        self._convert_page.set_device_info(info)
        self._flash_page.set_device_info(info)

    def _on_device_read_failed(self, msg: str) -> None:
        self._read_device_btn.setEnabled(True)
        self._read_device_btn.setText(self.i18n.t("topbar.read_device"))
        self._device_pill.set_state(self.i18n.t("topbar.no_device"), "warning", "alert_triangle")
        QMessageBox.warning(self, self.i18n.t("common.warning"), msg)

    def _refresh_device_pill(self) -> None:
        t = self.i18n.t
        dev = self._device_info
        if not dev or not dev.is_connected:
            self._device_pill.set_state(t("topbar.no_device"), "neutral", "smartphone")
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
                slot=(dev.current_slot or "?").upper(),
                lock_state=lock_state,
            ),
            variant,
            "smartphone",
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        busy = (
            self._convert_page.is_busy()
            or self._flash_page.is_busy()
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
            self._tools_page.cancel_active_jobs()
        event.accept()
