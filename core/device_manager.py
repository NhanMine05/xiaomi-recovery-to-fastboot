"""Live Fastboot & ADB device detector, `fastboot getvar` / `adb getprop` parser, and multi-mode rebooter."""

from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QThread, Signal

from core.log_sanitizer import decode_subprocess_bytes, process_log_line
from core.models import DeviceInfo, RebootTarget, get_subprocess_creation_flags, parse_size_bytes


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

ADB_VALID_STATES = frozenset({"device", "recovery", "sideload", "unauthorized", "offline"})


class DeviceQueryError(RuntimeError):
    """Raised when fastboot/adb device detection, querying, or rebooting fails."""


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


def parse_adb_devices_long(output: str) -> List[Dict[str, str]]:
    """Parse `adb devices -l` output into a list of dicts with serial, state, device, model, product."""
    devices: List[Dict[str, str]] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("list of devices") or low.startswith("*") or low.startswith("daemon"):
            continue
        parts = re.split(r"\s+", line)
        if len(parts) < 2:
            continue
        serial = parts[0]
        state = parts[1].lower()
        if state not in ADB_VALID_STATES:
            continue
        entry: Dict[str, str] = {"serial": serial, "state": state}
        for tok in parts[2:]:
            if ":" in tok:
                k, v = tok.split(":", 1)
                entry[k.strip().lower()] = v.strip()
        devices.append(entry)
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
        transport="fastboot",
    )


