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
    QVBoxLayout,
    QWidget,
)

from core.config_store import ConfigStore
from core.i18n import I18nManager
from core.models import ToolStatus, format_bytes
from core.tool_manager import ToolDownloadWorker, ToolManager
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import LogConsole, StatusPill


class ToolsPage(QWidget):
    """Detects external CLI tools in ./bin/, handles 1-click downloads, and custom path overrides."""

    tools_updated = Signal(dict)  # Dict[str, ToolStatus]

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

        # Tool Panels (flat single-level panels, zero nested cards)
        for key, title in (
            ("payload_dumper", "payload-dumper-go.exe"),
            ("platform_tools", "Android Platform-Tools (fastboot.exe + DLLs)"),
            ("lpmake", "lpmake.exe"),
        ):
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

            root.addWidget(panel)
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

        self._log_console = LogConsole(self.i18n, "tools.log_section")
        root.addWidget(self._log_console, 1)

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
            req_key = "tools.required_super" if key == "lpmake" else "tools.required_core"
            widgets["req_lbl"].setText(t(req_key))
            if widgets["url_widgets"]:
                url_lbl, _, url_save_btn = widgets["url_widgets"]
                url_lbl.setText(t("tools.lpmake_url_label"))
                url_save_btn.setText(t("tools.lpmake_url_save"))

        self._render_statuses()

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
                variant = "warning" if key == "lpmake" else "danger"
                icon = "alert_triangle" if key == "lpmake" else "x_circle"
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
            folder = QFileDialog.getExistingDirectory(
                self, "Select platform-tools folder (containing fastboot.exe & DLLs)"
            )
            if folder:
                self.config_store.settings.platform_tools_override = folder
                self.config_store.save()
                self._log_console.append_log("INFO", f"Custom Platform-Tools path set: {folder}")
                self.refresh_statuses(probe_versions=True)
        else:
            exe_label = "payload-dumper-go.exe" if key == "payload_dumper" else "lpmake.exe"
            file_path, _ = QFileDialog.getOpenFileName(
                self, f"Select {exe_label}", "", "Windows Executable (*.exe);;All Files (*.*)"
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
