"""Scrcpy CLI argument builder and non-blocking QProcess controller for Android screen mirroring."""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from core.log_sanitizer import IncrementalLineDecoder
from core.models import EXE_SUFFIX


SCRCPY_RESOLUTION_CHOICES = (0, 1920, 1600, 1280, 1024, 800)
SCRCPY_FPS_CHOICES = (0, 30, 60, 90, 120)
SCRCPY_BITRATE_CHOICES = ("4M", "8M", "12M", "16M", "24M")
SCRCPY_CODEC_CHOICES = ("h264", "h265", "av1")


class ScrcpyError(RuntimeError):
    """Raised when scrcpy arguments or executable are invalid."""


@dataclass
class ScrcpyOptions:
    """User-configurable options passed to `scrcpy.exe`."""

    serial: str = ""
    max_size: int = 0  # 0 = Native resolution
    max_fps: int = 60  # 0 = Device default
    video_bitrate: str = "8M"
    video_codec: str = "h264"
    audio_enabled: bool = True
    stay_awake: bool = True
    turn_screen_off: bool = False
    always_on_top: bool = False
    show_touches: bool = False
    read_only: bool = False
    fullscreen: bool = False
    record_path: str = ""
    window_title: str = ""
    extra_args: str = ""


def parse_extra_args(raw: str) -> List[str]:
    """Split optional user CLI flags safely using POSIX-like quoting without invoking a shell."""
    text = (raw or "").strip()
    if not text:
        return []
    try:
        return shlex.split(text, posix=True)
    except ValueError as exc:
        raise ScrcpyError(f"Invalid extra arguments syntax: {exc}") from exc


def build_scrcpy_args(options: ScrcpyOptions) -> List[str]:
    """Build deterministic CLI argument list for `scrcpy.exe`."""
    args: List[str] = []

    serial = options.serial.strip()
    if serial:
        args.extend(["-s", serial])

    if options.max_size > 0:
        args.extend(["-m", str(options.max_size)])

    if options.max_fps > 0:
        args.append(f"--max-fps={options.max_fps}")

    bitrate = options.video_bitrate.strip()
    if bitrate:
        args.extend(["-b", bitrate])

    codec = options.video_codec.strip().lower()
    if codec and codec != "h264":
        args.append(f"--video-codec={codec}")

    if not options.audio_enabled:
        args.append("--no-audio")

    if options.stay_awake and not options.read_only:
        args.append("--stay-awake")

    if options.turn_screen_off and not options.read_only:
        args.append("--turn-screen-off")

    if options.always_on_top:
        args.append("--always-on-top")

    if options.show_touches and not options.read_only:
        args.append("--show-touches")

    if options.read_only:
        args.append("--no-control")

    if options.fullscreen:
        args.append("--fullscreen")

    record_path = options.record_path.strip()
    if record_path:
        args.append(f"--record={record_path}")

    window_title = options.window_title.strip()
    if window_title:
        args.append(f"--window-title={window_title}")

    if options.extra_args.strip():
        args.extend(parse_extra_args(options.extra_args))

    return args


def format_scrcpy_preview(scrcpy_exe: Optional[Path], options: ScrcpyOptions) -> str:
    """Render a copyable single-line preview of the exact scrcpy command."""
    exe_name = scrcpy_exe.name if scrcpy_exe else f"scrcpy{EXE_SUFFIX}"
    try:
        args = build_scrcpy_args(options)
    except ScrcpyError as exc:
        return f"! {exc}"

    parts = [exe_name]
    for tok in args:
        if " " in tok or "\t" in tok:
            parts.append(f'"{tok}"')
        else:
            parts.append(tok)
    return " ".join(parts)


