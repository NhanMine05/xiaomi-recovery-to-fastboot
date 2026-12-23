"""Unit tests for core/script_generator.py: safety guards, no vbmeta AVB injection, Hybrid & MiFlash scripts."""

from __future__ import annotations

import json
from pathlib import Path

from core.models import ConversionMode
from core.script_generator import (
    generate_flash_script,
    generate_linux_flash_script,
    write_conversion_scripts,
)


def test_hybrid_flash_all_contains_codename_guard_fastbootd_and_wipe_never_lock() -> None:
    script = generate_flash_script(
        codename="corot",
        allowed_codenames=["corot", "corot_global"],
        mode=ConversionMode.HYBRID_FASTBOOTD,
        physical_partitions=["boot", "dtbo", "vbmeta", "vbmeta_system", "modem"],
        logical_partitions=["system", "vendor", "product", "mi_ext"],
        wipe_data=True,
        rom_version="OS1.0.12.0.UMLMIXM",
    )

    # Embedded codename guard
    assert "getvar product" in script
    assert 'if /i "%ACTUAL_DEVICE%"=="corot"' in script
    assert 'if /i "%ACTUAL_DEVICE%"=="corot_global"' in script

    # Interactive error recovery handler (Skip / Retry / Abort) for partition flashes
    assert ":ask_on_error" in script
    assert "choice /c SRA" in script
    assert 'call :ask_on_error "boot_ab"' in script
    assert 'call :ask_on_error "system_a"' in script
    assert 'call :ask_on_error "system_b"' in script
    assert "anti_version.txt" in script
    assert "erase boot_ab" in script

    # Codename mismatch must remain strictly non-skippable (goes straight to :error)
    mismatch_block = script[
        script.index('if "%CODENAME_MATCH%"=="0"') : script.index("Phase 1 (Bootloader)")
    ]
    assert "goto :error" in mismatch_block
    assert "ask_on_error" not in mismatch_block

    # Official Xiaomi order: firmware (_ab) -> reboot fastboot -> logical (_a + _b) -> late boot/vbmeta (_ab) -> set_active -> wipe -> reboot
    idx_modem = script.index("flash modem_ab")
    idx_reboot_fb = script.index('"%FASTBOOT%" %* reboot fastboot')
    idx_sys_a = script.index("flash system_a")
    idx_sys_b = script.index("flash system_b")
    idx_boot = script.index("flash boot_ab")
    idx_set_active = script.index('"%FASTBOOT%" %* set_active a')
    idx_erase_meta = script.index('"%FASTBOOT%" %* erase metadata')
    idx_erase_user = script.index('"%FASTBOOT%" %* erase userdata')
    idx_reboot = script.rindex('"%FASTBOOT%" %* reboot')

    assert (
        idx_modem
        < idx_reboot_fb
        < idx_sys_a
        < idx_sys_b
        < idx_boot
        < idx_set_active
        < idx_erase_meta
        < idx_erase_user
        < idx_reboot
    )

    # vbmeta AVB disable flags must NEVER be injected
    assert "--disable-verity" not in script
    assert "--disable-verification" not in script

    # STRICT SAFETY RULE: NEVER emit bootloader relock commands
    lower = script.lower()
    assert "oem lock" not in lower
    assert "flashing lock" not in lower
    assert "flash_all_lock" not in lower


def test_hybrid_flash_keep_data_preserves_userdata_and_never_injects_vbmeta_avb_flags() -> None:
    script = generate_flash_script(
        codename="mondrian",
        allowed_codenames=["mondrian"],
        mode=ConversionMode.HYBRID_FASTBOOTD,
        physical_partitions=["boot", "dtbo", "vbmeta", "vbmeta_system", "vbmeta_vendor"],
        logical_partitions=["system", "vendor"],
        wipe_data=False,
    )

    # vbmeta partitions flash to both slots (_ab) cleanly without --disable-verity / --disable-verification
    assert '"%FASTBOOT%" flash vbmeta_ab ' in script
    assert '"%FASTBOOT%" flash vbmeta_system_ab ' in script
    assert '"%FASTBOOT%" flash vbmeta_vendor_ab ' in script
    assert "platform_security_patch.txt" in script
    assert "--disable-verity" not in script
    assert "--disable-verification" not in script

    # Keep data mode must NOT erase userdata or metadata
    assert "erase userdata" not in script.lower()
    assert "erase metadata" not in script.lower()

    # No lock commands
    assert "oem lock" not in script.lower()
    assert "flashing lock" not in script.lower()


