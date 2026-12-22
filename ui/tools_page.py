"""Tools & Binaries manager page for ./bin/ detection, overrides, and 1-click auto-download."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.config_store import ConfigStore
from core.driver_manager import DriverCheckResult
from core.i18n import I18nManager
from core.models import IS_WINDOWS, ToolStatus, format_bytes
from core.tool_manager import (
    LPMAKE_BIN,
    PAYLOAD_DUMPER_BIN,
    SCRCPY_BIN,
    ToolDownloadWorker,
    ToolManager,
)
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import LogConsole, StatusPill, escape_btn_text


class ToolsPage(QWidget):
    """Detects external CLI tools in ./bin/, manages USB drivers, overrides, and 1-click downloads."""

    tools_updated = Signal(dict)  # Dict[str, ToolStatus]
    check_drivers_requested = Signal()
    install_drivers_requested = Signal()
    open_driver_url_requested = Signal()

    def __init__(
        self,
        i18n: I18nManager,
        config_store: ConfigStore,
        tool_manager: ToolManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.config_store = config_store
        self.tool_manager = tool_manager

        self._statuses: Dict[str, ToolStatus] = {}
        self._driver_status: Optional[DriverCheckResult] = None
        self._driver_busy: bool = False
        self._download_worker: Optional[ToolDownloadWorker] = None
        self._rows: Dict[str, dict] = {}

        self._build_ui()
        self.retranslate()
        self.refresh_statuses()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Toolbar Row
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self._rescan_btn = QPushButton()
        self._rescan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rescan_btn.setIcon(svg_icon("refresh", T.text_primary, size=14))
        self._rescan_btn.clicked.connect(lambda: self.refresh_statuses(probe_versions=True))

        self._download_all_btn = QPushButton()
        self._download_all_btn.setProperty("variant", "primary")
        self._download_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._download_all_btn.setIcon(svg_icon("download", T.accent_on, size=14))
        self._download_all_btn.clicked.connect(self._download_all_missing)

        self._import_sys_btn = QPushButton()
        self._import_sys_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._import_sys_btn.setIcon(svg_icon("folder", T.accent, size=14))
        self._import_sys_btn.setVisible(False)
        self._import_sys_btn.clicked.connect(self._import_system_platform_tools)

        self._cancel_dl_btn = QPushButton()
        self._cancel_dl_btn.setProperty("variant", "danger")
        self._cancel_dl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_dl_btn.setIcon(svg_icon("square", T.danger_btn_on, size=13))
        self._cancel_dl_btn.setVisible(False)
        self._cancel_dl_btn.clicked.connect(self._cancel_downloads)

        toolbar.addWidget(self._download_all_btn)
        toolbar.addWidget(self._rescan_btn)
        toolbar.addWidget(self._import_sys_btn)
        toolbar.addStretch(1)
        toolbar.addWidget(self._cancel_dl_btn)
        root.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        cards_scroll = QScrollArea()
        cards_scroll.setWidgetResizable(True)
        cards_scroll.setFrameShape(QFrame.Shape.NoFrame)
        cards_container = QWidget()
        cards_lay = QVBoxLayout(cards_container)
        cards_lay.setContentsMargins(0, 0, 4, 0)
        cards_lay.setSpacing(10)

        # Tool Panels (flat single-level panels, zero nested cards)
        tool_titles = (
            ("payload_dumper", PAYLOAD_DUMPER_BIN),
            (
                "platform_tools",
                "Android Platform-Tools (fastboot.exe + DLLs)"
                if IS_WINDOWS
                else "Android Platform-Tools (fastboot + adb)",
            ),
            ("lpmake", LPMAKE_BIN),
            ("scrcpy", f"Scrcpy ({SCRCPY_BIN} + scrcpy-server)"),
        )
        for key, title in tool_titles:
            panel = QFrame()
            panel.setProperty("panel", True)
            p_lay = QVBoxLayout(panel)
            p_lay.setContentsMargins(14, 12, 14, 12)
            p_lay.setSpacing(8)

            top_row = QHBoxLayout()
            top_row.setSpacing(10)

            ic_lbl = QLabel()
            ic_lbl.setFixedSize(32, 32)
            ic_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ic_lbl.setPixmap(svg_pixmap("tools", T.accent, size=17))
            ic_lbl.setStyleSheet(
                f"background-color: {T.well_bg}; border: 1px solid {T.border}; border-radius: 7px;"
            )

            info_col = QVBoxLayout()
            info_col.setSpacing(2)
            name_row = QHBoxLayout()
            name_row.setSpacing(8)
            name_lbl = QLabel(title)
            name_lbl.setProperty("role", "sectionTitle")
            status_pill = StatusPill("", "neutral", "info")
            custom_pill = StatusPill("", "info")
            custom_pill.setVisible(False)
            name_row.addWidget(name_lbl)
            name_row.addWidget(status_pill)
            name_row.addWidget(custom_pill)
            name_row.addStretch(1)

            req_lbl = QLabel()
            req_lbl.setProperty("role", "muted")
            path_lbl = QLabel()
            path_lbl.setProperty("role", "monoMuted")
            path_lbl.setWordWrap(True)
            path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

            info_col.addLayout(name_row)
            info_col.addWidget(req_lbl)
            info_col.addWidget(path_lbl)

            dl_btn = QPushButton()
            dl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            dl_btn.setIcon(svg_icon("download", T.text_primary, size=14))
            dl_btn.clicked.connect(lambda _=False, k=key: self._start_download([k]))

            browse_btn = QPushButton()
            browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            browse_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
            browse_btn.clicked.connect(lambda _=False, k=key: self._browse_override(k))

            reset_btn = QPushButton()
            reset_btn.setProperty("variant", "subtle")
            reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            reset_btn.setVisible(False)
            reset_btn.clicked.connect(lambda _=False, k=key: self._reset_override(k))

            top_row.addWidget(ic_lbl, 0, Qt.AlignmentFlag.AlignTop)
            top_row.addLayout(info_col, 1)
            top_row.addWidget(dl_btn)
            top_row.addWidget(browse_btn)
            top_row.addWidget(reset_btn)
            p_lay.addLayout(top_row)

            # Inline progress bar (shown only during active download for this tool)
            prog_bar = QProgressBar()
            prog_bar.setRange(0, 100)
            prog_bar.setVisible(False)
            prog_lbl = QLabel()
            prog_lbl.setProperty("role", "monoMuted")
            prog_lbl.setVisible(False)
            p_lay.addWidget(prog_bar)
            p_lay.addWidget(prog_lbl)

            # Configurable lpmake release URL row
            url_row_widgets = None
            if key == "lpmake":
                url_row = QHBoxLayout()
                url_row.setSpacing(8)
                url_lbl = QLabel()
                url_lbl.setProperty("role", "metaKey")
                url_edit = QLineEdit(self.config_store.settings.lpmake_download_url)
                url_edit.setProperty("mono", True)
                url_save_btn = QPushButton()
                url_save_btn.setProperty("variant", "subtle")
                url_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                url_save_btn.clicked.connect(self._save_lpmake_url)
                url_row.addWidget(url_lbl)
                url_row.addWidget(url_edit, 1)
                url_row.addWidget(url_save_btn)
                p_lay.addLayout(url_row)
                url_row_widgets = (url_lbl, url_edit, url_save_btn)

            cards_lay.addWidget(panel)
            self._rows[key] = {
                "status_pill": status_pill,
                "custom_pill": custom_pill,
                "req_lbl": req_lbl,
                "path_lbl": path_lbl,
                "dl_btn": dl_btn,
                "browse_btn": browse_btn,
                "reset_btn": reset_btn,
                "prog_bar": prog_bar,
                "prog_lbl": prog_lbl,
                "url_widgets": url_row_widgets,
            }

        # Qualcomm & MediaTek USB Drivers Panel
        drv_panel = QFrame()
        drv_panel.setProperty("panel", True)
        drv_lay = QVBoxLayout(drv_panel)
        drv_lay.setContentsMargins(14, 12, 14, 12)
        drv_lay.setSpacing(8)

        drv_top = QHBoxLayout()
        drv_top.setSpacing(10)

        drv_ic = QLabel()
        drv_ic.setFixedSize(32, 32)
        drv_ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drv_ic.setPixmap(svg_pixmap("usb", T.accent, size=17))
        drv_ic.setStyleSheet(
            f"background-color: {T.well_bg}; border: 1px solid {T.border}; border-radius: 7px;"
        )

        drv_info_col = QVBoxLayout()
        drv_info_col.setSpacing(3)
        self._drv_title_lbl = QLabel()
        self._drv_title_lbl.setProperty("role", "sectionTitle")
        self._drv_desc_lbl = QLabel()
        self._drv_desc_lbl.setProperty("role", "muted")
        self._drv_desc_lbl.setWordWrap(True)
        drv_info_col.addWidget(self._drv_title_lbl)
        drv_info_col.addWidget(self._drv_desc_lbl)

        self._drv_check_btn = QPushButton()
        self._drv_check_btn.setProperty("variant", "subtle")
        self._drv_check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._drv_check_btn.setIcon(svg_icon("refresh", T.text_secondary, size=13))
        self._drv_check_btn.clicked.connect(self.check_drivers_requested.emit)

        self._drv_install_btn = QPushButton()
        self._drv_install_btn.setProperty("variant", "primary")
        self._drv_install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._drv_install_btn.setIcon(svg_icon("download", T.accent_on, size=13))
        self._drv_install_btn.clicked.connect(self.install_drivers_requested.emit)

        self._drv_update_btn = QPushButton()
        self._drv_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._drv_update_btn.setIcon(svg_icon("external_link", T.text_primary, size=13))
        self._drv_update_btn.clicked.connect(self.open_driver_url_requested.emit)

        drv_top.addWidget(drv_ic, 0, Qt.AlignmentFlag.AlignTop)
        drv_top.addLayout(drv_info_col, 1)
        drv_top.addWidget(self._drv_check_btn)
        drv_top.addWidget(self._drv_install_btn)
        drv_top.addWidget(self._drv_update_btn)
        drv_lay.addLayout(drv_top)

        drv_pills_row = QHBoxLayout()
        drv_pills_row.setSpacing(8)
        self._qcom_pill = StatusPill("", "neutral", "info")
        self._mtk_pill = StatusPill("", "neutral", "info")
        self._google_pill = StatusPill("", "neutral", "info")
        drv_pills_row.addWidget(self._qcom_pill)
        drv_pills_row.addWidget(self._mtk_pill)
        drv_pills_row.addWidget(self._google_pill)
        drv_pills_row.addStretch(1)
        drv_lay.addLayout(drv_pills_row)

        self._drv_local_lbl = QLabel()
        self._drv_local_lbl.setProperty("role", "monoMuted")
        self._drv_local_lbl.setWordWrap(True)
        drv_lay.addWidget(self._drv_local_lbl)

        cards_lay.addWidget(drv_panel)
        if not IS_WINDOWS:
            drv_panel.setVisible(False)
        cards_lay.addStretch(1)
        cards_scroll.setWidget(cards_container)

        self._log_console = LogConsole(self.i18n, "tools.log_section")
        splitter.addWidget(cards_scroll)
        splitter.addWidget(self._log_console)
        splitter.setStretchFactor(0, 68)
        splitter.setStretchFactor(1, 32)
        root.addWidget(splitter, 1)

    def retranslate(self) -> None:
        t = self.i18n.t
        self._log_console.retranslate()
        self._rescan_btn.setText(t("tools.toolbar_rescan"))
        self._download_all_btn.setText(t("tools.toolbar_download_all"))
        self._import_sys_btn.setText(t("tools.toolbar_import_system"))
        self._cancel_dl_btn.setText(t("common.cancel"))

        for key, widgets in self._rows.items():
            widgets["dl_btn"].setText(t("tools.download_btn"))
            widgets["browse_btn"].setText(t("tools.override_btn"))
            widgets["reset_btn"].setText(t("tools.reset_override"))
            widgets["custom_pill"].set_state(t("tools.custom_badge"), "info")
            if key == "lpmake":
                req_key = "tools.required_super"
            elif key == "scrcpy":
                req_key = "tools.required_scrcpy"
            else:
                req_key = "tools.required_core"
            widgets["req_lbl"].setText(t(req_key))
            if widgets["url_widgets"]:
                url_lbl, _, url_save_btn = widgets["url_widgets"]
                url_lbl.setText(t("tools.lpmake_url_label"))
                url_save_btn.setText(t("tools.lpmake_url_save"))

        self._drv_title_lbl.setText(t("drivers.section_title"))
        self._drv_desc_lbl.setText(t("drivers.section_desc"))
        self._drv_check_btn.setText(t("drivers.check_btn"))
        self._drv_install_btn.setText(escape_btn_text(t("drivers.install_btn")))
        self._drv_update_btn.setText(escape_btn_text(t("drivers.update_btn")))

        self._render_statuses()
        self._render_driver_status()

    def append_log(self, level: str, message: str) -> None:
        self._log_console.append_log(level, message)

    def set_driver_status(self, result: Optional[DriverCheckResult]) -> None:
        self._driver_status = result
        self._render_driver_status()

    def set_driver_busy(self, busy: bool) -> None:
        self._driver_busy = busy
        self._drv_check_btn.setEnabled(not busy)
        self._drv_install_btn.setEnabled(not busy)

    def _render_driver_status(self) -> None:
        t = self.i18n.t
        st = self._driver_status
        if st is None:
            checking = t("drivers.checking")
            self._qcom_pill.set_state(f"{t('drivers.qcom_label')}: {checking}", "neutral", "refresh")
            self._mtk_pill.set_state(f"{t('drivers.mtk_label')}: {checking}", "neutral", "refresh")
            self._google_pill.set_state(f"{t('drivers.google_label')}: {checking}", "neutral", "refresh")
            self._drv_local_lbl.setText("")
            return

        if st.qualcomm_installed:
            self._qcom_pill.set_state(
                f"{t('drivers.qcom_label')}: {t('drivers.installed')}", "success", "check_circle"
            )
        else:
            self._qcom_pill.set_state(
                f"{t('drivers.qcom_label')}: {t('drivers.not_installed')}", "warning", "alert_triangle"
            )

        if st.mediatek_installed:
            self._mtk_pill.set_state(
                f"{t('drivers.mtk_label')}: {t('drivers.installed')}", "success", "check_circle"
            )
        else:
            self._mtk_pill.set_state(
                f"{t('drivers.mtk_label')}: {t('drivers.not_installed')}", "warning", "alert_triangle"
            )

        if st.google_fastboot_installed:
            self._google_pill.set_state(
                f"{t('drivers.google_label')}: {t('drivers.installed')}", "info", "check_circle"
            )
        else:
            self._google_pill.set_state(
                f"{t('drivers.google_label')}: {t('drivers.not_installed')}", "neutral", "info"
            )

        total_local = len(st.local_inf_files) + len(st.local_installers)
        if st.local_package_available:
            self._drv_local_lbl.setText(
                t("drivers.local_ready", count=total_local, path=str(st.local_drivers_dir))
            )
        else:
            self._drv_local_lbl.setText(t("drivers.local_missing"))

    def sync_urls_from_settings(self) -> None:
        url_widgets = self._rows["lpmake"]["url_widgets"]
        if url_widgets:
            url_widgets[1].setText(self.config_store.settings.lpmake_download_url)

    def is_busy(self) -> bool:
        return bool(self._download_worker and self._download_worker.isRunning())

    def cancel_active_jobs(self) -> None:
        self._cancel_downloads()

    def refresh_statuses(self, probe_versions: bool = False) -> Dict[str, ToolStatus]:
        self._statuses = self.tool_manager.get_all_statuses(probe_versions=probe_versions)
        self._render_statuses()
        self.tools_updated.emit(self._statuses)
        return self._statuses

    def _render_statuses(self) -> None:
        t = self.i18n.t
        missing_any = False
        for key, status in self._statuses.items():
            w = self._rows[key]
            if status.found:
                w["status_pill"].set_state(t("common.ready"), "success", "check_circle")
                detail = str(status.path)
                if status.version_info:
                    detail += f"  ({status.version_info})"
                w["path_lbl"].setText(detail)
            else:
                missing_any = True
                variant = "warning" if key in ("lpmake", "scrcpy") else "danger"
                icon = "alert_triangle" if key in ("lpmake", "scrcpy") else "x_circle"
                w["status_pill"].set_state(t("common.missing"), variant, icon)
                if status.path and status.missing_files:
                    w["path_lbl"].setText(
                        f"{status.path} — {t('tools.missing_files', files=', '.join(status.missing_files))}"
                    )
                else:
                    w["path_lbl"].setText(t("tools.path_missing"))

            w["custom_pill"].setVisible(status.is_custom_override)
            w["reset_btn"].setVisible(status.is_custom_override)

        self._download_all_btn.setEnabled(missing_any and not self.is_busy())

        # Offer 1-click import if platform-tools is missing in ./bin/ but installed on system PATH
        pt_missing = not self._statuses.get("platform_tools", ToolStatus("platform_tools", "", False)).found
        sys_pt = self.tool_manager.find_system_platform_tools_dir() if pt_missing else None
        self._import_sys_btn.setVisible(bool(pt_missing and sys_pt))

    def _save_lpmake_url(self) -> None:
        url_widgets = self._rows["lpmake"]["url_widgets"]
        if not url_widgets:
            return
        new_url = url_widgets[1].text().strip()
        self.config_store.settings.lpmake_download_url = new_url
        self.config_store.save()
        self._log_console.append_log("OK", f"Saved lpmake download URL: {new_url}")

    def _import_system_platform_tools(self) -> None:
        try:
            dest = self.tool_manager.import_system_platform_tools()
            self._log_console.append_log("OK", f"Imported system Platform-Tools -> {dest}")
            self.refresh_statuses(probe_versions=True)
        except Exception as exc:
            self._log_console.append_log("ERROR", str(exc))

    def _browse_override(self, key: str) -> None:
        if key == "platform_tools":
            pt_hint = "fastboot.exe & DLLs" if IS_WINDOWS else "fastboot & adb"
            folder = QFileDialog.getExistingDirectory(
                self, f"Select platform-tools folder (containing {pt_hint})"
            )
            if folder:
                self.config_store.settings.platform_tools_override = folder
                self.config_store.save()
                self._log_console.append_log("INFO", f"Custom Platform-Tools path set: {folder}")
                self.refresh_statuses(probe_versions=True)
        elif key == "scrcpy":
            folder = QFileDialog.getExistingDirectory(
                self, f"Select scrcpy folder (containing {SCRCPY_BIN} & scrcpy-server)"
            )
            if folder:
                self.config_store.settings.scrcpy_override = folder
                self.config_store.save()
                self._log_console.append_log("INFO", f"Custom Scrcpy path set: {folder}")
                self.refresh_statuses(probe_versions=True)
        else:
            exe_label = PAYLOAD_DUMPER_BIN if key == "payload_dumper" else LPMAKE_BIN
            file_filter = (
                "Windows Executable (*.exe);;All Files (*.*)" if IS_WINDOWS else "All Files (*)"
            )
            file_path, _ = QFileDialog.getOpenFileName(
                self, f"Select {exe_label}", "", file_filter
            )
            if file_path:
                if key == "payload_dumper":
                    self.config_store.settings.payload_dumper_override = file_path
                else:
                    self.config_store.settings.lpmake_override = file_path
                self.config_store.save()
                self._log_console.append_log("INFO", f"Custom {exe_label} path set: {file_path}")
                self.refresh_statuses(probe_versions=True)

    def _reset_override(self, key: str) -> None:
        if key == "payload_dumper":
            self.config_store.settings.payload_dumper_override = ""
        elif key == "platform_tools":
            self.config_store.settings.platform_tools_override = ""
        elif key == "lpmake":
            self.config_store.settings.lpmake_override = ""
        elif key == "scrcpy":
            self.config_store.settings.scrcpy_override = ""
        self.config_store.save()
        self._log_console.append_log("INFO", f"Reset custom path override for {key}.")
        self.refresh_statuses(probe_versions=True)

    def _download_all_missing(self) -> None:
        missing = [k for k, st in self._statuses.items() if not st.found]
        if missing:
            self._start_download(missing)

    def _start_download(self, keys: List[str]) -> None:
        if self.is_busy():
            return
        self._save_lpmake_url()
        self._set_downloading_ui(True, keys)

        worker = ToolDownloadWorker(self.tool_manager, keys, self)
        worker.progress.connect(self._on_dl_progress)
        worker.log_message.connect(self._log_console.append_log)
        worker.tool_finished.connect(self._on_tool_finished)
        worker.all_finished.connect(self._on_all_finished)
        self._download_worker = worker
        worker.start()

    def _cancel_downloads(self) -> None:
        if self._download_worker and self._download_worker.isRunning():
            self._cancel_dl_btn.setEnabled(False)
            self._download_worker.cancel()

    def _set_downloading_ui(self, active: bool, keys: Optional[List[str]] = None) -> None:
        self._download_all_btn.setEnabled(not active)
        self._rescan_btn.setEnabled(not active)
        self._cancel_dl_btn.setVisible(active)
        self._cancel_dl_btn.setEnabled(active)
        for k, w in self._rows.items():
            w["dl_btn"].setEnabled(not active)
            w["browse_btn"].setEnabled(not active)
            if active and keys and k in keys:
                w["prog_bar"].setRange(0, 0)
                w["prog_bar"].setVisible(True)
                w["prog_lbl"].setText(self.i18n.t("tools.download_started", tool=k))
                w["prog_lbl"].setVisible(True)
            elif not active:
                w["prog_bar"].setVisible(False)
                w["prog_lbl"].setVisible(False)

    def _on_dl_progress(self, key: str, downloaded: int, total: int, status: str) -> None:
        w = self._rows.get(key)
        if not w:
            return
        if total > 0:
            w["prog_bar"].setRange(0, 100)
            pct = min(100, int((downloaded / total) * 100))
            w["prog_bar"].setValue(pct)
            w["prog_lbl"].setText(
                f"{status}: {format_bytes(downloaded)} / {format_bytes(total)} ({pct}%)"
            )
        else:
            w["prog_bar"].setRange(0, 0)
            w["prog_lbl"].setText(f"{status}: {format_bytes(downloaded)}")

    def _on_tool_finished(self, key: str, ok: bool, detail: str) -> None:
        w = self._rows.get(key)
        if w:
            w["prog_bar"].setVisible(False)
            w["prog_lbl"].setVisible(False)
        if ok:
            self._log_console.append_log("OK", self.i18n.t("tools.download_ok", tool=key))
        else:
            self._log_console.append_log(
                "ERROR", self.i18n.t("tools.download_failed", tool=key, detail=detail)
            )

    def _on_all_finished(self, _all_ok: bool) -> None:
        self._set_downloading_ui(False)
        self.refresh_statuses(probe_versions=True)
