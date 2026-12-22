"""Convert ROM workspace page: Drag-drop inspector, partition selector, mode options & live logs."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config_store import ConfigStore
from core.converter import (
    ConversionWorker,
    SuperSizeOverflowError,
    check_disk_space,
    estimate_required_disk_bytes,
    validate_super_partition_budget,
)
from core.device_manager import DeviceStateStore
from core.i18n import I18nManager
from core.models import (
    ArchiveFormat,
    ConversionConfig,
    ConversionMode,
    DEFAULT_SUPER_GROUP_OVERHEAD,
    DEFAULT_SUPER_METADATA_SIZE,
    DEFAULT_SUPER_METADATA_SLOTS,
    DeviceInfo,
    RomInfo,
    SuperBuildConfig,
    format_bytes,
    parse_size_bytes,
    parse_strict_super_size,
)
from core.rom_inspector import RomInspectorWorker
from core.tool_manager import ToolManager
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import (
    AlertBanner,
    CheckableHeaderView,
    LogConsole,
    PartitionStorageBar,
    PipelineStepper,
    RomDropZone,
    StatusPill,
    WrappedCheckBox,
    set_dynamic_prop,
)


class ConvertPage(QWidget):
    """Primary workbench for inspecting Recovery ROMs and converting them to Fastboot ROMs."""

    open_in_flash_requested = Signal(str)
    open_tools_requested = Signal()
    request_device_read = Signal()

    def __init__(
        self,
        i18n: I18nManager,
        config_store: ConfigStore,
        tool_manager: ToolManager,
        device_store: Optional[DeviceStateStore] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.config_store = config_store
        self.tool_manager = tool_manager
        self.device_store = device_store

        self._rom_info: Optional[RomInfo] = None
        self._device_info: Optional[DeviceInfo] = (
            device_store.device_info if device_store else None
        )
        self._inspect_worker: Optional[RomInspectorWorker] = None
        self._convert_worker: Optional[ConversionWorker] = None
        self._filter_mode: str = "all"  # "all" | "logical" | "physical"
        self._selection_map: Dict[str, bool] = {}
        self._last_output_dir: str = ""
        self._populating_table: bool = False
        self._super_size_error_key: str = ""

        self._build_ui()
        if self.device_store is not None:
            self.device_store.device_changed.connect(self.set_device_info)
        self.retranslate()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # ================= LEFT WORK AREA (ROM + Metadata + Partitions) =================
        left_widget = QWidget()
        left_lay = QVBoxLayout(left_widget)
        left_lay.setContentsMargins(0, 0, 4, 0)
        left_lay.setSpacing(10)

        self._drop_zone = RomDropZone(self.i18n)
        self._drop_zone.file_selected.connect(self.load_rom_zip)
        left_lay.addWidget(self._drop_zone)

        # Codename mismatch alert banner (hidden until mismatch detected)
        self._mismatch_banner = AlertBanner("warning", "", "")
        self._mismatch_banner.setVisible(False)
        left_lay.addWidget(self._mismatch_banner)

        # Inline ROM error banner (e.g., missing payload.bin or missing tool)
        self._error_banner = AlertBanner("danger", "", "")
        self._error_banner.setVisible(False)
        left_lay.addWidget(self._error_banner)

        # Metadata Panel
        self._meta_panel = QFrame()
        self._meta_panel.setProperty("panel", True)
        meta_root = QVBoxLayout(self._meta_panel)
        meta_root.setContentsMargins(14, 12, 14, 12)
        meta_root.setSpacing(10)

        meta_hdr = QHBoxLayout()
        meta_icon = QLabel()
        meta_icon.setPixmap(svg_pixmap("layers", T.accent, size=16))
        self._meta_title_lbl = QLabel()
        self._meta_title_lbl.setProperty("role", "sectionTitle")
        self._inspect_pill = StatusPill("", "neutral", "info")
        self._inspect_pill.setVisible(False)
        meta_hdr.addWidget(meta_icon)
        meta_hdr.addWidget(self._meta_title_lbl, 1)
        meta_hdr.addWidget(self._inspect_pill)
        meta_root.addLayout(meta_hdr)

        meta_grid = QGridLayout()
        meta_grid.setHorizontalSpacing(18)
        meta_grid.setVerticalSpacing(8)

        self._meta_keys: Dict[str, QLabel] = {}
        self._meta_vals: Dict[str, QLabel] = {}
        fields = [
            ("codename", 0, 0, True),
            ("version", 0, 1, True),
            ("android", 0, 2, False),
            ("patch", 1, 0, True),
            ("group", 1, 1, True),
            ("vab", 1, 2, False),
        ]
        for key, row, col, is_mono in fields:
            cell = QVBoxLayout()
            cell.setSpacing(2)
            k_lbl = QLabel()
            k_lbl.setProperty("role", "metaKey")
            v_lbl = QLabel("—")
            v_lbl.setProperty("role", "mono" if is_mono else "metaVal")
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            cell.addWidget(k_lbl)
            cell.addWidget(v_lbl)
            meta_grid.addLayout(cell, row, col)
            self._meta_keys[key] = k_lbl
            self._meta_vals[key] = v_lbl
        meta_grid.setColumnStretch(0, 1)
        meta_grid.setColumnStretch(1, 2)
        meta_grid.setColumnStretch(2, 1)
        meta_root.addLayout(meta_grid)

        left_lay.addWidget(self._meta_panel)

        # Partitions Table Panel
        self._parts_panel = QFrame()
        self._parts_panel.setProperty("panel", True)
        parts_lay = QVBoxLayout(self._parts_panel)
        parts_lay.setContentsMargins(14, 12, 14, 12)
        parts_lay.setSpacing(8)

        # Header + quick select logical button
        parts_hdr = QHBoxLayout()
        parts_hdr.setSpacing(8)
        self._parts_title_lbl = QLabel()
        self._parts_title_lbl.setProperty("role", "sectionTitle")

        self._sel_logical_btn = QPushButton()
        self._sel_logical_btn.setProperty("variant", "subtle")
        self._sel_logical_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sel_logical_btn.clicked.connect(self._select_logical_only)

        parts_hdr.addWidget(self._parts_title_lbl, 1)
        parts_hdr.addWidget(self._sel_logical_btn)
        parts_lay.addLayout(parts_hdr)

        # Filter & Search toolbar
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self._search_input = QLineEdit()
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._refresh_table_visibility)

        self._chip_all = QPushButton()
        self._chip_logical = QPushButton()
        self._chip_physical = QPushButton()
        for chip, mode in (
            (self._chip_all, "all"),
            (self._chip_logical, "logical"),
            (self._chip_physical, "physical"),
        ):
            chip.setProperty("chip", True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, m=mode: self._set_filter_mode(m))

        filter_row.addWidget(self._search_input, 1)
        filter_row.addWidget(self._chip_all)
        filter_row.addWidget(self._chip_logical)
        filter_row.addWidget(self._chip_physical)
        parts_lay.addLayout(filter_row)

        # Fallback classification subtle info note
        self._fallback_lbl = QLabel()
        self._fallback_lbl.setStyleSheet(f"color: {T.warning_fg}; font-size: 12px;")
        self._fallback_lbl.setWordWrap(True)
        self._fallback_lbl.setVisible(False)
        parts_lay.addWidget(self._fallback_lbl)

        # Signature Operate Move: Segmented Partition Storage Allocation / Super Budget Bar
        self._storage_bar = PartitionStorageBar()
        self._storage_summary_lbl = QLabel()
        self._storage_summary_lbl.setProperty("role", "monoMuted")
        self._storage_summary_lbl.setWordWrap(True)
        self._super_budget_lbl = QLabel()
        self._super_budget_lbl.setProperty("role", "monoMuted")
        self._super_budget_lbl.setVisible(False)

        self._sel_all_btn = QPushButton()
        self._sel_all_btn.setProperty("variant", "subtle")
        self._sel_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sel_all_btn.clicked.connect(self._select_all_partitions)

        self._sel_none_btn = QPushButton()
        self._sel_none_btn.setProperty("variant", "subtle")
        self._sel_none_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sel_none_btn.clicked.connect(self._select_no_partitions)

        summary_col = QVBoxLayout()
        summary_col.setContentsMargins(0, 0, 0, 0)
        summary_col.setSpacing(2)
        summary_col.addWidget(self._storage_summary_lbl)
        summary_col.addWidget(self._super_budget_lbl)

        bar_meta_row = QHBoxLayout()
        bar_meta_row.setSpacing(6)
        bar_meta_row.addLayout(summary_col, 1)
        bar_meta_row.addWidget(self._sel_all_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        bar_meta_row.addWidget(self._sel_none_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        parts_lay.addWidget(self._storage_bar)
        parts_lay.addLayout(bar_meta_row)

        # Partition QTableWidget with master tri-state header checkbox in column 0
        self._table = QTableWidget(0, 4)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(32)
        self._table.setShowGrid(False)
        self._table.itemChanged.connect(self._on_table_item_changed)

        self._header_view = CheckableHeaderView(0, self._table)
        self._header_view.toggled_all.connect(self._on_header_toggle_all)
        self._table.setHorizontalHeader(self._header_view)

        self._header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 78)
        self._header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(2, 146)
        self._header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 98)

        parts_lay.addWidget(self._table, 1)
        left_lay.addWidget(self._parts_panel, 1)

        # ================= RIGHT WORK AREA (Mode/Options + Stepper/Logs) =================
        right_splitter = QSplitter(Qt.Orientation.Vertical)
        right_splitter.setChildrenCollapsible(False)

        # Scrollable configuration panel
        options_scroll = QScrollArea()
        options_scroll.setWidgetResizable(True)
        options_scroll.setFrameShape(QFrame.Shape.NoFrame)
        options_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        options_container = QWidget()
        options_container.setMinimumWidth(0)
        opt_lay = QVBoxLayout(options_container)
        opt_lay.setContentsMargins(4, 0, 4, 0)
        opt_lay.setSpacing(10)

        # Mode Selection Panel
        mode_panel = QFrame()
        mode_panel.setProperty("panel", True)
        mode_lay = QVBoxLayout(mode_panel)
        mode_lay.setContentsMargins(12, 10, 12, 10)
        mode_lay.setSpacing(6)

        self._mode_section_lbl = QLabel()
        self._mode_section_lbl.setProperty("role", "sectionTitle")
        mode_lay.addWidget(self._mode_section_lbl)

        # Hybrid option card
        self._hybrid_card = QFrame()
        self._hybrid_card.setProperty("modeOption", True)
        self._hybrid_card.setCursor(Qt.CursorShape.PointingHandCursor)
        hyb_lay = QVBoxLayout(self._hybrid_card)
        hyb_lay.setContentsMargins(10, 7, 10, 7)
        hyb_lay.setSpacing(3)
        hyb_top = QHBoxLayout()
        self._radio_hybrid = QRadioButton()
        self._radio_hybrid.setChecked(True)
        self._radio_hybrid.setStyleSheet("font-weight: 600;")
        self._hybrid_badge = StatusPill("", "accent")
        hyb_top.addWidget(self._radio_hybrid, 1)
        hyb_top.addWidget(self._hybrid_badge)
        self._hybrid_desc_lbl = QLabel()
        self._hybrid_desc_lbl.setProperty("role", "secondary")
        self._hybrid_desc_lbl.setWordWrap(True)
        hyb_lay.addLayout(hyb_top)
        hyb_lay.addWidget(self._hybrid_desc_lbl)
        self._hybrid_card.mousePressEvent = lambda _e: self._radio_hybrid.setChecked(True)

        # MiFlash super.img option card
        self._super_card = QFrame()
        self._super_card.setProperty("modeOption", True)
        self._super_card.setCursor(Qt.CursorShape.PointingHandCursor)
        sup_lay = QVBoxLayout(self._super_card)
        sup_lay.setContentsMargins(10, 7, 10, 7)
        sup_lay.setSpacing(3)
        sup_top = QHBoxLayout()
        self._radio_super = QRadioButton()
        self._radio_super.setStyleSheet("font-weight: 600;")
        self._super_badge = StatusPill("", "info")
        sup_top.addWidget(self._radio_super, 1)
        sup_top.addWidget(self._super_badge)
        self._super_desc_lbl = QLabel()
        self._super_desc_lbl.setProperty("role", "secondary")
        self._super_desc_lbl.setWordWrap(True)
        sup_lay.addLayout(sup_top)
        sup_lay.addWidget(self._super_desc_lbl)
        self._super_card.mousePressEvent = lambda _e: self._radio_super.setChecked(True)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self._radio_hybrid)
        self._mode_group.addButton(self._radio_super)

        self._radio_hybrid.toggled.connect(self._on_mode_changed)
        self._radio_super.toggled.connect(self._on_mode_changed)

        mode_lay.addWidget(self._hybrid_card)
        mode_lay.addWidget(self._super_card)

        # Progressive disclosure: Super.img lpmake parameters (separated by crisp hairline, no nested box)
        self._super_params_box = QWidget()
        self._super_params_box.setVisible(False)
        sp_lay = QGridLayout(self._super_params_box)
        sp_lay.setContentsMargins(2, 8, 2, 2)
        sp_lay.setHorizontalSpacing(10)
        sp_lay.setVerticalSpacing(6)

        sp_divider = QFrame()
        sp_divider.setProperty("divider", "horizontal")
        sp_lay.addWidget(sp_divider, 0, 0, 1, 2)

        self._sp_header_lbl = QLabel()
        self._sp_header_lbl.setProperty("role", "sectionTitle")
        self._fill_device_btn = QPushButton()
        self._fill_device_btn.setProperty("variant", "subtle")
        self._fill_device_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fill_device_btn.setIcon(svg_icon("smartphone", T.accent, size=14))
        self._fill_device_btn.clicked.connect(self._on_fill_from_device_clicked)

        sp_hdr_row = QHBoxLayout()
        sp_hdr_row.addWidget(self._sp_header_lbl, 1)
        sp_hdr_row.addWidget(self._fill_device_btn)
        sp_lay.addLayout(sp_hdr_row, 1, 0, 1, 2)

        self._super_size_lbl = QLabel()
        self._super_size_lbl.setProperty("role", "metaKey")
        self._super_size_input = QLineEdit()
        self._super_size_input.setProperty("mono", True)
        self._super_size_input.setMinimumWidth(0)
        self._super_size_input.textChanged.connect(self._on_super_size_changed)

        self._super_size_err_lbl = QLabel()
        self._super_size_err_lbl.setWordWrap(True)
        self._super_size_err_lbl.setStyleSheet(
            f"color: {T.danger_fg}; font-size: 11px; font-weight: 500;"
        )
        self._super_size_err_lbl.setVisible(False)

        self._group_name_lbl = QLabel()
        self._group_name_lbl.setProperty("role", "metaKey")
        self._group_name_input = QLineEdit("qti_dynamic_partitions")
        self._group_name_input.setProperty("mono", True)
        self._group_name_input.setMinimumWidth(0)

        self._group_size_lbl = QLabel()
        self._group_size_lbl.setProperty("role", "metaKey")
        self._group_size_input = QLineEdit()
        self._group_size_input.setProperty("mono", True)
        self._group_size_input.setMinimumWidth(0)
        self._group_size_input.textChanged.connect(self._update_storage_and_budget)

        self._slots_lbl = QLabel()
        self._slots_lbl.setProperty("role", "metaKey")
        self._slots_spin = QSpinBox()
        self._slots_spin.setRange(1, 2)
        self._slots_spin.setValue(DEFAULT_SUPER_METADATA_SLOTS)

        self._meta_size_lbl = QLabel()
        self._meta_size_lbl.setProperty("role", "metaKey")
        self._meta_size_input = QLineEdit(str(DEFAULT_SUPER_METADATA_SIZE))
        self._meta_size_input.setProperty("mono", True)
        self._meta_size_input.setMinimumWidth(0)

        self._cleanup_logical_chk = WrappedCheckBox()
        self._cleanup_logical_chk.setChecked(self.config_store.settings.cleanup_logical_after_super)

        sp_lay.addWidget(self._super_size_lbl, 2, 0, 1, 2)
        sp_lay.addWidget(self._super_size_input, 3, 0, 1, 2)
        sp_lay.addWidget(self._super_size_err_lbl, 4, 0, 1, 2)
        sp_lay.addWidget(self._group_name_lbl, 5, 0)
        sp_lay.addWidget(self._group_size_lbl, 5, 1)
        sp_lay.addWidget(self._group_name_input, 6, 0)
        sp_lay.addWidget(self._group_size_input, 6, 1)
        sp_lay.addWidget(self._slots_lbl, 7, 0)
        sp_lay.addWidget(self._meta_size_lbl, 7, 1)
        sp_lay.addWidget(self._slots_spin, 8, 0)
        sp_lay.addWidget(self._meta_size_input, 8, 1)
        sp_lay.addWidget(self._cleanup_logical_chk, 9, 0, 1, 2)
        sp_lay.setColumnStretch(0, 1)
        sp_lay.setColumnStretch(1, 1)

        mode_lay.addWidget(self._super_params_box)
        opt_lay.addWidget(mode_panel)

        # Output, AVB, Archive & CTA Panel
        out_panel = QFrame()
        out_panel.setProperty("panel", True)
        out_lay = QVBoxLayout(out_panel)
        out_lay.setContentsMargins(14, 12, 14, 12)
        out_lay.setSpacing(10)

        self._out_section_lbl = QLabel()
        self._out_section_lbl.setProperty("role", "sectionTitle")
        out_lay.addWidget(self._out_section_lbl)

        self._out_dir_lbl = QLabel()
        self._out_dir_lbl.setProperty("role", "metaKey")
        out_dir_row = QHBoxLayout()
        out_dir_row.setSpacing(8)
        self._out_dir_input = QLineEdit(self.config_store.settings.default_output_dir)
        self._out_dir_input.setProperty("mono", True)
        self._out_dir_input.textChanged.connect(self._update_disk_space_indicator)
        self._out_browse_btn = QPushButton()
        self._out_browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._out_browse_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._out_browse_btn.clicked.connect(self._browse_output_dir)
        out_dir_row.addWidget(self._out_dir_input, 1)
        out_dir_row.addWidget(self._out_browse_btn)
        out_lay.addWidget(self._out_dir_lbl)
        out_lay.addLayout(out_dir_row)

        # Live Disk Space Pre-Check row
        self._disk_pill = StatusPill("", "neutral", "hard_drive")
        self._disk_pill.setVisible(False)
        out_lay.addWidget(self._disk_pill)

        # Optional archive format
        arch_row = QHBoxLayout()
        arch_row.setSpacing(10)
        self._archive_lbl = QLabel()
        self._archive_lbl.setProperty("role", "metaKey")
        self._archive_combo = QComboBox()
        self._archive_combo.addItem("", ArchiveFormat.NONE.value)
        self._archive_combo.addItem("", ArchiveFormat.ZIP.value)
        self._archive_combo.addItem("", ArchiveFormat.TGZ.value)
        self._archive_combo.currentIndexChanged.connect(self._update_disk_space_indicator)
        arch_row.addWidget(self._archive_lbl)
        arch_row.addWidget(self._archive_combo, 1)
        out_lay.addLayout(arch_row)

        # Permanent no-relock assurance banner (compact inline row)
        safety_row = QHBoxLayout()
        safety_row.setSpacing(6)
        shield_lbl = QLabel()
        shield_lbl.setPixmap(svg_pixmap("shield_check", T.success_fg, size=15))
        self._no_relock_lbl = QLabel()
        self._no_relock_lbl.setStyleSheet(f"color: {T.success_fg}; font-size: 12px;")
        self._no_relock_lbl.setWordWrap(True)
        safety_row.addWidget(shield_lbl, 0, Qt.AlignmentFlag.AlignTop)
        safety_row.addWidget(self._no_relock_lbl, 1)
        out_lay.addLayout(safety_row)

        opt_lay.addWidget(out_panel)
        opt_lay.addStretch(1)
        options_scroll.setWidget(options_container)

        # Sticky Action Bar pinned directly beneath scrollable options so primary CTA is always visible
        top_right_col = QWidget()
        tr_lay = QVBoxLayout(top_right_col)
        tr_lay.setContentsMargins(0, 0, 0, 0)
        tr_lay.setSpacing(8)
        tr_lay.addWidget(options_scroll, 1)

        cta_bar = QFrame()
        cta_bar.setProperty("panel", True)
        cta_bar_lay = QVBoxLayout(cta_bar)
        cta_bar_lay.setContentsMargins(12, 10, 12, 10)
        cta_bar_lay.setSpacing(6)

        cta_row = QHBoxLayout()
        cta_row.setSpacing(8)
        self._start_btn = QPushButton()
        self._start_btn.setProperty("variant", "primary")
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.setIcon(svg_icon("play", T.accent_on, size=15))
        self._start_btn.clicked.connect(self._start_conversion)

        self._cancel_btn = QPushButton()
        self._cancel_btn.setProperty("variant", "danger")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.setIcon(svg_icon("square", T.danger_btn_on, size=14))
        self._cancel_btn.setVisible(False)
        self._cancel_btn.clicked.connect(self._cancel_conversion)

        self._open_flash_btn = QPushButton()
        self._open_flash_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_flash_btn.setIcon(svg_icon("arrow_right", T.accent, size=15))
        self._open_flash_btn.setVisible(False)
        self._open_flash_btn.clicked.connect(self._on_open_in_flash)

        self._open_folder_btn = QPushButton()
        self._open_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_folder_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._open_folder_btn.setVisible(False)
        self._open_folder_btn.clicked.connect(self._on_open_output_folder)

        cta_row.addWidget(self._start_btn, 1)
        cta_row.addWidget(self._cancel_btn)
        cta_bar_lay.addLayout(cta_row)

        self._post_actions_widget = QWidget()
        self._post_actions_widget.setVisible(False)
        post_row = QHBoxLayout(self._post_actions_widget)
        post_row.setContentsMargins(0, 0, 0, 0)
        post_row.setSpacing(8)
        post_row.addWidget(self._open_flash_btn, 1)
        post_row.addWidget(self._open_folder_btn)
        cta_bar_lay.addWidget(self._post_actions_widget)
        tr_lay.addWidget(cta_bar)

        # Execution Progress + Live Log Console panel
        exec_container = QWidget()
        exec_lay = QVBoxLayout(exec_container)
        exec_lay.setContentsMargins(4, 4, 4, 0)
        exec_lay.setSpacing(8)

        progress_panel = QFrame()
        progress_panel.setProperty("panel", True)
        prog_lay = QVBoxLayout(progress_panel)
        prog_lay.setContentsMargins(12, 10, 12, 10)
        prog_lay.setSpacing(8)

        self._stepper = PipelineStepper(["1", "2", "3", "4"])
        prog_lay.addWidget(self._stepper)

        prog_meta = QHBoxLayout()
        self._status_lbl = QLabel()
        self._status_lbl.setProperty("role", "secondary")
        self._pct_lbl = QLabel("0%")
        self._pct_lbl.setProperty("role", "mono")
        prog_meta.addWidget(self._status_lbl, 1)
        prog_meta.addWidget(self._pct_lbl)
        prog_lay.addLayout(prog_meta)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        prog_lay.addWidget(self._progress_bar)

        exec_lay.addWidget(progress_panel)

        self._log_console = LogConsole(self.i18n, "convert.log_section")
        exec_lay.addWidget(self._log_console, 1)

        right_splitter.addWidget(top_right_col)
        right_splitter.addWidget(exec_container)
        right_splitter.setStretchFactor(0, 68)
        right_splitter.setStretchFactor(1, 32)

        splitter.addWidget(left_widget)
        splitter.addWidget(right_splitter)
        splitter.setStretchFactor(0, 56)
        splitter.setStretchFactor(1, 44)

        root.addWidget(splitter, 1)

        self._set_filter_mode("all")
        self._on_mode_changed()

    def retranslate(self) -> None:
        t = self.i18n.t
        self._drop_zone.retranslate()
        self._log_console.retranslate()
        self._meta_title_lbl.setText(t("convert.meta_section"))
        self._meta_keys["codename"].setText(t("convert.meta_codename"))
        self._meta_keys["version"].setText(t("convert.meta_version"))
        self._meta_keys["android"].setText(t("convert.meta_android"))
        self._meta_keys["patch"].setText(t("convert.meta_patch"))
        self._meta_keys["group"].setText(t("convert.meta_group"))
        self._meta_keys["vab"].setText(t("convert.meta_vab"))

        self._parts_title_lbl.setText(t("convert.partitions_section"))
        self._sel_all_btn.setText(t("convert.select_all"))
        self._sel_none_btn.setText(t("convert.select_none"))
        self._sel_logical_btn.setText(t("convert.select_logical"))
        self._search_input.setPlaceholderText(t("convert.search_placeholder"))
        self._chip_all.setText(t("convert.filter_all"))
        self._chip_logical.setText(t("convert.filter_logical"))
        self._chip_physical.setText(t("convert.filter_physical"))
        self._fallback_lbl.setText(t("convert.fallback_notice"))

        self._table.setHorizontalHeaderLabels(
            [
                t("convert.col_use"),
                t("convert.col_name"),
                t("convert.col_type"),
                t("convert.col_size"),
            ]
        )
        # Retranslate type cells in table if populated
        if self._rom_info:
            self._populate_partition_table()

        self._mode_section_lbl.setText(t("convert.mode_section"))
        self._radio_hybrid.setText(t("convert.mode_hybrid_title"))
        self._hybrid_badge.set_state(t("convert.mode_hybrid_badge"), "accent")
        self._hybrid_desc_lbl.setText(t("convert.mode_hybrid_desc"))

        self._radio_super.setText(t("convert.mode_super_title"))
        self._super_badge.set_state(t("convert.mode_super_badge"), "info")
        self._super_desc_lbl.setText(t("convert.mode_super_desc"))

        self._sp_header_lbl.setText(t("convert.super_params_section"))
        self._fill_device_btn.setText(t("convert.super_fill_device"))
        self._super_size_lbl.setText(t("convert.super_size_label"))
        self._super_size_input.setPlaceholderText(t("convert.super_size_placeholder"))
        self._group_name_lbl.setText(t("convert.super_group_label"))
        self._group_size_lbl.setText(t("convert.super_group_size_label"))
        self._slots_lbl.setText(t("convert.super_slots_label"))
        self._meta_size_lbl.setText(t("convert.super_meta_size_label"))
        self._cleanup_logical_chk.setText(t("convert.super_cleanup_check"))

        self._out_section_lbl.setText(t("convert.output_section"))
        self._out_dir_lbl.setText(t("convert.output_dir_label"))
        self._out_browse_btn.setText(t("common.browse"))
        self._archive_lbl.setText(t("convert.archive_label"))
        self._archive_combo.setItemText(0, t("convert.archive_none"))
        self._archive_combo.setItemText(1, t("convert.archive_zip"))
        self._archive_combo.setItemText(2, t("convert.archive_tgz"))
        self._no_relock_lbl.setText(t("convert.no_relock_note"))

        self._start_btn.setText(t("convert.start_convert"))
        self._cancel_btn.setText(t("convert.cancel_convert"))
        self._open_flash_btn.setText(t("convert.open_in_flash"))
        self._open_folder_btn.setText(t("common.open_folder"))

        self._stepper.set_labels(
            [
                t("convert.step_preflight"),
                t("convert.step_extract"),
                t("convert.step_build"),
                t("convert.step_package"),
            ]
        )

        self._validate_super_size_state()

        if not self._rom_info:
            self._status_lbl.setText(t("convert.status_idle"))
        else:
            vab_txt = (
                t("common.yes") if self._rom_info.dynamic_info.virtual_ab else t("common.no")
            )
            if self._rom_info.dynamic_info.virtual_ab_compression:
                vab_txt += " (Compressed)"
            self._meta_vals["vab"].setText(vab_txt)
            if not self._is_converting():
                self._status_lbl.setText(
                    t(
                        "convert.status_ready",
                        codename=self._rom_info.codename or t("common.unknown"),
                        count=len(self._rom_info.partitions),
                    )
                )
            self._update_mismatch_banner()
            self._update_storage_and_budget()
            self._update_disk_space_indicator()

    # ================= PUBLIC SYNC HOOKS =================
    def set_device_info(self, device: Optional[DeviceInfo]) -> None:
        self._device_info = device
        self._update_mismatch_banner()
        if device and device.super_size_bytes and not self._super_size_input.text().strip():
            self._super_size_input.setText(str(device.super_size_bytes))
            self._validate_super_size_state()
            self._update_storage_and_budget()

    def is_busy(self) -> bool:
        return bool(
            (self._convert_worker and self._convert_worker.isRunning())
            or (self._inspect_worker and self._inspect_worker.isRunning())
        )

    def cancel_active_jobs(self) -> None:
        if self._inspect_worker and self._inspect_worker.isRunning():
            self._inspect_worker.cancel()
        if self._convert_worker and self._convert_worker.isRunning():
            self._convert_worker.cancel()

    # ================= ROM INSPECTION =================
    def load_rom_zip(self, zip_path_str: str) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            return
        if self._inspect_worker and self._inspect_worker.isRunning():
            self._inspect_worker.cancel()
            self._inspect_worker.wait(1500)

        zip_path = Path(zip_path_str)
        self._error_banner.setVisible(False)
        self._post_actions_widget.setVisible(False)
        self._open_flash_btn.setVisible(False)
        self._open_folder_btn.setVisible(False)
        self._inspect_pill.set_state(self.i18n.t("common.loading"), "accent", "refresh")
        self._inspect_pill.setVisible(True)
        self._status_lbl.setText(self.i18n.t("convert.inspecting"))
        self._stepper.reset()
        self._progress_bar.setRange(0, 0)  # Indeterminate during inspection

        pd_exe, _ = self.tool_manager.resolve_payload_dumper()
        worker = RomInspectorWorker(zip_path, pd_exe, self)
        worker.log_message.connect(self._log_console.append_log)
        worker.finished_ok.connect(self._on_inspect_ok)
        worker.failed.connect(self._on_inspect_failed)
        self._inspect_worker = worker
        worker.start()

    def _on_inspect_ok(self, info: RomInfo) -> None:
        self._rom_info = info
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._pct_lbl.setText("0%")
        self._drop_zone.set_loaded_file(info.zip_path, info.zip_size_bytes)
        self._inspect_pill.set_state(self.i18n.t("common.ready"), "success", "check_circle")
        self._error_banner.setVisible(False)

        # Populate metadata strip
        self._meta_vals["codename"].setText(info.codename or self.i18n.t("common.unknown"))
        self._meta_vals["version"].setText(
            info.miui_or_hyperos_version or self.i18n.t("common.unknown")
        )
        and_txt = info.android_version or self.i18n.t("common.unknown")
        if info.sdk_level:
            and_txt = f"Android {and_txt} (API {info.sdk_level})"
        self._meta_vals["android"].setText(and_txt)
        self._meta_vals["patch"].setText(info.security_patch or "—")
        self._meta_vals["group"].setText(info.dynamic_info.group_name or "—")
        vab_txt = self.i18n.t("common.yes") if info.dynamic_info.virtual_ab else self.i18n.t("common.no")
        if info.dynamic_info.virtual_ab_compression:
            vab_txt += " (Compressed)"
        self._meta_vals["vab"].setText(vab_txt)

        # Auto-fill super.img fields from dynamic_partitions_info.txt (+ device fallback)
        if info.dynamic_info.group_name:
            self._group_name_input.setText(info.dynamic_info.group_name)
        if info.dynamic_info.group_size:
            self._group_size_input.setText(str(info.dynamic_info.group_size))
        if info.dynamic_info.super_device_size:
            self._super_size_input.setText(str(info.dynamic_info.super_device_size))
        elif self._device_info and self._device_info.super_size_bytes:
            self._super_size_input.setText(str(self._device_info.super_size_bytes))
        elif info.dynamic_info.group_size:
            self._super_size_input.setText(
                str(info.dynamic_info.group_size + DEFAULT_SUPER_GROUP_OVERHEAD)
            )

        # Default suggested output subfolder
        base_out = Path(
            self.config_store.settings.default_output_dir
            or (info.zip_path.parent / "fastboot_output")
        )
        safe_tag = re.sub(r"[^a-zA-Z0-9._\-]+", "_", info.miui_or_hyperos_version or info.zip_path.stem)
        folder_name = f"{info.codename or 'xiaomi'}_{safe_tag}_fastboot"
        self._out_dir_input.setText(str(base_out / folder_name))

        # Populate partitions
        self._selection_map = {p.name: True for p in info.partitions}
        self._fallback_lbl.setVisible(info.used_logical_fallback)
        self._populate_partition_table()
        self._validate_super_size_state()
        self._update_mismatch_banner()
        self._update_storage_and_budget()
        self._update_disk_space_indicator()

        self._status_lbl.setText(
            self.i18n.t(
                "convert.status_ready",
                codename=info.codename or "unknown",
                count=len(info.partitions),
            )
        )

    def _on_inspect_failed(self, err_type: str, message: str) -> None:
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._inspect_pill.set_state(self.i18n.t("common.error"), "danger", "x_circle")
        title = self.i18n.t("common.error")
        if err_type == "missing_tool":
            body = self.i18n.t("convert.err_missing_dumper")
        else:
            body = message
        self._error_banner.set_content("danger", title, body)
        self._error_banner.setVisible(True)
        self._status_lbl.setText(body)

    # ================= PARTITION TABLE & TELEMETRY =================
    def _populate_partition_table(self) -> None:
        if not self._rom_info:
            self._table.setRowCount(0)
            return

        self._populating_table = True
        try:
            parts = self._rom_info.partitions
            self._table.setRowCount(len(parts))
            mono_font = QFont("Cascadia Mono", 9)
            mono_font.setStyleHint(QFont.StyleHint.Monospace)

            for row, part in enumerate(parts):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(
                    Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                checked = self._selection_map.get(part.name, True)
                chk_item.setCheckState(
                    Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                )
                chk_item.setData(Qt.ItemDataRole.UserRole, part.name)

                name_item = QTableWidgetItem(part.name)
                name_item.setFont(mono_font)
                name_item.setData(Qt.ItemDataRole.UserRole, part.partition_type.value)

                type_text = (
                    self.i18n.t("convert.type_logical")
                    if part.is_logical
                    else self.i18n.t("convert.type_physical")
                )
                type_item = QTableWidgetItem(type_text)
                type_item.setForeground(
                    QColor(T.info_fg if part.is_logical else T.accent_soft_fg)
                )

                size_item = QTableWidgetItem(part.formatted_size)
                size_item.setFont(mono_font)
                size_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                size_item.setToolTip(f"{part.size_bytes:,} bytes")

                self._table.setItem(row, 0, chk_item)
                self._table.setItem(row, 1, name_item)
                self._table.setItem(row, 2, type_item)
                self._table.setItem(row, 3, size_item)
        finally:
            self._populating_table = False

        self._refresh_table_visibility()
        self._update_header_check_state()
        self._update_storage_and_budget()

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._populating_table or item.column() != 0:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        if name:
            self._selection_map[name] = item.checkState() == Qt.CheckState.Checked
            self._update_header_check_state()
            self._update_storage_and_budget()

    def _on_header_toggle_all(self, select_all: bool) -> None:
        if select_all:
            self._select_all_partitions()
        else:
            self._select_no_partitions()

    def _update_header_check_state(self) -> None:
        if not self._rom_info or not self._rom_info.partitions:
            self._header_view.set_check_state(Qt.CheckState.Unchecked)
            return
        total = len(self._rom_info.partitions)
        checked = sum(1 for p in self._rom_info.partitions if self._selection_map.get(p.name, False))
        if checked == 0:
            self._header_view.set_check_state(Qt.CheckState.Unchecked)
        elif checked == total:
            self._header_view.set_check_state(Qt.CheckState.Checked)
        else:
            self._header_view.set_check_state(Qt.CheckState.PartiallyChecked)

    def _apply_selection_to_table_rows(self) -> None:
        """Fast in-place sync of column-0 checkboxes without recreating the table."""
        self._populating_table = True
        try:
            for row in range(self._table.rowCount()):
                chk_item = self._table.item(row, 0)
                if not chk_item:
                    continue
                pname = chk_item.data(Qt.ItemDataRole.UserRole)
                checked = self._selection_map.get(pname, False)
                chk_item.setCheckState(
                    Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                )
        finally:
            self._populating_table = False

    def _set_filter_mode(self, mode: str) -> None:
        self._filter_mode = mode
        for chip, m in (
            (self._chip_all, "all"),
            (self._chip_logical, "logical"),
            (self._chip_physical, "physical"),
        ):
            set_dynamic_prop(chip, "active", m == mode)
        self._refresh_table_visibility()

    def _refresh_table_visibility(self) -> None:
        query = self._search_input.text().strip().lower()
        for row in range(self._table.rowCount()):
            name_item = self._table.item(row, 1)
            if not name_item:
                continue
            pname = name_item.text().lower()
            ptype = name_item.data(Qt.ItemDataRole.UserRole)
            matches_query = (not query) or (query in pname)
            matches_type = self._filter_mode == "all" or ptype == self._filter_mode
            self._table.setRowHidden(row, not (matches_query and matches_type))

    def _select_all_partitions(self) -> None:
        if not self._rom_info:
            return
        for p in self._rom_info.partitions:
            self._selection_map[p.name] = True
        self._apply_selection_to_table_rows()
        self._update_header_check_state()
        self._update_storage_and_budget()

    def _select_no_partitions(self) -> None:
        if not self._rom_info:
            return
        for p in self._rom_info.partitions:
            self._selection_map[p.name] = False
        self._apply_selection_to_table_rows()
        self._update_header_check_state()
        self._update_storage_and_budget()

    def _select_logical_only(self) -> None:
        if not self._rom_info:
            return
        for p in self._rom_info.partitions:
            self._selection_map[p.name] = p.is_logical
        self._apply_selection_to_table_rows()
        self._update_header_check_state()
        self._update_storage_and_budget()

    def _update_mismatch_banner(self) -> None:
        if (
            self._rom_info
            and self._rom_info.codename
            and self._device_info
            and self._device_info.is_connected
            and self._device_info.product
        ):
            dev = self._device_info.product.strip().lower()
            allowed = [c.lower() for c in self._rom_info.allowed_codenames] or [
                self._rom_info.codename.lower()
            ]
            if dev not in allowed:
                self._mismatch_banner.set_content(
                    "warning",
                    self.i18n.t("convert.mismatch_title"),
                    self.i18n.t(
                        "convert.mismatch_body",
                        device=self._device_info.product,
                        rom=self._rom_info.codename,
                    ),
                )
                self._mismatch_banner.setVisible(True)
                return
        self._mismatch_banner.setVisible(False)

    def _current_mode(self) -> ConversionMode:
        return (
            ConversionMode.MIFLASH_SUPER
            if self._radio_super.isChecked()
            else ConversionMode.HYBRID_FASTBOOTD
        )

    def _on_mode_changed(self) -> None:
        is_super = self._radio_super.isChecked()
        set_dynamic_prop(self._hybrid_card, "selected", not is_super)
        set_dynamic_prop(self._super_card, "selected", is_super)
        self._super_params_box.setVisible(is_super)
        self._validate_super_size_state()
        self._update_storage_and_budget()
        self._update_disk_space_indicator()

    def _on_super_size_changed(self) -> None:
        self._validate_super_size_state()
        self._update_storage_and_budget()

    def _is_converting(self) -> bool:
        return bool(self._convert_worker and self._convert_worker.isRunning())

    def _validate_super_size_state(self) -> bool:
        """Strictly validate Super partition size when MiFlash super.img mode is active.

        Disables Start Conversion, applies red border, and displays inline format guidance when invalid.
        Clears error state immediately when valid or when Hybrid Fastboot mode is selected.
        """
        if self._current_mode() != ConversionMode.MIFLASH_SUPER:
            self._super_size_error_key = ""
            set_dynamic_prop(self._super_size_input, "invalid", False)
            self._super_size_err_lbl.setVisible(False)
            self._start_btn.setEnabled(not self._is_converting())
            return True

        raw = self._super_size_input.text().strip()
        if not raw:
            self._super_size_error_key = "convert.super_size_err_empty"
            set_dynamic_prop(self._super_size_input, "invalid", True)
            self._super_size_err_lbl.setText(self.i18n.t(self._super_size_error_key))
            self._super_size_err_lbl.setVisible(True)
            self._start_btn.setEnabled(False)
            return False

        try:
            parse_strict_super_size(raw)
        except ValueError:
            self._super_size_error_key = "convert.super_size_err_invalid"
            set_dynamic_prop(self._super_size_input, "invalid", True)
            self._super_size_err_lbl.setText(self.i18n.t(self._super_size_error_key))
            self._super_size_err_lbl.setVisible(True)
            self._start_btn.setEnabled(False)
            return False

        self._super_size_error_key = ""
        set_dynamic_prop(self._super_size_input, "invalid", False)
        self._super_size_err_lbl.setVisible(False)
        self._start_btn.setEnabled(not self._is_converting())
        return True

    def _parse_current_super_limit(self) -> int:
        if self._current_mode() != ConversionMode.MIFLASH_SUPER:
            return 0
        grp_txt = self._group_size_input.text().strip()
        if grp_txt:
            try:
                return parse_size_bytes(grp_txt)
            except ValueError:
                return 0
        sup_txt = self._super_size_input.text().strip()
        if sup_txt:
            try:
                return max(0, parse_strict_super_size(sup_txt) - DEFAULT_SUPER_GROUP_OVERHEAD)
            except ValueError:
                return 0
        return 0

    def _update_storage_and_budget(self) -> None:
        if not self._rom_info:
            self._storage_bar.set_metrics(0, 0, 0)
            self._storage_summary_lbl.setText("—")
            self._super_budget_lbl.setVisible(False)
            return

        selected = [p for p in self._rom_info.partitions if self._selection_map.get(p.name, False)]
        phys_bytes = sum(p.size_bytes for p in selected if not p.is_logical)
        log_bytes = sum(p.size_bytes for p in selected if p.is_logical)
        super_limit = self._parse_current_super_limit()

        self._storage_bar.set_metrics(phys_bytes, log_bytes, super_limit)
        self._storage_summary_lbl.setText(
            self.i18n.t(
                "convert.storage_bar_summary",
                count=len(selected),
                total=len(self._rom_info.partitions),
                phys=format_bytes(phys_bytes),
                log=format_bytes(log_bytes),
            )
        )

        if super_limit > 0:
            self._super_budget_lbl.setVisible(True)
            if log_bytes > super_limit:
                over = log_bytes - super_limit
                self._super_budget_lbl.setText(
                    self.i18n.t("convert.storage_bar_overflow", over=format_bytes(over))
                )
                self._super_budget_lbl.setStyleSheet(
                    f"font-family: {T.font_mono}; font-size: 12px; font-weight: 600; color: {T.danger_fg};"
                )
            else:
                self._super_budget_lbl.setText(
                    self.i18n.t(
                        "convert.storage_bar_super",
                        log=format_bytes(log_bytes),
                        limit=format_bytes(super_limit),
                    )
                )
                self._super_budget_lbl.setStyleSheet(
                    f"font-family: {T.font_mono}; font-size: 12px; color: {T.info_fg};"
                )
        else:
            self._super_budget_lbl.setVisible(False)

    def _update_disk_space_indicator(self) -> None:
        if not self._rom_info:
            self._disk_pill.setVisible(False)
            return
        out_txt = self._out_dir_input.text().strip()
        if not out_txt:
            self._disk_pill.setVisible(False)
            return
        try:
            arch_fmt = ArchiveFormat(self._archive_combo.currentData())
            req = estimate_required_disk_bytes(
                self._rom_info.zip_size_bytes, self._current_mode(), arch_fmt
            )
            ok, free_b, req_b = check_disk_space(Path(out_txt), req)
            if ok:
                self._disk_pill.set_state(
                    self.i18n.t(
                        "convert.disk_ok",
                        free=format_bytes(free_b),
                        req=format_bytes(req_b),
                    ),
                    "success",
                    "hard_drive",
                )
            else:
                self._disk_pill.set_state(
                    self.i18n.t(
                        "convert.disk_low",
                        free=format_bytes(free_b),
                        req=format_bytes(req_b),
                    ),
                    "danger",
                    "alert_triangle",
                )
            self._disk_pill.setVisible(True)
        except Exception:
            self._disk_pill.setVisible(False)

    def _browse_output_dir(self) -> None:
        current = self._out_dir_input.text().strip()
        folder = QFileDialog.getExistingDirectory(
            self, self.i18n.t("convert.output_dir_label"), current
        )
        if folder:
            self._out_dir_input.setText(folder)

    def _on_fill_from_device_clicked(self) -> None:
        if self._device_info and self._device_info.super_size_bytes:
            self._super_size_input.setText(str(self._device_info.super_size_bytes))
            if self._device_info.slot_count in (1, 2):
                self._slots_spin.setValue(self._device_info.slot_count)
            self._validate_super_size_state()
            self._update_storage_and_budget()
            self._log_console.append_log(
                "OK",
                f"Populated super size from device ({self._device_info.product}): "
                f"{self._device_info.super_size_bytes:,} bytes ({self._device_info.super_size_raw})",
            )
        else:
            self.request_device_read.emit()

    # ================= CONVERSION EXECUTION =================
    def _build_super_config(self) -> SuperBuildConfig:
        sup_raw = self._super_size_input.text().strip()
        super_bytes = parse_strict_super_size(sup_raw)
        group_name = self._group_name_input.text().strip()
        if not group_name:
            raise ValueError("Dynamic partition group name is required.")
        grp_raw = self._group_size_input.text().strip()
        group_bytes = parse_size_bytes(grp_raw) if grp_raw else None
        meta_size = parse_size_bytes(self._meta_size_input.text().strip() or "65536")
        return SuperBuildConfig(
            super_size_bytes=super_bytes,
            group_name=group_name,
            group_size_bytes=group_bytes,
            metadata_size=meta_size,
            metadata_slots=self._slots_spin.value(),
            cleanup_logical_images=self._cleanup_logical_chk.isChecked(),
            super_size_raw=sup_raw,
        )

    def _start_conversion(self) -> None:
        t = self.i18n.t
        mode = self._current_mode()
        if mode == ConversionMode.MIFLASH_SUPER and not self._validate_super_size_state():
            self._super_size_input.setFocus()
            return

        if not self._rom_info:
            QMessageBox.warning(self, t("common.warning"), t("convert.err_no_rom"))
            return

        selected_names = [
            p.name
            for p in self._rom_info.partitions
            if self._selection_map.get(p.name, False)
        ]
        if not selected_names:
            QMessageBox.warning(self, t("common.warning"), t("convert.err_no_parts"))
            return

        # Verify required tools before starting
        statuses = self.tool_manager.get_all_statuses()
        if not statuses["payload_dumper"].found or not statuses["platform_tools"].found:
            QMessageBox.warning(self, t("common.warning"), t("convert.err_missing_dumper"))
            self.open_tools_requested.emit()
            return

        super_cfg: Optional[SuperBuildConfig] = None
        if mode == ConversionMode.MIFLASH_SUPER:
            if not statuses["lpmake"].found:
                QMessageBox.warning(self, t("common.warning"), t("convert.err_missing_lpmake"))
                self.open_tools_requested.emit()
                return
            try:
                super_cfg = self._build_super_config()
                logical_pairs = [
                    (p.name, p.size_bytes)
                    for p in self._rom_info.partitions
                    if p.is_logical and p.name in selected_names
                ]
                validate_super_partition_budget(logical_pairs, super_cfg)
            except (ValueError, SuperSizeOverflowError) as exc:
                QMessageBox.critical(
                    self, t("common.error"), t("convert.err_invalid_super", detail=str(exc))
                )
                return

        out_dir = Path(self._out_dir_input.text().strip())
        arch_fmt = ArchiveFormat(self._archive_combo.currentData())

        # Disk space pre-check gate
        req_bytes = estimate_required_disk_bytes(self._rom_info.zip_size_bytes, mode, arch_fmt)
        enough, free_bytes, _ = check_disk_space(out_dir, req_bytes)
        if not enough:
            QMessageBox.critical(
                self,
                t("common.error"),
                t("convert.disk_low", free=format_bytes(free_bytes), req=format_bytes(req_bytes)),
            )
            return

        cfg = ConversionConfig(
            rom_info=self._rom_info,
            output_dir=out_dir,
            mode=mode,
            selected_partitions=selected_names,
            archive_format=arch_fmt,
            super_config=super_cfg,
            concurrency=self.config_store.settings.extraction_concurrency,
        )

        self._set_running_ui(True)
        self._stepper.set_stage(0)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        set_dynamic_prop(self._progress_bar, "state", "")
        self._pct_lbl.setText("0%")
        self._error_banner.setVisible(False)
        self._post_actions_widget.setVisible(False)
        self._open_flash_btn.setVisible(False)
        self._open_folder_btn.setVisible(False)

        worker = ConversionWorker(cfg, self.tool_manager, self)
        worker.stage_changed.connect(self._on_stage_changed)
        worker.progress_changed.connect(self._on_progress_changed)
        worker.log_message.connect(self._log_console.append_log)
        worker.conversion_finished.connect(self._on_conversion_finished)
        worker.conversion_failed.connect(self._on_conversion_failed)
        worker.conversion_cancelled.connect(self._on_conversion_cancelled)
        self._convert_worker = worker
        worker.start()

    def _cancel_conversion(self) -> None:
        if self._convert_worker and self._convert_worker.isRunning():
            self._cancel_btn.setEnabled(False)
            self._convert_worker.cancel()

    def _set_running_ui(self, running: bool) -> None:
        self._cancel_btn.setVisible(running)
        self._cancel_btn.setEnabled(running)
        self._drop_zone.setEnabled(not running)
        self._table.setEnabled(not running)
        self._header_view.set_check_enabled(not running)
        self._sel_all_btn.setEnabled(not running)
        self._sel_none_btn.setEnabled(not running)
        self._sel_logical_btn.setEnabled(not running)
        self._radio_hybrid.setEnabled(not running)
        self._radio_super.setEnabled(not running)
        if running:
            self._start_btn.setEnabled(False)
        else:
            self._validate_super_size_state()

    def _on_stage_changed(self, idx: int, _label: str) -> None:
        self._stepper.set_stage(idx)

    def _on_progress_changed(self, pct: int, detail: str) -> None:
        self._progress_bar.setValue(max(0, min(100, pct)))
        self._pct_lbl.setText(f"{pct}%")
        self._status_lbl.setText(detail)

    def _on_conversion_finished(self, output_dir: str, archive_path: str) -> None:
        self._set_running_ui(False)
        self._stepper.set_completed()
        self._progress_bar.setValue(100)
        set_dynamic_prop(self._progress_bar, "state", "success")
        self._pct_lbl.setText("100%")
        self._last_output_dir = output_dir
        self.config_store.settings.last_converted_dir = output_dir
        self.config_store.save()

        self._post_actions_widget.setVisible(True)
        self._open_flash_btn.setVisible(True)
        self._open_folder_btn.setVisible(True)
        summary = self.i18n.t("convert.status_done")
        if archive_path:
            summary += f" ({Path(archive_path).name})"
        self._status_lbl.setText(summary)

    def _on_conversion_failed(self, message: str) -> None:
        self._set_running_ui(False)
        self._stepper.set_failed()
        set_dynamic_prop(self._progress_bar, "state", "danger")
        self._error_banner.set_content("danger", self.i18n.t("common.error"), message)
        self._error_banner.setVisible(True)
        self._status_lbl.setText(message)

    def _on_conversion_cancelled(self) -> None:
        self._set_running_ui(False)
        self._stepper.reset()
        self._progress_bar.setValue(0)
        self._pct_lbl.setText("0%")
        self._status_lbl.setText(self.i18n.t("convert.status_cancelled"))

    def _on_open_in_flash(self) -> None:
        if self._last_output_dir:
            self.open_in_flash_requested.emit(self._last_output_dir)

    def _on_open_output_folder(self) -> None:
        if self._last_output_dir and Path(self._last_output_dir).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._last_output_dir).resolve())))