def test_miflash_super_script_flashes_super_in_bootloader_without_fastbootd() -> None:
    script = generate_flash_script(
        codename="houji",
        allowed_codenames=["houji"],
        mode=ConversionMode.MIFLASH_SUPER,
        physical_partitions=["boot", "init_boot", "dtbo", "vbmeta"],
        logical_partitions=["system", "vendor", "product"],
        wipe_data=True,
    )

    assert "getvar product" in script
    assert 'if /i "%ACTUAL_DEVICE%"=="houji"' in script
    assert 'flash super "%IMAGES_DIR%\\super.img"' in script
    assert "reboot fastboot" not in script.lower()
    assert "flash system_a" not in script.lower()
    assert "--disable-verity" not in script
    assert "--disable-verification" not in script
    assert "oem lock" not in script.lower()
    assert "flashing lock" not in script.lower()


def test_write_conversion_scripts_never_creates_flash_all_lock_bat(tmp_path: Path) -> None:
    # Even if a stale flash_all_lock.bat pre-existed, writer must remove it
    stale_lock = tmp_path / "flash_all_lock.bat"
    stale_lock.write_text("fastboot oem lock", encoding="utf-8")

    outputs = write_conversion_scripts(
        output_dir=tmp_path,
        codename="fuxi",
        allowed_codenames=["fuxi"],
        mode=ConversionMode.HYBRID_FASTBOOTD,
        physical_partitions=["boot", "vbmeta"],
        logical_partitions=["system", "vendor"],
        rom_version="OS2.0.1.0.UMCMIXM",
        android_version="15",
    )

    assert outputs["flash_all"].is_file()
    assert outputs["flash_all_except_data"].is_file()
    assert outputs["manifest"].is_file()
    assert not (tmp_path / "flash_all_lock.bat").exists()

    manifest = json.loads(outputs["manifest"].read_text(encoding="utf-8"))
    assert "disable_avb" not in manifest

    for key in ("flash_all", "flash_all_except_data", "flash_all_sh", "flash_all_except_data_sh"):
        assert outputs[key].is_file()
        content = outputs[key].read_text(encoding="utf-8").lower()
        assert "--disable-verity" not in content
        assert "--disable-verification" not in content
        assert "oem lock" not in content
        assert "flashing lock" not in content
        assert "flash_all_lock" not in content
    assert not (tmp_path / "flash_all_lock.sh").exists()


def test_linux_flash_script_has_codename_guard_fastbootd_and_never_locks() -> None:
    sh = generate_linux_flash_script(
        codename="myron",
        allowed_codenames=["myron", "myron_global"],
        mode=ConversionMode.HYBRID_FASTBOOTD,
        physical_partitions=["boot", "vendor_boot", "vbmeta"],
        logical_partitions=["system", "vendor"],
        wipe_data=True,
        rom_version="OS2.0.10.0",
    )
    assert sh.startswith("#!/usr/bin/env bash\n")
    assert "\r\n" not in sh
    assert "getvar product" in sh
    assert '"myron"' in sh and '"myron_global"' in sh
    assert 'run_step "boot_ab"' in sh
    assert 'run_step "reboot fastboot"' in sh
    assert 'run_step "system_a"' in sh
    assert 'run_step "system_b"' in sh
    assert 'run_step "erase userdata"' in sh
    low = sh.lower()
    assert "oem lock" not in low
    assert "flashing lock" not in low
    assert "flash_all_lock" not in low


def test_elf_and_pe_executable_validators(tmp_path: Path) -> None:
    from core.tool_manager import is_valid_elf_executable, is_valid_pe_executable

    elf_bin = tmp_path / "fastboot"
    elf_bin.write_bytes(b"\x7fELF" + b"\x00" * 64)
    assert is_valid_elf_executable(elf_bin) is True
    assert is_valid_pe_executable(elf_bin) is False

    pe_bin = tmp_path / "fastboot.exe"
    pe_bin.write_bytes(b"MZ" + b"\x00" * 128)
    assert is_valid_pe_executable(pe_bin) is True
    assert is_valid_elf_executable(pe_bin) is False

    bad_bin = tmp_path / "broken"
    bad_bin.write_bytes(b"<html>404</html>")
    assert is_valid_elf_executable(bad_bin) is False
    assert is_valid_pe_executable(bad_bin) is False
