"""Direct Fastboot Flasher page with live device telemetry, 3-layer pre-flight checks & QProcess runner."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.device_manager import DeviceStateStore
from core.flasher import (
    DirectFlashController,
    FlashPlanError,
    evaluate_preflight_checks,
    inspect_fastboot_rom_folder,
)
from core.i18n import I18nManager
from core.models import (
    ConversionMode,
    DeviceInfo,
    FlashMode,
    FlashPlan,
    format_bytes,
)
from core.tool_manager import ToolManager
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import (
    AlertBanner,
    DoubleConfirmFlashDialog,
    FlashStepErrorDialog,
    LogConsole,
    StatusPill,
    set_dynamic_prop,
)


def resolve_dropped_rom_folder(dropped: Path) -> Optional[Path]:
    """Resolve a dragged folder (or file inside a Fastboot ROM folder) to the ROM root folder."""
    candidate = Path(dropped)
    if candidate.is_dir():
        # If user dropped the inner `images/` directory directly, resolve to its ROM root parent
        if (
            candidate.name.lower() == "images"
            and not (candidate / "images").is_dir()
            and any(candidate.glob("*.img"))
        ):
            return candidate.parent
        return candidate
    if candidate.is_file():
        parent = candidate.parent
        if (parent / "images").is_dir():
            return parent
        if parent.name.lower() == "images" and candidate.suffix.lower() == ".img":
            return parent.parent
    return None


class RomFolderDropPanel(QFrame):
    """Panel accepting drag-and-drop of Fastboot ROM folders with orange dashed hover state."""

    folder_dropped = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setProperty("panel", True)
        self.setAcceptDrops(True)
        self._drop_enabled: bool = True

    def set_drop_enabled(self, enabled: bool) -> None:
        self._drop_enabled = enabled
        if not enabled:
            set_dynamic_prop(self, "dragOver", False)

    def _extract_folder(self, event: QDragEnterEvent | QDropEvent) -> Optional[Path]:
        if not self._drop_enabled or not event.mimeData().hasUrls():
            return None
        for url in event.mimeData().urls():
            if url.isLocalFile():
                resolved = resolve_dropped_rom_folder(Path(url.toLocalFile()))
                if resolved is not None:
                    return resolved
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_folder(event) is not None:
            set_dynamic_prop(self, "dragOver", True)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        set_dynamic_prop(self, "dragOver", False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        set_dynamic_prop(self, "dragOver", False)
        folder = self._extract_folder(event)
        if folder is not None:
            self.folder_dropped.emit(str(folder))
            event.acceptProposedAction()
            return
        event.ignore()


class FlashPage(QWidget):
    """Built-in direct Fastboot flasher with strict pre-flight guards and double confirmation."""

    request_device_read = Signal()
    request_reboot_to_fastboot = Signal()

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
        self._rom_dir: Optional[Path] = None
        self._plan: Optional[FlashPlan] = None

        self._controller = DirectFlashController(self)
        self._controller.step_started.connect(self._on_step_started)
        self._controller.progress_changed.connect(self._on_progress_changed)
        self._controller.log_message.connect(self._on_flash_log)
        self._controller.step_failed_prompt.connect(self._on_step_failed_prompt)
        self._controller.flash_finished.connect(self._on_flash_finished)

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

        # ================= TOP CONTROL AREA =================
        top_widget = QWidget()
        top_grid = QGridLayout(top_widget)
        top_grid.setContentsMargins(0, 0, 0, 0)
        top_grid.setHorizontalSpacing(12)
        top_grid.setVerticalSpacing(10)

        # -- Left Column: ROM Folder + Flash Mode --
        left_col = QVBoxLayout()
        left_col.setSpacing(10)

        self._rom_panel = RomFolderDropPanel()
        self._rom_panel.folder_dropped.connect(self.load_rom_folder)
        rom_lay = QVBoxLayout(self._rom_panel)
        rom_lay.setContentsMargins(14, 12, 14, 12)
        rom_lay.setSpacing(8)

        self._rom_title_lbl = QLabel()
        self._rom_title_lbl.setProperty("role", "sectionTitle")
        rom_row = QHBoxLayout()
        rom_row.setSpacing(8)
        self._rom_path_input = QLineEdit()
        self._rom_path_input.setProperty("mono", True)
        self._rom_path_input.setReadOnly(True)
        self._rom_path_input.setAcceptDrops(False)
        self._rom_browse_btn = QPushButton()
        self._rom_browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rom_browse_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._rom_browse_btn.clicked.connect(self._browse_rom_folder)
        rom_row.addWidget(self._rom_path_input, 1)
        rom_row.addWidget(self._rom_browse_btn)

        self._rom_summary_lbl = QLabel()
        self._rom_summary_lbl.setProperty("role", "monoMuted")
        self._rom_summary_lbl.setWordWrap(True)

        self._rom_error_banner = AlertBanner("danger", "", "")
        self._rom_error_banner.setVisible(False)

        rom_lay.addWidget(self._rom_title_lbl)
        rom_lay.addLayout(rom_row)
        rom_lay.addWidget(self._rom_summary_lbl)
        rom_lay.addWidget(self._rom_error_banner)
        left_col.addWidget(self._rom_panel)

        # Flash Mode selector panel
        mode_panel = QFrame()
        mode_panel.setProperty("panel", True)
        mode_lay = QVBoxLayout(mode_panel)
        mode_lay.setContentsMargins(12, 10, 12, 10)
        mode_lay.setSpacing(6)

        self._mode_title_lbl = QLabel()
        self._mode_title_lbl.setProperty("role", "sectionTitle")
        mode_lay.addWidget(self._mode_title_lbl)

        self._update_card = QFrame()
        self._update_card.setProperty("modeOption", True)
        self._update_card.setCursor(Qt.CursorShape.PointingHandCursor)
        upd_lay = QVBoxLayout(self._update_card)
        upd_lay.setContentsMargins(10, 7, 10, 7)
        upd_lay.setSpacing(3)
        self._radio_update = QRadioButton()
        self._radio_update.setChecked(True)
        self._radio_update.setStyleSheet("font-weight: 600;")
        self._update_desc_lbl = QLabel()
        self._update_desc_lbl.setProperty("role", "secondary")
        self._update_desc_lbl.setWordWrap(True)
        upd_lay.addWidget(self._radio_update)
        upd_lay.addWidget(self._update_desc_lbl)
        self._update_card.mousePressEvent = lambda _e: self._radio_update.setChecked(True)

        self._clean_card = QFrame()
        self._clean_card.setProperty("modeOption", "danger")
        self._clean_card.setCursor(Qt.CursorShape.PointingHandCursor)
        cln_lay = QVBoxLayout(self._clean_card)
        cln_lay.setContentsMargins(10, 7, 10, 7)
        cln_lay.setSpacing(3)
        self._radio_clean = QRadioButton()
        self._radio_clean.setStyleSheet(f"font-weight: 600; color: {T.danger_fg};")
        self._clean_desc_lbl = QLabel()
        self._clean_desc_lbl.setProperty("role", "secondary")
        self._clean_desc_lbl.setWordWrap(True)
        cln_lay.addWidget(self._radio_clean)
        cln_lay.addWidget(self._clean_desc_lbl)
        self._clean_card.mousePressEvent = lambda _e: self._radio_clean.setChecked(True)

        self._flash_mode_group = QButtonGroup(self)
        self._flash_mode_group.setExclusive(True)
        self._flash_mode_group.addButton(self._radio_update)
        self._flash_mode_group.addButton(self._radio_clean)

        self._radio_update.toggled.connect(self._on_flash_mode_changed)
        self._radio_clean.toggled.connect(self._on_flash_mode_changed)

        mode_lay.addWidget(self._update_card)
        mode_lay.addWidget(self._clean_card)

        # Hairline divider + Direct Flash options (skip abl, init_boot, modem, modemfirmware, boot.img, auto-reboot)
        opt_divider = QFrame()
        opt_divider.setProperty("divider", "horizontal")
        mode_lay.addWidget(opt_divider)

        self._options_title_lbl = QLabel()
        self._options_title_lbl.setProperty("role", "metaKey")
        mode_lay.addWidget(self._options_title_lbl)

        skip_grid = QGridLayout()
        skip_grid.setContentsMargins(0, 0, 0, 0)
        skip_grid.setHorizontalSpacing(14)
        skip_grid.setVerticalSpacing(6)

        self._skip_abl_chk = QCheckBox()
        self._skip_abl_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_abl_chk.toggled.connect(self._on_flash_options_changed)

        self._skip_init_boot_chk = QCheckBox()
        self._skip_init_boot_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_init_boot_chk.toggled.connect(self._on_flash_options_changed)

        self._skip_modem_chk = QCheckBox()
        self._skip_modem_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_modem_chk.toggled.connect(self._on_flash_options_changed)

        self._skip_modemfirmware_chk = QCheckBox()
        self._skip_modemfirmware_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_modemfirmware_chk.toggled.connect(self._on_flash_options_changed)

        self._skip_boot_chk = QCheckBox()
        self._skip_boot_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_boot_chk.toggled.connect(self._on_flash_options_changed)

        skip_grid.addWidget(self._skip_abl_chk, 0, 0)
        skip_grid.addWidget(self._skip_init_boot_chk, 0, 1)
        skip_grid.addWidget(self._skip_modem_chk, 1, 0)
        skip_grid.addWidget(self._skip_modemfirmware_chk, 1, 1)
        skip_grid.addWidget(self._skip_boot_chk, 2, 0)
        skip_grid.setColumnStretch(0, 1)
        skip_grid.setColumnStretch(1, 1)
        mode_lay.addLayout(skip_grid)

        self._auto_reboot_chk = QCheckBox()
        self._auto_reboot_chk.setChecked(True)
        self._auto_reboot_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._auto_reboot_chk.toggled.connect(self._on_flash_options_changed)
        mode_lay.addWidget(self._auto_reboot_chk)

        left_col.addWidget(mode_panel, 1)

        # -- Right Column: Live Connected Device + 3-Layer Pre-Flight Checklist --
        right_col = QVBoxLayout()
        right_col.setSpacing(10)

        dev_panel = QFrame()
        dev_panel.setProperty("panel", True)
        dev_lay = QVBoxLayout(dev_panel)
        dev_lay.setContentsMargins(14, 12, 14, 12)
        dev_lay.setSpacing(10)

        dev_hdr = QHBoxLayout()
        dev_icon = QLabel()
        dev_icon.setPixmap(svg_pixmap("smartphone", T.accent, size=16))
        self._dev_title_lbl = QLabel()
        self._dev_title_lbl.setProperty("role", "sectionTitle")
        self._read_dev_btn = QPushButton()
        self._read_dev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._read_dev_btn.setIcon(svg_icon("refresh", T.text_primary, size=14))
        self._read_dev_btn.clicked.connect(self.request_device_read.emit)
        dev_hdr.addWidget(dev_icon)
        dev_hdr.addWidget(self._dev_title_lbl, 1)
        dev_hdr.addWidget(self._read_dev_btn)
        dev_lay.addLayout(dev_hdr)

        self._dev_empty_lbl = QLabel()
        self._dev_empty_lbl.setProperty("role", "secondary")
        self._dev_empty_lbl.setWordWrap(True)
        dev_lay.addWidget(self._dev_empty_lbl)

        self._dev_adb_box = QWidget()
        self._dev_adb_box.setVisible(False)
        adb_box_lay = QHBoxLayout(self._dev_adb_box)
        adb_box_lay.setContentsMargins(0, 0, 0, 0)
        adb_box_lay.setSpacing(10)
        self._dev_adb_lbl = QLabel()
        self._dev_adb_lbl.setProperty("role", "secondary")
        self._dev_adb_lbl.setWordWrap(True)
        self._reboot_fb_btn = QPushButton()
        self._reboot_fb_btn.setProperty("variant", "primary")
        self._reboot_fb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reboot_fb_btn.setIcon(svg_icon("flash", T.accent_on, size=13))
        self._reboot_fb_btn.clicked.connect(self.request_reboot_to_fastboot.emit)
        adb_box_lay.addWidget(self._dev_adb_lbl, 1)
        adb_box_lay.addWidget(self._reboot_fb_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        dev_lay.addWidget(self._dev_adb_box)

        self._dev_grid_widget = QWidget()
        self._dev_grid_widget.setVisible(False)
        dev_grid = QGridLayout(self._dev_grid_widget)
        dev_grid.setContentsMargins(0, 0, 0, 0)
        dev_grid.setHorizontalSpacing(14)
        dev_grid.setVerticalSpacing(8)

        self._dev_keys: Dict[str, QLabel] = {}
        self._dev_vals: Dict[str, QLabel] = {}
        dev_fields = [
            ("serial", 0, 0),
            ("product", 0, 1),
            ("unlocked", 0, 2),
            ("slot", 1, 0),
            ("super", 1, 1),
            ("anti", 1, 2),
        ]
        for key, row, col in dev_fields:
            cell = QVBoxLayout()
            cell.setSpacing(2)
            k_lbl = QLabel()
            k_lbl.setProperty("role", "metaKey")
            v_lbl = QLabel("—")
            v_lbl.setProperty("role", "mono")
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            cell.addWidget(k_lbl)
            cell.addWidget(v_lbl)
            dev_grid.addLayout(cell, row, col)
            self._dev_keys[key] = k_lbl
            self._dev_vals[key] = v_lbl
        dev_lay.addWidget(self._dev_grid_widget)
        right_col.addWidget(dev_panel)

        # Pre-flight Safety Checklist Panel
        check_panel = QFrame()
        check_panel.setProperty("panel", True)
        chk_lay = QVBoxLayout(check_panel)
        chk_lay.setContentsMargins(14, 12, 14, 12)
        chk_lay.setSpacing(8)

        chk_hdr = QHBoxLayout()
        shield_ic = QLabel()
        shield_ic.setPixmap(svg_pixmap("shield_check", T.success_fg, size=16))
        self._preflight_title_lbl = QLabel()
        self._preflight_title_lbl.setProperty("role", "sectionTitle")
        chk_hdr.addWidget(shield_ic)
        chk_hdr.addWidget(self._preflight_title_lbl, 1)
        chk_lay.addLayout(chk_hdr)

        self._check_rows: Dict[str, tuple[QLabel, StatusPill]] = {}
        for key in ("connected", "unlocked", "codename"):
            row = QHBoxLayout()
            row.setSpacing(10)
            lbl = QLabel()
            lbl.setProperty("role", "secondary")
            pill = StatusPill("", "neutral", "x_circle")
            row.addWidget(lbl, 1)
            row.addWidget(pill)
            chk_lay.addLayout(row)
            self._check_rows[key] = (lbl, pill)

        self._blocked_hint_lbl = QLabel()
        self._blocked_hint_lbl.setStyleSheet(f"color: {T.warning_fg}; font-size: 12px;")
        self._blocked_hint_lbl.setWordWrap(True)
        chk_lay.addWidget(self._blocked_hint_lbl)

        # Action CTA Row
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self._start_flash_btn = QPushButton()
        self._start_flash_btn.setProperty("variant", "primary")
        self._start_flash_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_flash_btn.setIcon(svg_icon("flash", T.accent_on, size=15))
        self._start_flash_btn.setEnabled(False)
        self._start_flash_btn.clicked.connect(self._on_start_flash_clicked)

        self._abort_btn = QPushButton()
        self._abort_btn.setProperty("variant", "danger")
        self._abort_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._abort_btn.setIcon(svg_icon("square", T.danger_btn_on, size=14))
        self._abort_btn.setVisible(False)
        self._abort_btn.clicked.connect(self._on_abort_clicked)

        action_row.addWidget(self._start_flash_btn, 1)
        action_row.addWidget(self._abort_btn)
        chk_lay.addLayout(action_row)

        right_col.addWidget(check_panel, 1)

        top_grid.addLayout(left_col, 0, 0)
        top_grid.addLayout(right_col, 0, 1)
        top_grid.setColumnStretch(0, 50)
        top_grid.setColumnStretch(1, 50)

        # ================= BOTTOM PROGRESS + LIVE FASTBOOT LOGS =================
        bottom_widget = QWidget()
        bot_lay = QVBoxLayout(bottom_widget)
        bot_lay.setContentsMargins(0, 4, 0, 0)
        bot_lay.setSpacing(8)

        prog_frame = QFrame()
        prog_frame.setProperty("panel", True)
        pf_lay = QVBoxLayout(prog_frame)
        pf_lay.setContentsMargins(14, 10, 14, 10)
        pf_lay.setSpacing(6)

        pf_top = QHBoxLayout()
        self._phase_pill = StatusPill("Idle", "neutral", "flash")
        self._flash_status_lbl = QLabel()
        self._flash_status_lbl.setProperty("role", "secondary")
        self._flash_pct_lbl = QLabel("0%")
        self._flash_pct_lbl.setProperty("role", "mono")
        pf_top.addWidget(self._phase_pill)
        pf_top.addWidget(self._flash_status_lbl, 1)
        pf_top.addWidget(self._flash_pct_lbl)

        self._flash_progress = QProgressBar()
        self._flash_progress.setRange(0, 100)
        self._flash_progress.setValue(0)

        pf_lay.addLayout(pf_top)
        pf_lay.addWidget(self._flash_progress)
        bot_lay.addWidget(prog_frame)

        self._log_console = LogConsole(self.i18n, "flash.log_section")
        bot_lay.addWidget(self._log_console, 1)

        splitter.addWidget(top_widget)
        splitter.addWidget(bottom_widget)
        splitter.setStretchFactor(0, 58)
        splitter.setStretchFactor(1, 42)
        root.addWidget(splitter, 1)

        self._on_flash_mode_changed()

    def retranslate(self) -> None:
        t = self.i18n.t
        self._log_console.retranslate()
        self._rom_title_lbl.setText(t("flash.rom_section"))
        self._rom_path_input.setPlaceholderText(t("flash.rom_placeholder"))
        self._rom_browse_btn.setText(t("flash.rom_browse"))

        self._mode_title_lbl.setText(t("flash.mode_section"))
        self._radio_update.setText(t("flash.mode_update_title"))
        self._update_desc_lbl.setText(t("flash.mode_update_desc"))
        self._radio_clean.setText(t("flash.mode_clean_title"))
        self._clean_desc_lbl.setText(t("flash.mode_clean_desc"))
        self._options_title_lbl.setText(t("flash.options_title"))
        self._skip_abl_chk.setText(t("flash.skip_abl_chk"))
        self._skip_init_boot_chk.setText(t("flash.skip_init_boot_chk"))
        self._skip_modem_chk.setText(t("flash.skip_modem_chk"))
        self._skip_modemfirmware_chk.setText(t("flash.skip_modemfirmware_chk"))
        self._skip_boot_chk.setText(t("flash.skip_boot_chk"))
        self._auto_reboot_chk.setText(t("flash.auto_reboot_chk"))

        self._dev_title_lbl.setText(t("flash.device_section"))
        is_reading = bool(self.device_store and self.device_store.is_reading)
        self._read_dev_btn.setText(
            t("topbar.reading_device") if is_reading else t("flash.device_read_btn")
        )
        self._dev_empty_lbl.setText(t("flash.device_empty"))
        self._reboot_fb_btn.setText(t("flash.reboot_to_fastboot_btn"))
        self._dev_keys["serial"].setText(t("flash.dev_serial"))
        self._dev_keys["product"].setText(t("flash.dev_product"))
        self._dev_keys["unlocked"].setText(t("flash.dev_unlocked"))
        self._dev_keys["slot"].setText(t("flash.dev_slot"))
        self._dev_keys["super"].setText(t("flash.dev_super"))
        self._dev_keys["anti"].setText(t("flash.dev_anti"))

        self._preflight_title_lbl.setText(t("flash.preflight_section"))
        self._check_rows["connected"][0].setText(t("flash.check_connected"))
        self._check_rows["unlocked"][0].setText(t("flash.check_unlocked"))
        self._check_rows["codename"][0].setText(t("flash.check_codename"))
        self._blocked_hint_lbl.setText(t("flash.status_preflight_blocked"))

        self._start_flash_btn.setText(t("flash.start_flash"))
        self._abort_btn.setText(t("flash.abort_flash"))

        if not self._controller.is_running:
            self._flash_status_lbl.setText(t("flash.status_idle"))

        self._refresh_rom_summary()
        self._refresh_device_view()
        self._refresh_preflight()

    def is_busy(self) -> bool:
        return self._controller.is_running

    def set_device_info(self, device: Optional[DeviceInfo]) -> None:
        self._device_info = device
        self._refresh_device_view()
        self._refresh_preflight()

    def sync_from_device_store(self) -> None:
        """Ensure displayed device info mirrors the shared DeviceStateStore immediately."""
        if self.device_store is not None:
            self._device_info = self.device_store.device_info
            self._on_device_reading_changed(self.device_store.is_reading)
            self._refresh_device_view()
            self._refresh_preflight()

    def _on_device_reading_changed(self, reading: bool) -> None:
        t = self.i18n.t
        if not self._controller.is_running:
            self._read_dev_btn.setEnabled(not reading)
        self._read_dev_btn.setText(
            t("topbar.reading_device") if reading else t("flash.device_read_btn")
        )

    def load_rom_folder(self, folder_str: str) -> None:
        self._rom_dir = Path(folder_str)
        self._rom_path_input.setText(str(self._rom_dir))
        self._rebuild_plan()

    def _browse_rom_folder(self) -> None:
        start = str(self._rom_dir) if self._rom_dir else ""
        folder = QFileDialog.getExistingDirectory(self, self.i18n.t("flash.rom_browse"), start)
        if folder:
            self.load_rom_folder(folder)

    def _current_flash_mode(self) -> FlashMode:
        return (
            FlashMode.CLEAN_WIPE_DATA
            if self._radio_clean.isChecked()
            else FlashMode.UPDATE_KEEP_DATA
        )

    def _on_flash_mode_changed(self) -> None:
        is_clean = self._radio_clean.isChecked()
        set_dynamic_prop(self._update_card, "selected", not is_clean)
        set_dynamic_prop(self._clean_card, "selected", is_clean)
        set_dynamic_prop(
            self._start_flash_btn, "variant", "danger" if is_clean else "primary"
        )
        self._start_flash_btn.setIcon(
            svg_icon("flash", T.danger_btn_on if is_clean else T.accent_on, size=15)
        )
        if self._rom_dir:
            self._rebuild_plan()

    def _selected_skip_partitions(self) -> list[str]:
        skips: list[str] = []
        if self._skip_abl_chk.isChecked():
            skips.append("abl")
        if self._skip_init_boot_chk.isChecked():
            skips.append("init_boot")
        if self._skip_modem_chk.isChecked():
            skips.append("modem")
        if self._skip_modemfirmware_chk.isChecked():
            skips.append("modemfirmware")
        if self._skip_boot_chk.isChecked():
            skips.append("boot")
        return skips

    def _on_flash_options_changed(self) -> None:
        if self._rom_dir:
            self._rebuild_plan()

    def _rebuild_plan(self) -> None:
        if not self._rom_dir:
            self._plan = None
            self._refresh_rom_summary()
            self._refresh_preflight()
            return
        try:
            fallback_fb = self.tool_manager.resolve_fastboot_exe()
            self._plan = inspect_fastboot_rom_folder(
                self._rom_dir,
                flash_mode=self._current_flash_mode(),
                fallback_fastboot_exe=fallback_fb,
                skip_partitions=self._selected_skip_partitions(),
                auto_reboot=self._auto_reboot_chk.isChecked(),
            )
            self._rom_error_banner.setVisible(False)
            extra = ""
            if self._plan.skipped_by_option:
                extra += f", skipped={','.join(self._plan.skipped_by_option)}"
            if not self._plan.auto_reboot:
                extra += ", auto_reboot=off"
            self._log_console.append_log(
                "OK",
                f"Loaded Fastboot ROM '{self._rom_dir.name}': codename={self._plan.codename or '?'}, "
                f"mode={self._plan.conversion_mode.value}, steps={len(self._plan.steps)}{extra}",
            )
        except FlashPlanError as exc:
            self._plan = None
            self._rom_error_banner.set_content("danger", self.i18n.t("common.error"), str(exc))
            self._rom_error_banner.setVisible(True)
            self._log_console.append_log("ERROR", str(exc))
        self._refresh_rom_summary()
        self._refresh_preflight()

    def _refresh_rom_summary(self) -> None:
        t = self.i18n.t
        if not self._plan:
            self._rom_summary_lbl.setText(t("flash.rom_not_loaded"))
            return
        mode_lbl = (
            "Hybrid fastbootd"
            if self._plan.conversion_mode == ConversionMode.HYBRID_FASTBOOTD
            else "MiFlash super.img"
        )
        text = t(
            "flash.rom_summary",
            codename=self._plan.codename or t("common.unknown"),
            mode=mode_lbl,
            steps=len(self._plan.steps),
        )
        if self._plan.skipped_by_option:
            text += " · " + t(
                "flash.rom_summary_skip", parts=", ".join(self._plan.skipped_by_option)
            )
        if not self._plan.auto_reboot:
            text += " · " + t("flash.rom_summary_no_reboot")
        self._rom_summary_lbl.setText(text)

    def _refresh_device_view(self) -> None:
        t = self.i18n.t
        dev = self._device_info
        if not dev or not dev.is_connected:
            self._dev_empty_lbl.setVisible(True)
            self._dev_adb_box.setVisible(False)
            self._dev_grid_widget.setVisible(False)
            return

        if dev.is_adb:
            self._dev_empty_lbl.setVisible(False)
            self._dev_adb_box.setVisible(True)
            self._dev_grid_widget.setVisible(False)
            self._dev_adb_lbl.setText(
                t(
                    "flash.device_adb_notice",
                    device=dev.product or dev.model or t("common.unknown"),
                    serial=dev.serial,
                )
            )
            self._reboot_fb_btn.setEnabled(
                dev.adb_state not in ("unauthorized", "offline") and not self._controller.is_running
            )
            return

        self._dev_empty_lbl.setVisible(False)
        self._dev_adb_box.setVisible(False)
        self._dev_grid_widget.setVisible(True)
        self._dev_vals["serial"].setText(dev.serial)
        self._dev_vals["product"].setText(dev.product or t("common.unknown"))
        if dev.unlocked is True:
            self._dev_vals["unlocked"].setText(f"{t('topbar.unlocked')} (yes)")
            self._dev_vals["unlocked"].setStyleSheet(
                f"font-family: {T.font_mono}; font-size: 12px; font-weight: 600; color: {T.success_fg};"
            )
        elif dev.unlocked is False:
            self._dev_vals["unlocked"].setText(f"{t('topbar.locked')} (no)")
            self._dev_vals["unlocked"].setStyleSheet(
                f"font-family: {T.font_mono}; font-size: 12px; font-weight: 600; color: {T.danger_fg};"
            )
        else:
            self._dev_vals["unlocked"].setText(dev.unlocked_raw or t("common.unknown"))
            self._dev_vals["unlocked"].setStyleSheet(
                f"font-family: {T.font_mono}; font-size: 12px; color: {T.warning_fg};"
            )

        slot_val = dev.current_slot.upper() if dev.current_slot else "—"
        count_val = str(dev.slot_count) if dev.slot_count else "—"
        slot_txt = f"{slot_val} / {count_val}"
        if dev.is_fastbootd:
            slot_txt += " (fastbootd)"
        self._dev_vals["slot"].setText(slot_txt)

        if dev.super_size_bytes:
            self._dev_vals["super"].setText(
                f"{format_bytes(dev.super_size_bytes)} ({dev.super_size_raw})"
            )
        else:
            self._dev_vals["super"].setText("—")

        self._dev_vals["anti"].setText(dev.anti or "—")

    def _refresh_preflight(self) -> None:
        t = self.i18n.t
        connected, unlocked, codename_ok = evaluate_preflight_checks(self._device_info, self._plan)
        mapping = {
            "connected": connected,
            "unlocked": unlocked,
            "codename": codename_ok,
        }
        for key, passed in mapping.items():
            _, pill = self._check_rows[key]
            if passed:
                pill.set_state(t("flash.check_pass"), "success", "check_circle")
            else:
                pill.set_state(t("flash.check_fail"), "danger", "x_circle")

        all_ok = connected and unlocked and codename_ok and self._plan is not None
        self._blocked_hint_lbl.setVisible(not all_ok)
        self._start_flash_btn.setEnabled(all_ok and not self._controller.is_running)

    def _on_start_flash_clicked(self) -> None:
        if not self._plan or not self._device_info:
            return
        fastboot_exe = self._plan.fastboot_exe or self.tool_manager.resolve_fastboot_exe()
        if not fastboot_exe or not fastboot_exe.is_file():
            QMessageBox.critical(
                self,
                self.i18n.t("common.error"),
                "fastboot.exe not found. Download Android Platform-Tools in the Tools tab.",
            )
            return

        is_clean = self._plan.flash_mode == FlashMode.CLEAN_WIPE_DATA
        pkg_lbl = (
            "Hybrid Fastboot (fastbootd)"
            if self._plan.conversion_mode == ConversionMode.HYBRID_FASTBOOTD
            else "MiFlash super.img (bootloader)"
        )
        flash_lbl = self.i18n.t(
            "flash.mode_clean_title" if is_clean else "flash.mode_update_title"
        )

        dlg = DoubleConfirmFlashDialog(
            i18n=self.i18n,
            codename=self._plan.codename or self._device_info.product,
            serial=self._device_info.serial,
            rom_dir=str(self._plan.rom_dir),
            pkg_mode_label=pkg_lbl,
            flash_mode_label=flash_lbl,
            step_count=len(self._plan.steps),
            is_clean_flash=is_clean,
            skipped_partitions=self._plan.skipped_by_option,
            auto_reboot=self._plan.auto_reboot,
            parent=self,
        )
        if dlg.exec() != DoubleConfirmFlashDialog.DialogCode.Accepted:
            return

        self._set_flashing_ui(True)
        self._flash_progress.setValue(0)
        set_dynamic_prop(self._flash_progress, "state", "")
        self._flash_pct_lbl.setText("0%")
        self._controller.start_flash(self._plan, self._device_info.serial, fastboot_exe)

    def _on_abort_clicked(self) -> None:
        ans = QMessageBox.warning(
            self,
            self.i18n.t("flash.abort_confirm_title"),
            self.i18n.t("flash.abort_confirm_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._controller.abort()

    def _set_flashing_ui(self, running: bool) -> None:
        self._start_flash_btn.setEnabled(not running)
        self._abort_btn.setVisible(running)
        self._rom_browse_btn.setEnabled(not running)
        self._rom_panel.set_drop_enabled(not running)
        self._read_dev_btn.setEnabled(not running)
        self._radio_update.setEnabled(not running)
        self._radio_clean.setEnabled(not running)
        self._skip_abl_chk.setEnabled(not running)
        self._skip_init_boot_chk.setEnabled(not running)
        self._skip_modem_chk.setEnabled(not running)
        self._skip_modemfirmware_chk.setEnabled(not running)
        self._skip_boot_chk.setEnabled(not running)
        self._auto_reboot_chk.setEnabled(not running)

    def _on_step_started(self, idx: int, total: int, phase: str, label: str) -> None:
        variant = "info" if phase in ("transition", "fastbootd") else "accent"
        self._phase_pill.set_state(phase.upper(), variant, "flash")
        self._flash_status_lbl.setText(f"[{idx}/{total}] {label}")

    def _on_progress_changed(self, pct: int, detail: str) -> None:
        self._flash_progress.setValue(max(0, min(100, pct)))
        self._flash_pct_lbl.setText(f"{pct}%")
        self._flash_status_lbl.setText(detail)

    def _on_flash_log(self, level: str, msg: str) -> None:
        self._log_console.append_log(level, msg)

    def _on_step_failed_prompt(
        self,
        step_index: int,
        total_steps: int,
        partition_name: str,
        step_label: str,
        exit_code: int,
        error_output: str,
        is_critical: bool,
    ) -> None:
        self._phase_pill.set_state(
            self.i18n.t("flash.phase_paused"), "warning", "alert_triangle"
        )
        dlg = FlashStepErrorDialog(
            i18n=self.i18n,
            step_index=step_index,
            total_steps=total_steps,
            partition_name=partition_name,
            step_label=step_label,
            exit_code=exit_code,
            error_output=error_output,
            is_critical=is_critical,
            parent=self,
        )
        dlg.exec()

        if dlg.chosen_action == FlashStepErrorDialog.ACTION_RETRY:
            self._controller.retry_failed_step()
        elif dlg.chosen_action == FlashStepErrorDialog.ACTION_SKIP:
            self._controller.skip_failed_step()
        else:
            self._controller.stop_after_failure()

    def _on_flash_finished(self, ok: bool, summary: str) -> None:
        self._set_flashing_ui(False)
        self._refresh_preflight()
        skipped = self._controller.skipped_steps
        if ok and skipped:
            self._phase_pill.set_state(
                self.i18n.t("flash.pill_completed_skipped"), "warning", "alert_triangle"
            )
            self._flash_progress.setValue(100)
            set_dynamic_prop(self._flash_progress, "state", "")
            self._flash_pct_lbl.setText("100%")
            self._flash_status_lbl.setText(
                self.i18n.t(
                    "flash.status_completed_skipped",
                    count=len(skipped),
                    items=", ".join(skipped),
                )
            )
            return
        if ok:
            self._phase_pill.set_state(self.i18n.t("common.success"), "success", "check_circle")
            self._flash_progress.setValue(100)
            set_dynamic_prop(self._flash_progress, "state", "success")
            self._flash_pct_lbl.setText("100%")
        else:
            self._phase_pill.set_state(self.i18n.t("common.error"), "danger", "x_circle")
            set_dynamic_prop(self._flash_progress, "state", "danger")
        self._flash_status_lbl.setText(summary)