def _run_cli_cmd(
    exe_path: Path,
    args: List[str],
    timeout: float = 8.0,
) -> Tuple[int, str]:
    proc = subprocess.run(
        [str(exe_path), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        creationflags=get_subprocess_creation_flags(),
    )
    return proc.returncode, decode_subprocess_bytes(proc.stdout or b"")


def list_fastboot_devices(fastboot_exe: Path) -> List[Tuple[str, str]]:
    """Return currently connected fastboot devices [(serial, mode), ...]."""
    if not fastboot_exe or not fastboot_exe.is_file():
        raise DeviceQueryError("fastboot.exe is not available. Download Platform-Tools first.")
    try:
        _, out = _run_cli_cmd(fastboot_exe, ["devices"], timeout=6.0)
    except subprocess.TimeoutExpired as exc:
        raise DeviceQueryError("Timed out querying `fastboot devices`.") from exc
    except OSError as exc:
        raise DeviceQueryError(f"Could not start fastboot.exe: {exc}") from exc
    return parse_fastboot_devices(out)


def list_adb_devices(adb_exe: Path) -> List[Dict[str, str]]:
    """Return currently connected ADB devices parsed from `adb devices -l`."""
    if not adb_exe or not adb_exe.is_file():
        return []
    try:
        _, out = _run_cli_cmd(adb_exe, ["devices", "-l"], timeout=8.0)
    except (subprocess.TimeoutExpired, OSError):
        return []
    return parse_adb_devices_long(out)


def _read_adb_prop(adb_exe: Path, serial: str, prop: str) -> str:
    try:
        rc, out = _run_cli_cmd(adb_exe, ["-s", serial, "shell", "getprop", prop], timeout=4.0)
        if rc == 0:
            return out.strip().splitlines()[0].strip() if out.strip() else ""
    except (subprocess.TimeoutExpired, OSError):
        pass
    return ""


def read_connected_adb_device(
    adb_exe: Path,
    cancel_event: Optional[threading.Event] = None,
) -> Optional[DeviceInfo]:
    """Detect the first connected ADB device (system / recovery / sideload / unauthorized)."""
    devices = list_adb_devices(adb_exe)
    if not devices:
        return None

    # Prefer authorized active devices over offline/unauthorized when multiple exist
    devices.sort(key=lambda d: 0 if d["state"] in ("device", "recovery", "sideload") else 1)
    first = devices[0]
    serial = first["serial"]
    state = first["state"]

    product = first.get("device", "") or first.get("product", "")
    model = first.get("model", "").replace("_", " ")
    android_ver = ""
    current_slot = ""
    raw_vars: Dict[str, str] = {"adb_state": state}

    if state in ("device", "recovery"):
        if cancel_event and cancel_event.is_set():
            raise DeviceQueryError("Device query cancelled.")
        prop_dev = _read_adb_prop(adb_exe, serial, "ro.product.device")
        if prop_dev:
            product = prop_dev
            raw_vars["ro.product.device"] = prop_dev
        prop_model = _read_adb_prop(adb_exe, serial, "ro.product.model")
        if prop_model:
            model = prop_model
            raw_vars["ro.product.model"] = prop_model
        prop_ver = _read_adb_prop(adb_exe, serial, "ro.build.version.release")
        if prop_ver:
            android_ver = prop_ver
            raw_vars["ro.build.version.release"] = prop_ver
        prop_slot = _read_adb_prop(adb_exe, serial, "ro.boot.slot_suffix").lstrip("_")
        if prop_slot:
            current_slot = prop_slot
            raw_vars["ro.boot.slot_suffix"] = prop_slot

    conn_mode = "adb" if state == "device" else f"adb_{state}"
    return DeviceInfo(
        serial=serial,
        connection_mode=conn_mode,
        product=product,
        current_slot=current_slot,
        raw_vars=raw_vars,
        transport="adb",
        adb_state=state,
        model=model,
        android_version=android_ver,
    )


def read_connected_device(
    fastboot_exe: Optional[Path],
    cancel_event: Optional[threading.Event] = None,
    adb_exe: Optional[Path] = None,
) -> Optional[DeviceInfo]:
    """Detect connected device in Fastboot/fastbootd first, then fall back to ADB."""
    has_fb = bool(fastboot_exe and fastboot_exe.is_file())
    has_adb = bool(adb_exe and adb_exe.is_file())
    if not has_fb and not has_adb:
        raise DeviceQueryError(
            "Neither fastboot.exe nor adb.exe is available. Download Android Platform-Tools in Tools tab."
        )

    if has_fb and fastboot_exe is not None:
        devices = list_fastboot_devices(fastboot_exe)
        if devices:
            serial, mode = devices[0]
            raw_outputs: Dict[str, str] = {}
            for var in QUERIED_GETVARS:
                if cancel_event and cancel_event.is_set():
                    raise DeviceQueryError("Device query cancelled.")
                try:
                    _, out = _run_cli_cmd(
                        fastboot_exe, ["-s", serial, "getvar", var], timeout=6.0
                    )
                    raw_outputs[var] = out
                except subprocess.TimeoutExpired:
                    raw_outputs[var] = ""
                except OSError as exc:
                    raise DeviceQueryError(
                        f"USB communication lost while querying '{var}': {exc}"
                    ) from exc

            return parse_device_vars(serial, mode, raw_outputs)

    if has_adb and adb_exe is not None:
        return read_connected_adb_device(adb_exe, cancel_event=cancel_event)

    return None


def build_reboot_command(
    device: DeviceInfo,
    target: RebootTarget,
    fastboot_exe: Optional[Path],
    adb_exe: Optional[Path],
) -> Tuple[Path, List[str]]:
    """Construct the exact CLI command (exe, args) to reboot an ADB or Fastboot device to target mode."""
    if not device or not device.is_connected:
        raise DeviceQueryError("No ADB or Fastboot device connected.")

    if device.is_adb:
        if not adb_exe or not adb_exe.is_file():
            raise DeviceQueryError("adb.exe not found. Download Android Platform-Tools first.")
        if device.adb_state == "unauthorized":
            raise DeviceQueryError(
                "ADB device is unauthorized. Unlock the phone screen and accept the USB Debugging prompt."
            )
        if device.adb_state == "offline":
            raise DeviceQueryError("ADB device is offline. Reconnect the USB cable and retry.")
        base = ["-s", device.serial] if device.serial else []
        adb_map = {
            RebootTarget.SYSTEM: ["reboot"],
            RebootTarget.BOOTLOADER: ["reboot", "bootloader"],
            RebootTarget.FASTBOOTD: ["reboot", "fastboot"],
            RebootTarget.RECOVERY: ["reboot", "recovery"],
            RebootTarget.EDL: ["reboot", "edl"],
        }
        return adb_exe, base + adb_map[target]

    # Fastboot / fastbootd transport
    if not fastboot_exe or not fastboot_exe.is_file():
        raise DeviceQueryError("fastboot.exe not found. Download Android Platform-Tools first.")
    base = ["-s", device.serial] if device.serial else []
    fb_map = {
        RebootTarget.SYSTEM: ["reboot"],
        RebootTarget.BOOTLOADER: ["reboot", "bootloader"],
        RebootTarget.FASTBOOTD: ["reboot", "fastboot"],
        RebootTarget.RECOVERY: ["reboot", "recovery"],
        RebootTarget.EDL: ["oem", "edl"],
    }
    return fastboot_exe, base + fb_map[target]


class DeviceReadWorker(QThread):
    """Non-blocking Qt worker for live Fastboot + ADB device inspection."""

    device_read = Signal(object)  # Optional[DeviceInfo]
    failed = Signal(str)
    log_message = Signal(str, str)

    def __init__(
        self,
        fastboot_exe: Optional[Path],
        parent=None,
        adb_exe: Optional[Path] = None,
    ) -> None:
        super().__init__(parent)
        self.fastboot_exe = fastboot_exe
        self.adb_exe = adb_exe
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        has_fb = bool(self.fastboot_exe and self.fastboot_exe.is_file())
        has_adb = bool(self.adb_exe and self.adb_exe.is_file())
        if not has_fb and not has_adb:
            msg = "fastboot.exe / adb.exe not found. Download Android Platform-Tools in the Tools tab."
            self.log_message.emit("ERROR", msg)
            self.failed.emit(msg)
            return

        self.log_message.emit("INFO", "Querying connected Fastboot / ADB device...")
        try:
            info = read_connected_device(
                self.fastboot_exe,
                cancel_event=self._cancel_event,
                adb_exe=self.adb_exe,
            )
            if info is None:
                self.log_message.emit("WARN", "No Fastboot or ADB device detected over USB.")
            elif info.is_adb:
                self.log_message.emit(
                    "OK",
                    f"Connected via ADB: {info.product or info.model or 'unknown'} "
                    f"(serial={info.serial}, state={info.adb_state or 'device'}"
                    + (f", Android {info.android_version}" if info.android_version else "")
                    + ")",
                )
            else:
                self.log_message.emit(
                    "OK",
                    f"Connected via Fastboot: {info.product or 'unknown'} (serial={info.serial}, "
                    f"slot={info.current_slot or '?'}, unlocked={info.unlocked_raw or '?'})",
                )
            self.device_read.emit(info)
        except Exception as exc:
            self.log_message.emit("ERROR", str(exc))
            self.failed.emit(str(exc))


class DeviceRebootWorker(QThread):
    """Non-blocking Qt worker executing ADB or Fastboot reboot to any target mode."""

    log_message = Signal(str, str)
    finished_result = Signal(bool, str)  # ok, message

    def __init__(
        self,
        device: DeviceInfo,
        target: RebootTarget,
        fastboot_exe: Optional[Path],
        adb_exe: Optional[Path],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.device = device
        self.target = target
        self.fastboot_exe = fastboot_exe
        self.adb_exe = adb_exe

    def run(self) -> None:
        try:
            exe, args = build_reboot_command(
                self.device, self.target, self.fastboot_exe, self.adb_exe
            )
            cmd_str = f"{exe.name} {' '.join(args)}"
            self.log_message.emit("CMD", cmd_str)
            rc, out = _run_cli_cmd(exe, args, timeout=15.0)
            for raw_ln in out.splitlines():
                clean = process_log_line(raw_ln)
                if clean:
                    lvl = "ERROR" if ("failed" in clean.lower() or "error" in clean.lower()) else "INFO"
                    self.log_message.emit(lvl, clean)
            if rc == 0:
                msg = f"Sent reboot command -> {self.target.value} ({cmd_str})."
                self.log_message.emit("OK", msg)
                self.finished_result.emit(True, msg)
            else:
                msg = f"Reboot to {self.target.value} failed (exit code {rc})."
                self.log_message.emit("ERROR", msg)
                self.finished_result.emit(False, msg)
        except Exception as exc:
            self.log_message.emit("ERROR", str(exc))
            self.finished_result.emit(False, str(exc))


class DeviceStateStore(QObject):
    """Shared app-level Fastboot & ADB device state store synchronized across all tabs.

    Prevents losing previously read device state when switching tabs and deduplicates
    concurrent background reads.
    """

    device_changed = Signal(object)  # Optional[DeviceInfo]
    reading_changed = Signal(bool)
    read_failed = Signal(str, bool)  # error_message, is_silent
    log_message = Signal(str, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._device_info: Optional[DeviceInfo] = None
        self._has_queried: bool = False
        self._is_reading: bool = False
        self._last_error: str = ""
        self._worker: Optional[DeviceReadWorker] = None
        self._active_read_silent: bool = False

    @property
    def device_info(self) -> Optional[DeviceInfo]:
        return self._device_info

    @property
    def has_queried(self) -> bool:
        return self._has_queried

    @property
    def is_reading(self) -> bool:
        return self._is_reading

    @property
    def last_error(self) -> str:
        return self._last_error

    def set_device_info(self, info: Optional[DeviceInfo], mark_queried: bool = True) -> None:
        """Update stored device info directly and broadcast to all subscribers."""
        self._device_info = info
        if mark_queried:
            self._has_queried = True
        self._last_error = ""
        self.device_changed.emit(info)

    def refresh(
        self,
        fastboot_exe: Optional[Path],
        silent: bool = False,
        adb_exe: Optional[Path] = None,
    ) -> bool:
        """Start a non-blocking, deduplicated device read. Returns False if already running."""
        if self._is_reading or (self._worker and self._worker.isRunning()):
            return False

        self._is_reading = True
        self._active_read_silent = silent
        self.reading_changed.emit(True)

        worker = DeviceReadWorker(fastboot_exe, self, adb_exe=adb_exe)
        worker.log_message.connect(self.log_message.emit)
        worker.device_read.connect(self._on_worker_done)
        worker.failed.connect(self._on_worker_failed)
        self._worker = worker
        worker.start()
        return True

    def ensure_loaded(
        self,
        fastboot_exe: Optional[Path],
        adb_exe: Optional[Path] = None,
    ) -> bool:
        """Ensure device state is populated on tab switch without resetting valid cached state."""
        if self._device_info and self._device_info.is_connected:
            return False
        if self._has_queried or self._is_reading:
            return False
        return self.refresh(fastboot_exe, silent=True, adb_exe=adb_exe)

    def _on_worker_done(self, info: Optional[DeviceInfo]) -> None:
        self._is_reading = False
        self._has_queried = True
        self._last_error = ""
        self._device_info = info
        self.reading_changed.emit(False)
        self.device_changed.emit(info)

    def _on_worker_failed(self, msg: str) -> None:
        self._is_reading = False
        self._has_queried = True
        self._last_error = msg
        silent = self._active_read_silent
        self.reading_changed.emit(False)
        self.read_failed.emit(msg, silent)
