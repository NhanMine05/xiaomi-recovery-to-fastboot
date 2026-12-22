"""Token-driven PySide6 (Qt6) Dark Mode QSS stylesheet."""

from __future__ import annotations

from core.models import get_resource_path
from ui.theme import TOKENS as T


def build_stylesheet() -> str:
    """Build the complete application QSS exclusively from semantic theme tokens."""
    check_svg = get_resource_path("ui", "assets", "check.svg").as_posix()
    minus_svg = get_resource_path("ui", "assets", "minus.svg").as_posix()
    chevron_svg = get_resource_path("ui", "assets", "chevron_down.svg").as_posix()
    return f"""
/* ==== Global Base ==== */
QWidget {{
    color: {T.text_primary};
    font-family: {T.font_ui};
    font-size: 13px;
    selection-background-color: {T.accent_soft_bg};
    selection-color: {T.text_primary};
}}

QMainWindow, QDialog {{
    background-color: {T.canvas_bg};
}}

QScrollArea {{
    background: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

/* ==== Navigation Rail ==== */
QFrame#NavRail {{
    background-color: {T.rail_bg};
    border-right: 1px solid {T.divider};
}}

QLabel#BrandTitle {{
    color: {T.text_primary};
    font-size: 15px;
    font-weight: 700;
}}

QLabel#BrandSubtitle {{
    color: {T.text_muted};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton[navItem="true"] {{
    background-color: transparent;
    color: {T.text_secondary};
    border: 1px solid transparent;
    border-radius: {T.radius_md}px;
    padding: 10px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton[navItem="true"]:hover {{
    background-color: {T.hover_bg};
    color: {T.text_primary};
}}

QPushButton[navItem="true"][active="true"] {{
    background-color: {T.accent_soft_bg};
    color: {T.text_primary};
    border: 1px solid {T.accent_soft_border};
    font-weight: 600;
}}

QPushButton[navItem="true"]:focus {{
    outline: none;
    border: 1px solid {T.border_strong};
}}

QPushButton[navItem="true"][active="true"]:focus {{
    border: 1px solid {T.accent};
}}

QFrame#SafetyRailCard {{
    background-color: {T.success_bg};
    border: 1px solid {T.success_border};
    border-radius: {T.radius_md}px;
}}

/* ==== Top Bar ==== */
QFrame#TopBar {{
    background-color: {T.header_bg};
    border-bottom: 1px solid {T.divider};
}}

QLabel#PageTitle {{
    color: {T.text_primary};
    font-size: 17px;
    font-weight: 600;
}}

/* ==== Language Segmented Switcher ==== */
QFrame#LangSwitch {{
    background-color: {T.well_bg};
    border: 1px solid {T.border};
    border-radius: {T.radius_sm}px;
}}

QPushButton[langBtn="true"] {{
    background-color: transparent;
    color: {T.text_secondary};
    border: none;
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
    min-width: 32px;
}}

QPushButton[langBtn="true"]:hover {{
    color: {T.text_primary};
    background-color: {T.hover_bg};
}}

QPushButton[langBtn="true"][active="true"] {{
    background-color: {T.accent};
    color: {T.accent_on};
}}

/* ==== Panels & Section Frames (flat hierarchy, full 1px border, no nested cards) ==== */
QFrame[panel="true"] {{
    background-color: {T.panel_bg};
    border: 1px solid {T.border};
    border-radius: {T.radius_lg}px;
}}

QFrame[panel="true"][dragOver="true"] {{
    background-color: {T.accent_soft_bg};
    border: 2px dashed {T.accent};
}}

QFrame[recessed="true"] {{
    background-color: {T.well_bg};
    border: 1px solid {T.border};
    border-radius: {T.radius_md}px;
}}

QFrame#DropZone {{
    background-color: {T.panel_bg};
    border: 2px dashed {T.border_strong};
    border-radius: {T.radius_lg}px;
}}

QFrame#DropZone[dragOver="true"] {{
    background-color: {T.accent_soft_bg};
    border: 2px dashed {T.accent};
}}

QFrame#DropZone[loaded="true"] {{
    background-color: {T.panel_bg};
    border: 1px solid {T.border};
}}

/* ==== Semantic Alert Banners (full border + dark tint, NO left-only bar) ==== */
QFrame[banner="warning"] {{
    background-color: {T.warning_bg};
    border: 1px solid {T.warning_border};
    border-radius: {T.radius_md}px;
}}

QFrame[banner="danger"] {{
    background-color: {T.danger_bg};
    border: 1px solid {T.danger_border};
    border-radius: {T.radius_md}px;
}}

QFrame[banner="success"] {{
    background-color: {T.success_bg};
    border: 1px solid {T.success_border};
    border-radius: {T.radius_md}px;
}}

QFrame[banner="info"] {{
    background-color: {T.info_bg};
    border: 1px solid {T.info_border};
    border-radius: {T.radius_md}px;
}}

/* ==== Typography Roles ==== */
QLabel[role="sectionTitle"] {{
    color: {T.text_primary};
    font-size: 14px;
    font-weight: 600;
}}

QLabel[role="secondary"] {{
    color: {T.text_secondary};
    font-size: 12px;
}}

QLabel[role="muted"] {{
    color: {T.text_muted};
    font-size: 12px;
}}

QLabel[role="mono"] {{
    font-family: {T.font_mono};
    font-size: 12px;
    color: {T.text_primary};
}}

QLabel[role="monoMuted"] {{
    font-family: {T.font_mono};
    font-size: 12px;
    color: {T.text_secondary};
}}

QLabel[role="metaKey"] {{
    color: {T.text_muted};
    font-size: 12px;
    font-weight: 500;
}}

QLabel[role="metaVal"] {{
    color: {T.text_primary};
    font-size: 13px;
    font-weight: 600;
}}

/* ==== Buttons ==== */
QPushButton {{
    background-color: {T.hover_bg};
    color: {T.text_primary};
    border: 1px solid {T.border_strong};
    border-radius: {T.radius_sm}px;
    padding: 7px 14px;
    font-weight: 500;
    min-height: 20px;
}}

QPushButton:hover {{
    background-color: {T.active_bg};
    border-color: #535D6F;
}}

QPushButton:pressed {{
    background-color: {T.well_bg};
}}

QPushButton:focus {{
    border: 1px solid {T.focus_ring};
}}

QPushButton:disabled {{
    background-color: #1F2329;
    color: {T.text_disabled};
    border-color: #282D36;
}}

QPushButton[variant="primary"] {{
    background-color: {T.accent};
    color: {T.accent_on};
    border: 1px solid {T.accent};
    font-weight: 700;
    padding: 9px 18px;
}}

QPushButton[variant="primary"]:hover {{
    background-color: {T.accent_hover};
    border-color: {T.accent_hover};
}}

QPushButton[variant="primary"]:pressed {{
    background-color: {T.accent_pressed};
    border-color: {T.accent_pressed};
}}

QPushButton[variant="primary"]:disabled {{
    background-color: #3B2C22;
    color: #8E7869;
    border-color: #4A3527;
}}

QPushButton[variant="danger"] {{
    background-color: {T.danger_btn};
    color: {T.danger_btn_on};
    border: 1px solid {T.danger_btn};
    font-weight: 600;
    padding: 8px 16px;
}}

QPushButton[variant="danger"]:hover {{
    background-color: {T.danger_btn_hover};
    border-color: {T.danger_btn_hover};
}}

QPushButton[variant="danger"]:disabled {{
    background-color: #3B1E21;
    color: #8A6165;
    border-color: #4D262A;
}}

QPushButton[variant="subtle"] {{
    background-color: transparent;
    color: {T.text_secondary};
    border: 1px solid {T.border};
    padding: 5px 10px;
    font-size: 12px;
}}

QPushButton[variant="subtle"]:hover {{
    background-color: {T.hover_bg};
    color: {T.text_primary};
}}

QPushButton[chip="true"] {{
    background-color: {T.well_bg};
    color: {T.text_secondary};
    border: 1px solid {T.border};
    border-radius: {T.radius_sm}px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 500;
}}

QPushButton[chip="true"]:hover {{
    color: {T.text_primary};
    border-color: {T.border_strong};
}}

QPushButton[chip="true"][active="true"] {{
    background-color: {T.accent_soft_bg};
    color: {T.accent_soft_fg};
    border-color: {T.accent_soft_border};
    font-weight: 600;
}}

/* ==== Mode Selectable Rows (clean hairline segmented options, no nested card clutter) ==== */
QFrame[modeOption="true"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {T.radius_sm}px;
}}

QFrame[modeOption="true"]:hover {{
    background-color: {T.hover_bg};
}}

QFrame[modeOption="true"][selected="true"] {{
    background-color: {T.accent_soft_bg};
    border: 1px solid {T.accent_soft_border};
}}

QFrame[modeOption="danger"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {T.radius_sm}px;
}}

QFrame[modeOption="danger"]:hover {{
    background-color: {T.hover_bg};
}}

QFrame[modeOption="danger"][selected="true"] {{
    background-color: {T.danger_bg};
    border: 1px solid {T.danger_border};
}}

QFrame[divider="horizontal"] {{
    background-color: {T.divider};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

/* ==== Inputs, Combos, SpinBoxes ==== */
QLineEdit, QComboBox, QSpinBox {{
    background-color: {T.well_bg};
    color: {T.text_primary};
    border: 1px solid {T.border};
    border-radius: {T.radius_sm}px;
    padding: 6px 10px;
    min-height: 20px;
}}

QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{
    border-color: {T.border_strong};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {T.focus_ring};
}}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{
    color: {T.text_disabled};
    background-color: #15181C;
}}

QLineEdit[mono="true"] {{
    font-family: {T.font_mono};
    font-size: 12px;
}}

QLineEdit[invalid="true"] {{
    border: 1px solid {T.danger_fg};
    background-color: #211518;
}}

QLineEdit[invalid="true"]:hover, QLineEdit[invalid="true"]:focus {{
    border: 1px solid {T.danger_fg};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox::down-arrow {{
    image: url("{chevron_svg}");
    width: 12px;
    height: 12px;
}}

QComboBox QAbstractItemView {{
    background-color: {T.panel_bg};
    color: {T.text_primary};
    border: 1px solid {T.border_strong};
    selection-background-color: {T.accent_soft_bg};
    selection-color: {T.text_primary};
    outline: 0;
}}

/* ==== Checkboxes & Radios ==== */
QCheckBox, QRadioButton {{
    spacing: 8px;
    color: {T.text_primary};
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {T.border_strong};
    background-color: {T.well_bg};
}}

QCheckBox::indicator:hover {{
    border-color: {T.accent};
}}

QCheckBox::indicator:checked {{
    background-color: {T.accent};
    border-color: {T.accent};
    image: url("{check_svg}");
}}

QCheckBox::indicator:indeterminate {{
    background-color: {T.accent};
    border-color: {T.accent};
    image: url("{minus_svg}");
}}

QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 8px;
    border: 2px solid {T.border_strong};
    background-color: {T.well_bg};
}}

QRadioButton::indicator:hover {{
    border-color: {T.accent};
}}

QRadioButton::indicator:checked {{
    width: 8px;
    height: 8px;
    border-radius: 8px;
    border: 5px solid {T.accent};
    background-color: {T.well_bg};
}}

/* ==== Data Table (Partitions) ==== */
QTableWidget {{
    background-color: {T.well_bg};
    alternate-background-color: #15191E;
    color: {T.text_primary};
    border: 1px solid {T.border};
    border-radius: {T.radius_md}px;
    gridline-color: #1F242C;
    outline: 0;
}}

QTableWidget::item {{
    padding: 5px 8px;
    border-bottom: 1px solid #1E232B;
}}

QTableWidget::item:selected {{
    background-color: {T.hover_bg};
    color: {T.text_primary};
}}

QTableWidget::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {T.border_strong};
    background-color: {T.well_bg};
}}

QTableWidget::indicator:hover {{
    border-color: {T.accent};
}}

QTableWidget::indicator:checked {{
    background-color: {T.accent};
    border-color: {T.accent};
    image: url("{check_svg}");
}}

QHeaderView::section {{
    background-color: {T.panel_bg};
    color: {T.text_secondary};
    font-size: 12px;
    font-weight: 600;
    padding: 7px 8px;
    border: none;
    border-bottom: 1px solid {T.border};
    border-right: 1px solid #232832;
}}

/* ==== Progress Bar ==== */
QProgressBar {{
    background-color: {T.well_bg};
    border: 1px solid {T.border};
    border-radius: 5px;
    min-height: 10px;
    max-height: 10px;
    text-align: center;
    color: transparent;
}}

QProgressBar::chunk {{
    background-color: {T.accent};
    border-radius: 4px;
}}

QProgressBar[state="success"]::chunk {{
    background-color: {T.success_fg};
}}

QProgressBar[state="danger"]::chunk {{
    background-color: {T.danger_fg};
}}

/* ==== Log Console ==== */
QPlainTextEdit#LogConsole {{
    background-color: {T.log_bg};
    color: {T.log_info};
    border: 1px solid {T.border};
    border-radius: {T.radius_md}px;
    font-family: {T.font_mono};
    font-size: 12px;
    padding: 8px;
}}

/* ==== Scrollbars ==== */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: #353C49;
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: #4B5568;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background: #353C49;
    border-radius: 4px;
    min-width: 28px;
}}

QScrollBar::handle:horizontal:hover {{
    background: #4B5568;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

/* ==== Splitter ==== */
QSplitter::handle {{
    background-color: transparent;
    width: 10px;
    height: 10px;
}}
"""
