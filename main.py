"""Application entry point for Xiaomi Recovery-to-Fastboot Studio."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from core.models import APP_NAME, APP_VERSION, IS_WINDOWS
from ui.main_window import MainWindow
from ui.styles import build_stylesheet


def main() -> int:
    if "--version" in sys.argv:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName("xiaomi-recovery-to-fastboot")
    app.setStyle("Fusion")

    if IS_WINDOWS:
        app.setFont(QFont("Segoe UI", 10))
    else:
        base_font = app.font()
        if base_font.pointSize() <= 0:
            base_font.setPointSize(10)
        app.setFont(base_font)
    app.setStyleSheet(build_stylesheet())

    window = MainWindow()
    if "--smoke-test" in sys.argv:
        window._startup_driver_timer.stop()
        window.show()
        app.processEvents()
        page_count = window._stack.count()
        window.close()
        window.deleteLater()
        app.processEvents()
        print(f"SMOKE_TEST_OK pages={page_count} version={APP_VERSION}")
        return 0

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
