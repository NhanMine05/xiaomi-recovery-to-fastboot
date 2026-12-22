"""Dedicated Vendor Boot No-AVB Studio page implementing the `/vendor-boot-noavb` workflow.

Provides 4 integrated workflows for Android / Xiaomi HyperOS VNDRBOOT v3/v4 images:
1. Inspect: header version, page size, cmdline, kernel `.ko` vermagic, DTB, bootconfig,
   ramdisk compression/CPIO entries, fstab* AVB/FBE flags, and AVB0/AVBf hash validity.
2. Patch No-AVB: strip AVB/dm-verity flags from fstab*, clean CPIO 4-byte boundary trailer,
   recompress LZ4 Legacy HC-12, and rebuild unsigned AOSP avbtool 1.4.0 AVB0 hash footer.
3. Verify: automated & standalone verification of 0 AVB flags + valid AVB0 SHA-256 hash.
4. Compare / Diff: side-by-side comparison of two vendor_boot.img images (vermagic compatibility,
   DTB, bootconfig, .ko changed vs identical count, and color-coded unified fstab diff).
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.i18n import I18nManager
from core.models import format_bytes
from core.vendor_boot_patcher import (
    VendorBootDiffResult,
    VendorBootDiffWorker,
    VendorBootInspectResult,
    VendorBootInspectWorker,
    VendorBootPatchResult,
    VendorBootPatchWorker,
    VendorBootVerifyResult,
    VendorBootVerifyWorker,
)
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import (
    AlertBanner,
    LogConsole,
    StatusPill,
    WrappedCheckBox,
    escape_btn_text,
    set_dynamic_prop,
)


class VendorBootDropZone(QFrame):
    """Drag-and-drop zone dedicated to vendor_boot.img (.img) files."""

    file_selected = Signal(str)

    def __init__(self, i18n: I18nManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self._loaded_path: Optional[Path] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(0)

        # Empty state
        self._empty_box = QWidget()
        empty_lay = QHBoxLayout(self._empty_box)
        empty_lay.setContentsMargins(0, 2, 0, 2)
        empty_lay.setSpacing(12)

        ic_lbl = QLabel()
        ic_lbl.setFixedSize(36, 36)
        ic_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic_lbl.setPixmap(svg_pixmap("shield_off", T.accent, size=21))
        ic_lbl.setStyleSheet(
            f"background-color: {T.accent_soft_bg}; border: 1px solid {T.accent_soft_border}; border-radius: 8px;"
        )

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self._title_lbl = QLabel()
        self._title_lbl.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {T.text_primary};")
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
        loaded_ic.setPixmap(svg_pixmap("file_check", T.success_fg, size=19))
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

    def retranslate(self) -> None:
        self._title_lbl.setText(self.i18n.t("vendor_boot.drop_title"))
        self._subtitle_lbl.setText(self.i18n.t("vendor_boot.drop_subtitle"))
        self._pick_btn.setText(self.i18n.t("vendor_boot.pick_btn"))
        self._change_btn.setText(self.i18n.t("vendor_boot.change_btn"))

    def set_loaded_file(self, path: Optional[Path], size_bytes: int = 0) -> None:
        self._loaded_path = path
        if path is None:
            self._empty_box.setVisible(True)
            self._loaded_box.setVisible(False)
            set_dynamic_prop(self, "loaded", False)
        else:
            self._empty_box.setVisible(False)
            self._loaded_box.setVisible(True)
            self._file_name_lbl.setText(path.name)
            self._file_path_lbl.setText(f"{path.parent}  ·  {format_bytes(size_bytes)}")
            set_dynamic_prop(self, "loaded", True)

    def _browse(self) -> None:
        start = str(self._loaded_path.parent) if self._loaded_path else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            self.i18n.t("vendor_boot.pick_btn"),
            start,
            "Vendor Boot Image (*.img);;All Files (*.*)",
        )
        if file_path:
            self.file_selected.emit(file_path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith(".img"):
                    set_dynamic_prop(self, "dragOver", True)
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        set_dynamic_prop(self, "dragOver", False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        set_dynamic_prop(self, "dragOver", False)
        for url in event.mimeData().urls():
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".img"):
                self.file_selected.emit(url.toLocalFile())
                event.acceptProposedAction()
                return
        event.ignore()


class VendorBootPage(QWidget):
    """Standalone Vendor Boot No-AVB workbench: Inspect, Patch (LZ4 HC-12 + AVB0), Verify & Diff."""

    def __init__(self, i18n: I18nManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.i18n = i18n

        self._current_image: Optional[Path] = None
        self._inspect_result: Optional[VendorBootInspectResult] = None
        self._verify_result: Optional[VendorBootVerifyResult] = None
        self._diff_result: Optional[VendorBootDiffResult] = None

        self._inspect_worker: Optional[VendorBootInspectWorker] = None
        self._patch_worker: Optional[VendorBootPatchWorker] = None
        self._verify_worker: Optional[VendorBootVerifyWorker] = None
        self._diff_worker: Optional[VendorBootDiffWorker] = None

        self._build_ui()
        self.retranslate()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Sub-mode switcher row + Kernel vermagic safety notice
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self._tab_inspect_btn = QPushButton()
        self._tab_inspect_btn.setProperty("chip", True)
        self._tab_inspect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tab_inspect_btn.setIcon(svg_icon("shield_off", T.accent, size=14))
        self._tab_inspect_btn.clicked.connect(lambda: self._switch_submode(0))

        self._tab_diff_btn = QPushButton()
        self._tab_diff_btn.setProperty("chip", True)
        self._tab_diff_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tab_diff_btn.setIcon(svg_icon("git_compare", T.text_secondary, size=14))
        self._tab_diff_btn.clicked.connect(lambda: self._switch_submode(1))

        top_row.addWidget(self._tab_inspect_btn)
        top_row.addWidget(self._tab_diff_btn)
        top_row.addStretch(1)
        root.addLayout(top_row)

        self._safety_banner = AlertBanner("info", "", "")
        root.addWidget(self._safety_banner)

        # Vertical splitter: Top workspace stack + Bottom Live LogConsole
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        self._sub_stack = QStackedWidget()
        self._sub_stack.addWidget(self._build_inspect_patch_view())
        self._sub_stack.addWidget(self._build_diff_view())

        self._log_console = LogConsole(self.i18n, "vendor_boot.log_section")

        splitter.addWidget(self._sub_stack)
        splitter.addWidget(self._log_console)
        splitter.setStretchFactor(0, 72)
        splitter.setStretchFactor(1, 28)
        root.addWidget(splitter, 1)

        self._switch_submode(0)

    def _build_inspect_patch_view(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 2, 4, 4)
        lay.setSpacing(10)

        self._drop_zone = VendorBootDropZone(self.i18n)
        self._drop_zone.file_selected.connect(self.load_image)
        lay.addWidget(self._drop_zone)

        self._err_banner = AlertBanner("danger", "", "")
        self._err_banner.setVisible(False)
        lay.addWidget(self._err_banner)

        # Two-column layout: Left = Inspection Metadata & fstab table; Right = Patch & Verify controls
        cols = QHBoxLayout()
        cols.setSpacing(12)

        # -- Left Column: Inspection Telemetry + fstab table --
        left_col = QVBoxLayout()
        left_col.setSpacing(10)

        inspect_panel = QFrame()
        inspect_panel.setProperty("panel", True)
        ins_lay = QVBoxLayout(inspect_panel)
        ins_lay.setContentsMargins(14, 12, 14, 12)
        ins_lay.setSpacing(10)

        ins_hdr = QHBoxLayout()
        ins_ic = QLabel()
        ins_ic.setPixmap(svg_pixmap("layers", T.accent, size=16))
        self._inspect_title_lbl = QLabel()
        self._inspect_title_lbl.setProperty("role", "sectionTitle")
        self._avb_status_pill = StatusPill("—", "neutral", "info")
        ins_hdr.addWidget(ins_ic)
        ins_hdr.addWidget(self._inspect_title_lbl, 1)
        ins_hdr.addWidget(self._avb_status_pill)
        ins_lay.addLayout(ins_hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        self._meta_keys: Dict[str, QLabel] = {}
        self._meta_vals: Dict[str, QLabel] = {}
        meta_specs = [
            ("header", 0, 0),
            ("size", 0, 1),
            ("vermagic", 1, 0),
            ("ramdisk", 1, 1),
            ("dtb", 2, 0),
            ("bootconfig", 2, 1),
            ("avb", 3, 0),
            ("cmdline", 3, 1),
        ]
        for key, r, c in meta_specs:
            cell = QVBoxLayout()
            cell.setSpacing(2)
            k_lbl = QLabel()
            k_lbl.setProperty("role", "metaKey")
            v_lbl = QLabel("—")
            v_lbl.setProperty("role", "mono")
            v_lbl.setWordWrap(True)
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            cell.addWidget(k_lbl)
            cell.addWidget(v_lbl)
            grid.addLayout(cell, r, c)
            self._meta_keys[key] = k_lbl
            self._meta_vals[key] = v_lbl
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        ins_lay.addLayout(grid)

        # fstab table inside the inspection panel (separated by hairline)
        fs_div = QFrame()
        fs_div.setProperty("divider", "horizontal")
        ins_lay.addWidget(fs_div)

        self._fstab_title_lbl = QLabel()
        self._fstab_title_lbl.setProperty("role", "metaKey")
        ins_lay.addWidget(self._fstab_title_lbl)

        self._fstab_table = QTableWidget(0, 4)
        self._fstab_table.setAlternatingRowColors(True)
        self._fstab_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._fstab_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self._fstab_table.verticalHeader().setVisible(False)
        self._fstab_table.verticalHeader().setDefaultSectionSize(30)
        self._fstab_table.setMinimumHeight(110)
        self._fstab_table.setMaximumHeight(180)
        fhdr = self._fstab_table.horizontalHeader()
        fhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        fhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self._fstab_table.setColumnWidth(1, 84)
        fhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._fstab_table.setColumnWidth(2, 130)
        fhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._fstab_table.setColumnWidth(3, 130)
        ins_lay.addWidget(self._fstab_table)

        left_col.addWidget(inspect_panel)
        left_col.addStretch(1)

        # -- Right Column: Patch & Verify Controls --
        right_col = QVBoxLayout()
        right_col.setSpacing(10)

        patch_panel = QFrame()
        patch_panel.setProperty("panel", True)
        p_lay = QVBoxLayout(patch_panel)
        p_lay.setContentsMargins(14, 12, 14, 12)
        p_lay.setSpacing(10)

        p_hdr = QHBoxLayout()
        p_ic = QLabel()
        p_ic.setPixmap(svg_pixmap("tools", T.accent, size=16))
        self._patch_title_lbl = QLabel()
        self._patch_title_lbl.setProperty("role", "sectionTitle")
        p_hdr.addWidget(p_ic)
        p_hdr.addWidget(self._patch_title_lbl, 1)
        p_lay.addLayout(p_hdr)

        self._out_path_lbl = QLabel()
        self._out_path_lbl.setProperty("role", "metaKey")
        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        self._out_path_input = QLineEdit()
        self._out_path_input.setProperty("mono", True)
        self._out_browse_btn = QPushButton()
        self._out_browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._out_browse_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._out_browse_btn.clicked.connect(self._browse_output_path)
        out_row.addWidget(self._out_path_input, 1)
        out_row.addWidget(self._out_browse_btn)
        p_lay.addWidget(self._out_path_lbl)
        p_lay.addLayout(out_row)

        lvl_row = QHBoxLayout()
        lvl_row.setSpacing(10)
        self._lz4_lvl_lbl = QLabel()
        self._lz4_lvl_lbl.setProperty("role", "metaKey")
        self._lz4_spin = QSpinBox()
        self._lz4_spin.setRange(1, 12)
        self._lz4_spin.setValue(12)
        self._lz4_spin.setFixedWidth(74)
        lvl_row.addWidget(self._lz4_lvl_lbl, 1)
        lvl_row.addWidget(self._lz4_spin)
        p_lay.addLayout(lvl_row)

        self._auto_verify_chk = WrappedCheckBox()
        self._auto_verify_chk.setChecked(True)
        p_lay.addWidget(self._auto_verify_chk)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._patch_btn = QPushButton()
        self._patch_btn.setProperty("variant", "primary")
        self._patch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._patch_btn.setIcon(svg_icon("play", T.accent_on, size=14))
        self._patch_btn.setEnabled(False)
        self._patch_btn.clicked.connect(self._start_patch)

        self._verify_btn = QPushButton()
        self._verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._verify_btn.setIcon(svg_icon("shield_check", T.text_primary, size=14))
        self._verify_btn.setEnabled(False)
        self._verify_btn.clicked.connect(self._start_verify)

        btn_row.addWidget(self._patch_btn, 1)
        btn_row.addWidget(self._verify_btn)
        p_lay.addLayout(btn_row)

        self._verify_banner = AlertBanner("success", "", "")
        self._verify_banner.setVisible(False)
        p_lay.addWidget(self._verify_banner)

        right_col.addWidget(patch_panel)
        right_col.addStretch(1)

        cols.addLayout(left_col, 60)
        cols.addLayout(right_col, 40)
        lay.addLayout(cols, 1)

        scroll.setWidget(container)
        return scroll

    def _build_diff_view(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 2, 4, 4)
        lay.setSpacing(10)

        picker_panel = QFrame()
        picker_panel.setProperty("panel", True)
        pk_lay = QGridLayout(picker_panel)
        pk_lay.setContentsMargins(14, 12, 14, 12)
        pk_lay.setHorizontalSpacing(10)
        pk_lay.setVerticalSpacing(8)

        self._diff_title_lbl = QLabel()
        self._diff_title_lbl.setProperty("role", "sectionTitle")
        pk_lay.addWidget(self._diff_title_lbl, 0, 0, 1, 3)

        self._diff_a_lbl = QLabel()
        self._diff_a_lbl.setProperty("role", "metaKey")
        self._diff_a_input = QLineEdit()
        self._diff_a_input.setProperty("mono", True)
        self._diff_a_btn = QPushButton()
        self._diff_a_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._diff_a_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._diff_a_btn.clicked.connect(lambda: self._browse_diff_img("a"))

        self._diff_b_lbl = QLabel()
        self._diff_b_lbl.setProperty("role", "metaKey")
        self._diff_b_input = QLineEdit()
        self._diff_b_input.setProperty("mono", True)
        self._diff_b_btn = QPushButton()
        self._diff_b_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._diff_b_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._diff_b_btn.clicked.connect(lambda: self._browse_diff_img("b"))

        self._diff_run_btn = QPushButton()
        self._diff_run_btn.setProperty("variant", "primary")
        self._diff_run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._diff_run_btn.setIcon(svg_icon("git_compare", T.accent_on, size=14))
        self._diff_run_btn.clicked.connect(self._start_diff)

        pk_lay.addWidget(self._diff_a_lbl, 1, 0)
        pk_lay.addWidget(self._diff_a_input, 1, 1)
        pk_lay.addWidget(self._diff_a_btn, 1, 2)
        pk_lay.addWidget(self._diff_b_lbl, 2, 0)
        pk_lay.addWidget(self._diff_b_input, 2, 1)
        pk_lay.addWidget(self._diff_b_btn, 2, 2)
        pk_lay.addWidget(self._diff_run_btn, 3, 1, 1, 2, Qt.AlignmentFlag.AlignRight)
        pk_lay.setColumnStretch(1, 1)
        lay.addWidget(picker_panel)

        self._diff_vermagic_banner = AlertBanner("info", "", "")
        self._diff_vermagic_banner.setVisible(False)
        lay.addWidget(self._diff_vermagic_banner)

        # Diff summary panel
        self._diff_res_panel = QFrame()
        self._diff_res_panel.setProperty("panel", True)
        self._diff_res_panel.setVisible(False)
        dr_lay = QVBoxLayout(self._diff_res_panel)
        dr_lay.setContentsMargins(14, 12, 14, 12)
        dr_lay.setSpacing(10)

        stat_row = QHBoxLayout()
        stat_row.setSpacing(10)
        self._diff_dtb_pill = StatusPill("DTB: —", "neutral", "info")
        self._diff_bc_pill = StatusPill("Bootconfig: —", "neutral", "info")
        self._diff_ko_pill = StatusPill(".ko: —", "neutral", "layers")
        self._diff_nonko_lbl = QLabel()
        self._diff_nonko_lbl.setProperty("role", "monoMuted")
        self._diff_nonko_lbl.setWordWrap(True)
        stat_row.addWidget(self._diff_dtb_pill)
        stat_row.addWidget(self._diff_bc_pill)
        stat_row.addWidget(self._diff_ko_pill)
        stat_row.addStretch(1)
        dr_lay.addLayout(stat_row)
        dr_lay.addWidget(self._diff_nonko_lbl)

        self._diff_viewer_lbl = QLabel()
        self._diff_viewer_lbl.setProperty("role", "metaKey")
        dr_lay.addWidget(self._diff_viewer_lbl)

        self._diff_viewer = QPlainTextEdit()
        self._diff_viewer.setObjectName("LogConsole")
        self._diff_viewer.setReadOnly(True)
        self._diff_viewer.setMinimumHeight(170)
        self._diff_viewer.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        dr_lay.addWidget(self._diff_viewer, 1)

        lay.addWidget(self._diff_res_panel, 1)
        scroll.setWidget(container)
        return scroll

    def _switch_submode(self, idx: int) -> None:
        self._sub_stack.setCurrentIndex(idx)
        set_dynamic_prop(self._tab_inspect_btn, "active", idx == 0)
        set_dynamic_prop(self._tab_diff_btn, "active", idx == 1)
        self._tab_inspect_btn.setIcon(
            svg_icon("shield_off", T.accent_soft_fg if idx == 0 else T.text_secondary, size=14)
        )
        self._tab_diff_btn.setIcon(
            svg_icon("git_compare", T.accent_soft_fg if idx == 1 else T.text_secondary, size=14)
        )

    def is_busy(self) -> bool:
        return any(
            w is not None and w.isRunning()
            for w in (
                self._inspect_worker,
                self._patch_worker,
                self._verify_worker,
                self._diff_worker,
            )
        )

    def retranslate(self) -> None:
        t = self.i18n.t
        self._drop_zone.retranslate()
        self._log_console.retranslate()
        self._tab_inspect_btn.setText(escape_btn_text(t("vendor_boot.tab_inspect_patch")))
        self._tab_diff_btn.setText(escape_btn_text(t("vendor_boot.tab_diff")))
        self._safety_banner.set_content(
            "info", t("vendor_boot.safety_title"), t("vendor_boot.safety_body")
        )

        self._inspect_title_lbl.setText(t("vendor_boot.inspect_section"))
        self._meta_keys["header"].setText(t("vendor_boot.meta_header"))
        self._meta_keys["size"].setText(t("vendor_boot.meta_size"))
        self._meta_keys["vermagic"].setText(t("vendor_boot.meta_vermagic"))
        self._meta_keys["cmdline"].setText(t("vendor_boot.meta_cmdline"))
        self._meta_keys["dtb"].setText(t("vendor_boot.meta_dtb"))
        self._meta_keys["bootconfig"].setText(t("vendor_boot.meta_bootconfig"))
        self._meta_keys["ramdisk"].setText(t("vendor_boot.meta_ramdisk"))
        self._meta_keys["avb"].setText(t("vendor_boot.meta_avb"))

        self._fstab_title_lbl.setText(t("vendor_boot.fstab_section"))
        self._fstab_table.setHorizontalHeaderLabels(
            [
                t("vendor_boot.fstab_col_path"),
                t("vendor_boot.fstab_col_size"),
                t("vendor_boot.fstab_col_avb"),
                t("vendor_boot.fstab_col_enc"),
            ]
        )

        self._patch_title_lbl.setText(t("vendor_boot.patch_section"))
        self._out_path_lbl.setText(t("vendor_boot.output_label"))
        self._out_browse_btn.setText(t("common.browse"))
        self._lz4_lvl_lbl.setText(t("vendor_boot.lz4_level_label"))
        self._auto_verify_chk.setText(t("vendor_boot.auto_verify_chk"))
        self._patch_btn.setText(escape_btn_text(t("vendor_boot.patch_btn")))
        self._verify_btn.setText(escape_btn_text(t("vendor_boot.verify_btn")))

        self._diff_title_lbl.setText(t("vendor_boot.diff_section"))
        self._diff_a_lbl.setText(t("vendor_boot.diff_img_a"))
        self._diff_b_lbl.setText(t("vendor_boot.diff_img_b"))
        self._diff_a_btn.setText(t("common.browse"))
        self._diff_b_btn.setText(t("common.browse"))
        self._diff_run_btn.setText(t("vendor_boot.diff_run_btn"))
        self._diff_viewer_lbl.setText(t("vendor_boot.diff_viewer_title"))

        if self._inspect_result is not None:
            self._render_inspect_result(self._inspect_result)
        if self._verify_result is not None:
            self._render_verify_result(self._verify_result)
        if self._diff_result is not None:
            self._render_diff_result(self._diff_result)

    # ================= INSPECT / PATCH / VERIFY =================
    def load_image(self, file_path: str) -> None:
        if self.is_busy():
            return
        path = Path(file_path)
        self._current_image = path
        self._err_banner.setVisible(False)
        self._verify_banner.setVisible(False)
        self._verify_result = None

        suggested = path.with_name(f"{path.stem}_noavb.img")
        self._out_path_input.setText(str(suggested))
        if not self._diff_a_input.text().strip():
            self._diff_a_input.setText(str(path))

        self._patch_btn.setEnabled(False)
        self._verify_btn.setEnabled(False)
        self._avb_status_pill.set_state(self.i18n.t("common.loading"), "accent", "refresh")

        worker = VendorBootInspectWorker(path, self)
        worker.log_message.connect(self._log_console.append_log)
        worker.finished_ok.connect(self._on_inspect_ok)
        worker.failed.connect(self._on_inspect_failed)
        self._inspect_worker = worker
        worker.start()

    def _on_inspect_ok(self, res: VendorBootInspectResult) -> None:
        self._inspect_result = res
        self._drop_zone.set_loaded_file(res.path, res.total_size)
        self._patch_btn.setEnabled(True)
        self._verify_btn.setEnabled(True)
        self._render_inspect_result(res)

    def _on_inspect_failed(self, err: str) -> None:
        self._inspect_result = None
        self._err_banner.set_content("danger", self.i18n.t("common.error"), err)
        self._err_banner.setVisible(True)
        self._avb_status_pill.set_state(self.i18n.t("common.error"), "danger", "x_circle")

    def _render_inspect_result(self, res: VendorBootInspectResult) -> None:
        t = self.i18n.t
        self._meta_vals["header"].setText(
            f"VNDRBOOT v{res.version} · page={res.page_size} B · hdr={res.header_size} B"
        )
        self._meta_vals["size"].setText(
            f"{format_bytes(res.total_size)} ({res.total_size:,} B)\nSHA256: {res.sha256[:20]}..."
        )
        self._meta_vals["vermagic"].setText(res.vermagic or "N/A")
        self._meta_vals["cmdline"].setText(res.cmdline or "—")
        self._meta_vals["dtb"].setText(
            f"{format_bytes(res.dtb_size)} · FDTs={res.dtb_fdt_count} · {res.dtb_sha256[:12]}..."
        )
        self._meta_vals["bootconfig"].setText(
            f"{res.bootconfig_size:,} B · {res.bootconfig_sha256[:12]}..."
            if res.bootconfig_size
            else "0 B"
        )

        rd_summary_parts = [
            f"[{rd.index}] {rd.fmt} ({format_bytes(rd.compressed_size)} -> {format_bytes(rd.cpio_size)}, {rd.entry_count} entries)"
            for rd in res.ramdisks
        ]
        self._meta_vals["ramdisk"].setText("\n".join(rd_summary_parts) or "—")

        if res.avb:
            h_alg = res.avb.hashes[0].hash_alg if res.avb.hashes else "none"
            if res.avb.all_hashes_valid:
                avb_txt = t("vendor_boot.avb_valid", alg=h_alg, type=res.avb.alg_type)
            else:
                avb_txt = t("vendor_boot.avb_invalid")
            fp = res.avb.props.get("com.android.build.vendor_boot.fingerprint", "")
            extra = f"\n{res.avb.release}" + (f" · {fp}" if fp else "")
            self._meta_vals["avb"].setText(avb_txt + extra)
        else:
            self._meta_vals["avb"].setText(t("vendor_boot.avb_absent"))

        if res.total_avb_flags == 0:
            self._avb_status_pill.set_state(t("vendor_boot.fstab_clean"), "success", "check_circle")
        else:
            self._avb_status_pill.set_state(
                t("vendor_boot.fstab_has_avb", count=res.total_avb_flags),
                "warning",
                "alert_triangle",
            )

        # Populate fstab table
        fstabs = res.all_fstabs
        self._fstab_table.setRowCount(len(fstabs))
        mono_font = QFont("Cascadia Mono", 9)
        mono_font.setStyleHint(QFont.StyleHint.Monospace)
        for row, fs in enumerate(fstabs):
            path_item = QTableWidgetItem(fs.path)
            path_item.setFont(mono_font)

            sz_item = QTableWidgetItem(f"{fs.size:,} B")
            sz_item.setFont(mono_font)
            sz_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            if fs.avb_flag_count == 0:
                avb_item = QTableWidgetItem(t("vendor_boot.fstab_clean"))
                avb_item.setForeground(QColor(T.success_fg))
            else:
                avb_item = QTableWidgetItem(
                    t("vendor_boot.fstab_has_avb", count=fs.avb_flag_count)
                )
                avb_item.setForeground(QColor(T.warning_fg))

            enc_item = QTableWidgetItem(
                t("vendor_boot.enc_intact") if fs.has_encryption else t("vendor_boot.enc_none")
            )
            enc_item.setForeground(QColor(T.info_fg if fs.has_encryption else T.text_muted))

            self._fstab_table.setItem(row, 0, path_item)
            self._fstab_table.setItem(row, 1, sz_item)
            self._fstab_table.setItem(row, 2, avb_item)
            self._fstab_table.setItem(row, 3, enc_item)

    def _browse_output_path(self) -> None:
        current = self._out_path_input.text().strip()
        out_file, _ = QFileDialog.getSaveFileName(
            self,
            self.i18n.t("vendor_boot.pick_out"),
            current,
            "Vendor Boot Image (*.img);;All Files (*.*)",
        )
        if out_file:
            self._out_path_input.setText(out_file)

    def _start_patch(self) -> None:
        if self.is_busy() or not self._current_image:
            return
        out_txt = self._out_path_input.text().strip()
        if not out_txt:
            out_path = self._current_image.with_name(f"{self._current_image.stem}_noavb.img")
            self._out_path_input.setText(str(out_path))
        else:
            out_path = Path(out_txt)

        self._patch_btn.setEnabled(False)
        self._verify_btn.setEnabled(False)
        self._verify_banner.setVisible(False)
        self._err_banner.setVisible(False)

        worker = VendorBootPatchWorker(
            input_path=self._current_image,
            output_path=out_path,
            lz4_level=self._lz4_spin.value(),
            auto_verify=self._auto_verify_chk.isChecked(),
            parent=self,
        )
        worker.log_message.connect(self._log_console.append_log)
        worker.finished_ok.connect(self._on_patch_ok)
        worker.failed.connect(self._on_patch_failed)
        self._patch_worker = worker
        worker.start()

    def _on_patch_ok(self, res: VendorBootPatchResult) -> None:
        self._patch_btn.setEnabled(True)
        self._verify_btn.setEnabled(True)
        # Pre-populate Diff Image B so the user can immediately compare stock vs patched!
        self._diff_b_input.setText(str(res.output_path))
        if res.verify_result is not None:
            self._verify_result = res.verify_result
            self._render_verify_result(res.verify_result)
        else:
            t = self.i18n.t
            msg = (
                t("vendor_boot.done_clean", name=res.output_path.name)
                if res.already_bypassed
                else t(
                    "vendor_boot.done_ok",
                    name=res.output_path.name,
                    count=res.flags_removed,
                    fstabs=", ".join(res.patched_fstabs),
                )
            )
            self._verify_banner.set_content("success", t("common.success"), msg)
            self._verify_banner.setVisible(True)

    def _on_patch_failed(self, err: str) -> None:
        self._patch_btn.setEnabled(True)
        self._verify_btn.setEnabled(True)
        self._err_banner.set_content("danger", self.i18n.t("common.error"), err)
        self._err_banner.setVisible(True)

    def _start_verify(self) -> None:
        if self.is_busy() or not self._current_image:
            return
        self._patch_btn.setEnabled(False)
        self._verify_btn.setEnabled(False)
        worker = VendorBootVerifyWorker(self._current_image, self)
        worker.log_message.connect(self._log_console.append_log)
        worker.finished_ok.connect(self._on_verify_ok)
        worker.failed.connect(self._on_verify_failed)
        self._verify_worker = worker
        worker.start()

    def _on_verify_ok(self, res: VendorBootVerifyResult) -> None:
        self._patch_btn.setEnabled(True)
        self._verify_btn.setEnabled(True)
        self._verify_result = res
        self._render_verify_result(res)

    def _on_verify_failed(self, err: str) -> None:
        self._patch_btn.setEnabled(True)
        self._verify_btn.setEnabled(True)
        self._verify_banner.set_content("danger", self.i18n.t("common.error"), err)
        self._verify_banner.setVisible(True)

    def _render_verify_result(self, res: VendorBootVerifyResult) -> None:
        t = self.i18n.t
        if res.ok:
            body = t("vendor_boot.verify_pass", fstabs=res.fstab_count)
            self._verify_banner.set_content("success", t("common.success"), body)
        else:
            body = t(
                "vendor_boot.verify_fail",
                count=len(res.errors),
                detail="; ".join(res.errors),
            )
            self._verify_banner.set_content("danger", t("common.error"), body)
        self._verify_banner.setVisible(True)

    # ================= COMPARE / DIFF =================
    def _browse_diff_img(self, which: str) -> None:
        target = self._diff_a_input if which == "a" else self._diff_b_input
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            self.i18n.t("vendor_boot.pick_btn"),
            target.text().strip(),
            "Vendor Boot Image (*.img);;All Files (*.*)",
        )
        if file_path:
            target.setText(file_path)

    def _start_diff(self) -> None:
        if self.is_busy():
            return
        pa = self._diff_a_input.text().strip()
        pb = self._diff_b_input.text().strip()
        if not pa or not pb:
            QMessageBox.warning(
                self, self.i18n.t("common.warning"), self.i18n.t("vendor_boot.err_pick_both")
            )
            return

        self._diff_run_btn.setEnabled(False)
        worker = VendorBootDiffWorker(Path(pa), Path(pb), self)
        worker.log_message.connect(self._log_console.append_log)
        worker.finished_ok.connect(self._on_diff_ok)
        worker.failed.connect(self._on_diff_failed)
        self._diff_worker = worker
        worker.start()

    def _on_diff_ok(self, res: VendorBootDiffResult) -> None:
        self._diff_run_btn.setEnabled(True)
        self._diff_result = res
        self._render_diff_result(res)

    def _on_diff_failed(self, err: str) -> None:
        self._diff_run_btn.setEnabled(True)
        self._diff_vermagic_banner.set_content("danger", self.i18n.t("common.error"), err)
        self._diff_vermagic_banner.setVisible(True)

    def _render_diff_result(self, res: VendorBootDiffResult) -> None:
        t = self.i18n.t
        if res.vermagic_match:
            self._diff_vermagic_banner.set_content(
                "success",
                t("vendor_boot.diff_vermagic_ok"),
                f"vermagic: {res.vermagic_a}",
            )
        else:
            self._diff_vermagic_banner.set_content(
                "danger",
                t("vendor_boot.diff_vermagic_mismatch"),
                f"A: {res.vermagic_a}\nB: {res.vermagic_b}",
            )
        self._diff_vermagic_banner.setVisible(True)

        dtb_state = t("vendor_boot.diff_match") if res.dtb_match else t("vendor_boot.diff_changed")
        bc_state = (
            t("vendor_boot.diff_match") if res.bootconfig_match else t("vendor_boot.diff_changed")
        )
        self._diff_dtb_pill.set_state(
            f"{t('vendor_boot.diff_dtb')}: {dtb_state}",
            "success" if res.dtb_match else "warning",
            "check_circle" if res.dtb_match else "alert_triangle",
        )
        self._diff_bc_pill.set_state(
            f"{t('vendor_boot.diff_bootconfig')}: {bc_state}",
            "success" if res.bootconfig_match else "warning",
            "check_circle" if res.bootconfig_match else "alert_triangle",
        )
        ko_txt = t(
            "vendor_boot.diff_ko_summary",
            changed=res.ko_changed_count,
            same=res.ko_identical_count,
        )
        self._diff_ko_pill.set_state(
            f"{t('vendor_boot.diff_ko')}: {ko_txt}",
            "success" if res.ko_changed_count == 0 else "warning",
            "layers",
        )

        non_ko_str = ", ".join(res.non_ko_changed) if res.non_ko_changed else "—"
        self._diff_nonko_lbl.setText(f"{t('vendor_boot.diff_non_ko')}: {non_ko_str}")

        # Populate color-coded unified diff
        self._diff_viewer.clear()
        if not res.text_diffs:
            self._diff_viewer.setPlainText(t("vendor_boot.diff_no_text_changes"))
        else:
            cursor = self._diff_viewer.textCursor()
            for fname, diff_text in res.text_diffs.items():
                hdr_fmt = QTextCharFormat()
                hdr_fmt.setForeground(QColor(T.accent_soft_fg))
                hdr_fmt.setFontWeight(700)
                cursor.insertText(f"=== {fname} ===\n", hdr_fmt)
                for ln in diff_text.splitlines():
                    fmt = QTextCharFormat()
                    if ln.startswith("+++") or ln.startswith("---"):
                        fmt.setForeground(QColor(T.text_secondary))
                    elif ln.startswith("@@"):
                        fmt.setForeground(QColor(T.info_fg))
                    elif ln.startswith("+"):
                        fmt.setForeground(QColor(T.success_fg))
                    elif ln.startswith("-"):
                        fmt.setForeground(QColor(T.danger_fg))
                    else:
                        fmt.setForeground(QColor(T.log_info))
                    cursor.insertText(ln + "\n", fmt)
                cursor.insertText("\n", QTextCharFormat())
            self._diff_viewer.moveCursor(QTextCursor.MoveOperation.Start)

        self._diff_res_panel.setVisible(True)
