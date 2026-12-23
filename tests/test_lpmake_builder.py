"""Unit tests for lpmake argument construction, super budget checks, device vars & flash preflight."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.converter import (
    SuperSizeOverflowError,
    build_lpmake_args,
    estimate_required_disk_bytes,
    validate_super_partition_budget,
)
from core.device_manager import parse_device_vars, parse_fastboot_devices
from core.flasher import (
    DirectFlashController,
    evaluate_preflight_checks,
    inspect_fastboot_rom_folder,
    is_critical_partition,
)
from core.models import (
    ArchiveFormat,
    ConversionMode,
    FlashMode,
    FlashPlan,
    FlashStep,
    SuperBuildConfig,
    parse_size_bytes,
)
from core.script_generator import write_conversion_scripts


def test_parse_size_bytes_decimal_hex_and_units() -> None:
    assert parse_size_bytes("9126805504") == 9126805504
    assert parse_size_bytes("0x220000000") == 9126805504
    assert parse_size_bytes("220000000", assume_hex_if_plain=True) == 9126805504
    assert parse_size_bytes("100 MB") == 100_000_000
    assert parse_size_bytes("1 GiB") == 1024**3
    with pytest.raises(ValueError):
        parse_size_bytes("")
    with pytest.raises(ValueError):
        parse_size_bytes("not-a-number")


def test_build_lpmake_args_ab_sparse_structure(tmp_path: Path) -> None:
    lpmake_exe = tmp_path / "lpmake.exe"
    sys_img = tmp_path / "system.img"
    ven_img = tmp_path / "vendor.img"
    out_super = tmp_path / "super.img"

    super_cfg = SuperBuildConfig(
        super_size_bytes=9126805504,
        group_name="qti_dynamic_partitions",
        group_size_bytes=9122611200,
        metadata_size=65536,
        metadata_slots=2,
    )
    args = build_lpmake_args(
        lpmake_exe=lpmake_exe,
        logical_images=[
            ("system", sys_img, 3_221_225_472),
            ("vendor", ven_img, 1_073_741_824),
        ],
        super_output_path=out_super,
        super_config=super_cfg,
    )

    assert args[0] == str(lpmake_exe)
    assert "--metadata-size" in args
    assert args[args.index("--metadata-size") + 1] == "65536"
    assert "--super-name" in args
    assert args[args.index("--super-name") + 1] == "super"
    assert "--metadata-slots" in args
    assert args[args.index("--metadata-slots") + 1] == "2"
    assert "--device" in args
    assert args[args.index("--device") + 1] == "super:9126805504"
    assert "qti_dynamic_partitions_a:9122611200" in args
    assert "qti_dynamic_partitions_b:9122611200" in args
    assert "system_a:readonly:3221225472:qti_dynamic_partitions_a" in args
    assert f"system_a={sys_img}" in args
    assert "system_b:readonly:0:qti_dynamic_partitions_b" in args
    assert "vendor_a:readonly:1073741824:qti_dynamic_partitions_a" in args
    assert f"vendor_a={ven_img}" in args
    assert "vendor_b:readonly:0:qti_dynamic_partitions_b" in args
    assert "--sparse" in args
    assert args[-2:] == ["--output", str(out_super)]


def test_validate_super_partition_budget_rejects_overflow() -> None:
    cfg = SuperBuildConfig(
        super_size_bytes=4_000_000_000,
        group_name="main",
        group_size_bytes=3_990_000_000,
    )
    with pytest.raises(SuperSizeOverflowError, match="exceeds dynamic group"):
        validate_super_partition_budget(
            [
                ("system", 2_500_000_000),
                ("product", 1_600_000_000),
            ],
            cfg,
        )


def test_build_lpmake_args_single_slot(tmp_path: Path) -> None:
    cfg = SuperBuildConfig(
        super_size_bytes=4_294_967_296,
        group_name="main",
        group_size_bytes=4_290_772_992,
        metadata_slots=1,
    )
    args = build_lpmake_args(
        lpmake_exe=tmp_path / "lpmake.exe",
        logical_images=[("system", tmp_path / "system.img", 1_048_576_000)],
        super_output_path=tmp_path / "super.img",
        super_config=cfg,
    )
    assert "main:4290772992" in args
    assert "system:readonly:1048576000:main" in args
    assert "system_b:readonly:0:main_b" not in args


def test_disk_space_estimation_scales_with_mode_and_archive() -> None:
    rom_sz = 5 * 1024**3
    hybrid = estimate_required_disk_bytes(rom_sz, ConversionMode.HYBRID_FASTBOOTD, ArchiveFormat.NONE)
    super_only = estimate_required_disk_bytes(rom_sz, ConversionMode.MIFLASH_SUPER, ArchiveFormat.NONE)
    super_tgz = estimate_required_disk_bytes(rom_sz, ConversionMode.MIFLASH_SUPER, ArchiveFormat.TGZ)
    assert hybrid == int(rom_sz * 2.5)
    assert super_only == int(rom_sz * 3.5)
    assert super_tgz == int(rom_sz * 4.5)


def test_device_manager_parsers_and_flash_preflight(tmp_path: Path) -> None:
    devices = parse_fastboot_devices("a1b2c3d4\tfastboot\n")
    assert devices == [("a1b2c3d4", "fastboot")]

    dev = parse_device_vars(
        "a1b2c3d4",
        "fastboot",
        {
            "product": "product: corot\nFinished. Total time: 0.001s",
            "partition-size:super": "partition-size:super: 0x220000000\nFinished.",
            "slot-count": "slot-count: 2\n",
            "current-slot": "current-slot: a\n",
            "unlocked": "(bootloader) unlocked: yes\n",
            "anti": "anti: 1\n",
            "is-userspace": "is-userspace: no\n",
        },
    )
    assert dev.product == "corot"
    assert dev.super_size_bytes == 9126805504
    assert dev.slot_count == 2
    assert dev.current_slot == "a"
    assert dev.unlocked is True
    assert dev.anti == "1"
    assert dev.is_fastbootd is False

    # Create a mock converted Hybrid Fastboot ROM folder and inspect flash plan
    images_dir = tmp_path / "images"
    images_dir.mkdir()
    for name in ("boot", "vbmeta", "system", "vendor"):
        (images_dir / f"{name}.img").write_bytes(b"\x00" * 16)

    write_conversion_scripts(
        output_dir=tmp_path,
        codename="corot",
        allowed_codenames=["corot"],
        mode=ConversionMode.HYBRID_FASTBOOTD,
        physical_partitions=["boot", "vbmeta"],
        logical_partitions=["system", "vendor"],
    )

    plan = inspect_fastboot_rom_folder(tmp_path, flash_mode=FlashMode.CLEAN_WIPE_DATA)
    connected, unlocked, codename_ok = evaluate_preflight_checks(dev, plan)
    assert (connected, unlocked, codename_ok) == (True, True, True)
    # Confirm transition step to fastbootd and erase userdata are present, no AVB flags and no lock command
    all_cmd_strings = [" ".join(s.args).lower() for s in plan.steps]
    assert any("reboot fastboot" in c for c in all_cmd_strings)
    assert any("flash vbmeta_ab " in c for c in all_cmd_strings)
    assert not any("--disable-verity" in c or "--disable-verification" in c for c in all_cmd_strings)
    assert any("erase userdata" in c for c in all_cmd_strings)
    assert not any("oem lock" in c or "flashing lock" in c for c in all_cmd_strings)


def test_is_critical_partition_and_skip_error_flow(tmp_path: Path) -> None:
    assert is_critical_partition("boot") is True
    assert is_critical_partition("system_a") is True
    assert is_critical_partition("super") is True
    assert is_critical_partition("vbmeta_system") is True
    assert is_critical_partition("cust") is False
    assert is_critical_partition("rescue") is False

    # Verify DirectFlashController pauses on failure and advances cleanly when skip_failed_step is called
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication.instance() or QCoreApplication([])
    assert app is not None

    ctrl = DirectFlashController()
    plan = FlashPlan(
        rom_dir=tmp_path,
        codename="corot",
        allowed_codenames=["corot"],
        conversion_mode=ConversionMode.HYBRID_FASTBOOTD,
        flash_mode=FlashMode.UPDATE_KEEP_DATA,
        steps=[
            FlashStep(index=1, phase="bootloader", label="Flash cust", args=["flash", "cust", "cust.img"], partition_name="cust"),
            FlashStep(index=2, phase="finalize", label="Reboot", args=["reboot"]),
        ],
    )
    ctrl._plan = plan
    ctrl._fastboot_exe = tmp_path / "fastboot.exe"
    ctrl._running = True
    ctrl._step_cursor = 0
    ctrl._current_step_lines = ["FAILED (remote: 'No such partition.')"]

    prompted = []
    finished = []
    ctrl.step_failed_prompt.connect(lambda *args: prompted.append(args))
    ctrl.flash_finished.connect(lambda ok, msg: finished.append((ok, msg)))

    ctrl._pause_for_step_failure(plan.steps[0], exit_code=1, fallback_error="err")
    assert len(prompted) == 1
    assert prompted[0][2] == "cust"
    assert prompted[0][6] is False  # non-critical

    # Simulate stopping after failure cleanly
    ctrl.stop_after_failure()
    assert ctrl.is_running is False
    assert finished == [(False, "Flashing stopped at step 1 (Flash cust).")]

    # Simulate skipping the last step and completing with skipped summary
    finished.clear()
    ctrl._running = True
    ctrl._step_cursor = 1
    ctrl._awaiting_decision = True
    ctrl._skipped_steps = []
    ctrl.skip_failed_step()
    assert ctrl.is_running is False
    assert ctrl.skipped_steps == ["Reboot"]
    assert finished and finished[0][0] is True and "skipped" in finished[0][1].lower()


def test_flash_plan_skip_abl_init_boot_and_disable_auto_reboot(tmp_path: Path) -> None:
    images_dir = tmp_path / "images"
    images_dir.mkdir()
    for name in ("abl", "boot", "init_boot", "vbmeta", "system", "vendor"):
        (images_dir / f"{name}.img").write_bytes(b"\x00" * 16)

    write_conversion_scripts(
        output_dir=tmp_path,
        codename="myron",
        allowed_codenames=["myron"],
        mode=ConversionMode.HYBRID_FASTBOOTD,
        physical_partitions=["abl", "boot", "init_boot", "vbmeta"],
        logical_partitions=["system", "vendor"],
    )

    plan = inspect_fastboot_rom_folder(
        tmp_path,
        flash_mode=FlashMode.UPDATE_KEEP_DATA,
        skip_partitions=["abl", "init_boot"],
        auto_reboot=False,
    )
    assert plan.skipped_by_option == ["abl", "init_boot"]
    assert plan.auto_reboot is False

    cmds = [" ".join(s.args) for s in plan.steps]
    assert not any("flash abl" in c for c in cmds)
    assert not any("flash init_boot" in c for c in cmds)
    assert any("flash boot_ab " in c for c in cmds)
    assert any("flash vbmeta_ab " in c for c in cmds)
    assert any("flash system_a " in c for c in cmds)
    assert any("flash system_b " in c for c in cmds)
    assert cmds[-1] != "reboot"
    assert not any(s.args == ["reboot"] for s in plan.steps)
