"""ADB Xiaomi Debloater page: automatic safe bloatware removal + manual per-app selection & restore."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.debloater import (
    AdbDebloatWorker,
    AdbPackageScanWorker,
    AppCategory,
    InstalledAppInfo,
)
from core.device_manager import DeviceStateStore
from core.i18n import I18nManager
from core.models import DeviceInfo
from core.tool_manager import ToolManager
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import (
    AlertBanner,
    CheckableHeaderView,
    LogConsole,
    StatusPill,
    escape_btn_text,
    set_dynamic_prop,
)


class DebloatPage(QWidget):
    """Detects installed apps over ADB for automatic Xiaomi bloatware removal and manual per-app management."""

    request_device_read = Signal()
    request_reboot_to_system = Signal()

    def __init__(
        self,
        i18n: I18nManager,
        tool_manager: ToolManager,
        device_store: Optional[DeviceStateStore] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.tool_manager = tool_manager
        self.device_store = device_store

        self._device_info: Optional[DeviceInfo] = (
            device_store.device_info if device_store else None
        )
        self._apps: List[InstalledAppInfo] = []
        self._apps_by_pkg: Dict[str, InstalledAppInfo] = {}
        self._selected_pkgs: Dict[str, bool] = {}
        self._filter_mode: str = "all"  # all | safe_bloat | optional | user | system | uninstalled
        self._populating_table: bool = False
        self._last_scanned_serial: str = ""

        self._scan_worker: Optional[AdbPackageScanWorker] = None
        self._debloat_worker: Optional[AdbDebloatWorker] = None

        self._build_ui()
        if self.device_store is not None:
            self.device_store.device_changed.connect(self.set_device_info)
            self.device_store.reading_changed.connect(self._on_device_reading_changed)
        self.retranslate()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        top_widget = QWidget()
        top_lay = QVBoxLayout(top_widget)
        top_lay.setContentsMargins(0, 0, 0, 0)
        top_lay.setSpacing(10)

        # ================= TOP ADB DEVICE & AUTO-DEBLOAT PANEL =================
        dev_panel = QFrame()
        dev_panel.setProperty("panel", True)
        dev_lay = QVBoxLayout(dev_panel)
        dev_lay.setContentsMargins(14, 10, 14, 10)
        dev_lay.setSpacing(8)

        dev_hdr = QHBoxLayout()
        dev_hdr.setSpacing(8)
        dev_ic = QLabel()
        dev_ic.setPixmap(svg_pixmap("sparkles", T.accent, size=16))
        self._dev_title_lbl = QLabel()
        self._dev_title_lbl.setProperty("role", "sectionTitle")
        self._adb_pill = StatusPill("", "neutral", "smartphone")

        self._scan_btn = QPushButton()
        self._scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scan_btn.setIcon(svg_icon("refresh", T.text_primary, size=14))
        self._scan_btn.clicked.connect(self.scan_packages)

        self._auto_debloat_btn = QPushButton()
        self._auto_debloat_btn.setProperty("variant", "primary")
        self._auto_debloat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._auto_debloat_btn.setIcon(svg_icon("sparkles", T.accent_on, size=14))
        self._auto_debloat_btn.clicked.connect(self._on_auto_debloat_clicked)

        dev_hdr.addWidget(dev_ic)
        dev_hdr.addWidget(self._dev_title_lbl, 1)
        dev_hdr.addWidget(self._adb_pill)
        dev_hdr.addWidget(self._scan_btn)
        dev_hdr.addWidget(self._auto_debloat_btn)
        dev_lay.addLayout(dev_hdr)

        dev_sub_row = QHBoxLayout()
        dev_sub_row.setSpacing(10)
        self._dev_detail_lbl = QLabel()
        self._dev_detail_lbl.setProperty("role", "monoMuted")
        self._dev_detail_lbl.setWordWrap(True)

        self._reboot_sys_btn = QPushButton()
        self._reboot_sys_btn.setProperty("variant", "subtle")
        self._reboot_sys_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reboot_sys_btn.setIcon(svg_icon("power", T.success_fg, size=13))
        self._reboot_sys_btn.setVisible(False)
        self._reboot_sys_btn.clicked.connect(self.request_reboot_to_system.emit)

        dev_sub_row.addWidget(self._dev_detail_lbl, 1)
        dev_sub_row.addWidget(self._reboot_sys_btn)
        dev_lay.addLayout(dev_sub_row)

        self._notice_banner = AlertBanner("warning", "", "")
        self._notice_banner.setVisible(False)
        dev_lay.addWidget(self._notice_banner)

        top_lay.addWidget(dev_panel)

        # ================= INSTALLED APPS TABLE PANEL =================
        table_panel = QFrame()
        table_panel.setProperty("panel", True)
        tbl_lay = QVBoxLayout(table_panel)
        tbl_lay.setContentsMargins(14, 10, 14, 10)
        tbl_lay.setSpacing(8)

        # Search + Filter chips row
        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self._search_input = QLineEdit()
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._apply_table_filter)

        self._select_bloat_btn = QPushButton()
        self._select_bloat_btn.setProperty("variant", "subtle")
        self._select_bloat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_bloat_btn.setIcon(svg_icon("sparkles", T.accent, size=13))
        self._select_bloat_btn.clicked.connect(self._select_safe_bloat_only)

        search_row.addWidget(self._search_input, 1)
        search_row.addWidget(self._select_bloat_btn)
        tbl_lay.addLayout(search_row)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)
        self._filter_chips: Dict[str, QPushButton] = {}
        for mode in ("all", "safe_bloat", "optional", "user", "system", "uninstalled"):
            chip = QPushButton()
            chip.setProperty("chip", True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, m=mode: self._set_filter_mode(m))
            chips_row.addWidget(chip)
            self._filter_chips[mode] = chip
        chips_row.addStretch(1)
        tbl_lay.addLayout(chips_row)

        # Summary + Select All / Deselect All row
        sum_row = QHBoxLayout()
        sum_row.setSpacing(6)
        self._summary_lbl = QLabel()
        self._summary_lbl.setProperty("role", "monoMuted")
        self._summary_lbl.setWordWrap(True)

        self._sel_all_btn = QPushButton()
        self._sel_all_btn.setProperty("variant", "subtle")
        self._sel_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sel_all_btn.clicked.connect(lambda: self._set_visible_checked(True))

        self._sel_none_btn = QPushButton()
        self._sel_none_btn.setProperty("variant", "subtle")
        self._sel_none_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sel_none_btn.clicked.connect(lambda: self._set_visible_checked(False))

        sum_row.addWidget(self._summary_lbl, 1)
        sum_row.addWidget(self._sel_all_btn)
        sum_row.addWidget(self._sel_none_btn)
        tbl_lay.addLayout(sum_row)

        # Apps QTableWidget with master tri-state header checkbox
        self._table = QTableWidget(0, 4)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(30)
        self._table.setShowGrid(False)
        self._table.itemChanged.connect(self._on_table_item_changed)

        self._header_view = CheckableHeaderView(0, self._table)
        self._header_view.toggled_all.connect(self._set_visible_checked)
        self._table.setHorizontalHeader(self._header_view)
        self._header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 78)
        self._header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 158)

        tbl_lay.addWidget(self._table, 1)

        # Action Bar + Progress Strip
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self._status_lbl = QLabel()
        self._status_lbl.setProperty("role", "secondary")
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFixedWidth(180)
        self._progress_bar.setVisible(False)

        self._uninstall_btn = QPushButton()
        self._uninstall_btn.setProperty("variant", "danger")
        self._uninstall_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._uninstall_btn.setIcon(svg_icon("trash", T.danger_btn_on, size=14))
        self._uninstall_btn.clicked.connect(self._on_manual_uninstall_clicked)

        self._restore_btn = QPushButton()
        self._restore_btn.setProperty("variant", "primary")
        self._restore_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._restore_btn.setIcon(svg_icon("rotate_ccw", T.accent_on, size=14))
        self._restore_btn.setVisible(False)
        self._restore_btn.clicked.connect(self._on_restore_clicked)

        self._cancel_btn = QPushButton()
        self._cancel_btn.setProperty("variant", "danger")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.setIcon(svg_icon("square", T.danger_btn_on, size=13))
        self._cancel_btn.setVisible(False)
        self._cancel_btn.clicked.connect(self.cancel_active_jobs)

        act_row.addWidget(self._status_lbl, 1)
        act_row.addWidget(self._progress_bar)
        act_row.addWidget(self._uninstall_btn)
        act_row.addWidget(self._restore_btn)
        act_row.addWidget(self._cancel_btn)
        tbl_lay.addLayout(act_row)

        top_lay.addWidget(table_panel, 1)

        # ================= BOTTOM LOG CONSOLE =================
        self._log_console = LogConsole(self.i18n, "debloat.log_section")

        splitter.addWidget(top_widget)
        splitter.addWidget(self._log_console)
        splitter.setStretchFactor(0, 74)
        splitter.setStretchFactor(1, 26)
        root.addWidget(splitter, 1)

        self._set_filter_mode("all")

    def is_busy(self) -> bool:
        return bool(
            (self._scan_worker and self._scan_worker.isRunning())
            or (self._debloat_worker and self._debloat_worker.isRunning())
        )

    def cancel_active_jobs(self) -> None:
        if self._debloat_worker and self._debloat_worker.isRunning():
            self._cancel_btn.setEnabled(False)
            self._debloat_worker.cancel()
        if self._scan_worker and self._scan_worker.isRunning():
            self._scan_worker.cancel()

    def _is_adb_ready(self) -> bool:
        return bool(
            self._device_info
            and self._device_info.is_adb
            and self._device_info.adb_state == "device"
        )

    def sync_from_device_store(self, auto_scan_if_empty: bool = False) -> None:
        if self.device_store is not None:
            self._device_info = self.device_store.device_info
            self._on_device_reading_changed(self.device_store.is_reading)
        self._refresh_device_ui()
        if (
            auto_scan_if_empty
            and self._is_adb_ready()
            and self._device_info
            and (not self._apps or self._last_scanned_serial != self._device_info.serial)
            and not self.is_busy()
        ):
            self.scan_packages()

    def set_device_info(self, device: Optional[DeviceInfo]) -> None:
        self._device_info = device
        self._refresh_device_ui()

    def _on_device_reading_changed(self, _reading: bool) -> None:
        self._refresh_device_ui()

    def retranslate(self) -> None:
        t = self.i18n.t
        self._log_console.retranslate()
        self._dev_title_lbl.setText(t("debloat.device_section"))
        self._scan_btn.setText(t("debloat.scan_btn"))
        self._auto_debloat_btn.setText(escape_btn_text(t("debloat.auto_btn")))
        self._reboot_sys_btn.setText(t("debloat.reboot_system_btn"))
        self._select_bloat_btn.setText(escape_btn_text(t("debloat.select_bloat_btn")))
        self._search_input.setPlaceholderText(t("debloat.search_placeholder"))
        self._sel_all_btn.setText(t("debloat.select_visible_all"))
        self._sel_none_btn.setText(t("debloat.select_visible_none"))
        self._cancel_btn.setText(t("debloat.cancel_btn"))

        self._table.setHorizontalHeaderLabels(
            [
                t("debloat.col_use"),
                t("debloat.col_pkg"),
                t("debloat.col_name"),
                t("debloat.col_cat"),
            ]
        )

        if not self.is_busy():
            self._status_lbl.setText(t("debloat.status_idle"))

        if self._apps:
            self._populate_table()
        self._refresh_filter_chip_counts()
        self._refresh_device_ui()
        self._refresh_selection_summary()

    def _refresh_device_ui(self) -> None:
        t = self.i18n.t
        dev = self._device_info
        busy = self.is_busy()

        if not dev or not dev.is_connected:
            self._adb_pill.set_state(t("quick.transport_none"), "neutral", "smartphone")
            self._dev_detail_lbl.setText(t("debloat.device_need_adb"))
            self._reboot_sys_btn.setVisible(False)
            self._notice_banner.setVisible(False)
            self._scan_btn.setEnabled(False)
            self._auto_debloat_btn.setEnabled(False)
            self._refresh_action_buttons()
            return

        if dev.is_fastboot:
            self._adb_pill.set_state(t("quick.transport_fastboot"), "warning", "flash")
            self._dev_detail_lbl.setText(t("debloat.device_in_fastboot"))
            self._reboot_sys_btn.setVisible(True)
            self._reboot_sys_btn.setEnabled(not busy)
            self._notice_banner.setVisible(False)
            self._scan_btn.setEnabled(False)
            self._auto_debloat_btn.setEnabled(False)
            self._refresh_action_buttons()
            return

        # ADB transport
        self._reboot_sys_btn.setVisible(False)
        if dev.adb_state != "device":
            self._adb_pill.set_state(
                f"ADB ({dev.adb_state or 'unknown'})", "warning", "alert_triangle"
            )
            self._dev_detail_lbl.setText(t("debloat.device_unauth"))
            self._notice_banner.set_content("warning", t("common.warning"), t("debloat.device_unauth"))
            self._notice_banner.setVisible(True)
            self._scan_btn.setEnabled(False)
            self._auto_debloat_btn.setEnabled(False)
            self._refresh_action_buttons()
            return

        self._notice_banner.setVisible(False)
        self._adb_pill.set_state("ADB Ready", "success", "check_circle")
        self._dev_detail_lbl.setText(
            t(
                "debloat.device_ready",
                device=dev.product or t("common.unknown"),
                model=dev.model or "—",
                serial=dev.serial,
                android=dev.android_version or "?",
            )
        )
        self._scan_btn.setEnabled(not busy)
        has_safe_bloat = any(
            not a.is_uninstalled and a.category == AppCategory.SAFE_BLOAT for a in self._apps
        )
        self._auto_debloat_btn.setEnabled((not busy) and has_safe_bloat)
        self._refresh_action_buttons()

    # ================= SCANNING & TABLE POPULATION =================
    def scan_packages(self) -> None:
        if self.is_busy():
            return
        if not self._is_adb_ready() or not self._device_info:
            self.request_device_read.emit()
            return

        adb_exe = self.tool_manager.resolve_adb_exe()
        self._progress_bar.setRange(0, 0)
        self._progress_bar.setVisible(True)
        self._status_lbl.setText(self.i18n.t("debloat.scanning"))

        worker = AdbPackageScanWorker(adb_exe, self._device_info.serial, self)
        worker.log_message.connect(self._log_console.append_log)
        worker.finished_ok.connect(self._on_scan_ok)
        worker.failed.connect(self._on_scan_failed)
        worker.finished.connect(worker.deleteLater)
        self._scan_worker = worker
        worker.start()
        self._set_busy_ui(True)

    def _on_scan_ok(self, apps: List[InstalledAppInfo]) -> None:
        if self._scan_worker is not None:
            self._scan_worker.wait(500)
            self._scan_worker = None
        self._set_busy_ui(False)
        self._progress_bar.setVisible(False)
        self._apps = list(apps)
        self._apps_by_pkg = {a.package_name: a for a in apps}
        self._selected_pkgs = {a.package_name: False for a in apps}
        if self._device_info:
            self._last_scanned_serial = self._device_info.serial
        self._populate_table()
        self._refresh_filter_chip_counts()
        self._refresh_device_ui()
        self._status_lbl.setText(self.i18n.t("debloat.status_idle"))

    def _on_scan_failed(self, err: str) -> None:
        if self._scan_worker is not None:
            self._scan_worker.wait(500)
            self._scan_worker = None
        self._set_busy_ui(False)
        self._progress_bar.setVisible(False)
        self._notice_banner.set_content("danger", self.i18n.t("common.error"), err)
        self._notice_banner.setVisible(True)
        self._status_lbl.setText(err)

    def _category_display(self, app: InstalledAppInfo) -> tuple[str, str]:
        t = self.i18n.t
        if app.is_uninstalled:
            return t("debloat.cat_uninstalled"), T.text_muted
        mapping = {
            AppCategory.SAFE_BLOAT: (t("debloat.cat_safe_bloat"), T.accent_soft_fg),
            AppCategory.OPTIONAL_MIUI: (t("debloat.cat_optional"), T.info_fg),
            AppCategory.USER_APP: (t("debloat.cat_user"), T.success_fg),
            AppCategory.SYSTEM_OTHER: (t("debloat.cat_system"), T.text_secondary),
            AppCategory.CRITICAL: (t("debloat.cat_critical"), T.danger_fg),
        }
        return mapping.get(app.category, (t("debloat.cat_system"), T.text_secondary))

    def _populate_table(self) -> None:
        self._populating_table = True
        try:
            self._table.setRowCount(len(self._apps))
            mono_font = QFont("Cascadia Mono", 9)
            mono_font.setStyleHint(QFont.StyleHint.Monospace)
            lang = self.i18n.language

            for row, app in enumerate(self._apps):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(
                    Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                checked = self._selected_pkgs.get(app.package_name, False)
                chk_item.setCheckState(
                    Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                )
                chk_item.setData(Qt.ItemDataRole.UserRole, app.package_name)

                pkg_item = QTableWidgetItem(app.package_name)
                pkg_item.setFont(mono_font)

                desc_item = QTableWidgetItem(app.display_label(lang))

                cat_txt, cat_col = self._category_display(app)
                cat_item = QTableWidgetItem(cat_txt)
                cat_item.setForeground(QColor(cat_col))
                if app.category == AppCategory.CRITICAL and not app.is_uninstalled:
                    bold_f = QFont(cat_item.font())
                    bold_f.setBold(True)
                    cat_item.setFont(bold_f)

                self._table.setItem(row, 0, chk_item)
                self._table.setItem(row, 1, pkg_item)
                self._table.setItem(row, 2, desc_item)
                self._table.setItem(row, 3, cat_item)
        finally:
            self._populating_table = False

        self._apply_table_filter()

    def _set_filter_mode(self, mode: str) -> None:
        self._filter_mode = mode
        for m, chip in self._filter_chips.items():
            set_dynamic_prop(chip, "active", m == mode)
        # Clear cross-mode selections cleanly when toggling between installed & uninstalled views
        want_uninstalled = mode == "uninstalled"
        for pkg, app in self._apps_by_pkg.items():
            if app.is_uninstalled != want_uninstalled:
                self._selected_pkgs[pkg] = False
        self._sync_selection_to_rows()
        self._apply_table_filter()

    def _matches_filter(self, app: InstalledAppInfo, query: str) -> bool:
        if self._filter_mode == "uninstalled":
            if not app.is_uninstalled:
                return False
        else:
            if app.is_uninstalled:
                return False
            if self._filter_mode == "safe_bloat" and app.category != AppCategory.SAFE_BLOAT:
                return False
            if self._filter_mode == "optional" and app.category != AppCategory.OPTIONAL_MIUI:
                return False
            if self._filter_mode == "user" and app.category != AppCategory.USER_APP:
                return False
            if self._filter_mode == "system" and app.category not in (
                AppCategory.SYSTEM_OTHER,
                AppCategory.CRITICAL,
            ):
                return False

        if query:
            haystack = f"{app.package_name} {app.label_vi} {app.label_en}".lower()
            if query not in haystack:
                return False
        return True

    def _apply_table_filter(self) -> None:
        query = self._search_input.text().strip().lower()
        for row, app in enumerate(self._apps):
            self._table.setRowHidden(row, not self._matches_filter(app, query))
        self._update_header_check_state()
        self._refresh_selection_summary()
        self._refresh_action_buttons()

    def _refresh_filter_chip_counts(self) -> None:
        t = self.i18n.t
        active = [a for a in self._apps if not a.is_uninstalled]
        counts = {
            "all": len(active),
            "safe_bloat": sum(1 for a in active if a.category == AppCategory.SAFE_BLOAT),
            "optional": sum(1 for a in active if a.category == AppCategory.OPTIONAL_MIUI),
            "user": sum(1 for a in active if a.category == AppCategory.USER_APP),
            "system": sum(
                1 for a in active if a.category in (AppCategory.SYSTEM_OTHER, AppCategory.CRITICAL)
            ),
            "uninstalled": sum(1 for a in self._apps if a.is_uninstalled),
        }
        keys = {
            "all": "debloat.filter_all",
            "safe_bloat": "debloat.filter_bloat",
            "optional": "debloat.filter_optional",
            "user": "debloat.filter_user",
            "system": "debloat.filter_system",
            "uninstalled": "debloat.filter_uninstalled",
        }
        for mode, chip in self._filter_chips.items():
            chip.setText(t(keys[mode], count=counts[mode]))

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._populating_table or item.column() != 0:
            return
        pkg = item.data(Qt.ItemDataRole.UserRole)
        if pkg:
            self._selected_pkgs[pkg] = item.checkState() == Qt.CheckState.Checked
            self._update_header_check_state()
            self._refresh_selection_summary()
            self._refresh_action_buttons()

    def _sync_selection_to_rows(self) -> None:
        self._populating_table = True
        try:
            for row in range(self._table.rowCount()):
                chk = self._table.item(row, 0)
                if not chk:
                    continue
                pkg = chk.data(Qt.ItemDataRole.UserRole)
                chk.setCheckState(
                    Qt.CheckState.Checked
                    if self._selected_pkgs.get(pkg, False)
                    else Qt.CheckState.Unchecked
                )
        finally:
            self._populating_table = False

    def _set_visible_checked(self, checked: bool) -> None:
        """Toggle all visible rows; protects CRITICAL core system packages from accidental bulk-select."""
        for row in range(self._table.rowCount()):
            if self._table.isRowHidden(row):
                continue
            chk = self._table.item(row, 0)
            if not chk:
                continue
            pkg = chk.data(Qt.ItemDataRole.UserRole)
            app = self._apps_by_pkg.get(pkg)
            if not app:
                continue
            if checked and app.category == AppCategory.CRITICAL and not app.is_uninstalled:
                # Never auto-check critical bootloop-risk packages during Select All
                continue
            self._selected_pkgs[pkg] = checked
        self._sync_selection_to_rows()
        self._update_header_check_state()
        self._refresh_selection_summary()
        self._refresh_action_buttons()

    def _select_safe_bloat_only(self) -> None:
        """Quickly check only installed SAFE_BLOAT Xiaomi packages and switch to the bloat filter."""
        if not self._apps:
            return
        for app in self._apps:
            self._selected_pkgs[app.package_name] = (
                (not app.is_uninstalled) and app.category == AppCategory.SAFE_BLOAT
            )
        self._set_filter_mode("safe_bloat")
        self._sync_selection_to_rows()
        self._update_header_check_state()
        self._refresh_selection_summary()
        self._refresh_action_buttons()

    def _update_header_check_state(self) -> None:
        visible_selectable: List[str] = []
        for row in range(self._table.rowCount()):
            if self._table.isRowHidden(row):
                continue
            chk = self._table.item(row, 0)
            if not chk:
                continue
            pkg = chk.data(Qt.ItemDataRole.UserRole)
            app = self._apps_by_pkg.get(pkg)
            if app and (app.is_uninstalled or app.category != AppCategory.CRITICAL):
                visible_selectable.append(pkg)

        if not visible_selectable:
            self._header_view.set_check_state(Qt.CheckState.Unchecked)
            return
        checked_cnt = sum(1 for p in visible_selectable if self._selected_pkgs.get(p, False))
        if checked_cnt == 0:
            self._header_view.set_check_state(Qt.CheckState.Unchecked)
        elif checked_cnt == len(visible_selectable):
            self._header_view.set_check_state(Qt.CheckState.Checked)
        else:
            self._header_view.set_check_state(Qt.CheckState.PartiallyChecked)

    def _selected_packages_for_current_mode(self) -> List[str]:
        want_uninstalled = self._filter_mode == "uninstalled"
        return [
            a.package_name
            for a in self._apps
            if a.is_uninstalled == want_uninstalled and self._selected_pkgs.get(a.package_name, False)
        ]

    def _refresh_selection_summary(self) -> None:
        t = self.i18n.t
        if not self._apps:
            self._summary_lbl.setText(t("debloat.summary_empty"))
            return
        active = [a for a in self._apps if not a.is_uninstalled]
        bloat_cnt = sum(1 for a in active if a.category == AppCategory.SAFE_BLOAT)
        selected_cnt = len(self._selected_packages_for_current_mode())
        total_cnt = (
            sum(1 for a in self._apps if a.is_uninstalled)
            if self._filter_mode == "uninstalled"
            else len(active)
        )
        self._summary_lbl.setText(
            t("debloat.summary_bar", selected=selected_cnt, total=total_cnt, bloat=bloat_cnt)
        )

    def _refresh_action_buttons(self) -> None:
        t = self.i18n.t
        busy = self.is_busy()
        ready = self._is_adb_ready()
        is_restore_view = self._filter_mode == "uninstalled"
        sel = self._selected_packages_for_current_mode()
        cnt = len(sel)

        self._uninstall_btn.setVisible(not is_restore_view)
        self._restore_btn.setVisible(is_restore_view)

        self._uninstall_btn.setText(
            t("debloat.uninstall_btn", count=cnt) if cnt > 0 else t("debloat.uninstall_btn_idle")
        )
        self._restore_btn.setText(
            t("debloat.restore_btn", count=cnt) if cnt > 0 else t("debloat.restore_btn_idle")
        )
        self._uninstall_btn.setEnabled(ready and not busy and cnt > 0)
        self._restore_btn.setEnabled(ready and not busy and cnt > 0)

    # ================= AUTO-DEBLOAT, MANUAL UNINSTALL & RESTORE =================
    def _format_pkg_preview(self, pkgs: List[str], limit: int = 12) -> str:
        lines = [f"• {p}" for p in pkgs[:limit]]
        if len(pkgs) > limit:
            lines.append(f"... (+{len(pkgs) - limit})")
        return "\n".join(lines)

    def _on_auto_debloat_clicked(self) -> None:
        if self.is_busy() or not self._is_adb_ready() or not self._device_info:
            return
        t = self.i18n.t
        bloat_pkgs = [
            a.package_name
            for a in self._apps
            if (not a.is_uninstalled) and a.category == AppCategory.SAFE_BLOAT
        ]
        if not bloat_pkgs:
            QMessageBox.information(self, t("common.success"), t("debloat.no_bloat_found"))
            return

        ans = QMessageBox.question(
            self,
            t("debloat.confirm_auto_title"),
            t(
                "debloat.confirm_auto_body",
                count=len(bloat_pkgs),
                device=self._device_info.product or self._device_info.serial,
                preview=self._format_pkg_preview(bloat_pkgs),
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._start_batch_operation(bloat_pkgs, action="uninstall")

    def _on_manual_uninstall_clicked(self) -> None:
        if self.is_busy() or not self._is_adb_ready() or not self._device_info:
            return
        t = self.i18n.t
        pkgs = self._selected_packages_for_current_mode()
        if not pkgs:
            QMessageBox.warning(self, t("common.warning"), t("debloat.no_selection"))
            return

        # Extra red bootloop confirmation if user manually checked any CRITICAL package!
        critical_selected = [
            p
            for p in pkgs
            if self._apps_by_pkg.get(p)
            and self._apps_by_pkg[p].category == AppCategory.CRITICAL
        ]
        if critical_selected:
            warn_ans = QMessageBox.critical(
                self,
                t("common.warning"),
                t(
                    "debloat.confirm_critical_warn",
                    count=len(critical_selected),
                    pkgs=", ".join(critical_selected[:5]),
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if warn_ans != QMessageBox.StandardButton.Yes:
                return

        ans = QMessageBox.question(
            self,
            t("debloat.confirm_manual_title"),
            t(
                "debloat.confirm_manual_body",
                count=len(pkgs),
                device=self._device_info.product or self._device_info.serial,
                preview=self._format_pkg_preview(pkgs),
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._start_batch_operation(pkgs, action="uninstall")

    def _on_restore_clicked(self) -> None:
        if self.is_busy() or not self._is_adb_ready() or not self._device_info:
            return
        t = self.i18n.t
        pkgs = self._selected_packages_for_current_mode()
        if not pkgs:
            QMessageBox.warning(self, t("common.warning"), t("debloat.no_selection"))
            return

        ans = QMessageBox.question(
            self,
            t("debloat.confirm_restore_title"),
            t(
                "debloat.confirm_restore_body",
                count=len(pkgs),
                preview=self._format_pkg_preview(pkgs),
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._start_batch_operation(pkgs, action="restore")

    def _start_batch_operation(self, packages: List[str], action: str) -> None:
        adb_exe = self.tool_manager.resolve_adb_exe()
        if not adb_exe or not adb_exe.is_file() or not self._device_info:
            return

        self._cancel_btn.setVisible(True)
        self._cancel_btn.setEnabled(True)
        self._progress_bar.setRange(0, max(1, len(packages)))
        self._progress_bar.setValue(0)
        self._progress_bar.setVisible(True)

        worker = AdbDebloatWorker(adb_exe, self._device_info.serial, packages, action=action, parent=self)
        worker.progress_changed.connect(self._on_debloat_progress)
        worker.log_message.connect(self._log_console.append_log)
        worker.finished_summary.connect(self._on_debloat_finished)
        worker.finished.connect(worker.deleteLater)
        self._debloat_worker = worker
        worker.start()
        self._set_busy_ui(True)

    def _set_busy_ui(self, busy: bool) -> None:
        self._table.setEnabled(not busy)
        self._header_view.set_check_enabled(not busy)
        self._sel_all_btn.setEnabled(not busy)
        self._sel_none_btn.setEnabled(not busy)
        self._select_bloat_btn.setEnabled(not busy)
        self._scan_btn.setEnabled(not busy and self._is_adb_ready())
        if not busy:
            self._cancel_btn.setVisible(False)
        self._refresh_device_ui()

    def _on_debloat_progress(self, done: int, total: int, pkg: str) -> None:
        self._progress_bar.setRange(0, max(1, total))
        self._progress_bar.setValue(done)
        self._status_lbl.setText(
            self.i18n.t("debloat.status_working", done=done, total=total, pkg=pkg)
        )

    def _on_debloat_finished(self, ok_count: int, fail_count: int, action: str) -> None:
        if self._debloat_worker is not None:
            self._debloat_worker.wait(500)
            self._debloat_worker = None
        self._set_busy_ui(False)
        self._progress_bar.setVisible(False)
        key = "debloat.status_done_uninstall" if action == "uninstall" else "debloat.status_done_restore"
        msg = self.i18n.t(key, ok=ok_count, fail=fail_count)
        self._status_lbl.setText(msg)
        self._log_console.append_log("OK" if fail_count == 0 else "WARN", msg)
        # Rescan packages automatically so table reflects the updated installed/uninstalled list
        if self._is_adb_ready():
            self.scan_packages()
