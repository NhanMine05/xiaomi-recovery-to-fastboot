"""Integrated CMD / Terminal page with pre-configured ADB/Fastboot/tool PATH."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFont, QKeyEvent, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.i18n import I18nManager
from core.k100_toolkit import get_default_k100_root
from core.models import IS_WINDOWS, get_app_root
from core.tool_manager import ToolManager
from ui.icons import svg_icon
from ui.theme import TOKENS as T


def collect_tool_path_dirs(tool_manager: ToolManager) -> List[str]:
    """Collect existing tool binary directories to prepend to shell PATH."""
    candidates: List[Path] = []
    pt_dir, _ok, _missing = tool_manager.resolve_platform_tools_dir()
    if pt_dir and pt_dir.is_dir():
        candidates.append(pt_dir)
    if tool_manager.bin_dir.is_dir():
        candidates.append(tool_manager.bin_dir)
    k100_bin = get_default_k100_root() / "bin"
    if k100_bin.is_dir():
        candidates.append(k100_bin)
    k100_scrcpy = k100_bin / "scrcpy"
    if k100_scrcpy.is_dir():
        candidates.append(k100_scrcpy)

    seen: set[str] = set()
    result: List[str] = []
    for p in candidates:
        s = str(p)
        key = s.lower() if IS_WINDOWS else s
        if key not in seen:
            seen.add(key)
            result.append(s)
    return result


def build_shell_env_dict(tool_manager: ToolManager) -> Dict[str, str]:
    """Return environment dictionary with tool PATH and isolated ADB log path."""
    env = dict(os.environ)
    extra = collect_tool_path_dirs(tool_manager)
    if extra:
        existing = env.get("PATH", "")
        env["PATH"] = os.pathsep.join(extra + ([existing] if existing else []))
    tmp_dir = get_app_root() / "_tmp"
    try:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        env["ANDROID_ADB_LOG_PATH"] = str(tmp_dir / "adb.log")
    except OSError:
        pass
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def format_dropped_paths(urls) -> str:
    """Format dropped file/folder URLs for CMD/shell input (quoting paths with spaces)."""
    formatted: List[str] = []
    for url in urls:
        local = url.toLocalFile()
        if not local:
            continue
        p = str(Path(local))
        if any(ch in p for ch in (" ", "\t", "&", "(", ")", "^", ";")):
            formatted.append(f'"{p}"')
        else:
            formatted.append(p)
    return " ".join(formatted)


class _DropTextEdit(QPlainTextEdit):
    """Read-only console that forwards dropped file URLs to a signal."""

    files_dropped = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            text = format_dropped_paths(event.mimeData().urls())
            if text:
                self.files_dropped.emit(text)
            event.acceptProposedAction()
            return
        super().dropEvent(event)


class _CommandLineEdit(QLineEdit):
    """QLineEdit with Up/Down command history, Ctrl+L clear, and file drag-and-drop."""

    clear_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._history: List[str] = []
        self._hist_idx: int = 0
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            text = format_dropped_paths(event.mimeData().urls())
            if text:
                self.insert_dropped_text(text)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def insert_dropped_text(self, text: str) -> None:
        cur = self.text()
        if cur and not cur.endswith((" ", "\t", "=", '"')):
            self.setText(f"{cur} {text}")
        else:
            self.setText(f"{cur}{text}")
        self.setCursorPosition(len(self.text()))
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def push_history(self, cmd: str) -> None:
        text = cmd.strip()
        if not text:
            return
        if not self._history or self._history[-1] != text:
            self._history.append(text)
        self._hist_idx = len(self._history)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_L and (mods & Qt.KeyboardModifier.ControlModifier):
            self.clear_requested.emit()
            return
        if key == Qt.Key.Key_Up:
            if self._history and self._hist_idx > 0:
                self._hist_idx -= 1
                self.setText(self._history[self._hist_idx])
                self.setCursorPosition(len(self.text()))
            return
        if key == Qt.Key.Key_Down:
            if self._history and self._hist_idx < len(self._history) - 1:
                self._hist_idx += 1
                self.setText(self._history[self._hist_idx])
                self.setCursorPosition(len(self.text()))
            else:
                self._hist_idx = len(self._history)
                self.clear()
            return
        super().keyPressEvent(event)


class TerminalPage(QWidget):
    """Interactive integrated CMD / shell tab with pre-configured adb/fastboot PATH."""

    QUICK_COMMANDS = (
        ("adb devices", "adb devices"),
        ("fastboot devices", "fastboot devices"),
        ("fastboot oem device-info", "fastboot oem device-info"),
        ("fastboot getvar all", "fastboot getvar all"),
    )

    def __init__(
        self,
        i18n: I18nManager,
        tool_manager: ToolManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.i18n = i18n
        self.tool_manager = tool_manager
        self._cwd: Path = get_app_root()
        self._process: Optional[QProcess] = None
        self._started_once: bool = False

        self._build_ui()
        self.setAcceptDrops(True)
        self.retranslate()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Top toolbar panel
        top = QFrame()
        top.setProperty("panel", True)
        tl = QVBoxLayout(top)
        tl.setContentsMargins(12, 10, 12, 10)
        tl.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self._cwd_lbl = QLabel()
        self._cwd_lbl.setStyleSheet(f"color: {T.text_secondary}; font-size: 12px;")
        self._cwd_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._btn_cwd = QPushButton()
        self._btn_cwd.setIcon(svg_icon("folder", T.text_primary, size=14))
        self._btn_cwd.clicked.connect(self._choose_cwd)
        self._btn_external = QPushButton()
        self._btn_external.setIcon(svg_icon("external_link", T.text_primary, size=14))
        self._btn_external.clicked.connect(self._open_external_cmd)
        self._btn_restart = QPushButton()
        self._btn_restart.setIcon(svg_icon("refresh", T.text_primary, size=14))
        self._btn_restart.clicked.connect(self.restart_shell)
        self._btn_stop = QPushButton()
        self._btn_stop.setProperty("variant", "danger")
        self._btn_stop.clicked.connect(self.stop_shell)
        row1.addWidget(self._cwd_lbl, 1)
        row1.addWidget(self._btn_cwd)
        row1.addWidget(self._btn_external)
        row1.addWidget(self._btn_restart)
        row1.addWidget(self._btn_stop)
        tl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self._quick_lbl = QLabel()
        self._quick_lbl.setStyleSheet(f"color: {T.text_secondary}; font-size: 12px;")
        row2.addWidget(self._quick_lbl)
        for label, cmd in self.QUICK_COMMANDS:
            b = QPushButton(label)
            b.setProperty("variant", "subtle")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=cmd: self.send_command(c))
            row2.addWidget(b)
        row2.addStretch(1)
        self._btn_copy = QPushButton()
        self._btn_copy.setProperty("variant", "subtle")
        self._btn_copy.setIcon(svg_icon("copy", T.text_secondary, size=13))
        self._btn_copy.clicked.connect(self._copy_output)
        self._btn_clear = QPushButton()
        self._btn_clear.setProperty("variant", "subtle")
        self._btn_clear.setIcon(svg_icon("trash", T.text_secondary, size=13))
        self._btn_clear.clicked.connect(self._output_clear)
        row2.addWidget(self._btn_copy)
        row2.addWidget(self._btn_clear)
        tl.addLayout(row2)
        root.addWidget(top)

        # Monospace terminal output console
        console_frame = QFrame()
        console_frame.setProperty("panel", True)
        cl = QVBoxLayout(console_frame)
        cl.setContentsMargins(10, 10, 10, 10)
        cl.setSpacing(8)

        self._output = _DropTextEdit()
        self._output.setObjectName("LogConsole")
        self._output.setReadOnly(True)
        self._output.setMaximumBlockCount(8000)
        self._output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._output.files_dropped.connect(self._on_files_dropped)
        mono = QFont("Cascadia Mono" if IS_WINDOWS else "Monospace", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self._output.setFont(mono)
        cl.addWidget(self._output, 1)

        # Command input bar
        in_row = QHBoxLayout()
        in_row.setSpacing(8)
        prompt = QLabel(">")
        prompt.setStyleSheet(f"color: {T.accent}; font-weight: 700; font-family: monospace; font-size: 14px;")
        self._input = _CommandLineEdit()
        self._input.setFont(mono)
        self._input.returnPressed.connect(self._on_submit)
        self._input.clear_requested.connect(self._output_clear)
        self._btn_send = QPushButton()
        self._btn_send.setProperty("variant", "primary")
        self._btn_send.clicked.connect(self._on_submit)
        in_row.addWidget(prompt)
        in_row.addWidget(self._input, 1)
        in_row.addWidget(self._btn_send)
        cl.addLayout(in_row)
        root.addWidget(console_frame, 1)

    def retranslate(self) -> None:
        t = self.i18n.t
        self._cwd_lbl.setText(f"{t('terminal.cwd_label')}: {self._cwd}")
        self._btn_cwd.setText(t("terminal.change_cwd"))
        self._btn_external.setText(t("terminal.open_external"))
        self._btn_restart.setText(t("terminal.restart"))
        self._btn_stop.setText(t("terminal.stop"))
        self._quick_lbl.setText(t("terminal.quick_label"))
        self._btn_copy.setText(t("common.copy"))
        self._btn_clear.setText(t("common.clear"))
        self._btn_send.setText(t("terminal.send"))
        self._input.setPlaceholderText(t("terminal.placeholder"))

    def ensure_started(self) -> None:
        """Lazily start the interactive shell the first time the user opens this tab."""
        if self._process and self._process.state() != QProcess.ProcessState.NotRunning:
            return
        if not self._started_once:
            self._started_once = True
        self._start_shell()

    def _start_shell(self) -> None:
        self.stop_shell()
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.setWorkingDirectory(str(self._cwd))

        env = QProcessEnvironment()
        for k, v in build_shell_env_dict(self.tool_manager).items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(self._on_ready_read)
        proc.finished.connect(self._on_shell_finished)

        if IS_WINDOWS:
            proc.start("cmd.exe", ["/K", "chcp 65001 >nul"])
        else:
            shell = "/bin/bash" if Path("/bin/bash").exists() else "/bin/sh"
            proc.start(shell, [])

        self._process = proc
        self._append_text(f"[{self.i18n.t('terminal.started')}] CWD: {self._cwd}\n")
        extra_paths = collect_tool_path_dirs(self.tool_manager)
        if extra_paths:
            self._append_text(f"[PATH+] {'; '.join(extra_paths)}\n\n")

    def restart_shell(self) -> None:
        self._output.clear()
        self._start_shell()

    def stop_shell(self) -> None:
        if self._process and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.terminate()
            if not self._process.waitForFinished(1200):
                self._process.kill()
                self._process.waitForFinished(800)
        self._process = None

    def shutdown(self) -> None:
        self.stop_shell()

    def is_busy(self) -> bool:
        return False

    def send_command(self, cmd: str) -> None:
        self.ensure_started()
        if not self._process or self._process.state() == QProcess.ProcessState.NotRunning:
            return
        line = cmd.strip()
        if not line:
            return
        self._input.push_history(line)
        newline = "\r\n" if IS_WINDOWS else "\n"
        self._process.write((line + newline).encode("utf-8"))

    def _on_files_dropped(self, text: str) -> None:
        self._input.insert_dropped_text(text)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            text = format_dropped_paths(event.mimeData().urls())
            if text:
                self._input.insert_dropped_text(text)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def _on_submit(self) -> None:
        text = self._input.text()
        self._input.clear()
        if not text.strip():
            return
        if text.strip().lower() in ("cls", "clear"):
            self._output_clear()
            return
        self.send_command(text)

    def _on_ready_read(self) -> None:
        if not self._process:
            return
        raw = bytes(self._process.readAllStandardOutput())
        if not raw:
            return
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        self._append_text(text)

    def _on_shell_finished(self, exit_code: int, _status) -> None:
        self._append_text(f"\n[{self.i18n.t('terminal.exited', code=exit_code)}]\n")

    def _append_text(self, text: str) -> None:
        cursor = self._output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        self._output.setTextCursor(cursor)
        self._output.ensureCursorVisible()

    def _output_clear(self) -> None:
        self._output.clear()

    def _copy_output(self) -> None:
        cb = QApplication.clipboard()
        if cb:
            cb.setText(self._output.toPlainText())

    def _choose_cwd(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self.i18n.t("terminal.change_cwd"), str(self._cwd))
        if not folder:
            return
        self._cwd = Path(folder)
        self._cwd_lbl.setText(f"{self.i18n.t('terminal.cwd_label')}: {self._cwd}")
        if self._process and self._process.state() != QProcess.ProcessState.NotRunning:
            if IS_WINDOWS:
                self.send_command(f'cd /d "{self._cwd}"')
            else:
                self.send_command(f'cd "{self._cwd}"')

    def _open_external_cmd(self) -> None:
        env = build_shell_env_dict(self.tool_manager)
        if IS_WINDOWS:
            subprocess.Popen(
                ["cmd.exe", "/K", "chcp 65001 >nul"],
                cwd=str(self._cwd),
                env=env,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        else:
            term = os.environ.get("TERMINAL") or "x-terminal-emulator"
            try:
                subprocess.Popen([term], cwd=str(self._cwd), env=env)
            except OSError:
                self._append_text(f"[WARN] Could not launch external terminal ({term}).\n")
