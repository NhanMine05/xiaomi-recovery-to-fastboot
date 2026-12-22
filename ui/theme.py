"""Semantic design tokens for Xiaomi Recovery-to-Fastboot Studio (Dark Operate Workbench).

Palette & contrast discipline:
- Committed warm anodized carbon surfaces with a distinct darker neutral navigation rail.
- Precision Xiaomi/HyperOS amber-orange primary action (#FF7A26 with dark ink #111316: ~7.2:1 contrast).
- All primary, secondary, and muted text tokens verified >= 4.5:1 against their background surfaces.
- Semantic state surfaces use full 1px borders + tinted fills + explicit SVG icons (never color-only, never left-accent bars).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemeTokens:
    # Neutral surface layers
    rail_bg: str = "#111316"
    canvas_bg: str = "#16191D"
    panel_bg: str = "#1D2127"
    well_bg: str = "#121519"
    hover_bg: str = "#252B33"
    active_bg: str = "#2B323C"
    header_bg: str = "#13161A"

    # Borders & dividers
    border: str = "#2D333E"
    border_strong: str = "#3F4756"
    divider: str = "#252A33"

    # Text hierarchy (all >= 4.5:1 on panel_bg / canvas_bg)
    text_primary: str = "#F3F5F8"
    text_secondary: str = "#A8B2C1"
    text_muted: str = "#8B96A8"
    text_disabled: str = "#606978"

    # Brand primary action (Xiaomi Hardware Amber-Orange)
    accent: str = "#FF7A26"
    accent_hover: str = "#FF8E47"
    accent_pressed: str = "#E06314"
    accent_on: str = "#111316"
    accent_soft_bg: str = "#2C1E14"
    accent_soft_border: str = "#6B3D1D"
    accent_soft_fg: str = "#FFA163"

    # Semantic state surfaces (full border + dark tint + high-contrast ink)
    success_bg: str = "#11261F"
    success_border: str = "#1F5240"
    success_fg: str = "#42E3A7"

    info_bg: str = "#132236"
    info_border: str = "#264B75"
    info_fg: str = "#70B5FF"

    warning_bg: str = "#2A2010"
    warning_border: str = "#61481B"
    warning_fg: str = "#FBC54B"

    danger_bg: str = "#2B1518"
    danger_border: str = "#6E2B33"
    danger_fg: str = "#F98088"
    danger_btn: str = "#DC2626"
    danger_btn_hover: str = "#EF4444"
    danger_btn_on: str = "#FFFFFF"

    # Focus ring
    focus_ring: str = "#FF9652"

    # Log console syntax tones
    log_bg: str = "#0D1014"
    log_time: str = "#7D889B"
    log_info: str = "#D5DCE6"
    log_cmd: str = "#70B5FF"
    log_ok: str = "#42E3A7"
    log_warn: str = "#FBC54B"
    log_error: str = "#F98088"

    # Fonts (UI sans for chrome/labels/headings, monospace strictly for technical data)
    font_ui: str = '"Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans", sans-serif'
    font_mono: str = '"Cascadia Mono", "Consolas", "JetBrains Mono", "Noto Sans Mono", "DejaVu Sans Mono", monospace'

    # Spacing rhythm (4px/8px grid)
    space_xs: int = 4
    space_sm: int = 8
    space_md: int = 12
    space_lg: int = 16
    space_xl: int = 24

    # Radii
    radius_sm: int = 6
    radius_md: int = 8
    radius_lg: int = 10


TOKENS = ThemeTokens()