class ScrcpyController(QObject):
    """Manages a live `scrcpy.exe` QProcess with sanitized log streaming and clean shutdown."""

    running_changed = Signal(bool)
    log_message = Signal(str, str)  # level, text
    process_finished = Signal(int, str)  # exit_code, reason

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._process: Optional[QProcess] = None
        self._decoder = IncrementalLineDecoder(filter_unknown_command=False)
        self._stopping: bool = False

    def is_running(self) -> bool:
        return (
            self._process is not None
            and self._process.state() != QProcess.ProcessState.NotRunning
        )

    def start(
        self,
        scrcpy_exe: Path,
        options: ScrcpyOptions,
        adb_exe: Optional[Path] = None,
    ) -> None:
        """Launch scrcpy.exe asynchronously and stream logs."""
        if self.is_running():
            raise ScrcpyError("Scrcpy is already running.")
        if not scrcpy_exe or not scrcpy_exe.is_file():
            raise ScrcpyError(f"scrcpy{EXE_SUFFIX} not found. Download Scrcpy first.")

        args = build_scrcpy_args(options)
        self._decoder = IncrementalLineDecoder(filter_unknown_command=False)
        self._stopping = False

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        # Keep working directory next to portable scrcpy folder, or user home for system /usr/bin/scrcpy
        if (scrcpy_exe.parent / "scrcpy-server").is_file():
            proc.setWorkingDirectory(str(scrcpy_exe.parent))

        env = QProcessEnvironment.systemEnvironment()
        # Strip PyInstaller's LD_LIBRARY_PATH on Linux so scrcpy/FFmpeg doesn't clash with system VA-API / Mesa / NVIDIA drivers
        if env.contains("LD_LIBRARY_PATH_ORIG"):
            env.insert("LD_LIBRARY_PATH", env.value("LD_LIBRARY_PATH_ORIG"))
        elif env.contains("LD_LIBRARY_PATH") and ("_MEI" in env.value("LD_LIBRARY_PATH")):
            env.remove("LD_LIBRARY_PATH")
        # Reuse the app's resolved platform-tools adb.exe to prevent Windows ADB server version conflicts
        if adb_exe and adb_exe.is_file():
            env.insert("ADB", str(adb_exe))
        server_file = scrcpy_exe.parent / "scrcpy-server"
        if server_file.is_file():
            env.insert("SCRCPY_SERVER_PATH", str(server_file))
        proc.setProcessEnvironment(env)

        proc.readyReadStandardOutput.connect(self._on_ready_read)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)

        self._process = proc
        self.log_message.emit("CMD", format_scrcpy_preview(scrcpy_exe, options))
        proc.start(str(scrcpy_exe), args)
        if not proc.waitForStarted(4000):
            err = proc.errorString()
            self._process = None
            self.log_message.emit("ERROR", f"Failed to start scrcpy: {err}")
            raise ScrcpyError(f"Failed to start scrcpy: {err}")

        self.running_changed.emit(True)

    def stop(self) -> None:
        """Gracefully close scrcpy window and force-kill if still alive after 1.5s."""
        if not self.is_running() or self._process is None:
            return
        self._stopping = True
        self.log_message.emit("WARN", "Stopping scrcpy session...")
        proc = self._process
        proc.terminate()

        def _force_kill_if_alive() -> None:
            if proc.state() != QProcess.ProcessState.NotRunning:
                proc.kill()

        QTimer.singleShot(1500, _force_kill_if_alive)

    def stop_sync(self, timeout_ms: int = 2000) -> None:
        """Synchronously stop scrcpy during application shutdown."""
        if not self.is_running() or self._process is None:
            return
        self._stopping = True
        proc = self._process
        proc.terminate()
        if not proc.waitForFinished(timeout_ms):
            proc.kill()
            proc.waitForFinished(1000)

    def _emit_line(self, line: str) -> None:
        low = line.lower()
        if "error:" in low or "failed" in low or "exception" in low:
            lvl = "ERROR"
        elif "warn:" in low or "warning" in low:
            lvl = "WARN"
        elif "texture:" in low or "renderer:" in low or "device:" in low:
            lvl = "OK"
        else:
            lvl = "INFO"
        self.log_message.emit(lvl, line)

    def _on_ready_read(self) -> None:
        if not self._process:
            return
        raw = bytes(self._process.readAllStandardOutput())
        if not raw:
            return
        for line in self._decoder.feed(raw):
            self._emit_line(line)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if self._stopping:
            return
        if self._process:
            self.log_message.emit("ERROR", f"Scrcpy process error ({error.name}): {self._process.errorString()}")

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        if self._process:
            tail = bytes(self._process.readAllStandardOutput())
            if tail:
                for line in self._decoder.feed(tail):
                    self._emit_line(line)
        for line in self._decoder.flush():
            self._emit_line(line)

        was_stopping = self._stopping
        self._stopping = False
        self._process = None
        self.running_changed.emit(False)

        if was_stopping:
            reason = "stopped"
            self.log_message.emit("INFO", "Scrcpy session stopped.")
        elif exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit:
            reason = "closed"
            self.log_message.emit("OK", "Scrcpy session closed cleanly.")
        else:
            reason = "error"
            self.log_message.emit("ERROR", f"Scrcpy exited with code {exit_code}.")

        self.process_finished.emit(exit_code, reason)
