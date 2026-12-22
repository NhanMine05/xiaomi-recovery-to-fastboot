"""Quick .img Flasher & Multi-Mode Reboot (ADB / Fastboot) workspace page."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.device_manager import DeviceRebootWorker, DeviceStateStore
from core.flasher import (
    FlashPlanError,
    QUICK_FLASH_PARTITIONS,
    QuickImageFlashController,
    build_quick_flash_commands,
    guess_partition_from_filename,
)
from core.i18n import I18nManager
from core.models import DeviceInfo, RebootTarget, SlotTarget, format_bytes
from core.tool_manager import ToolManager
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import (
    AlertBanner,
    LogConsole,
    StatusPill,
    escape_btn_text,
    set_dynamic_prop,
)


class QuickImgDropZone(QFrame):
    """Drag-and-drop zone for single `.img` files with compact loaded state."""

    file_selected = Signal(str)

    def __init__(self, i18n: I18nManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self._loaded_path: Optional[Path] = None
        self._drop_enabled: bool = True

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(0)

        # Empty state
        self._empty_box = QWidget()
        empty_lay = QHBoxLayout(self._empty_box)
        empty_lay.setContentsMargins(0, 2, 0, 2)
        empty_lay.setSpacing(12)

        ic_lbl = QLabel()
        ic_lbl.setFixedSize(34, 34)
        ic_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic_lbl.setPixmap(svg_pixmap("upload", T.accent, size=20))
        ic_lbl.setStyleSheet(
            f"background-color: {T.accent_soft_bg}; border: 1px solid {T.accent_soft_border}; border-radius: 8px;"
        )

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self._title_lbl = QLabel()
        self._title_lbl.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {T.text_primary};")
        self._subtitle_lbl = QLabel()
        self._subtitle_lbl.setStyleSheet(f"font-size: 12px; color: {T.text_secondary};")
        self._subtitle_lbl.setWordWrap(True)
        text_col.addWidget(self._title_lbl)
        text_col.addWidget(self._subtitle_lbl)

        self._pick_btn = QPushButton()
        self._pick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pick_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._pick_btn.clicked.connect(self._browse)

        empty_lay.addWidget(ic_lbl)
        empty_lay.addLayout(text_col, 1)
        empty_lay.addWidget(self._pick_btn)

        # Loaded state
        self._loaded_box = QWidget()
        self._loaded_box.setVisible(False)
        loaded_lay = QHBoxLayout(self._loaded_box)
        loaded_lay.setContentsMargins(0, 0, 0, 0)
        loaded_lay.setSpacing(12)

        loaded_ic = QLabel()
        loaded_ic.setFixedSize(34, 34)
        loaded_ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        loaded_ic.setPixmap(svg_pixmap("file_check", T.success_fg, size=18))
        loaded_ic.setStyleSheet(
            f"background-color: {T.success_bg}; border: 1px solid {T.success_border}; border-radius: 8px;"
        )

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self._file_name_lbl = QLabel()
        self._file_name_lbl.setStyleSheet(
            f"font-family: {T.font_mono}; font-size: 12px; font-weight: 600; color: {T.text_primary};"
        )
        self._file_path_lbl = QLabel()
        self._file_path_lbl.setStyleSheet(f"font-size: 12px; color: {T.text_muted};")
        info_col.addWidget(self._file_name_lbl)
        info_col.addWidget(self._file_path_lbl)

        self._change_btn = QPushButton()
        self._change_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._change_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._change_btn.clicked.connect(self._browse)

        loaded_lay.addWidget(loaded_ic)
        loaded_lay.addLayout(info_col, 1)
        loaded_lay.addWidget(self._change_btn)

        root.addWidget(self._empty_box)
        root.addWidget(self._loaded_box)
        self.retranslate()

    def set_drop_enabled(self, enabled: bool) -> None:
        self._drop_enabled = enabled
        self._pick_btn.setEnabled(enabled)
        self._change_btn.setEnabled(enabled)
        if not enabled:
            set_dynamic_prop(self, "dragOver", False)

    def retranslate(self) -> None:
        self._title_lbl.setText(self.i18n.t("quick.drop_title"))
        self._subtitle_lbl.setText(self.i18n.t("quick.drop_subtitle"))
        self._pick_btn.setText(self.i18n.t("quick.pick_img_btn"))
        self._change_btn.setText(self.i18n.t("quick.change_img_btn"))

    def set_loaded_file(self, path: Optional[Path]) -> None:
        self._loaded_path = path
        if path is None or not path.is_file():
            self._empty_box.setVisible(True)
            self._loaded_box.setVisible(False)
            set_dynamic_prop(self, "loaded", False)
        else:
            size_bytes = path.stat().st_size
            self._empty_box.setVisible(False)
            self._loaded_box.setVisible(True)
            self._file_name_lbl.setText(path.name)
            self._file_path_lbl.setText(f"{path.parent}  ·  {format_bytes(size_bytes)}")
            set_dynamic_prop(self, "loaded", True)

    def _browse(self) -> None:
        if not self._drop_enabled:
            return
        start = str(self._loaded_path.parent) if self._loaded_path else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            self.i18n.t("quick.pick_img_btn"),
            start,
            "Partition Image (*.img *.bin);;All Files (*.*)",
        )
        if file_path:
            self.file_selected.emit(file_path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._drop_enabled and event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    fp = Path(url.toLocalFile())
                    if fp.is_file() and fp.suffix.lower() in (".img", ".bin"):
                        set_dynamic_prop(self, "dragOver", True)
                        event.acceptProposedAction()
                        return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        set_dynamic_prop(self, "dragOver", False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        set_dynamic_prop(self, "dragOver", False)
        if not self._drop_enabled:
            event.ignore()
            return
        for url in event.mimeData().urls():
            if url.isLocalFile():
                fp = Path(url.toLocalFile())
                if fp.is_file() and fp.suffix.lower() in (".img", ".bin"):
                    self.file_selected.emit(str(fp))
                    event.acceptProposedAction()
                    return
        event.ignore()


class QuickToolsPage(QWidget):
    """Unified ADB/Fastboot Quick Reboot + Fast Single .img Flasher workbench."""

    request_device_read = Signal()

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
        self._selected_img: Optional[Path] = None
        self._reboot_worker: Optional[DeviceRebootWorker] = None
        self._flash_ctrl = QuickImageFlashController(self)
        self._flash_ctrl.step_started.connect(self._on_flash_step_started)
        self._flash_ctrl.log_message.connect(self._on_log)
        self._flash_ctrl.finished_result.connect(self._on_flash_finished)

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

        # ================= PANEL 1: ADB / FASTBOOT DEVICE & QUICK REBOOT =================
        reboot_panel = QFrame()
        reboot_panel.setProperty("panel", True)
        rb_lay = QVBoxLayout(reboot_panel)
        rb_lay.setContentsMargins(14, 12, 14, 12)
        rb_lay.setSpacing(10)

        rb_hdr = QHBoxLayout()
        rb_hdr.setSpacing(8)
        rb_ic = QLabel()
        rb_ic.setPixmap(svg_pixmap("power", T.accent, size=16))
        self._reboot_title_lbl = QLabel()
        self._reboot_title_lbl.setProperty("role", "sectionTitle")
        self._transport_pill = StatusPill("", "neutral", "smartphone")
        self._refresh_dev_btn = QPushButton()
        self._refresh_dev_btn.setProperty("variant", "subtle")
        self._refresh_dev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_dev_btn.setIcon(svg_icon("refresh", T.text_secondary, size=13))
        self._refresh_dev_btn.clicked.connect(self.request_device_read.emit)

        rb_hdr.addWidget(rb_ic)
        rb_hdr.addWidget(self._reboot_title_lbl, 1)
        rb_hdr.addWidget(self._transport_pill)
        rb_hdr.addWidget(self._refresh_dev_btn)
        rb_lay.addLayout(rb_hdr)

        self._device_detail_lbl = QLabel()
        self._device_detail_lbl.setProperty("role", "monoMuted")
        self._device_detail_lbl.setWordWrap(True)
        self._device_detail_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        rb_lay.addWidget(self._device_detail_lbl)

        self._unauth_banner = AlertBanner("warning", "", "")
        self._unauth_banner.setVisible(False)
        rb_lay.addWidget(self._unauth_banner)

        # 5 Quick Reboot Buttons covering all modes
        rb_btn_row = QHBoxLayout()
        rb_btn_row.setSpacing(8)
        self._reboot_buttons: Dict[RebootTarget, QPushButton] = {}
        btn_specs = [
            (RebootTarget.SYSTEM, "power", T.success_fg),
            (RebootTarget.BOOTLOADER, "flash", T.accent),
            (RebootTarget.FASTBOOTD, "layers", T.info_fg),
            (RebootTarget.RECOVERY, "shield_check", T.text_primary),
            (RebootTarget.EDL, "cpu", T.warning_fg),
        ]
        for target, icon_name, color in btn_specs:
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(svg_icon(icon_name, color, size=14))
            btn.clicked.connect(lambda _=False, tg=target: self.trigger_reboot(tg))
            rb_btn_row.addWidget(btn, 1)
            self._reboot_buttons[target] = btn
        rb_lay.addLayout(rb_btn_row)

        self._reboot_hint_lbl = QLabel()
        self._reboot_hint_lbl.setProperty("role", "muted")
        rb_lay.addWidget(self._reboot_hint_lbl)

        top_lay.addWidget(reboot_panel)

        # ================= PANEL 2: QUICK SINGLE .IMG FLASHER =================
        flash_panel = QFrame()
        flash_panel.setProperty("panel", True)
        fl_lay = QVBoxLayout(flash_panel)
        fl_lay.setContentsMargins(14, 12, 14, 12)
        fl_lay.setSpacing(10)

        fl_hdr = QHBoxLayout()
        fl_hdr.setSpacing(8)
        fl_ic = QLabel()
        fl_ic.setPixmap(svg_pixmap("flash", T.accent, size=16))
        self._flash_title_lbl = QLabel()
        self._flash_title_lbl.setProperty("role", "sectionTitle")
        self._flash_state_pill = StatusPill("", "neutral", "flash")
        self._flash_state_pill.setVisible(False)
        fl_hdr.addWidget(fl_ic)
        fl_hdr.addWidget(self._flash_title_lbl, 1)
        fl_hdr.addWidget(self._flash_state_pill)
        fl_lay.addLayout(fl_hdr)

        self._img_drop = QuickImgDropZone(self.i18n)
        self._img_drop.file_selected.connect(self.load_image_file)
        fl_lay.addWidget(self._img_drop)

        # Partition + Slot selector grid
        form_grid = QGridLayout()
        form_grid.setContentsMargins(0, 0, 0, 0)
        form_grid.setHorizontalSpacing(12)
        form_grid.setVerticalSpacing(6)

        self._part_lbl = QLabel()
        self._part_lbl.setProperty("role", "metaKey")
        self._part_combo = QComboBox()
        self._part_combo.setEditable(True)
        self._part_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        for p in QUICK_FLASH_PARTITIONS:
            self._part_combo.addItem(p)
        self._part_combo.setCurrentText("")
        self._part_combo.currentTextChanged.connect(self._refresh_command_preview)

        self._slot_lbl = QLabel()
        self._slot_lbl.setProperty("role", "metaKey")
        self._slot_combo = QComboBox()
        self._slot_combo.addItem("", SlotTarget.DEFAULT.value)
        self._slot_combo.addItem("", SlotTarget.SLOT_A.value)
        self._slot_combo.addItem("", SlotTarget.SLOT_B.value)
        self._slot_combo.addItem("", SlotTarget.BOTH.value)
        self._slot_combo.currentIndexChanged.connect(self._refresh_command_preview)

        form_grid.addWidget(self._part_lbl, 0, 0)
        form_grid.addWidget(self._slot_lbl, 0, 1)
        form_grid.addWidget(self._part_combo, 1, 0)
        form_grid.addWidget(self._slot_combo, 1, 1)
        form_grid.setColumnStretch(0, 3)
        form_grid.setColumnStretch(1, 2)
        fl_lay.addLayout(form_grid)

        self._auto_reboot_chk = QCheckBox()
        self._auto_reboot_chk.setChecked(False)
        self._auto_reboot_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self._auto_reboot_chk.toggled.connect(self._refresh_command_preview)
        fl_lay.addWidget(self._auto_reboot_chk)

        # Command preview recessed strip
        preview_box = QFrame()
        preview_box.setProperty("recessed", True)
        pv_lay = QHBoxLayout(preview_box)
        pv_lay.setContentsMargins(10, 7, 10, 7)
        pv_lay.setSpacing(8)
        self._preview_key_lbl = QLabel()
        self._preview_key_lbl.setProperty("role", "metaKey")
        self._preview_val_lbl = QLabel()
        self._preview_val_lbl.setProperty("role", "mono")
        self._preview_val_lbl.setWordWrap(True)
        self._preview_val_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        pv_lay.addWidget(self._preview_key_lbl, 0, Qt.AlignmentFlag.AlignTop)
        pv_lay.addWidget(self._preview_val_lbl, 1)
        fl_lay.addWidget(preview_box)

        # Contextual warning banner (e.g., phone is in ADB mode or BL is locked)
        self._flash_warn_banner = AlertBanner("warning", "", "")
        self._flash_warn_banner.setVisible(False)
        fl_lay.addWidget(self._flash_warn_banner)

        # Action row
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self._flash_btn = QPushButton()
        self._flash_btn.setProperty("variant", "primary")
        self._flash_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._flash_btn.setIcon(svg_icon("flash", T.accent_on, size=15))
        self._flash_btn.clicked.connect(self._on_flash_clicked)

        self._abort_btn = QPushButton()
        self._abort_btn.setProperty("variant", "danger")
        self._abort_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._abort_btn.setIcon(svg_icon("square", T.danger_btn_on, size=14))
        self._abort_btn.setVisible(False)
        self._abort_btn.clicked.connect(self._flash_ctrl.abort)

        act_row.addWidget(self._flash_btn, 1)
        act_row.addWidget(self._abort_btn)
        fl_lay.addLayout(act_row)

        top_lay.addWidget(flash_panel, 1)

        # ================= BOTTOM: LIVE LOG CONSOLE =================
        self._log_console = LogConsole(self.i18n, "quick.log_section")

        splitter.addWidget(top_widget)
        splitter.addWidget(self._log_console)
        splitter.setStretchFactor(0, 68)
        splitter.setStretchFactor(1, 32)
        root.addWidget(splitter, 1)

    def is_busy(self) -> bool:
        return bool(
            self._flash_ctrl.is_running
            or (self._reboot_worker and self._reboot_worker.isRunning())
        )

    def sync_from_device_store(self) -> None:
        if self.device_store is not None:
            self._device_info = self.device_store.device_info
            self._on_device_reading_changed(self.device_store.is_reading)
            self._refresh_device_ui()
            self._refresh_command_preview()

    def set_device_info(self, device: Optional[DeviceInfo]) -> None:
        self._device_info = device
        self._refresh_device_ui()
        self._refresh_command_preview()

    def _on_device_reading_changed(self, reading: bool) -> None:
        t = self.i18n.t
        self._refresh_dev_btn.setEnabled(not reading and not self.is_busy())
        self._refresh_dev_btn.setText(
            t("topbar.reading_device") if reading else t("topbar.read_device")
        )

    def retranslate(self) -> None:
        t = self.i18n.t
        self._img_drop.retranslate()
        self._log_console.retranslate()
        self._reboot_title_lbl.setText(t("quick.reboot_section"))
        is_reading = bool(self.device_store and self.device_store.is_reading)
        self._refresh_dev_btn.setText(
            t("topbar.reading_device") if is_reading else t("topbar.read_device")
        )

        self._reboot_buttons[RebootTarget.SYSTEM].setText(escape_btn_text(t("quick.reboot_system")))
        self._reboot_buttons[RebootTarget.BOOTLOADER].setText(
            escape_btn_text(t("quick.reboot_bootloader"))
        )
        self._reboot_buttons[RebootTarget.FASTBOOTD].setText(
            escape_btn_text(t("quick.reboot_fastbootd"))
        )
        self._reboot_buttons[RebootTarget.RECOVERY].setText(
            escape_btn_text(t("quick.reboot_recovery"))
        )
        self._reboot_buttons[RebootTarget.EDL].setText(escape_btn_text(t("quick.reboot_edl")))

        self._flash_title_lbl.setText(t("quick.flash_section"))
        self._part_lbl.setText(t("quick.partition_label"))
        if self._part_combo.lineEdit():
            self._part_combo.lineEdit().setPlaceholderText(t("quick.partition_placeholder"))
        self._slot_lbl.setText(t("quick.slot_label"))
        self._slot_combo.setItemText(0, t("quick.slot_default"))
        self._slot_combo.setItemText(1, t("quick.slot_a"))
        self._slot_combo.setItemText(2, t("quick.slot_b"))
        self._slot_combo.setItemText(3, t("quick.slot_both"))
        self._auto_reboot_chk.setText(t("quick.auto_reboot_chk"))
        self._preview_key_lbl.setText(t("quick.preview_label"))
        self._flash_btn.setText(escape_btn_text(t("quick.flash_btn")))
        self._abort_btn.setText(t("quick.abort_btn"))

        self._refresh_device_ui()
        self._refresh_command_preview()

    def _adb_state_label(self, state: str) -> str:
        t = self.i18n.t
        mapping = {
            "device": "topbar.adb_state_device",
            "recovery": "topbar.adb_state_recovery",
            "sideload": "topbar.adb_state_sideload",
            "unauthorized": "topbar.adb_state_unauthorized",
            "offline": "topbar.adb_state_offline",
        }
        return t(mapping.get(state, "topbar.adb_state_device"))

    def _refresh_device_ui(self) -> None:
        t = self.i18n.t
        dev = self._device_info
        busy = self.is_busy()

        if not dev or not dev.is_connected:
            self._transport_pill.set_state(t("quick.transport_none"), "neutral", "smartphone")
            self._device_detail_lbl.setText(t("quick.device_disconnected"))
            self._unauth_banner.setVisible(False)
            self._reboot_hint_lbl.setText(t("quick.reboot_hint_none"))
            for btn in self._reboot_buttons.values():
                btn.setEnabled(False)
            self._flash_warn_banner.setVisible(False)
            self._flash_btn.setEnabled(False)
            return

        if dev.is_adb:
            state_lbl = self._adb_state_label(dev.adb_state)
            unauth = dev.adb_state in ("unauthorized", "offline")
            self._transport_pill.set_state(
                t("quick.transport_adb", state=state_lbl),
                "warning" if unauth else "info",
                "alert_triangle" if unauth else "smartphone",
            )
            self._device_detail_lbl.setText(
                t(
                    "quick.info_adb_detail",
                    device=dev.product or t("common.unknown"),
                    model=dev.model or "—",
                    serial=dev.serial,
                    android=dev.android_version or "—",
                    slot=(dev.current_slot or "—").upper(),
                )
            )
            if unauth:
                self._unauth_banner.set_content(
                    "warning", t("common.warning"), t("quick.adb_unauth_warn")
                )
                self._unauth_banner.setVisible(True)
            else:
                self._unauth_banner.setVisible(False)

            self._reboot_hint_lbl.setText(t("quick.reboot_hint_adb"))
            can_reboot = (not busy) and (not unauth)
            for btn in self._reboot_buttons.values():
                btn.setEnabled(can_reboot)

            self._flash_warn_banner.set_content(
                "info", t("common.warning"), t("quick.need_fastboot_warn")
            )
            self._flash_warn_banner.setVisible(True)
            self._flash_btn.setEnabled(False)
            return

        # Fastboot / fastbootd
        self._unauth_banner.setVisible(False)
        if dev.is_fastbootd:
            self._transport_pill.set_state(t("quick.transport_fastbootd"), "info", "layers")
        else:
            self._transport_pill.set_state(t("quick.transport_fastboot"), "success", "flash")

        lock_txt = (
            t("topbar.unlocked")
            if dev.unlocked is True
            else (t("topbar.locked") if dev.unlocked is False else t("topbar.lock_unknown"))
        )
        self._device_detail_lbl.setText(
            t(
                "quick.info_fb_detail",
                device=dev.product or t("common.unknown"),
                serial=dev.serial,
                slot=(dev.current_slot or "?").upper(),
                lock=lock_txt,
            )
        )
        self._reboot_hint_lbl.setText(t("quick.reboot_hint_fb"))
        for btn in self._reboot_buttons.values():
            btn.setEnabled(not busy)

        if dev.unlocked is False:
            self._flash_warn_banner.set_content(
                "warning", t("common.warning"), t("quick.locked_bl_warn")
            )
            self._flash_warn_banner.setVisible(True)
        else:
            self._flash_warn_banner.setVisible(False)

        can_flash = (
            not busy
            and self._selected_img is not None
            and self._selected_img.is_file()
            and bool(self._part_combo.currentText().strip())
        )
        self._flash_btn.setEnabled(can_flash)

    # ================= QUICK REBOOT ACTIONS =================
    def trigger_reboot(self, target: RebootTarget) -> None:
        if self.is_busy() or not self._device_info or not self._device_info.is_connected:
            return
        t = self.i18n.t
        if target == RebootTarget.EDL:
            ans = QMessageBox.warning(
                self,
                t("quick.edl_confirm_title"),
                t("quick.edl_confirm_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        fb_exe = self.tool_manager.resolve_fastboot_exe()
        adb_exe = self.tool_manager.resolve_adb_exe()
        self._set_busy_ui(True)

        worker = DeviceRebootWorker(self._device_info, target, fb_exe, adb_exe, self)
        worker.log_message.connect(self._on_log)
        worker.finished_result.connect(self._on_reboot_finished)
        self._reboot_worker = worker
        worker.start()

    def _on_reboot_finished(self, ok: bool, _msg: str) -> None:
        self._set_busy_ui(False)
        if ok:
            # Automatically refresh device state after 3 seconds as device re-enumerates
            QTimer.singleShot(3000, self.request_device_read.emit)

    # ================= QUICK .IMG FLASH ACTIONS =================
    def load_image_file(self, file_path: str) -> None:
        path = Path(file_path)
        if not path.is_file():
            return
        self._selected_img = path
        self._img_drop.set_loaded_file(path)

        guessed = guess_partition_from_filename(path)
        if guessed:
            self._part_combo.setCurrentText(guessed)
            self._log_console.append_log(
                "INFO", f"Loaded {path.name} ({format_bytes(path.stat().st_size)}) -> auto-detected partition '{guessed}'"
            )
        else:
            self._log_console.append_log(
                "INFO", f"Loaded {path.name} ({format_bytes(path.stat().st_size)}). Select target partition."
            )

        self._refresh_command_preview()
        self._refresh_device_ui()

    def _current_slot_target(self) -> SlotTarget:
        val = self._slot_combo.currentData()
        try:
            return SlotTarget(val)
        except ValueError:
            return SlotTarget.DEFAULT

    def _refresh_command_preview(self) -> None:
        t = self.i18n.t
        part = self._part_combo.currentText().strip()
        if not self._selected_img or not part:
            self._preview_val_lbl.setText(t("quick.preview_empty"))
            self._refresh_device_ui()
            return
        serial = self._device_info.serial if (self._device_info and self._device_info.is_fastboot) else ""
        try:
            cmds = build_quick_flash_commands(
                partition=part,
                img_path=self._selected_img,
                slot_target=self._current_slot_target(),
                auto_reboot=self._auto_reboot_chk.isChecked(),
                serial=serial,
            )
            lines = [
                f"fastboot {' '.join(f'\"{a}\"' if ' ' in a else a for a in args)}"
                for _, args in cmds
            ]
            self._preview_val_lbl.setText("\n".join(lines))
        except FlashPlanError as exc:
            self._preview_val_lbl.setText(str(exc))
        self._refresh_device_ui()

    def _on_flash_clicked(self) -> None:
        if self.is_busy():
            return
        t = self.i18n.t
        if not self._selected_img or not self._selected_img.is_file():
            QMessageBox.warning(self, t("common.warning"), t("quick.err_no_img"))
            return
        if not self._device_info or not self._device_info.is_fastboot:
            QMessageBox.warning(self, t("common.warning"), t("quick.err_no_fastboot_dev"))
            return

        fb_exe = self.tool_manager.resolve_fastboot_exe()
        if not fb_exe or not fb_exe.is_file():
            QMessageBox.critical(self, t("common.error"), t("quick.err_no_fastboot_exe"))
            return

        part = self._part_combo.currentText().strip()
        try:
            cmds = build_quick_flash_commands(
                partition=part,
                img_path=self._selected_img,
                slot_target=self._current_slot_target(),
                auto_reboot=self._auto_reboot_chk.isChecked(),
                serial=self._device_info.serial,
            )
        except FlashPlanError as exc:
            QMessageBox.warning(self, t("common.warning"), str(exc))
            return

        cmd_preview = "\n".join(
            f"  fastboot {' '.join(f'\"{a}\"' if ' ' in a else a for a in args)}"
            for _, args in cmds
        )
        ans = QMessageBox.question(
            self,
            t("quick.confirm_title"),
            t(
                "quick.confirm_body",
                device=self._device_info.product or t("common.unknown"),
                serial=self._device_info.serial,
                file=self._selected_img.name,
                size=format_bytes(self._selected_img.stat().st_size),
                partition=part,
                slot=self._slot_combo.currentText(),
                commands=cmd_preview,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._set_busy_ui(True)
        self._abort_btn.setVisible(True)
        self._flash_state_pill.set_state(t("common.loading"), "accent", "flash")
        self._flash_state_pill.setVisible(True)
        self._flash_ctrl.start_flash(fb_exe, cmds)

    def _set_busy_ui(self, busy: bool) -> None:
        self._img_drop.set_drop_enabled(not busy)
        self._part_combo.setEnabled(not busy)
        self._slot_combo.setEnabled(not busy)
        self._auto_reboot_chk.setEnabled(not busy)
        self._refresh_dev_btn.setEnabled(not busy)
        if not busy:
            self._abort_btn.setVisible(False)
        self._refresh_device_ui()

    def _on_flash_step_started(self, idx: int, total: int, label: str) -> None:
        self._flash_state_pill.set_state(
            self.i18n.t("quick.status_flashing", idx=idx, total=total, label=label),
            "accent",
            "flash",
        )

    def _on_flash_finished(self, ok: bool, summary: str) -> None:
        self._set_busy_ui(False)
        t = self.i18n.t
        if ok:
            self._flash_state_pill.set_state(t("common.success"), "success", "check_circle")
            if self._auto_reboot_chk.isChecked():
                QTimer.singleShot(3500, self.request_device_read.emit)
        else:
            self._flash_state_pill.set_state(t("common.error"), "danger", "x_circle")

    def _on_log(self, level: str, message: str) -> None:
        self._log_console.append_log(level, message)
