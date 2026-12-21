"""Built-in direct Fastboot flasher executing sequential QProcess commands safely."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from core.device_manager import list_fastboot_devices
from core.models import (
    ConversionMode,
    DEFAULT_LOGICAL_PARTITIONS,
    DeviceInfo,
    FlashMode,
    FlashPlan,
    FlashStep,
    VBMETA_PARTITIONS,
)
from core.script_generator import (
    FORBIDDEN_LOCK_PATTERNS,
    order_logical_partitions,
    order_physical_partitions,
)


BAT_CODENAME_RE = re.compile(
    r'ACTUAL_DEVICE"\s*==\s*"([a-zA-Z0-9_\-]+)"|product[^a-zA-Z0-9_\-]+([a-zA-Z0-9_\-]+)',
    re.IGNORECASE,
)

# Boot/system/firmware partitions whose failure should display an extra warning before skipping.
CRITICAL_PARTITIONS: frozenset[str] = frozenset(
    {
        "boot",
        "init_boot",
        "vendor_boot",
        "dtbo",
        "vbmeta",
        "vbmeta_system",
        "vbmeta_vendor",
        "super",
        "system",
        "system_ext",
        "vendor",
        "product",
        "odm",
        "xbl",
        "xbl_config",
        "abl",
        "preloader",
        "lk",
        "tz",
        "hyp",
    }
)


def is_critical_partition(partition_name: str) -> bool:
    """Return True if partition_name (with or without _a/_b slot suffix) is boot/system-critical."""
    base = partition_name.strip().lower()
    for suffix in ("_a", "_b", "_ab"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    return base in CRITICAL_PARTITIONS


class FlashPlanError(RuntimeError):
    """Raised when a Fastboot ROM folder cannot be parsed into a safe FlashPlan."""


def _parse_codenames_from_bat(bat_text: str) -> List[str]:
    found: List[str] = []
    for line in bat_text.splitlines():
        low = line.lower()
        if "getvar product" in low and "findstr" in low:
            # Classic MiFlash line: fastboot getvar product 2>&1 | findstr /r /c:"^product: *corot"
            m = re.search(r"product:\s*\*?([a-zA-Z0-9_\-]+)", line, re.IGNORECASE)
            if m and m.group(1) not in found:
                found.append(m.group(1))
        else:
            m = re.search(r'ACTUAL_DEVICE%"\s*==\s*"([a-zA-Z0-9_\-]+)"', line, re.IGNORECASE)
            if m and m.group(1) not in found:
                found.append(m.group(1))
    return found


def inspect_fastboot_rom_folder(
    rom_dir: Path,
    flash_mode: FlashMode = FlashMode.UPDATE_KEEP_DATA,
    fallback_fastboot_exe: Optional[Path] = None,
    skip_partitions: Optional[List[str]] = None,
    auto_reboot: bool = True,
) -> FlashPlan:
    """Inspect a generated or existing Fastboot ROM folder and construct a safe FlashPlan."""
    rom_dir = Path(rom_dir)
    if not rom_dir.is_dir():
        raise FlashPlanError(f"Fastboot ROM folder does not exist: {rom_dir}")

    images_dir = rom_dir / "images"
    if not images_dir.is_dir():
        raise FlashPlanError(
            f"Folder '{rom_dir.name}' is not a valid Fastboot ROM (missing 'images/' directory)."
        )

    bundled_fb = rom_dir / "platform-tools" / "fastboot.exe"
    fastboot_exe = bundled_fb if bundled_fb.is_file() else fallback_fastboot_exe

    warnings: List[str] = []
    codename = ""
    allowed_codenames: List[str] = []
    disable_avb = False
    mode = ConversionMode.HYBRID_FASTBOOTD
    physical_parts: List[str] = []
    logical_parts: List[str] = []

    manifest_path = rom_dir / "rom_manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            codename = str(data.get("codename", "")).strip()
            allowed_codenames = [
                str(c).strip() for c in data.get("allowed_codenames", []) if str(c).strip()
            ]
            if codename and codename not in allowed_codenames:
                allowed_codenames.insert(0, codename)
            mode_val = str(data.get("conversion_mode", ConversionMode.HYBRID_FASTBOOTD.value))
            mode = (
                ConversionMode.MIFLASH_SUPER
                if mode_val == ConversionMode.MIFLASH_SUPER.value
                else ConversionMode.HYBRID_FASTBOOTD
            )
            disable_avb = bool(data.get("disable_avb", False))
            physical_parts = [
                str(p)
                for p in data.get("physical_partitions", [])
                if (images_dir / f"{p}.img").is_file()
            ]
            logical_parts = [
                str(p)
                for p in data.get("logical_partitions", [])
                if (images_dir / f"{p}.img").is_file()
            ]
        except Exception as exc:
            warnings.append(f"Could not parse rom_manifest.json ({exc}); scanning folder instead.")

    # Fallback inspection when loading any external Fastboot ROM folder
    if not physical_parts and not logical_parts:
        bat_candidate = rom_dir / "flash_all_except_data.bat"
        if not bat_candidate.is_file():
            bat_candidate = rom_dir / "flash_all.bat"
        if bat_candidate.is_file():
            bat_text = bat_candidate.read_text(encoding="utf-8", errors="replace")
            if not allowed_codenames:
                allowed_codenames = _parse_codenames_from_bat(bat_text)
                codename = allowed_codenames[0] if allowed_codenames else ""
            if "--disable-verity" in bat_text.lower():
                disable_avb = True

        img_stems = sorted([p.stem for p in images_dir.glob("*.img")])
        if not img_stems:
            raise FlashPlanError(f"No .img files found in '{images_dir}'.")

        if "super" in img_stems:
            mode = ConversionMode.MIFLASH_SUPER
            physical_parts = order_physical_partitions(
                [s for s in img_stems if s != "super" and s not in DEFAULT_LOGICAL_PARTITIONS]
            )
            logical_parts = []
        else:
            mode = ConversionMode.HYBRID_FASTBOOTD
            logical_parts = order_logical_partitions(
                [s for s in img_stems if s in DEFAULT_LOGICAL_PARTITIONS]
            )
            physical_parts = order_physical_partitions(
                [s for s in img_stems if s not in DEFAULT_LOGICAL_PARTITIONS]
            )

    steps: List[FlashStep] = []
    idx = 0
    skip_set = {p.strip().lower() for p in (skip_partitions or []) if p and p.strip()}
    skipped_by_option: List[str] = []

    def _base_part_name(name: str) -> str:
        low = name.strip().lower()
        for suf in ("_a", "_b", "_ab"):
            if low.endswith(suf):
                return low[: -len(suf)]
        return low

    def _add_step(
        phase: str,
        label: str,
        args: List[str],
        partition_name: str = "",
        is_destructive: bool = False,
        wait_for_fastbootd: bool = False,
    ) -> None:
        nonlocal idx
        joined = " ".join(args).lower()
        for forbidden in FORBIDDEN_LOCK_PATTERNS:
            if forbidden in joined:
                raise FlashPlanError(
                    f"Blocked unsafe bootloader lock command in flash plan: {joined}"
                )
        idx += 1
        steps.append(
            FlashStep(
                index=idx,
                phase=phase,
                label=label,
                args=args,
                partition_name=partition_name,
                is_destructive=is_destructive,
                wait_for_fastbootd=wait_for_fastbootd,
            )
        )

    # Phase 1: Bootloader physical / firmware / boot partitions
    for part in order_physical_partitions(physical_parts):
        if _base_part_name(part) in skip_set:
            skipped_by_option.append(part)
            continue
        img_file = images_dir / f"{part}.img"
        if not img_file.is_file():
            continue
        cmd_args: List[str] = []
        if disable_avb and part in VBMETA_PARTITIONS:
            cmd_args.extend(["--disable-verity", "--disable-verification"])
        cmd_args.extend(["flash", part, str(img_file)])
        _add_step("bootloader", f"Flash {part}", cmd_args, partition_name=part)

    # Phase 2: super.img OR fastbootd logical partitions
    if mode == ConversionMode.MIFLASH_SUPER:
        super_img = images_dir / "super.img"
        if not super_img.is_file():
            raise FlashPlanError("MiFlash mode detected but images/super.img is missing.")
        _add_step(
            "bootloader",
            "Flash super.img",
            ["flash", "super", str(super_img)],
            partition_name="super",
        )
    else:
        filtered_logical = []
        for part in order_logical_partitions(logical_parts):
            if _base_part_name(part) in skip_set:
                skipped_by_option.append(part)
                continue
            filtered_logical.append(part)
        if filtered_logical:
            _add_step(
                "transition",
                "Reboot to fastbootd",
                ["reboot", "fastboot"],
                wait_for_fastbootd=True,
            )
            for part in filtered_logical:
                img_file = images_dir / f"{part}.img"
                if not img_file.is_file():
                    continue
                _add_step(
                    "fastbootd",
                    f"Flash {part}_a (fastbootd)",
                    ["flash", f"{part}_a", str(img_file)],
                    partition_name=f"{part}_a",
                )

    # Phase 3: Finalize active slot, optional wipe, and optional reboot
    _add_step("finalize", "Set active slot A", ["set_active", "a"])

    if flash_mode == FlashMode.CLEAN_WIPE_DATA:
        _add_step(
            "finalize",
            "Erase metadata",
            ["erase", "metadata"],
            partition_name="metadata",
            is_destructive=True,
        )
        _add_step(
            "finalize",
            "Erase userdata (Factory Reset)",
            ["erase", "userdata"],
            partition_name="userdata",
            is_destructive=True,
        )

    if auto_reboot:
        _add_step("finalize", "Reboot system", ["reboot"])

    return FlashPlan(
        rom_dir=rom_dir,
        codename=codename,
        allowed_codenames=allowed_codenames,
        conversion_mode=mode,
        flash_mode=flash_mode,
        disable_avb=disable_avb,
        steps=steps,
        fastboot_exe=fastboot_exe,
        warnings=warnings,
        skipped_by_option=skipped_by_option,
        auto_reboot=auto_reboot,
    )


def evaluate_preflight_checks(
    device: Optional[DeviceInfo],
    plan: Optional[FlashPlan],
) -> Tuple[bool, bool, bool]:
    """Return (device_connected, bootloader_unlocked, codename_matches)."""
    connected = bool(device and device.is_connected)
    unlocked = bool(device and device.unlocked is True)

    codename_ok = False
    if connected and device and plan:
        dev_prod = device.product.strip().lower()
        allowed = [c.strip().lower() for c in plan.allowed_codenames if c.strip()]
        if plan.codename and plan.codename.strip().lower() not in allowed:
            allowed.append(plan.codename.strip().lower())
        if dev_prod and allowed:
            codename_ok = dev_prod in allowed

    return connected, unlocked, codename_ok


class DirectFlashController(QObject):
    """Executes a FlashPlan step-by-step using QProcess without blocking the Qt event loop."""

    step_started = Signal(int, int, str, str)  # current_idx (1-based), total, phase, label
    progress_changed = Signal(int, str)  # 0..100, status_text
    log_message = Signal(str, str)  # level, message
    step_failed_prompt = Signal(
        int, int, str, str, int, str, bool
    )  # idx, total, partition, label, exit_code, error_output, is_critical
    flash_finished = Signal(bool, str)  # success, summary_message

    FASTBOOTD_POLL_INTERVAL_MS = 1200
    FASTBOOTD_MAX_WAIT_POLLS = 50  # ~60 seconds

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._plan: Optional[FlashPlan] = None
        self._serial: str = ""
        self._fastboot_exe: Optional[Path] = None
        self._step_cursor: int = 0
        self._aborted: bool = False
        self._running: bool = False
        self._awaiting_decision: bool = False
        self._current_step_lines: List[str] = []
        self._skipped_steps: List[str] = []
        self._process: Optional[QProcess] = None
        self._wait_timer = QTimer(self)
        self._wait_timer.setInterval(self.FASTBOOTD_POLL_INTERVAL_MS)
        self._wait_timer.timeout.connect(self._poll_fastbootd_ready)
        self._wait_polls: int = 0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def skipped_steps(self) -> List[str]:
        return list(self._skipped_steps)

    def start_flash(
        self,
        plan: FlashPlan,
        device_serial: str,
        fastboot_exe: Path,
    ) -> None:
        if self._running:
            return
        if not fastboot_exe or not fastboot_exe.is_file():
            self.flash_finished.emit(False, "fastboot.exe not found.")
            return
        if not plan.steps:
            self.flash_finished.emit(False, "Flash plan has no executable steps.")
            return

        self._plan = plan
        self._serial = device_serial
        self._fastboot_exe = fastboot_exe
        self._step_cursor = 0
        self._aborted = False
        self._running = True
        self._awaiting_decision = False
        self._current_step_lines = []
        self._skipped_steps = []

        self.log_message.emit(
            "INFO",
            f"Starting direct flash on {device_serial} "
            f"({len(plan.steps)} steps, mode={plan.conversion_mode.value}, "
            f"flash={plan.flash_mode.value})",
        )
        self._run_next_step()

    def abort(self) -> None:
        if not self._running:
            return
        self._aborted = True
        self._awaiting_decision = False
        self._wait_timer.stop()
        if self._process and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(2000)
        self._running = False
        self.log_message.emit("WARN", "Direct flash aborted by user.")
        self.flash_finished.emit(False, "Aborted by user.")

    def retry_failed_step(self) -> None:
        """Retry the currently paused failed step."""
        if not self._running or not self._awaiting_decision or not self._plan:
            return
        step = self._plan.steps[self._step_cursor]
        self._awaiting_decision = False
        self.log_message.emit("WARN", f"Retrying step {step.index}: {step.label}...")
        self._run_next_step()

    def skip_failed_step(self) -> None:
        """Skip the currently paused failed step and continue flashing remaining steps."""
        if not self._running or not self._awaiting_decision or not self._plan:
            return
        step = self._plan.steps[self._step_cursor]
        self._awaiting_decision = False
        skipped_name = step.partition_name or step.label
        self._skipped_steps.append(skipped_name)
        self.log_message.emit(
            "WARN",
            f"Skipped failed step {step.index} ({step.label}) by user confirmation. Continuing...",
        )
        self._step_cursor += 1
        self._run_next_step()

    def stop_after_failure(self) -> None:
        """Stop flashing cleanly after the user declines to skip/retry a failed step."""
        if not self._running or not self._awaiting_decision or not self._plan:
            return
        step = self._plan.steps[self._step_cursor]
        self._awaiting_decision = False
        self._running = False
        msg = f"Flashing stopped at step {step.index} ({step.label})."
        self.log_message.emit("ERROR", msg)
        self.flash_finished.emit(False, msg)

    def _run_next_step(self) -> None:
        if self._aborted or not self._plan or not self._fastboot_exe:
            return

        total = len(self._plan.steps)
        if self._step_cursor >= total:
            self._running = False
            if self._skipped_steps:
                skipped_str = ", ".join(self._skipped_steps)
                summary = (
                    f"Flashing completed with {len(self._skipped_steps)} skipped step(s): "
                    f"{skipped_str}"
                )
                self.progress_changed.emit(100, summary)
                self.log_message.emit("WARN", summary)
                self.flash_finished.emit(True, summary)
            else:
                self.progress_changed.emit(100, "Flashing completed.")
                self.log_message.emit("OK", "All fastboot steps completed successfully.")
                self.flash_finished.emit(True, "Flashing completed successfully.")
            return

        step = self._plan.steps[self._step_cursor]
        self._current_step_lines = []
        full_args: List[str] = []
        if self._serial:
            full_args.extend(["-s", self._serial])
        full_args.extend(step.args)

        pct = int((self._step_cursor / total) * 100)
        self.step_started.emit(step.index, total, step.phase, step.label)
        self.progress_changed.emit(pct, f"[{step.index}/{total}] {step.label}")
        self.log_message.emit(
            "CMD",
            f"fastboot {' '.join(f'\"{a}\"' if ' ' in a else a for a in full_args)}",
        )

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_proc_output)
        proc.finished.connect(self._on_proc_finished)
        proc.errorOccurred.connect(self._on_proc_error)
        self._process = proc
        proc.start(str(self._fastboot_exe), full_args)

    def _on_proc_output(self) -> None:
        if not self._process:
            return
        raw = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in raw.splitlines():
            clean = line.strip()
            if not clean:
                continue
            self._current_step_lines.append(clean)
            if len(self._current_step_lines) > 25:
                self._current_step_lines = self._current_step_lines[-25:]
            low = clean.lower()
            if "failed" in low or "error" in low:
                self.log_message.emit("ERROR", clean)
            elif "okay" in low or "finished." in low:
                self.log_message.emit("OK", clean)
            elif "waiting for" in low:
                self.log_message.emit("WARN", clean)
            else:
                self.log_message.emit("INFO", clean)

    def _on_proc_error(self, error: QProcess.ProcessError) -> None:
        if self._aborted or not self._running or not self._plan:
            return
        if self._awaiting_decision:
            return
        step = self._plan.steps[self._step_cursor]
        msg = f"Failed to execute fastboot process ({error.name})."
        self.log_message.emit("ERROR", msg)
        self._pause_for_step_failure(step, exit_code=-1, fallback_error=msg)

    def _on_proc_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        if self._aborted or not self._running or not self._plan:
            return
        if self._awaiting_decision:
            return

        step = self._plan.steps[self._step_cursor]
        if exit_status != QProcess.ExitStatus.NormalExit or exit_code != 0:
            msg = (
                f"Step {step.index} ({step.label}) failed with exit code {exit_code}. "
                f"Awaiting user choice (Skip / Retry / Stop)."
            )
            self.log_message.emit("ERROR", msg)
            self._pause_for_step_failure(step, exit_code=exit_code, fallback_error=msg)
            return

        self._step_cursor += 1

        if step.wait_for_fastbootd:
            self._wait_polls = 0
            self.log_message.emit(
                "INFO", "Waiting for device to re-enumerate in fastbootd mode..."
            )
            self.progress_changed.emit(
                int((self._step_cursor / len(self._plan.steps)) * 100),
                "Waiting for fastbootd connection...",
            )
            self._wait_timer.start()
        else:
            self._run_next_step()

    def _pause_for_step_failure(
        self,
        step: FlashStep,
        exit_code: int,
        fallback_error: str,
    ) -> None:
        assert self._plan is not None
        self._awaiting_decision = True
        err_text = "\n".join(self._current_step_lines[-10:]).strip() or fallback_error
        part_name = step.partition_name or step.label
        critical = is_critical_partition(step.partition_name) if step.partition_name else False
        self.step_failed_prompt.emit(
            step.index,
            len(self._plan.steps),
            part_name,
            step.label,
            exit_code,
            err_text,
            critical,
        )

    def _poll_fastbootd_ready(self) -> None:
        if self._aborted or not self._running or not self._fastboot_exe:
            self._wait_timer.stop()
            return

        self._wait_polls += 1
        try:
            devices = list_fastboot_devices(self._fastboot_exe)
        except Exception:
            devices = []

        matched = any(
            serial == self._serial or not self._serial for serial, _ in devices
        )
        if matched and self._wait_polls >= 2:
            self._wait_timer.stop()
            self.log_message.emit("OK", "Device reconnected in fastbootd. Continuing logical flashes...")
            self._run_next_step()
            return

        if self._wait_polls >= self.FASTBOOTD_MAX_WAIT_POLLS:
            self._wait_timer.stop()
            self._running = False
            msg = (
                "Timed out waiting for device to enter fastbootd (60s). "
                "Verify fastbootd USB drivers in Windows Device Manager."
            )
            self.log_message.emit("ERROR", msg)
            self.flash_finished.emit(False, msg)
