"""Live Fastboot device detector and `fastboot getvar` parser."""

from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal

from core.models import DeviceInfo, get_subprocess_creation_flags, parse_size_bytes


QUERIED_GETVARS = (
    "product",
    "partition-size:super",
    "slot-count",
    "current-slot",
    "unlocked",
    "anti",
    "is-userspace",
)

NOT_FOUND_MARKERS = (
    "not found",
    "unknown variable",
    "failed",
    "error",
    "unsupported",
)


class DeviceQueryError(RuntimeError):
    """Raised when fastboot device detection or querying fails."""


def parse_fastboot_devices(output: str) -> List[Tuple[str, str]]:
    """Parse `fastboot devices` stdout into [(serial, mode), ...]."""
    devices: List[Tuple[str, str]] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = re.split(r"\s+", line)
        if len(parts) >= 2 and "fastboot" in parts[1].lower():
            devices.append((parts[0], parts[1]))
    return devices


def parse_getvar_value(output: str, var_name: str) -> Optional[str]:
    """Extract the value for `var_name` from `fastboot getvar <var_name>` output."""
    target = var_name.lower()
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("finished.") or low.startswith("total time"):
            continue
        if low.startswith("(bootloader)"):
            line = line[len("(bootloader)") :].strip()
            low = line.lower()

        prefix = f"{target}:"
        if low.startswith(prefix):
            val = line[len(prefix) :].strip()
            if not val:
                return None
            if any(marker in val.lower() for marker in NOT_FOUND_MARKERS):
                return None
            return val
    return None


def parse_device_vars(
    serial: str,
    connection_mode: str,
    raw_outputs: Dict[str, str],
) -> DeviceInfo:
    """Convert raw `fastboot getvar` command outputs into a structured DeviceInfo."""
    parsed: Dict[str, str] = {}
    for var_name, raw in raw_outputs.items():
        val = parse_getvar_value(raw, var_name)
        if val is not None:
            parsed[var_name] = val

    product = parsed.get("product", "").strip()
    super_raw = parsed.get("partition-size:super", "").strip()
    super_bytes: Optional[int] = None
    if super_raw:
        try:
            # Android fastboot partition-size:* is reported in hexadecimal (with or without 0x)
            super_bytes = parse_size_bytes(super_raw, assume_hex_if_plain=True)
        except ValueError:
            super_bytes = None

    slot_count: Optional[int] = None
    slot_count_raw = parsed.get("slot-count", "").strip()
    if slot_count_raw:
        try:
            slot_count = int(slot_count_raw, 0)
        except ValueError:
            slot_count = None

    current_slot = parsed.get("current-slot", "").strip().lstrip("_")

    unlocked_raw = parsed.get("unlocked", "").strip()
    unlocked: Optional[bool] = None
    if unlocked_raw:
        low_u = unlocked_raw.lower()
        if low_u in {"yes", "true", "1"}:
            unlocked = True
        elif low_u in {"no", "false", "0"}:
            unlocked = False

    is_userspace: Optional[bool] = None
    userspace_raw = parsed.get("is-userspace", "").strip().lower()
    if userspace_raw in {"yes", "true", "1"}:
        is_userspace = True
    elif userspace_raw in {"no", "false", "0"}:
        is_userspace = False

    anti = parsed.get("anti", "").strip()

    return DeviceInfo(
        serial=serial,
        connection_mode=connection_mode,
        product=product,
        super_size_bytes=super_bytes,
        super_size_raw=super_raw,
        slot_count=slot_count,
        current_slot=current_slot,
        unlocked=unlocked,
        unlocked_raw=unlocked_raw,
        anti=anti,
        is_userspace=is_userspace,
        raw_vars=parsed,
    )


def _run_fastboot_cmd(
    fastboot_exe: Path,
    args: List[str],
    timeout: float = 8.0,
) -> Tuple[int, str]:
    proc = subprocess.run(
        [str(fastboot_exe), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        timeout=timeout,
        creationflags=get_subprocess_creation_flags(),
    )
    return proc.returncode, proc.stdout


def list_fastboot_devices(fastboot_exe: Path) -> List[Tuple[str, str]]:
    """Return currently connected fastboot devices [(serial, mode), ...]."""
    if not fastboot_exe or not fastboot_exe.is_file():
        raise DeviceQueryError("fastboot.exe is not available. Download Platform-Tools first.")
    try:
        _, out = _run_fastboot_cmd(fastboot_exe, ["devices"], timeout=6.0)
    except subprocess.TimeoutExpired as exc:
        raise DeviceQueryError("Timed out querying `fastboot devices`.") from exc
    except OSError as exc:
        raise DeviceQueryError(f"Could not start fastboot.exe: {exc}") from exc
    return parse_fastboot_devices(out)


def read_connected_device(
    fastboot_exe: Path,
    cancel_event: Optional[threading.Event] = None,
) -> Optional[DeviceInfo]:
    """Detect the first connected Fastboot device and read all hardware variables."""
    devices = list_fastboot_devices(fastboot_exe)
    if not devices:
        return None

    serial, mode = devices[0]
    raw_outputs: Dict[str, str] = {}
    for var in QUERIED_GETVARS:
        if cancel_event and cancel_event.is_set():
            raise DeviceQueryError("Device query cancelled.")
        try:
            _, out = _run_fastboot_cmd(
                fastboot_exe, ["-s", serial, "getvar", var], timeout=6.0
            )
            raw_outputs[var] = out
        except subprocess.TimeoutExpired:
            raw_outputs[var] = ""
        except OSError as exc:
            raise DeviceQueryError(f"USB communication lost while querying '{var}': {exc}") from exc

    return parse_device_vars(serial, mode, raw_outputs)


class DeviceReadWorker(QThread):
    """Non-blocking Qt worker for live Fastboot device inspection."""

    device_read = Signal(object)  # Optional[DeviceInfo]
    failed = Signal(str)
    log_message = Signal(str, str)

    def __init__(self, fastboot_exe: Optional[Path], parent=None) -> None:
        super().__init__(parent)
        self.fastboot_exe = fastboot_exe
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        if not self.fastboot_exe or not self.fastboot_exe.is_file():
            msg = "fastboot.exe not found. Download Android Platform-Tools in the Tools tab."
            self.log_message.emit("ERROR", msg)
            self.failed.emit(msg)
            return

        self.log_message.emit("INFO", "Querying connected Fastboot device...")
        try:
            info = read_connected_device(self.fastboot_exe, cancel_event=self._cancel_event)
            if info is None:
                self.log_message.emit("WARN", "No Fastboot device detected over USB.")
            else:
                self.log_message.emit(
                    "OK",
                    f"Connected: {info.product or 'unknown'} (serial={info.serial}, "
                    f"slot={info.current_slot or '?'}, unlocked={info.unlocked_raw or '?'})",
                )
            self.device_read.emit(info)
        except Exception as exc:
            self.log_message.emit("ERROR", str(exc))
            self.failed.emit(str(exc))
