"""Scrcpy Android screen mirroring & control workspace page."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.device_manager import DeviceStateStore
from core.i18n import I18nManager
from core.models import DeviceInfo, format_bytes
from core.scrcpy_manager import (
    SCRCPY_BITRATE_CHOICES,
    SCRCPY_CODEC_CHOICES,
    SCRCPY_FPS_CHOICES,
    SCRCPY_RESOLUTION_CHOICES,
    ScrcpyController,
    ScrcpyError,
    ScrcpyOptions,
    format_scrcpy_preview,
)
from core.tool_manager import ToolDownloadWorker, ToolManager
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import (
    AlertBanner,
    LogConsole,
    StatusPill,
    WrappedCheckBox,
    escape_btn_text,
)


class ScrcpyPage(QWidget):
    """Dedicated tab to mirror and control a connected ADB Android device using Scrcpy."""

    request_device_read = Signal()
    request_reboot_to_system = Signal()
    scrcpy_downloaded = Signal()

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

        self._device_info: Optional[DeviceInfo] = None
        self._controller = ScrcpyController(self)
        self._controller.running_changed.connect(self._on_running_changed)
        self._controller.log_message.connect(self._on_controller_log)
        self._controller.process_finished.connect(self._on_process_finished)

        self._dl_worker: Optional[ToolDownloadWorker] = None

        self._build_ui()
        if self.device_store is not None:
            self.device_store.device_changed.connect(self.set_device_info)
            if self.device_store.device_info is not None:
                self._device_info = self.device_store.device_info
        self.retranslate()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        top_scroll = QScrollArea()
        top_scroll.setWidgetResizable(True)
        top_scroll.setFrameShape(QFrame.Shape.NoFrame)
        top_container = QWidget()
        top_lay = QVBoxLayout(top_container)
        top_lay.setContentsMargins(0, 0, 4, 0)
        top_lay.setSpacing(12)

        # ================= 1. DEVICE & LAUNCH PANEL =================
        dev_panel = QFrame()
        dev_panel.setProperty("panel", True)
        dp_lay = QVBoxLayout(dev_panel)
        dp_lay.setContentsMargins(14, 12, 14, 12)
        dp_lay.setSpacing(8)

        dev_hdr = QHBoxLayout()
        dev_hdr.setSpacing(8)
        dev_ic = QLabel()
        dev_ic.setPixmap(svg_pixmap("monitor", T.accent, size=17))
        self._dev_title_lbl = QLabel()
        self._dev_title_lbl.setProperty("role", "sectionTitle")

        self._adb_pill = StatusPill("", "neutral", "smartphone")
        self._tool_pill = StatusPill("", "neutral", "tools")

        self._reboot_sys_btn = QPushButton()
        self._reboot_sys_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reboot_sys_btn.setIcon(svg_icon("power", T.accent, size=14))
        self._reboot_sys_btn.setVisible(False)
        self._reboot_sys_btn.clicked.connect(self.request_reboot_to_system.emit)

        self._dl_scrcpy_btn = QPushButton()
        self._dl_scrcpy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dl_scrcpy_btn.setIcon(svg_icon("download", T.text_primary, size=14))
        self._dl_scrcpy_btn.setVisible(False)
        self._dl_scrcpy_btn.clicked.connect(self._download_scrcpy)

        self._start_btn = QPushButton()
        self._start_btn.setProperty("variant", "primary")
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.setIcon(svg_icon("play", T.accent_on, size=14))
        self._start_btn.clicked.connect(self._on_start_clicked)

        self._stop_btn = QPushButton()
        self._stop_btn.setProperty("variant", "danger")
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setIcon(svg_icon("square", T.danger_btn_on, size=13))
        self._stop_btn.setVisible(False)
        self._stop_btn.clicked.connect(self._on_stop_clicked)

        dev_hdr.addWidget(dev_ic)
        dev_hdr.addWidget(self._dev_title_lbl)
        dev_hdr.addStretch(1)
        dev_hdr.addWidget(self._adb_pill)
        dev_hdr.addWidget(self._tool_pill)
        dev_hdr.addWidget(self._reboot_sys_btn)
        dev_hdr.addWidget(self._dl_scrcpy_btn)
        dev_hdr.addWidget(self._start_btn)
        dev_hdr.addWidget(self._stop_btn)
        dp_lay.addLayout(dev_hdr)

        self._dev_detail_lbl = QLabel()
        self._dev_detail_lbl.setProperty("role", "monoMuted")
        self._dev_detail_lbl.setWordWrap(True)
        dp_lay.addWidget(self._dev_detail_lbl)

        self._notice_banner = AlertBanner()
        self._notice_banner.setVisible(False)
        dp_lay.addWidget(self._notice_banner)

        # Inline download progress bar (shown only while downloading scrcpy)
        self._dl_bar = QProgressBar()
        self._dl_bar.setRange(0, 100)
        self._dl_bar.setVisible(False)
        self._dl_lbl = QLabel()
        self._dl_lbl.setProperty("role", "monoMuted")
        self._dl_lbl.setVisible(False)
        dp_lay.addWidget(self._dl_bar)
        dp_lay.addWidget(self._dl_lbl)

        top_lay.addWidget(dev_panel)

        # ================= 2. TWO-COLUMN CONFIG PANELS =================
        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(12)

        # Left Panel: Video, Audio, Recording & Extra CLI Flags
        video_panel = QFrame()
        video_panel.setProperty("panel", True)
        vp_lay = QVBoxLayout(video_panel)
        vp_lay.setContentsMargins(14, 12, 14, 12)
        vp_lay.setSpacing(10)

        self._video_title_lbl = QLabel()
        self._video_title_lbl.setProperty("role", "sectionTitle")
        vp_lay.addWidget(self._video_title_lbl)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        self._max_size_lbl = QLabel()
        self._max_size_lbl.setProperty("role", "metaKey")
        self._max_size_combo = QComboBox()
        for val in SCRCPY_RESOLUTION_CHOICES:
            self._max_size_combo.addItem("" if val == 0 else f"{val}p", val)
        self._max_size_combo.currentIndexChanged.connect(self._update_preview)

        self._fps_lbl = QLabel()
        self._fps_lbl.setProperty("role", "metaKey")
        self._fps_combo = QComboBox()
        for val in SCRCPY_FPS_CHOICES:
            self._fps_combo.addItem("" if val == 0 else f"{val} FPS", val)
        idx_60 = self._fps_combo.findData(60)
        if idx_60 >= 0:
            self._fps_combo.setCurrentIndex(idx_60)
        self._fps_combo.currentIndexChanged.connect(self._update_preview)

        self._bitrate_lbl = QLabel()
        self._bitrate_lbl.setProperty("role", "metaKey")
        self._bitrate_combo = QComboBox()
        for br in SCRCPY_BITRATE_CHOICES:
            self._bitrate_combo.addItem(f"{br}bps", br)
        idx_8m = self._bitrate_combo.findData("8M")
        if idx_8m >= 0:
            self._bitrate_combo.setCurrentIndex(idx_8m)
        self._bitrate_combo.currentIndexChanged.connect(self._update_preview)

        self._codec_lbl = QLabel()
        self._codec_lbl.setProperty("role", "metaKey")
        self._codec_combo = QComboBox()
        for c in SCRCPY_CODEC_CHOICES:
            self._codec_combo.addItem(c.upper(), c)
        self._codec_combo.currentIndexChanged.connect(self._update_preview)

        grid.addWidget(self._max_size_lbl, 0, 0)
        grid.addWidget(self._fps_lbl, 0, 1)
        grid.addWidget(self._max_size_combo, 1, 0)
        grid.addWidget(self._fps_combo, 1, 1)
        grid.addWidget(self._bitrate_lbl, 2, 0)
        grid.addWidget(self._codec_lbl, 2, 1)
        grid.addWidget(self._bitrate_combo, 3, 0)
        grid.addWidget(self._codec_combo, 3, 1)
        vp_lay.addLayout(grid)

        # Optional Screen Recording
        self._record_lbl = QLabel()
        self._record_lbl.setProperty("role", "metaKey")
        rec_row = QHBoxLayout()
        rec_row.setSpacing(6)
        self._record_edit = QLineEdit()
        self._record_edit.setProperty("mono", True)
        self._record_edit.textChanged.connect(self._update_preview)
        self._record_browse_btn = QPushButton()
        self._record_browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._record_browse_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._record_browse_btn.clicked.connect(self._browse_record_file)
        self._record_clear_btn = QPushButton()
        self._record_clear_btn.setProperty("variant", "subtle")
        self._record_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._record_clear_btn.clicked.connect(lambda: self._record_edit.setText(""))
        rec_row.addWidget(self._record_edit, 1)
        rec_row.addWidget(self._record_browse_btn)
        rec_row.addWidget(self._record_clear_btn)
        vp_lay.addWidget(self._record_lbl)
        vp_lay.addLayout(rec_row)

        # Extra CLI Flags
        self._extra_lbl = QLabel()
        self._extra_lbl.setProperty("role", "metaKey")
        self._extra_edit = QLineEdit()
        self._extra_edit.setProperty("mono", True)
        self._extra_edit.textChanged.connect(self._update_preview)
        vp_lay.addWidget(self._extra_lbl)
        vp_lay.addWidget(self._extra_edit)

        # Command Preview
        self._preview_lbl = QLabel()
        self._preview_lbl.setProperty("role", "metaKey")
        self._preview_val = QLabel()
        self._preview_val.setProperty("role", "monoMuted")
        self._preview_val.setWordWrap(True)
        self._preview_val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._preview_val.setStyleSheet(
            f"background-color: {T.well_bg}; border: 1px solid {T.border}; "
            f"border-radius: {T.radius_sm}px; padding: 7px 9px; "
            f"font-family: {T.font_mono}; font-size: 11px; color: {T.text_secondary};"
        )
        vp_lay.addWidget(self._preview_lbl)
        vp_lay.addWidget(self._preview_val)
        vp_lay.addStretch(1)

        # Right Panel: Behavior Toggles & Xiaomi Tip
        opts_panel = QFrame()
        opts_panel.setProperty("panel", True)
        op_lay = QVBoxLayout(opts_panel)
        op_lay.setContentsMargins(14, 12, 14, 12)
        op_lay.setSpacing(8)

        self._opts_title_lbl = QLabel()
        self._opts_title_lbl.setProperty("role", "sectionTitle")
        op_lay.addWidget(self._opts_title_lbl)

        self._chk_audio = WrappedCheckBox()
        self._chk_audio.setChecked(True)
        self._chk_stay_awake = WrappedCheckBox()
        self._chk_stay_awake.setChecked(True)
        self._chk_screen_off = WrappedCheckBox()
        self._chk_always_on_top = WrappedCheckBox()
        self._chk_show_touches = WrappedCheckBox()
        self._chk_read_only = WrappedCheckBox()
        self._chk_fullscreen = WrappedCheckBox()

        for chk in (
            self._chk_audio,
            self._chk_stay_awake,
            self._chk_screen_off,
            self._chk_always_on_top,
            self._chk_show_touches,
            self._chk_read_only,
            self._chk_fullscreen,
        ):
            chk.toggled.connect(self._on_option_toggled)
            op_lay.addWidget(chk)

        self._xiaomi_tip = AlertBanner()
        op_lay.addSpacing(4)
        op_lay.addWidget(self._xiaomi_tip)
        op_lay.addStretch(1)

        cfg_row.addWidget(video_panel, 52)
        cfg_row.addWidget(opts_panel, 48)
        top_lay.addLayout(cfg_row)

        # Status Line
        self._status_lbl = QLabel()
        self._status_lbl.setProperty("role", "muted")
        self._status_lbl.setWordWrap(True)
        top_lay.addWidget(self._status_lbl)

        top_scroll.setWidget(top_container)

        # ================= 3. LIVE LOG CONSOLE =================
        self._log_console = LogConsole(self.i18n, "scrcpy.log_section")

        splitter.addWidget(top_scroll)
        splitter.addWidget(self._log_console)
        splitter.setStretchFactor(0, 68)
        splitter.setStretchFactor(1, 32)
        root.addWidget(splitter, 1)

    # ================= STATE & DEVICE SYNC =================
    def is_busy(self) -> bool:
        return self._controller.is_running() or bool(
            self._dl_worker and self._dl_worker.isRunning()
        )

    def cancel_active_jobs(self) -> None:
        if self._dl_worker and self._dl_worker.isRunning():
            self._dl_worker.cancel()
        if self._controller.is_running():
            self._controller.stop_sync()

    def _is_adb_ready(self) -> bool:
        return bool(
            self._device_info
            and self._device_info.is_connected
            and self._device_info.is_adb
            and self._device_info.adb_state == "device"
        )

    def set_device_info(self, info: Optional[DeviceInfo]) -> None:
        self._device_info = info
        self._refresh_state_ui()

    def sync_from_device_store(self) -> None:
        if self.device_store is not None:
            self._device_info = self.device_store.device_info
        self._refresh_state_ui()

    def refresh_tool_status(self) -> None:
        self._refresh_state_ui()

    def retranslate(self) -> None:
        t = self.i18n.t
        self._log_console.retranslate()

        self._dev_title_lbl.setText(t("scrcpy.device_section"))
        self._reboot_sys_btn.setText(escape_btn_text(t("scrcpy.reboot_system_btn")))
        self._dl_scrcpy_btn.setText(escape_btn_text(t("scrcpy.download_btn")))
        self._start_btn.setText(escape_btn_text(t("scrcpy.start_btn")))
        self._stop_btn.setText(escape_btn_text(t("scrcpy.stop_btn")))

        self._video_title_lbl.setText(t("scrcpy.video_section"))
        self._max_size_lbl.setText(t("scrcpy.max_size_label"))
        self._max_size_combo.setItemText(0, t("scrcpy.max_size_native"))
        self._fps_lbl.setText(t("scrcpy.fps_label"))
        self._fps_combo.setItemText(0, t("scrcpy.fps_default"))
        self._bitrate_lbl.setText(t("scrcpy.bitrate_label"))
        self._codec_lbl.setText(t("scrcpy.codec_label"))
        self._record_lbl.setText(t("scrcpy.record_label"))
        self._record_edit.setPlaceholderText(t("scrcpy.record_placeholder"))
        self._record_browse_btn.setText(t("scrcpy.record_browse"))
        self._record_clear_btn.setText(t("scrcpy.record_clear"))
        self._extra_lbl.setText(t("scrcpy.extra_args_label"))
        self._extra_edit.setPlaceholderText(t("scrcpy.extra_args_placeholder"))
        self._preview_lbl.setText(t("scrcpy.preview_label"))

        self._opts_title_lbl.setText(t("scrcpy.options_section"))
        self._chk_audio.setText(t("scrcpy.opt_audio"))
        self._chk_stay_awake.setText(t("scrcpy.opt_stay_awake"))
        self._chk_screen_off.setText(t("scrcpy.opt_screen_off"))
        self._chk_always_on_top.setText(t("scrcpy.opt_always_on_top"))
        self._chk_show_touches.setText(t("scrcpy.opt_show_touches"))
        self._chk_read_only.setText(t("scrcpy.opt_read_only"))
        self._chk_fullscreen.setText(t("scrcpy.opt_fullscreen"))
        self._xiaomi_tip.set_content(
            "info", t("scrcpy.xiaomi_tip_title"), t("scrcpy.xiaomi_tip_body")
        )

        if not self._controller.is_running():
            self._status_lbl.setText(t("scrcpy.status_idle"))

        self._refresh_state_ui()

    def _current_options(self) -> ScrcpyOptions:
        dev = self._device_info
        serial = dev.serial if (dev and dev.is_adb and dev.adb_state == "device") else ""
        title = ""
        if dev and (dev.product or dev.model):
            title = f"{dev.product or dev.model} — Xiaomi Studio Scrcpy"

        return ScrcpyOptions(
            serial=serial,
            max_size=int(self._max_size_combo.currentData() or 0),
            max_fps=int(self._fps_combo.currentData() or 0),
            video_bitrate=str(self._bitrate_combo.currentData() or "8M"),
            video_codec=str(self._codec_combo.currentData() or "h264"),
            audio_enabled=self._chk_audio.isChecked(),
            stay_awake=self._chk_stay_awake.isChecked(),
            turn_screen_off=self._chk_screen_off.isChecked(),
            always_on_top=self._chk_always_on_top.isChecked(),
            show_touches=self._chk_show_touches.isChecked(),
            read_only=self._chk_read_only.isChecked(),
            fullscreen=self._chk_fullscreen.isChecked(),
            record_path=self._record_edit.text().strip(),
            window_title=title,
            extra_args=self._extra_edit.text().strip(),
        )

    def _on_option_toggled(self) -> None:
        ro = self._chk_read_only.isChecked()
        for chk in (self._chk_stay_awake, self._chk_screen_off, self._chk_show_touches):
            chk.setEnabled(not ro)
        self._update_preview()

    def _update_preview(self) -> None:
        sc_exe = self.tool_manager.resolve_scrcpy_exe()
        self._preview_val.setText(format_scrcpy_preview(sc_exe, self._current_options()))

    def _refresh_state_ui(self) -> None:
        t = self.i18n.t
        dev = self._device_info
        running = self._controller.is_running()
        downloading = bool(self._dl_worker and self._dl_worker.isRunning())
        sc_exe = self.tool_manager.resolve_scrcpy_exe()
        has_scrcpy = sc_exe is not None and sc_exe.is_file()

        if has_scrcpy:
            self._tool_pill.set_state(t("scrcpy.tool_ready"), "success", "check_circle")
            self._dl_scrcpy_btn.setVisible(False)
        else:
            self._tool_pill.set_state(t("scrcpy.tool_missing"), "warning", "alert_triangle")
            self._dl_scrcpy_btn.setVisible(True)
            self._dl_scrcpy_btn.setEnabled(not downloading)

        adb_ready = False
        if not dev or not dev.is_connected:
            self._adb_pill.set_state(t("quick.transport_none"), "neutral", "smartphone")
            self._dev_detail_lbl.setText(t("scrcpy.device_need_adb"))
            self._reboot_sys_btn.setVisible(False)
            self._notice_banner.setVisible(False)
        elif dev.is_fastboot:
            self._adb_pill.set_state(t("quick.transport_fastboot"), "warning", "flash")
            self._dev_detail_lbl.setText(t("scrcpy.device_in_fastboot"))
            self._reboot_sys_btn.setVisible(True)
            self._reboot_sys_btn.setEnabled(not running)
            self._notice_banner.setVisible(False)
        elif dev.adb_state != "device":
            self._adb_pill.set_state(
                f"ADB ({dev.adb_state or 'unknown'})", "warning", "alert_triangle"
            )
            self._dev_detail_lbl.setText(t("scrcpy.device_unauth"))
            self._notice_banner.set_content(
                "warning", t("common.warning"), t("scrcpy.device_unauth")
            )
            self._notice_banner.setVisible(True)
            self._reboot_sys_btn.setVisible(False)
        else:
            adb_ready = True
            self._adb_pill.set_state("ADB Ready", "success", "check_circle")
            self._dev_detail_lbl.setText(
                t(
                    "scrcpy.device_ready",
                    device=dev.product or t("common.unknown"),
                    model=dev.model or "—",
                    serial=dev.serial,
                    android=dev.android_version or "?",
                )
            )
            self._notice_banner.setVisible(False)
            self._reboot_sys_btn.setVisible(False)

        self._start_btn.setVisible(not running)
        self._stop_btn.setVisible(running)
        self._start_btn.setEnabled(adb_ready and has_scrcpy and not running and not downloading)
        self._stop_btn.setEnabled(running)

        self._update_preview()

    # ================= ACTIONS =================
    def _browse_record_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            self.i18n.t("scrcpy.record_label"),
            "scrcpy_recording.mp4",
            "Video (*.mp4 *.mkv);;All Files (*.*)",
        )
        if path:
            self._record_edit.setText(path)

    def _download_scrcpy(self) -> None:
        if self._dl_worker and self._dl_worker.isRunning():
            return
        self._dl_bar.setRange(0, 0)
        self._dl_bar.setVisible(True)
        self._dl_lbl.setText(self.i18n.t("scrcpy.downloading"))
        self._dl_lbl.setVisible(True)
        self._dl_scrcpy_btn.setEnabled(False)

        worker = ToolDownloadWorker(self.tool_manager, ["scrcpy"], parent=self)
        worker.progress.connect(self._on_dl_progress)
        worker.log_message.connect(self._log_console.append_log)
        worker.tool_finished.connect(self._on_dl_finished)
        self._dl_worker = worker
        worker.start()

    def _on_dl_progress(self, _key: str, downloaded: int, total: int, status: str) -> None:
        if total > 0:
            self._dl_bar.setRange(0, 100)
            pct = min(100, int((downloaded / total) * 100))
            self._dl_bar.setValue(pct)
            self._dl_lbl.setText(
                f"{status}: {format_bytes(downloaded)} / {format_bytes(total)} ({pct}%)"
            )
        else:
            self._dl_bar.setRange(0, 0)
            self._dl_lbl.setText(f"{status}: {format_bytes(downloaded)}")

    def _on_dl_finished(self, _key: str, ok: bool, detail: str) -> None:
        self._dl_bar.setVisible(False)
        self._dl_lbl.setVisible(False)
        t = self.i18n.t
        if ok:
            self._log_console.append_log("OK", t("scrcpy.download_ok"))
            self._status_lbl.setText(t("scrcpy.download_ok"))
            self.scrcpy_downloaded.emit()
        else:
            msg = t("scrcpy.download_failed", detail=detail)
            self._log_console.append_log("ERROR", msg)
            self._status_lbl.setText(msg)
        self._refresh_state_ui()

    def _on_start_clicked(self) -> None:
        if self._controller.is_running():
            return
        sc_exe = self.tool_manager.resolve_scrcpy_exe()
        if not sc_exe or not sc_exe.is_file():
            QMessageBox.warning(
                self, self.i18n.t("common.warning"), self.i18n.t("scrcpy.tool_missing")
            )
            return
        if not self._is_adb_ready() or not self._device_info:
            self.request_device_read.emit()
            return

        opts = self._current_options()
        adb_exe = self.tool_manager.resolve_adb_exe()
        try:
            self._controller.start(sc_exe, opts, adb_exe=adb_exe)
            dev_name = self._device_info.product or self._device_info.model or self._device_info.serial
            self._status_lbl.setText(self.i18n.t("scrcpy.status_running", device=dev_name))
        except ScrcpyError as exc:
            QMessageBox.critical(self, self.i18n.t("common.error"), str(exc))
            self._refresh_state_ui()

    def _on_stop_clicked(self) -> None:
        self._controller.stop()

    def _on_running_changed(self, _running: bool) -> None:
        self._refresh_state_ui()

    def _on_controller_log(self, level: str, text: str) -> None:
        self._log_console.append_log(level, text)

    def _on_process_finished(self, exit_code: int, reason: str) -> None:
        t = self.i18n.t
        if reason == "stopped":
            self._status_lbl.setText(t("scrcpy.status_stopped"))
        elif reason == "closed":
            self._status_lbl.setText(t("scrcpy.status_closed"))
        else:
            self._status_lbl.setText(t("scrcpy.status_error", code=exit_code))
        self._refresh_state_ui()
