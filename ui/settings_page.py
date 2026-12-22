"""Application Settings & Anti-Brick Safety Policy page."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.config_store import ConfigStore
from core.i18n import I18nManager
from core.models import APP_NAME, APP_VERSION
from ui.icons import svg_icon, svg_pixmap
from ui.theme import TOKENS as T
from ui.widgets import StatusPill, WrappedCheckBox


class SettingsPage(QWidget):
    """Configures UI language, default output path, extraction threads, and tool release URLs."""

    language_changed = Signal(str)
    settings_saved = Signal()

    def __init__(
        self,
        i18n: I18nManager,
        config_store: ConfigStore,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.config_store = config_store

        self._build_ui()
        self.retranslate()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        container.setMaximumWidth(880)
        lay = QVBoxLayout(container)
        lay.setContentsMargins(20, 16, 20, 20)
        lay.setSpacing(14)

        # ---- General Section ----
        gen_panel = QFrame()
        gen_panel.setProperty("panel", True)
        gen_lay = QVBoxLayout(gen_panel)
        gen_lay.setContentsMargins(16, 14, 16, 14)
        gen_lay.setSpacing(10)

        self._gen_title_lbl = QLabel()
        self._gen_title_lbl.setProperty("role", "sectionTitle")
        gen_lay.addWidget(self._gen_title_lbl)

        # Language row
        lang_row = QHBoxLayout()
        self._lang_lbl = QLabel()
        self._lang_lbl.setProperty("role", "secondary")
        self._lang_combo = QComboBox()
        self._lang_combo.addItem("Tiếng Việt (Mặc định)", "vi")
        self._lang_combo.addItem("English", "en")
        idx = self._lang_combo.findData(self.i18n.language)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        self._lang_combo.currentIndexChanged.connect(self._on_lang_combo_changed)
        lang_row.addWidget(self._lang_lbl, 1)
        lang_row.addWidget(self._lang_combo)
        gen_lay.addLayout(lang_row)

        # Default Output Dir
        self._out_lbl = QLabel()
        self._out_lbl.setProperty("role", "metaKey")
        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        self._out_edit = QLineEdit(self.config_store.settings.default_output_dir)
        self._out_edit.setProperty("mono", True)
        self._out_browse_btn = QPushButton()
        self._out_browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._out_browse_btn.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._out_browse_btn.clicked.connect(self._browse_default_output)
        out_row.addWidget(self._out_edit, 1)
        out_row.addWidget(self._out_browse_btn)
        gen_lay.addWidget(self._out_lbl)
        gen_lay.addLayout(out_row)

        # Concurrency
        conc_row = QHBoxLayout()
        self._conc_lbl = QLabel()
        self._conc_lbl.setProperty("role", "secondary")
        self._conc_spin = QSpinBox()
        self._conc_spin.setRange(1, 32)
        self._conc_spin.setValue(self.config_store.settings.extraction_concurrency)
        conc_row.addWidget(self._conc_lbl, 1)
        conc_row.addWidget(self._conc_spin)
        gen_lay.addLayout(conc_row)

        self._cleanup_chk = WrappedCheckBox()
        self._cleanup_chk.setChecked(self.config_store.settings.cleanup_logical_after_super)
        gen_lay.addWidget(self._cleanup_chk)

        lay.addWidget(gen_panel)

        # ---- External URLs Section ----
        urls_panel = QFrame()
        urls_panel.setProperty("panel", True)
        u_lay = QVBoxLayout(urls_panel)
        u_lay.setContentsMargins(16, 14, 16, 14)
        u_lay.setSpacing(8)

        self._urls_title_lbl = QLabel()
        self._urls_title_lbl.setProperty("role", "sectionTitle")
        u_lay.addWidget(self._urls_title_lbl)

        self._url_pd_lbl = QLabel()
        self._url_pd_lbl.setProperty("role", "metaKey")
        self._url_pd_edit = QLineEdit(self.config_store.settings.payload_dumper_api_url)
        self._url_pd_edit.setProperty("mono", True)

        self._url_pt_lbl = QLabel()
        self._url_pt_lbl.setProperty("role", "metaKey")
        self._url_pt_edit = QLineEdit(self.config_store.settings.platform_tools_url)
        self._url_pt_edit.setProperty("mono", True)

        self._url_lp_lbl = QLabel()
        self._url_lp_lbl.setProperty("role", "metaKey")
        self._url_lp_edit = QLineEdit(self.config_store.settings.lpmake_download_url)
        self._url_lp_edit.setProperty("mono", True)

        self._url_scrcpy_lbl = QLabel()
        self._url_scrcpy_lbl.setProperty("role", "metaKey")
        self._url_scrcpy_edit = QLineEdit(self.config_store.settings.scrcpy_api_url)
        self._url_scrcpy_edit.setProperty("mono", True)

        u_lay.addWidget(self._url_pd_lbl)
        u_lay.addWidget(self._url_pd_edit)
        u_lay.addWidget(self._url_pt_lbl)
        u_lay.addWidget(self._url_pt_edit)
        u_lay.addWidget(self._url_lp_lbl)
        u_lay.addWidget(self._url_lp_edit)
        u_lay.addWidget(self._url_scrcpy_lbl)
        u_lay.addWidget(self._url_scrcpy_edit)

        save_row = QHBoxLayout()
        self._save_btn = QPushButton()
        self._save_btn.setProperty("variant", "primary")
        self._save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_btn.clicked.connect(self._save_settings)
        self._saved_pill = StatusPill("", "success", "check_circle")
        self._saved_pill.setVisible(False)
        save_row.addWidget(self._save_btn)
        save_row.addWidget(self._saved_pill)
        save_row.addStretch(1)
        u_lay.addLayout(save_row)

        lay.addWidget(urls_panel)

        # ---- Anti-Brick Safety Policy Section ----
        safe_panel = QFrame()
        safe_panel.setProperty("banner", "success")
        s_lay = QVBoxLayout(safe_panel)
        s_lay.setContentsMargins(16, 14, 16, 14)
        s_lay.setSpacing(8)

        s_hdr = QHBoxLayout()
        s_hdr.setSpacing(8)
        s_ic = QLabel()
        s_ic.setPixmap(svg_pixmap("shield_check", T.success_fg, size=18))
        self._safety_title_lbl = QLabel()
        self._safety_title_lbl.setStyleSheet(
            f"background: transparent; border: none; color: {T.success_fg}; font-size: 14px; font-weight: 600;"
        )
        s_hdr.addWidget(s_ic)
        s_hdr.addWidget(self._safety_title_lbl, 1)
        s_lay.addLayout(s_hdr)

        self._safety_bullets: list[QLabel] = []
        for _ in range(3):
            b_lbl = QLabel()
            b_lbl.setWordWrap(True)
            b_lbl.setStyleSheet(
                f"background: transparent; border: none; color: {T.text_primary}; font-size: 12px;"
            )
            s_lay.addWidget(b_lbl)
            self._safety_bullets.append(b_lbl)

        lay.addWidget(safe_panel)

        # Version footer
        ver_lbl = QLabel(f"{APP_NAME} v{APP_VERSION} · Python / PySide6 Qt6")
        ver_lbl.setProperty("role", "muted")
        lay.addWidget(ver_lbl)
        lay.addStretch(1)

        wrapper = QWidget()
        w_lay = QHBoxLayout(wrapper)
        w_lay.setContentsMargins(0, 0, 0, 0)
        w_lay.addWidget(container, 1)
        w_lay.addStretch(0)
        scroll.setWidget(wrapper)
        outer.addWidget(scroll)

    def sync_language_combo(self, lang: str) -> None:
        self._lang_combo.blockSignals(True)
        idx = self._lang_combo.findData(lang)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        self._lang_combo.blockSignals(False)

    def sync_urls_from_settings(self) -> None:
        self._url_lp_edit.setText(self.config_store.settings.lpmake_download_url)

    def retranslate(self) -> None:
        t = self.i18n.t
        self._gen_title_lbl.setText(t("settings.general_section"))
        self._lang_lbl.setText(t("settings.language_label"))
        self._out_lbl.setText(t("settings.default_output_label"))
        self._out_browse_btn.setText(t("common.browse"))
        self._conc_lbl.setText(t("settings.concurrency_label"))
        self._cleanup_chk.setText(t("settings.cleanup_logical_label"))

        self._urls_title_lbl.setText(t("settings.urls_section"))
        self._url_pd_lbl.setText(t("settings.url_pd_label"))
        self._url_pt_lbl.setText(t("settings.url_pt_label"))
        self._url_lp_lbl.setText(t("settings.url_lp_label"))
        self._url_scrcpy_lbl.setText(t("settings.url_scrcpy_label"))
        self._save_btn.setText(t("settings.save_btn"))
        self._saved_pill.set_state(t("settings.saved_toast"), "success", "check_circle")

        self._safety_title_lbl.setText(t("settings.safety_section"))
        self._safety_bullets[0].setText(f"• {t('settings.safety_p1')}")
        self._safety_bullets[1].setText(f"• {t('settings.safety_p2')}")
        self._safety_bullets[2].setText(f"• {t('settings.safety_p3')}")

    def _on_lang_combo_changed(self) -> None:
        lang = self._lang_combo.currentData()
        if lang:
            self.language_changed.emit(lang)

    def _browse_default_output(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, self.i18n.t("settings.default_output_label"), self._out_edit.text().strip()
        )
        if folder:
            self._out_edit.setText(folder)

    def _save_settings(self) -> None:
        s = self.config_store.settings
        s.default_output_dir = self._out_edit.text().strip()
        s.extraction_concurrency = self._conc_spin.value()
        s.cleanup_logical_after_super = self._cleanup_chk.isChecked()
        s.payload_dumper_api_url = self._url_pd_edit.text().strip()
        s.platform_tools_url = self._url_pt_edit.text().strip()
        s.lpmake_download_url = self._url_lp_edit.text().strip()
        s.scrcpy_api_url = self._url_scrcpy_edit.text().strip()
        self.config_store.save()
        self.settings_saved.emit()

        self._saved_pill.setVisible(True)
        QTimer.singleShot(2500, lambda: self._saved_pill.setVisible(False))
