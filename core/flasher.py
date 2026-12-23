"""Built-in direct Fastboot flasher executing sequential QProcess commands safely."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from core.device_manager import list_fastboot_devices
from core.log_sanitizer import IncrementalLineDecoder
from core.models import (
    ConversionMode,
    DEFAULT_LOGICAL_PARTITIONS,
    DeviceInfo,
    EXE_SUFFIX,
    FlashMode,
    FlashPlan,
    FlashStep,
    SlotTarget,
    normalize_partition_base_name,
)
from core.script_generator import (
    FORBIDDEN_LOCK_PATTERNS,
    ab_target_name,
    order_logical_partitions,
    order_physical_partitions,
    split_physical_partitions,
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

    bundled_fb = rom_dir / "platform-tools" / f"fastboot{EXE_SUFFIX}"
    fastboot_exe = bundled_fb if bundled_fb.is_file() else fallback_fastboot_exe

    warnings: List[str] = []
    codename = ""
    allowed_codenames: List[str] = []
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
            # Legacy "disable_avb" key in older rom_manifest.json files is intentionally ignored.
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
        for script_name in (
            "flash_all_except_data.bat",
            "flash_all.bat",
            "flash_all_except_data.sh",
            "flash_all.sh",
        ):
            script_candidate = rom_dir / script_name
            if script_candidate.is_file():
                script_text = script_candidate.read_text(encoding="utf-8", errors="replace")
                if not allowed_codenames:
                    allowed_codenames = _parse_codenames_from_bat(script_text)
                    if not allowed_codenames:
                        # Also match Linux shell script codename checks (`"$ACTUAL_DEVICE" = "corot"` or `grep ... corot`)
                        for m in re.finditer(
                            r'ACTUAL_DEVICE"\s*=\s*"([a-zA-Z0-9_\-]+)"|product:\s*([a-zA-Z0-9_\-]+)',
                            script_text,
                            re.IGNORECASE,
                        ):
                            cand = m.group(1) or m.group(2)
                            if cand and cand not in allowed_codenames:
                                allowed_codenames.append(cand)
                    codename = allowed_codenames[0] if allowed_codenames else ""
                if allowed_codenames:
                    break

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
    skip_set = {normalize_partition_base_name(p) for p in (skip_partitions or []) if p and p.strip()}
    skipped_by_option: List[str] = []

    def _base_part_name(name: str) -> str:
        return normalize_partition_base_name(name)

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

    # Split physical partitions to match official Xiaomi .bat order (firmware -> super/logical -> wipe -> late boot/vbmeta)
    early_phys, late_phys = split_physical_partitions(physical_parts)
    filtered_early = []
    for part in early_phys:
        if _base_part_name(part) in skip_set:
            skipped_by_option.append(part)
            continue
        if (images_dir / f"{part}.img").is_file():
            filtered_early.append(part)
    filtered_late = []
    for part in late_phys:
        if _base_part_name(part) in skip_set:
            skipped_by_option.append(part)
            continue
        if (images_dir / f"{part}.img").is_file():
            filtered_late.append(part)

    # Pre-erase boot_ab when flashing boot (matches official Xiaomi reference scripts)
    if any(_base_part_name(p) == "boot" for p in filtered_early + filtered_late):
        _add_step(
            "bootloader",
            "Erase boot_ab",
            ["erase", "boot_ab"],
            partition_name="boot_ab",
        )

    def _emit_phys_steps(part_list: List[str]) -> None:
        for part in part_list:
            img_file = images_dir / f"{part}.img"
            target = ab_target_name(part)
            if _base_part_name(part) == "imagefv":
                _add_step(
                    "bootloader",
                    "Erase imagefv_ab",
                    ["erase", "imagefv_ab"],
                    partition_name="imagefv_ab",
                )
            _add_step(
                "bootloader",
                f"Flash {target}",
                ["flash", target, str(img_file)],
                partition_name=target,
            )

    # Phase 1: Bootloader firmware partitions (both slots via _ab)
    _emit_phys_steps(filtered_early)

    # Phase 2: super.img OR fastbootd logical partitions (both _a and _b)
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
        if flash_mode == FlashMode.CLEAN_WIPE_DATA:
            _add_step(
                "finalize",
                "Erase metadata",
                ["erase", "metadata"],
                partition_name="metadata",
                is_destructive=True,
            )
            meta_img = images_dir / "metadata.img"
            if meta_img.is_file():
                _add_step(
                    "finalize",
                    "Flash metadata.img",
                    ["flash", "metadata", str(meta_img)],
                    partition_name="metadata",
                    is_destructive=True,
                )
            user_img = images_dir / "userdata.img"
            if user_img.is_file():
                _add_step(
                    "finalize",
                    "Flash userdata.img",
                    ["flash", "userdata", str(user_img)],
                    partition_name="userdata",
                    is_destructive=True,
                )
            else:
                _add_step(
                    "finalize",
                    "Erase userdata (Factory Reset)",
                    ["erase", "userdata"],
                    partition_name="userdata",
                    is_destructive=True,
                )
        _emit_phys_steps(filtered_late)
    else:
        _emit_phys_steps(filtered_late)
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
                for slot in ("a", "b"):
                    target = f"{part}_{slot}"
                    _add_step(
                        "fastbootd",
                        f"Flash {target} (fastbootd)",
                        ["flash", target, str(img_file)],
                        partition_name=target,
                    )

    # Phase 3: Finalize active slot, optional wipe (Hybrid), and optional reboot
    _add_step("finalize", "Set active slot A", ["set_active", "a"])

    if flash_mode == FlashMode.CLEAN_WIPE_DATA and mode == ConversionMode.HYBRID_FASTBOOTD:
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
    """Return (device_connected_in_fastboot, bootloader_unlocked, codename_matches)."""
    connected = bool(device and device.is_fastboot)
    unlocked = bool(device and device.is_fastboot and device.unlocked is True)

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
        self._line_decoder = IncrementalLineDecoder(filter_unknown_command=True)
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
        self._line_decoder = IncrementalLineDecoder(filter_unknown_command=True)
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

    def _emit_sanitized_lines(self, lines: List[str]) -> None:
        for clean in lines:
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

    def _on_proc_output(self) -> None:
        if not self._process:
            return
        raw_bytes = bytes(self._process.readAllStandardOutput())
        self._emit_sanitized_lines(self._line_decoder.feed(raw_bytes))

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

        # Drain any remaining buffered stdout/stderr bytes before evaluating exit status
        if self._process:
            tail = bytes(self._process.readAllStandardOutput())
            if tail:
                self._emit_sanitized_lines(self._line_decoder.feed(tail))
        self._emit_sanitized_lines(self._line_decoder.flush())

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
                "Verify USB drivers (Windows Device Manager) or udev permissions (Linux android-udev)."
            )
            self.log_message.emit("ERROR", msg)
            self.flash_finished.emit(False, msg)


# ================= QUICK SINGLE .IMG FLASHER =================
QUICK_FLASH_PARTITIONS: Tuple[str, ...] = (
    "boot",
    "init_boot",
    "vendor_boot",
    "recovery",
    "dtbo",
    "vbmeta",
    "vbmeta_system",
    "vbmeta_vendor",
    "super",
    "system",
    "system_ext",
    "product",
    "vendor",
    "odm",
    "modem",
    "modemfirmware",
    "dsp",
    "abl",
    "cust",
    "misc",
    "userdata",
)

PARTITION_NAME_RE = re.compile(r"^[a-zA-Z0-9_\-]+$")


def guess_partition_from_filename(img_path: Path) -> str:
    """Heuristically guess the target fastboot partition from a `.img` filename."""
    stem = Path(img_path).stem.strip().lower()
    if not stem:
        return "boot"

    # Strip trailing slot suffix (_a, _b, _ab) for exact match check
    base = normalize_partition_base_name(stem)
    if base in QUICK_FLASH_PARTITIONS:
        return base

    # Order longest/most-specific names first so vendor_boot & init_boot win over boot
    ordered_hints = (
        "vendor_kernel_boot",
        "vendor_boot",
        "init_boot",
        "vbmeta_system",
        "vbmeta_vendor",
        "modemfirmware",
        "system_ext",
        "system_dlkm",
        "vendor_dlkm",
        "odm_dlkm",
        "recovery",
        "vbmeta",
        "super",
        "dtbo",
        "modem",
        "system",
        "vendor",
        "product",
        "boot",
        "odm",
        "dsp",
        "abl",
        "cust",
    )
    for hint in ordered_hints:
        if hint in stem:
            return hint

    # Common recovery image branding keywords
    if any(tok in stem for tok in ("twrp", "orangefox", "ofox", "pbrp", "shrp")):
        return "recovery"
    if any(tok in stem for tok in ("magisk", "kernelsu", "ksu", "apatch")):
        return "init_boot"

    return ""


def build_quick_flash_commands(
    partition: str,
    img_path: Path,
    slot_target: SlotTarget = SlotTarget.DEFAULT,
    auto_reboot: bool = False,
    serial: str = "",
) -> List[Tuple[str, List[str]]]:
    """Validate inputs and construct fastboot command tuples [(label, args), ...] for quick .img flash."""
    part = partition.strip()
    if not part or not PARTITION_NAME_RE.match(part):
        raise FlashPlanError(
            f"Invalid target partition name '{part}'. Use letters, digits, '_' or '-' only."
        )

    img_path = Path(img_path)
    if not img_path.is_file():
        raise FlashPlanError(f"Image file not found: {img_path}")

    # Strip explicit _a/_b if user chose an explicit slot target to avoid double suffix (boot_a_a)
    clean_base = part
    if slot_target in (SlotTarget.SLOT_A, SlotTarget.SLOT_B, SlotTarget.BOTH):
        for suf in ("_a", "_b"):
            if clean_base.lower().endswith(suf):
                clean_base = clean_base[:-2]
                break

    targets: List[str]
    if slot_target == SlotTarget.SLOT_A:
        targets = [f"{clean_base}_a"]
    elif slot_target == SlotTarget.SLOT_B:
        targets = [f"{clean_base}_b"]
    elif slot_target == SlotTarget.BOTH:
        targets = [f"{clean_base}_a", f"{clean_base}_b"]
    else:
        targets = [part]

    prefix = ["-s", serial] if serial else []
    commands: List[Tuple[str, List[str]]] = []
    for target_part in targets:
        args = [*prefix, "flash", target_part, str(img_path)]
        joined = " ".join(args).lower()
        for forbidden in FORBIDDEN_LOCK_PATTERNS:
            if forbidden in joined:
                raise FlashPlanError(f"Blocked forbidden command: {joined}")
        commands.append((f"Flash {target_part}", args))

    if auto_reboot:
        commands.append(("Reboot system", [*prefix, "reboot"]))

    return commands


class QuickImageFlashController(QObject):
    """Sequential QProcess runner for quick single/dual-slot `.img` flashing with sanitized logs."""

    step_started = Signal(int, int, str)  # current_idx (1-based), total, label
    log_message = Signal(str, str)  # level, message
    finished_result = Signal(bool, str)  # ok, summary

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._fastboot_exe: Optional[Path] = None
        self._commands: List[Tuple[str, List[str]]] = []
        self._cursor: int = 0
        self._running: bool = False
        self._aborted: bool = False
        self._process: Optional[QProcess] = None
        self._line_decoder = IncrementalLineDecoder(filter_unknown_command=True)

    @property
    def is_running(self) -> bool:
        return self._running

    def start_flash(
        self,
        fastboot_exe: Path,
        commands: List[Tuple[str, List[str]]],
    ) -> None:
        if self._running:
            return
        if not fastboot_exe or not fastboot_exe.is_file():
            self.finished_result.emit(False, "fastboot.exe not found.")
            return
        if not commands:
            self.finished_result.emit(False, "No flash commands queued.")
            return

        self._fastboot_exe = fastboot_exe
        self._commands = list(commands)
        self._cursor = 0
        self._running = True
        self._aborted = False
        self._run_next()

    def abort(self) -> None:
        if not self._running:
            return
        self._aborted = True
        if self._process and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(2000)
        self._running = False
        self.log_message.emit("WARN", "Quick image flash aborted by user.")
        self.finished_result.emit(False, "Aborted by user.")

    def _run_next(self) -> None:
        if self._aborted or not self._fastboot_exe:
            return
        total = len(self._commands)
        if self._cursor >= total:
            self._running = False
            msg = "Quick image flash completed successfully."
            self.log_message.emit("OK", msg)
            self.finished_result.emit(True, msg)
            return

        label, args = self._commands[self._cursor]
        self._line_decoder = IncrementalLineDecoder(filter_unknown_command=True)
        self.step_started.emit(self._cursor + 1, total, label)
        self.log_message.emit(
            "CMD",
            f"fastboot {' '.join(f'\"{a}\"' if ' ' in a else a for a in args)}",
        )

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_output)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._process = proc
        proc.start(str(self._fastboot_exe), args)

    def _emit_lines(self, lines: List[str]) -> None:
        for clean in lines:
            low = clean.lower()
            if "failed" in low or "error" in low:
                self.log_message.emit("ERROR", clean)
            elif "okay" in low or "finished." in low:
                self.log_message.emit("OK", clean)
            elif "waiting for" in low:
                self.log_message.emit("WARN", clean)
            else:
                self.log_message.emit("INFO", clean)

    def _on_output(self) -> None:
        if not self._process:
            return
        raw = bytes(self._process.readAllStandardOutput())
        self._emit_lines(self._line_decoder.feed(raw))

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if self._aborted or not self._running:
            return
        self._running = False
        msg = f"Failed to start fastboot process ({error.name})."
        self.log_message.emit("ERROR", msg)
        self.finished_result.emit(False, msg)

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        if self._aborted or not self._running:
            return
        if self._process:
            tail = bytes(self._process.readAllStandardOutput())
            if tail:
                self._emit_lines(self._line_decoder.feed(tail))
        self._emit_lines(self._line_decoder.flush())

        label, _ = self._commands[self._cursor]
        if exit_status != QProcess.ExitStatus.NormalExit or exit_code != 0:
            self._running = False
            msg = f"{label} failed with exit code {exit_code}."
            self.log_message.emit("ERROR", msg)
            self.finished_result.emit(False, msg)
            return

        self._cursor += 1
        self._run_next()
