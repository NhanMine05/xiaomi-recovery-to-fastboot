"""Safe Windows .bat Fastboot flash script generator.

STRICT SAFETY INVARIANT:
- NEVER generates flash_all_lock.bat.
- NEVER emits `fastboot oem lock` or `fastboot flashing lock`.
- ALWAYS embeds a `fastboot getvar product` codename guard at script startup.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Iterable, List, Sequence

from core.models import ConversionMode, IS_WINDOWS


FORBIDDEN_LOCK_PATTERNS = (
    "oem lock",
    "flashing lock",
    "flash_all_lock",
)

# Single-slot / non-A/B partitions that must NEVER receive an _ab suffix.
NON_AB_PARTITIONS: frozenset[str] = frozenset(
    {
        "super",
        "rescue",
        "misc",
        "ddr",
        "toolsfv",
        "logfs",
        "storsec",
        "xbl_sc_test_mode",
        "metadata",
        "userdata",
        "persist",
        "cust",
        "frp",
        "devinfo",
        "fsc",
        "fsg",
        "modemst1",
        "modemst2",
        "secdata",
        "efisp",
        "crclist",
        "sparsecrclist",
        "splash",
        "logo",
    }
)


def ab_target_name(partition_name: str) -> str:
    """Return dual-slot target name (`<part>_ab`) matching official Xiaomi fastboot scripts."""
    clean = partition_name.strip()
    low = clean.lower()
    if low.endswith(("_a", "_b", "_ab")) or low in NON_AB_PARTITIONS:
        return clean
    return f"{clean}_ab"


# Early physical partitions order matching official Xiaomi fastboot ROM scripts.
EARLY_PHYSICAL_ORDER = (
    "abl",
    "xbl",
    "xbl_config",
    "multiimgqti",
    "multiimgoem",
    "tme_seq_patch",
    "tme_fw",
    "tme_config",
    "xbl_ac_config",
    "ddr",
    "uefi",
    "aop",
    "aop_config",
    "tz",
    "hyp",
    "modem",
    "modemfirmware",
    "bluetooth",
    "dsp",
    "keymaster",
    "spuservice",
    "devcfg",
    "qupfw",
    "uefisecapp",
    "imagefv",
    "shrm",
    "cpucp",
    "idmanager",
    "featenabler",
    "xbl_ramdump",
    "cpucp_dtb",
    "soccp",
    "soccp_debug",
    "soccp_dcd",
    "pdp",
    "pdp_cdb",
    "xbl_sc_test_mode",
    "tz_ac_config",
    "hyp_ac_config",
    "dcp",
    "tz_qti_config",
    "secretkeeper",
    "toolsfv",
    "logfs",
    "storsec",
)

# Physical partitions flashed late in bootloader phase (after super/logical), matching Xiaomi official .bat.
LATE_PHYSICAL_ORDER = (
    "rescue",
    "misc",
    "vbmeta",
    "vbmeta_system",
    "vbmeta_vendor",
    "vm-bootsys",
    "qtvm_dtbo",
    "recovery",
    "pvmfw",
    "countrycode",
    "vendor_boot",
    "init_boot",
    "dtbo",
    "boot",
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


def split_physical_partitions(names: Iterable[str]) -> tuple[List[str], List[str]]:
    """Split physical partitions into (early_firmware, late_boot_vbmeta) in official Xiaomi order."""
    unique = list(dict.fromkeys(names))
    early_rank = {name: idx for idx, name in enumerate(EARLY_PHYSICAL_ORDER)}
    late_rank = {name: idx for idx, name in enumerate(LATE_PHYSICAL_ORDER)}
    early_known = sorted([n for n in unique if n in early_rank], key=lambda n: early_rank[n])
    early_other = sorted([n for n in unique if n not in early_rank and n not in late_rank])
    late = sorted([n for n in unique if n in late_rank], key=lambda n: late_rank[n])
    return early_known + early_other, late


def order_physical_partitions(names: Iterable[str]) -> List[str]:
    """Order physical/bootloader partitions deterministically matching official Xiaomi scripts."""
    early, late = split_physical_partitions(names)
    return early + late


def order_logical_partitions(names: Iterable[str]) -> List[str]:
    """Order logical/dynamic partitions deterministically."""
    unique = list(dict.fromkeys(names))
    rank = {name: idx for idx, name in enumerate(PREFERRED_LOGICAL_ORDER)}
    known = sorted([n for n in unique if n in rank], key=lambda n: rank[n])
    other = sorted([n for n in unique if n not in rank])
    return known + other


def _format_flash_command(partition_name: str, image_filename: str) -> str:
    return f'"%FASTBOOT%" flash {partition_name} "%IMAGES_DIR%\\{image_filename}"'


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
    rom_version: str = "",
) -> str:
    """Build a complete, safe Windows .bat script for Hybrid (fastbootd) or MiFlash (super.img)."""
    codenames = [c.strip() for c in allowed_codenames if c and c.strip()]
    if codename and codename.strip() and codename.strip() not in codenames:
        codenames.insert(0, codename.strip())
    primary_codename = codenames[0] if codenames else "unknown"

    early_physical, late_physical = split_physical_partitions(physical_partitions)
    ordered_logical = order_logical_partitions(logical_partitions)

    lines: List[str] = []

    # Codename guard matching official Xiaomi flash_all.bat / flash_all_except_storage.bat
    if codenames:
        pattern = " *\\| *".join(codenames) if len(codenames) > 1 else codenames[0]
        if len(codenames) == 1:
            lines.extend(
                [
                    f'fastboot %* getvar product 2>&1 | findstr /r /c:"^product: *{pattern}" || echo Missmatching image and device',
                    f'fastboot %* getvar product 2>&1 | findstr /r /c:"^product: *{pattern}" || exit /B 1',
                ]
            )
        else:
            joined = " ".join(f'/c:"^product: *{c}"' for c in codenames)
            lines.extend(
                [
                    f"fastboot %* getvar product 2>&1 | findstr /r {joined} || echo Missmatching image and device",
                    f"fastboot %* getvar product 2>&1 | findstr /r {joined} || exit /B 1",
                ]
            )

    lines.extend(
        [
            "",
            "::check anti_version",
            'if exist "%~dp0images\\anti_version.txt" (for /f "usebackq" %%a in ("%~dp0images\\anti_version.txt") do (set CURRENT_ANTI_VER=%%a))',
            "if [%CURRENT_ANTI_VER%] EQU [] set CURRENT_ANTI_VER=0",
            'for /f "tokens=2 delims=: " %%i in (\'fastboot %* getvar anti 2^>^&1 ^| findstr /r /c:"anti:"\') do (set version=%%i)',
            "if [%version%] EQU [] set version=0",
            'set anticheck="antirollback check pass"',
            'if %version% GTR %CURRENT_ANTI_VER% set anticheck="Current device antirollback version is greater than this pakcage"',
            'echo %anticheck% | findstr /r /c:"pass" || @echo "Antirollback check error" && exit /B 1',
        ]
    )

    if not wipe_data:
        lines.extend(
            [
                "",
                "::check security patch level",
                'if exist "%~dp0images\\platform_security_patch.txt" (',
                'for /f "usebackq" %%a in ("%~dp0images\\platform_security_patch.txt") do (set PACKAGE_SECURITY_PATCH_LEVEL_VER=%%a)',
                'for /f "delims=" %%a in (\'powershell -Command "$dateString = \'%PACKAGE_SECURITY_PATCH_LEVEL_VER%\'; $date = Get-Date $dateString; ($date - (Get-Date \'1970-01-01\')).TotalSeconds"\') do set "SECURITY_PATCH_LEVEL_VER=%%a"',
                'for /f "tokens=2 delims=: " %%i in (\'fastboot %* getvar security-patch-level 2^>^&1 ^| findstr /r /c:"security-patch-level:"\') do (set ver_string=%%i)',
                'if [%ver_string%] EQU [] (set ver=0) else (for /f "delims=" %%a in (\'powershell -Command "$dateString = \'%ver_string%\'; $date = Get-Date $dateString; ($date - (Get-Date \'1970-01-01\')).TotalSeconds"\') do set "ver=%%a")',
                'set secpatchlevelcheck="security patch level check pass"',
                'if %ver% GTR %SECURITY_PATCH_LEVEL_VER% set secpatchlevelcheck="Current device security patch level version(%ver_string%)) is greater than this pakcage(%PACKAGE_SECURITY_PATCH_LEVEL_VER%)"',
                'echo %secpatchlevelcheck% | findstr /r /c:"pass" || @echo "secpatchlevelcheck check error" && exit /B 1',
                ")",
            ]
        )

    lines.extend(
        [
            "",
            'fastboot %* getvar crc 2>&1 | findstr /r /c:"^crc: 1"',
            "if %errorlevel% equ 0 (",
            'fastboot %* flash crclist %~dp0images\\crclist.txt || @echo "Flash crclist error" && exit /B 1',
            'fastboot %* flash sparsecrclist %~dp0images\\sparsecrclist.txt || @echo "Flash sparsecrclist error" && exit /B 1',
            ")",
            "",
        ]
    )

    def _emit_official_physical(part_list: Sequence[str]) -> None:
        for part in part_list:
            target = ab_target_name(part)
            if part.lower() == "imagefv":
                lines.append('fastboot %* erase imagefv_ab || @echo "Erase imagefv error" && exit /B 1')
            lines.append(
                f'fastboot %* flash {target} %~dp0images/{part}.img || @echo "Flash {part} error" && exit 1'
            )

    if any(p.lower() == "boot" for p in early_physical + late_physical):
        lines.append('fastboot %* erase boot_ab || @echo "Erase boot error" && exit /B 1')

    _emit_official_physical(early_physical)

    if mode == ConversionMode.HYBRID_FASTBOOTD:
        lines.append('fastboot %* reboot fastboot || @echo "Reboot fastbootd error" && exit 1')
        for part in ordered_logical:
            for slot in ("a", "b"):
                target = f"{part}_{slot}"
                lines.append(
                    f'fastboot %* flash {target} %~dp0images/{part}.img || @echo "Flash {target} error" && exit 1'
                )
        _emit_official_physical(late_physical)
    else:
        lines.append('fastboot %* flash super %~dp0images/super.img || @echo "Flash super error" && exit 1')
        if wipe_data:
            lines.append('fastboot %* erase metadata || @echo "Erase metadata error" && exit 1')
            lines.append('if exist "%~dp0images\\metadata.img" fastboot %* flash metadata %~dp0images/metadata.img || @echo "Flash metadata error" && exit 1')
            lines.append('if exist "%~dp0images\\userdata.img" (fastboot %* flash userdata %~dp0images/userdata.img || @echo "Flash userdata error" && exit 1) else (fastboot %* erase userdata || @echo "Erase userdata error" && exit 1)')
        _emit_official_physical(late_physical)

    lines.append('fastboot %* set_active a || @echo "Set active a error" && exit 1')

    if wipe_data and mode == ConversionMode.HYBRID_FASTBOOTD:
        lines.append('fastboot %* erase metadata || @echo "Erase metadata error" && exit 1')
        lines.append('fastboot %* erase userdata || @echo "Erase userdata error" && exit 1')

    lines.append('fastboot %* reboot || @echo "Reboot error" && exit 1')
    lines.append("")

    script_text = "\r\n".join(lines)
    _assert_no_lock_commands(script_text)
    return script_text


def generate_linux_flash_script(
    codename: str,
    allowed_codenames: Sequence[str],
    mode: ConversionMode,
    physical_partitions: Sequence[str],
    logical_partitions: Sequence[str],
    wipe_data: bool,
    rom_version: str = "",
) -> str:
    """Build a complete, safe Linux bash .sh script for Hybrid (fastbootd) or MiFlash (super.img)."""
    codenames = [c.strip() for c in allowed_codenames if c and c.strip()]
    if codename and codename.strip() and codename.strip() not in codenames:
        codenames.insert(0, codename.strip())
    primary_codename = codenames[0] if codenames else "unknown"

    early_physical, late_physical = split_physical_partitions(physical_partitions)
    ordered_physical = early_physical + late_physical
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
        "#!/usr/bin/env bash",
        "set -u",
        'echo "============================================================================"',
        'echo "  Xiaomi Recovery-to-Fastboot Studio - Safe Linux Flash Script"',
        f'echo "  Target Device : {primary_codename}"',
        f'echo "  ROM Version   : {rom_version or "N/A"}"',
        f'echo "  Flash Mode    : {script_title}"',
        f'echo "  Package Type  : {mode_label}"',
        'echo "  Safety Policy : Bootloader relock is permanently disabled."',
        'echo "============================================================================"',
        'echo ""',
        'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"',
        'IMAGES_DIR="$SCRIPT_DIR/images"',
        'FASTBOOT="$SCRIPT_DIR/platform-tools/fastboot"',
        'if [ ! -x "$FASTBOOT" ]; then',
        '    FASTBOOT="$(command -v fastboot || true)"',
        "fi",
        'if [ -z "$FASTBOOT" ]; then',
        '    echo "[ERROR] fastboot binary not found. Install android-tools (pacman -S android-tools) or place fastboot in ./platform-tools/."',
        "    exit 1",
        "fi",
        "SKIPPED_COUNT=0",
        'SKIPPED_LIST=""',
        "",
        "run_step() {",
        '    local label="$1"',
        "    shift",
        "    while true; do",
        '        if "$@"; then',
        "            return 0",
        "        fi",
        '        echo ""',
        '        echo "----------------------------------------------------------------------------"',
        '        echo "[ERROR] Partition/step failed: $label"',
        '        echo "        [S] Skip this partition and continue flashing"',
        '        echo "        [R] Retry this partition"',
        '        echo "        [A] Abort flashing now"',
        '        echo "----------------------------------------------------------------------------"',
        '        read -r -p "Choose [S]kip / [R]etry / [A]bort: " choice',
        '        case "${choice^^}" in',
        "            R) continue ;;",
        "            S)",
        "                SKIPPED_COUNT=$((SKIPPED_COUNT + 1))",
        '                if [ -n "$SKIPPED_LIST" ]; then SKIPPED_LIST="$SKIPPED_LIST, $label"; else SKIPPED_LIST="$label"; fi',
        '                echo "[WARN] Skipped $label. Continuing remaining partitions..."',
        "                return 0",
        "                ;;",
        "            *)",
        '                echo "[FAILED] Flashing stopped at $label. Do NOT relock the bootloader."',
        "                exit 1",
        "                ;;",
        "        esac",
        "    done",
        "}",
        "",
        'echo "[1/4] Checking Fastboot connection and verifying device codename..."',
        'ACTUAL_DEVICE="$("$FASTBOOT" getvar product 2>&1 | awk -F: \'/product:/ {gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit}\')"',
        'if [ -z "$ACTUAL_DEVICE" ]; then',
        '    echo "[ERROR] Could not read device product via fastboot getvar product."',
        '    echo "        Ensure the phone is in Fastboot mode and udev rules (android-udev) are installed."',
        "    exit 1",
        "fi",
        "CODENAME_MATCH=0",
    ]

    for allowed in codenames:
        lines.append(
            f'if [ "${{ACTUAL_DEVICE,,}}" = "{allowed.lower()}" ]; then CODENAME_MATCH=1; fi'
        )

    if codenames:
        allowed_display = " / ".join(codenames)
        lines.extend(
            [
                'if [ "$CODENAME_MATCH" -eq 0 ]; then',
                f'    echo "[ERROR] Device codename mismatch! Expected: {allowed_display} | Connected: $ACTUAL_DEVICE"',
                '    echo "        Flashing aborted to protect your device from hard-brick."',
                "    exit 1",
                "fi",
                f'echo "[OK] Verified connected device: $ACTUAL_DEVICE (matches {allowed_display})"',
            ]
        )
    else:
        lines.append('echo "[WARN] ROM codename metadata was unavailable. Connected device: $ACTUAL_DEVICE"')

    lines.append("")

    if mode == ConversionMode.HYBRID_FASTBOOTD:
        lines.append('echo "[2/4] Phase 1 (Bootloader): Flashing physical partitions to both slots (_ab)..."')
        if any(p.lower() == "boot" for p in ordered_physical):
            lines.append('run_step "erase boot_ab" "$FASTBOOT" erase boot_ab')
        for part in ordered_physical:
            target = ab_target_name(part)
            if part.lower() == "imagefv":
                lines.append('run_step "erase imagefv_ab" "$FASTBOOT" erase imagefv_ab')
            lines.append(f'echo "      Flashing {target}..."')
            lines.append(
                f'run_step "{target}" "$FASTBOOT" flash "{target}" "$IMAGES_DIR/{part}.img"'
            )
        lines.extend(
            [
                "",
                'echo "[3/4] Phase 2 (fastbootd): Rebooting into userspace fastbootd..."',
                'run_step "reboot fastboot" "$FASTBOOT" reboot fastboot',
                'echo "      Waiting for fastbootd logical partitions (both _a and _b)..."',
            ]
        )
        for part in ordered_logical:
            for slot in ("a", "b"):
                target = f"{part}_{slot}"
                lines.append(f'echo "      Flashing {target}..."')
                lines.append(
                    f'run_step "{target}" "$FASTBOOT" flash "{target}" "$IMAGES_DIR/{part}.img"'
                )
    else:
        lines.append('echo "[2/4] Bootloader: Flashing physical partitions to both slots (_ab)..."')
        if any(p.lower() == "boot" for p in ordered_physical):
            lines.append('run_step "erase boot_ab" "$FASTBOOT" erase boot_ab')
        for part in ordered_physical:
            target = ab_target_name(part)
            if part.lower() == "imagefv":
                lines.append('run_step "erase imagefv_ab" "$FASTBOOT" erase imagefv_ab')
            lines.append(f'echo "      Flashing {target}..."')
            lines.append(
                f'run_step "{target}" "$FASTBOOT" flash "{target}" "$IMAGES_DIR/{part}.img"'
            )
        lines.extend(
            [
                "",
                'echo "[3/4] Bootloader: Flashing sparse super.img..."',
                'if [ ! -f "$IMAGES_DIR/super.img" ]; then',
                '    echo "[ERROR] images/super.img not found!"',
                "    exit 1",
                "fi",
                'run_step "super" "$FASTBOOT" flash super "$IMAGES_DIR/super.img"',
            ]
        )

    lines.extend(
        [
            "",
            'echo "[4/4] Finalizing active slot and rebooting..."',
            'run_step "set_active a" "$FASTBOOT" set_active a',
        ]
    )

    if wipe_data:
        lines.extend(
            [
                'echo "      Clean install selected: erasing metadata and userdata..."',
                'run_step "erase metadata" "$FASTBOOT" erase metadata',
                'run_step "erase userdata" "$FASTBOOT" erase userdata',
            ]
        )
    else:
        lines.append('echo "      Update mode: preserving userdata and metadata."')

    lines.extend(
        [
            '"$FASTBOOT" reboot || exit 1',
            'echo ""',
            'echo "============================================================================"',
            'if [ "$SKIPPED_COUNT" -eq 0 ]; then',
            '    echo "  [SUCCESS] Flashing completed safely. Your device is now rebooting."',
            "else",
            '    echo "  [WARN] Flashing finished with $SKIPPED_COUNT skipped step(s): $SKIPPED_LIST"',
            "fi",
            'echo "============================================================================"',
            "",
        ]
    )

    script_text = "\n".join(lines)
    _assert_no_lock_commands(script_text)
    return script_text


def write_conversion_scripts(
    output_dir: Path,
    codename: str,
    allowed_codenames: Sequence[str],
    mode: ConversionMode,
    physical_partitions: Sequence[str],
    logical_partitions: Sequence[str],
    rom_version: str = "",
    android_version: str = "",
) -> Dict[str, Path]:
    """Write safe .bat (Windows) and .sh (Linux) flash scripts + rom_manifest.json (NEVER lock scripts)."""
    output_dir.mkdir(parents=True, exist_ok=True)

    flash_all_content = generate_flash_script(
        codename=codename,
        allowed_codenames=allowed_codenames,
        mode=mode,
        physical_partitions=physical_partitions,
        logical_partitions=logical_partitions,
        wipe_data=True,
        rom_version=rom_version,
    )
    flash_keep_content = generate_flash_script(
        codename=codename,
        allowed_codenames=allowed_codenames,
        mode=mode,
        physical_partitions=physical_partitions,
        logical_partitions=logical_partitions,
        wipe_data=False,
        rom_version=rom_version,
    )
    flash_all_sh_content = generate_linux_flash_script(
        codename=codename,
        allowed_codenames=allowed_codenames,
        mode=mode,
        physical_partitions=physical_partitions,
        logical_partitions=logical_partitions,
        wipe_data=True,
        rom_version=rom_version,
    )
    flash_keep_sh_content = generate_linux_flash_script(
        codename=codename,
        allowed_codenames=allowed_codenames,
        mode=mode,
        physical_partitions=physical_partitions,
        logical_partitions=logical_partitions,
        wipe_data=False,
        rom_version=rom_version,
    )

    flash_all_path = output_dir / "flash_all.bat"
    flash_keep_path = output_dir / "flash_all_except_data.bat"
    flash_all_sh_path = output_dir / "flash_all.sh"
    flash_keep_sh_path = output_dir / "flash_all_except_data.sh"
    manifest_path = output_dir / "rom_manifest.json"

    flash_all_path.write_text(flash_all_content, encoding="utf-8", newline="")
    flash_keep_path.write_text(flash_keep_content, encoding="utf-8", newline="")
    flash_all_sh_path.write_text(flash_all_sh_content, encoding="utf-8", newline="")
    flash_keep_sh_path.write_text(flash_keep_sh_content, encoding="utf-8", newline="")

    if not IS_WINDOWS:
        for sh_p in (flash_all_sh_path, flash_keep_sh_path):
            try:
                os.chmod(sh_p, 0o755)
            except OSError:
                pass

    manifest = {
        "schema_version": 1,
        "codename": codename,
        "allowed_codenames": list(allowed_codenames) or ([codename] if codename else []),
        "rom_version": rom_version,
        "android_version": android_version,
        "conversion_mode": mode.value,
        "physical_partitions": order_physical_partitions(physical_partitions),
        "logical_partitions": order_logical_partitions(logical_partitions),
        "has_super_img": mode == ConversionMode.MIFLASH_SUPER,
        "relock_script_generated": False,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    # Safety guarantee: ensure no lock script exists in the output directory.
    for forbidden_name in ("flash_all_lock.bat", "flash_all_lock.sh"):
        lock_script = output_dir / forbidden_name
        if lock_script.exists():
            lock_script.unlink()

    return {
        "flash_all": flash_all_path,
        "flash_all_except_data": flash_keep_path,
        "flash_all_sh": flash_all_sh_path,
        "flash_all_except_data_sh": flash_keep_sh_path,
        "manifest": manifest_path,
    }
