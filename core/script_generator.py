"""Safe Windows .bat Fastboot flash script generator.

STRICT SAFETY INVARIANT:
- NEVER generates flash_all_lock.bat.
- NEVER emits `fastboot oem lock` or `fastboot flashing lock`.
- ALWAYS embeds a `fastboot getvar product` codename guard at script startup.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Sequence

from core.models import ConversionMode, VBMETA_PARTITIONS


FORBIDDEN_LOCK_PATTERNS = (
    "oem lock",
    "flashing lock",
    "flash_all_lock",
)

# Physical partitions flashed late in bootloader phase (after low-level firmware).
LATE_PHYSICAL_ORDER = (
    "dtbo",
    "vbmeta",
    "vbmeta_system",
    "vbmeta_vendor",
    "boot",
    "init_boot",
    "vendor_boot",
    "recovery",
)

# Preferred logical partition flash order in fastbootd.
PREFERRED_LOGICAL_ORDER = (
    "system",
    "system_ext",
    "product",
    "vendor",
    "odm",
    "mi_ext",
    "my_product",
    "system_dlkm",
    "vendor_dlkm",
    "odm_dlkm",
)


def order_physical_partitions(names: Iterable[str]) -> List[str]:
    """Order physical/bootloader partitions deterministically: firmware first, boot/vbmeta last."""
    unique = list(dict.fromkeys(names))
    late_rank = {name: idx for idx, name in enumerate(LATE_PHYSICAL_ORDER)}
    early = sorted([n for n in unique if n not in late_rank])
    late = sorted([n for n in unique if n in late_rank], key=lambda n: late_rank[n])
    return early + late


def order_logical_partitions(names: Iterable[str]) -> List[str]:
    """Order logical/dynamic partitions deterministically."""
    unique = list(dict.fromkeys(names))
    rank = {name: idx for idx, name in enumerate(PREFERRED_LOGICAL_ORDER)}
    known = sorted([n for n in unique if n in rank], key=lambda n: rank[n])
    other = sorted([n for n in unique if n not in rank])
    return known + other


def _format_flash_command(partition_name: str, image_filename: str, disable_avb: bool) -> str:
    base_name = partition_name
    for suffix in ("_a", "_b"):
        if base_name.endswith(suffix):
            base_name = base_name[:-2]
            break
    avb_flags = ""
    if disable_avb and base_name in VBMETA_PARTITIONS:
        avb_flags = "--disable-verity --disable-verification "
    return f'"%FASTBOOT%" {avb_flags}flash {partition_name} "%IMAGES_DIR%\\{image_filename}"'


def _append_recoverable_step(
    lines: List[str],
    step_id: int,
    step_label: str,
    command: str,
) -> None:
    """Emit a fastboot step that interactively asks Skip / Retry / Abort on failure."""
    label = f"step_{step_id}"
    lines.extend(
        [
            f":{label}",
            command,
            "if errorlevel 1 (",
            f'    call :ask_on_error "{step_label}"',
            '    if /i "!ERR_ACTION!"=="RETRY" goto :' + label,
            '    if /i "!ERR_ACTION!"=="ABORT" goto :error',
            ")",
        ]
    )


def _assert_no_lock_commands(script_text: str) -> None:
    lower = script_text.lower()
    for forbidden in FORBIDDEN_LOCK_PATTERNS:
        if forbidden in lower:
            raise AssertionError(
                f"Safety violation: forbidden bootloader lock command '{forbidden}' detected."
            )


def generate_flash_script(
    codename: str,
    allowed_codenames: Sequence[str],
    mode: ConversionMode,
    physical_partitions: Sequence[str],
    logical_partitions: Sequence[str],
    wipe_data: bool,
    disable_avb: bool = False,
    rom_version: str = "",
) -> str:
    """Build a complete, safe Windows .bat script for Hybrid (fastbootd) or MiFlash (super.img)."""
    codenames = [c.strip() for c in allowed_codenames if c and c.strip()]
    if codename and codename.strip() and codename.strip() not in codenames:
        codenames.insert(0, codename.strip())
    primary_codename = codenames[0] if codenames else "unknown"

    ordered_physical = order_physical_partitions(physical_partitions)
    ordered_logical = order_logical_partitions(logical_partitions)

    script_title = (
        "CLEAN INSTALL (WIPE DATA)" if wipe_data else "UPDATE (KEEP USER DATA)"
    )
    mode_label = (
        "Hybrid Fastboot (fastbootd)"
        if mode == ConversionMode.HYBRID_FASTBOOTD
        else "MiFlash Super Image (bootloader)"
    )

    lines: List[str] = [
        "@echo off",
        "setlocal EnableExtensions EnableDelayedExpansion",
        f"title Xiaomi Fastboot Flasher - {primary_codename} - {script_title}",
        "echo ============================================================================",
        "echo   Xiaomi Recovery-to-Fastboot Studio - Safe Flash Script",
        f"echo   Target Device : {primary_codename}",
        f"echo   ROM Version   : {rom_version or 'N/A'}",
        f"echo   Flash Mode    : {script_title}",
        f"echo   Package Type  : {mode_label}",
        f"echo   Disable AVB   : {'YES (--disable-verity --disable-verification)' if disable_avb else 'NO'}",
        "echo   Safety Policy : Bootloader relock is permanently disabled.",
        "echo ============================================================================",
        "echo.",
        'set "SCRIPT_DIR=%~dp0"',
        'if "%SCRIPT_DIR:~-1%"=="\\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"',
        'set "IMAGES_DIR=%SCRIPT_DIR%\\images"',
        'set "FASTBOOT=%SCRIPT_DIR%\\platform-tools\\fastboot.exe"',
        'if not exist "%FASTBOOT%" set "FASTBOOT=fastboot"',
        'set "SKIPPED_COUNT=0"',
        'set "SKIPPED_LIST="',
        "",
        "echo [1/4] Checking Fastboot connection and verifying device codename...",
        'set "ACTUAL_DEVICE="',
        'for /f "tokens=1,2 delims=: " %%A in (\'"%FASTBOOT%" getvar product 2^>^&1\') do (',
        '    if /i "%%A"=="product" set "ACTUAL_DEVICE=%%B"',
        ")",
        'if defined ACTUAL_DEVICE set "ACTUAL_DEVICE=%ACTUAL_DEVICE: =%"',
        'if not defined ACTUAL_DEVICE (',
        "    echo [ERROR] Could not read device product via fastboot getvar product.",
        "    echo         Ensure the phone is in Fastboot mode and USB drivers are installed.",
        "    goto :error",
        ")",
        'set "CODENAME_MATCH=0"',
    ]

    for allowed in codenames:
        lines.append(f'if /i "%ACTUAL_DEVICE%"=="{allowed}" set "CODENAME_MATCH=1"')

    if codenames:
        allowed_display = " / ".join(codenames)
        lines.extend(
            [
                'if "%CODENAME_MATCH%"=="0" (',
                f'    echo [ERROR] Device codename mismatch! Expected: {allowed_display} ^| Connected: %ACTUAL_DEVICE%',
                "    echo         Flashing aborted to protect your device from hard-brick.",
                "    goto :error",
                ")",
                f'echo [OK] Verified connected device: %ACTUAL_DEVICE% (matches {allowed_display})',
            ]
        )
    else:
        lines.append('echo [WARN] ROM codename metadata was unavailable. Connected device: %ACTUAL_DEVICE%')

    lines.append("")
    step_counter = 0

    if mode == ConversionMode.HYBRID_FASTBOOTD:
        lines.append("echo [2/4] Phase 1 (Bootloader): Flashing physical, firmware, and boot partitions...")
        for part in ordered_physical:
            step_counter += 1
            lines.append(f"echo       Flashing {part}...")
            _append_recoverable_step(
                lines,
                step_counter,
                part,
                _format_flash_command(part, f"{part}.img", disable_avb),
            )

        lines.extend(
            [
                "",
                "echo [3/4] Phase 2 (fastbootd): Rebooting into userspace fastbootd...",
            ]
        )
        step_counter += 1
        _append_recoverable_step(
            lines,
            step_counter,
            "reboot fastboot",
            '"%FASTBOOT%" reboot fastboot',
        )
        lines.append("echo       Waiting for fastbootd logical partitions...")
        for part in ordered_logical:
            step_counter += 1
            lines.append(f"echo       Flashing {part}_a...")
            _append_recoverable_step(
                lines,
                step_counter,
                f"{part}_a",
                _format_flash_command(f"{part}_a", f"{part}.img", disable_avb),
            )
    else:
        lines.append("echo [2/4] Bootloader: Flashing physical, firmware, and boot partitions...")
        for part in ordered_physical:
            step_counter += 1
            lines.append(f"echo       Flashing {part}...")
            _append_recoverable_step(
                lines,
                step_counter,
                part,
                _format_flash_command(part, f"{part}.img", disable_avb),
            )

        lines.extend(
            [
                "",
                "echo [3/4] Bootloader: Flashing sparse super.img...",
                'if not exist "%IMAGES_DIR%\\super.img" (',
                "    echo [ERROR] images\\super.img not found!",
                "    goto :error",
                ")",
            ]
        )
        step_counter += 1
        _append_recoverable_step(
            lines,
            step_counter,
            "super",
            '"%FASTBOOT%" flash super "%IMAGES_DIR%\\super.img"',
        )

    lines.extend(
        [
            "",
            "echo [4/4] Finalizing active slot and rebooting...",
        ]
    )
    step_counter += 1
    _append_recoverable_step(
        lines,
        step_counter,
        "set_active a",
        '"%FASTBOOT%" set_active a',
    )

    if wipe_data:
        lines.append("echo       Clean install selected: erasing metadata and userdata...")
        step_counter += 1
        _append_recoverable_step(
            lines,
            step_counter,
            "erase metadata",
            '"%FASTBOOT%" erase metadata',
        )
        step_counter += 1
        _append_recoverable_step(
            lines,
            step_counter,
            "erase userdata",
            '"%FASTBOOT%" erase userdata',
        )
    else:
        lines.append("echo       Update mode: preserving userdata and metadata.")

    lines.extend(
        [
            '"%FASTBOOT%" reboot || goto :error',
            "echo.",
            "echo ============================================================================",
            'if "!SKIPPED_COUNT!"=="0" (',
            "    echo   [SUCCESS] Flashing completed safely. Your device is now rebooting.",
            ") else (",
            '    echo   [WARN] Flashing finished with !SKIPPED_COUNT! skipped step^(s^): !SKIPPED_LIST!',
            ")",
            "echo ============================================================================",
            "pause",
            "exit /b 0",
            "",
            ":ask_on_error",
            'set "FAILED_PART=%~1"',
            "echo.",
            "echo ----------------------------------------------------------------------------",
            'echo [ERROR] Partition/step failed: !FAILED_PART!',
            "echo         [S] Skip this partition and continue flashing",
            "echo         [R] Retry this partition",
            "echo         [A] Abort flashing now",
            "echo ----------------------------------------------------------------------------",
            'choice /c SRA /n /m "Choose [S]kip / [R]etry / [A]bort: "',
            'if errorlevel 3 set "ERR_ACTION=ABORT"& exit /b 0',
            'if errorlevel 2 set "ERR_ACTION=RETRY"& exit /b 0',
            'set "ERR_ACTION=SKIP"',
            'set /a SKIPPED_COUNT+=1',
            'if defined SKIPPED_LIST (set "SKIPPED_LIST=!SKIPPED_LIST!, !FAILED_PART!") else (set "SKIPPED_LIST=!FAILED_PART!")',
            'echo [WARN] Skipped "!FAILED_PART!". Continuing remaining partitions...',
            "exit /b 0",
            "",
            ":error",
            "echo.",
            "echo ============================================================================",
            "echo   [FAILED] Flashing stopped due to an error above.",
            "echo            Do NOT relock the bootloader. Inspect the log and retry.",
            "echo ============================================================================",
            "pause",
            "exit /b 1",
            "",
        ]
    )

    script_text = "\r\n".join(lines)
    _assert_no_lock_commands(script_text)
    return script_text


def write_conversion_scripts(
    output_dir: Path,
    codename: str,
    allowed_codenames: Sequence[str],
    mode: ConversionMode,
    physical_partitions: Sequence[str],
    logical_partitions: Sequence[str],
    disable_avb: bool = False,
    rom_version: str = "",
    android_version: str = "",
) -> Dict[str, Path]:
    """Write ONLY flash_all.bat, flash_all_except_data.bat, and rom_manifest.json."""
    output_dir.mkdir(parents=True, exist_ok=True)

    flash_all_content = generate_flash_script(
        codename=codename,
        allowed_codenames=allowed_codenames,
        mode=mode,
        physical_partitions=physical_partitions,
        logical_partitions=logical_partitions,
        wipe_data=True,
        disable_avb=disable_avb,
        rom_version=rom_version,
    )
    flash_keep_content = generate_flash_script(
        codename=codename,
        allowed_codenames=allowed_codenames,
        mode=mode,
        physical_partitions=physical_partitions,
        logical_partitions=logical_partitions,
        wipe_data=False,
        disable_avb=disable_avb,
        rom_version=rom_version,
    )

    flash_all_path = output_dir / "flash_all.bat"
    flash_keep_path = output_dir / "flash_all_except_data.bat"
    manifest_path = output_dir / "rom_manifest.json"

    flash_all_path.write_text(flash_all_content, encoding="utf-8", newline="")
    flash_keep_path.write_text(flash_keep_content, encoding="utf-8", newline="")

    manifest = {
        "schema_version": 1,
        "codename": codename,
        "allowed_codenames": list(allowed_codenames) or ([codename] if codename else []),
        "rom_version": rom_version,
        "android_version": android_version,
        "conversion_mode": mode.value,
        "disable_avb": disable_avb,
        "physical_partitions": order_physical_partitions(physical_partitions),
        "logical_partitions": order_logical_partitions(logical_partitions),
        "has_super_img": mode == ConversionMode.MIFLASH_SUPER,
        "relock_script_generated": False,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    # Safety guarantee: ensure no lock script exists in the output directory.
    lock_script = output_dir / "flash_all_lock.bat"
    if lock_script.exists():
        lock_script.unlink()

    return {
        "flash_all": flash_all_path,
        "flash_all_except_data": flash_keep_path,
        "manifest": manifest_path,
    }
