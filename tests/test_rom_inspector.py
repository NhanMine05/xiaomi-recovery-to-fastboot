"""Unit tests for core/rom_inspector.py: metadata, dynamic_partitions_info, classification & validation."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from core.models import DynamicPartitionInfo, PartitionType
from core.rom_inspector import (
    InvalidRomError,
    MissingDumperError,
    classify_partitions,
    extract_metadata_summary,
    inspect_rom_zip,
    parse_dynamic_partitions_info,
    parse_key_value_text,
    parse_payload_dumper_list_output,
)


def test_parse_dynamic_partitions_info_qti_vab() -> None:
    sample = """
    # Xiaomi HyperOS VAB dynamic partitions
    super_partition_groups=qti_dynamic_partitions
    super_qti_dynamic_partitions_group_size=9122611200
    super_qti_dynamic_partitions_partition_list=system system_ext product vendor odm mi_ext system_dlkm vendor_dlkm
    super_super_device_size=9126805504
    virtual_ab=true
    virtual_ab_compression=true
    """
    info = parse_dynamic_partitions_info(sample)
    assert info.group_name == "qti_dynamic_partitions"
    assert info.group_size == 9122611200
    assert info.super_device_size == 9126805504
    assert info.virtual_ab is True
    assert info.virtual_ab_compression is True
    assert info.partition_list == [
        "system",
        "system_ext",
        "product",
        "vendor",
        "odm",
        "mi_ext",
        "system_dlkm",
        "vendor_dlkm",
    ]


def test_parse_dynamic_partitions_info_main_group_without_groups_header() -> None:
    sample = """
    super_main_group_size=8585740288
    super_main_partition_list=system vendor product odm
    virtual_ab=true
    """
    info = parse_dynamic_partitions_info(sample)
    assert info.group_name == "main"
    assert info.group_size == 8585740288
    assert info.partition_list == ["system", "vendor", "product", "odm"]


def test_classify_partitions_uses_dynamic_info_primarily() -> None:
    dyn = DynamicPartitionInfo(
        group_name="qti_dynamic_partitions",
        partition_list=["system", "vendor", "custom_logical_part"],
    )
    raw = [
        ("boot", 104857600),
        ("dtbo", 25165824),
        ("system", 3221225472),
        ("vendor", 1073741824),
        ("custom_logical_part", 52428800),
        ("product", 2147483648),  # Not listed in dyn -> classified physical because dyn is authoritative
    ]
    parts, used_fallback = classify_partitions(raw, dyn)
    assert used_fallback is False
    by_name = {p.name: p.partition_type for p in parts}
    assert by_name["boot"] == PartitionType.PHYSICAL
    assert by_name["dtbo"] == PartitionType.PHYSICAL
    assert by_name["system"] == PartitionType.LOGICAL
    assert by_name["vendor"] == PartitionType.LOGICAL
    assert by_name["custom_logical_part"] == PartitionType.LOGICAL
    assert by_name["product"] == PartitionType.PHYSICAL


def test_classify_partitions_uses_fallback_when_dynamic_info_empty() -> None:
    empty_dyn = DynamicPartitionInfo(partition_list=[])
    raw = [
        ("boot", 100_000_000),
        ("init_boot", 8_388_608),
        ("vbmeta", 8192),
        ("system", 3_000_000_000),
        ("system_ext", 500_000_000),
        ("product", 2_000_000_000),
        ("vendor", 1_000_000_000),
        ("odm", 200_000_000),
        ("mi_ext", 150_000_000),
        ("system_dlkm", 40_000_000),
        ("vendor_dlkm", 60_000_000),
        ("odm_dlkm", 20_000_000),
        ("my_product", 300_000_000),
    ]
    parts, used_fallback = classify_partitions(raw, empty_dyn)
    assert used_fallback is True
    by_name = {p.name: p.partition_type for p in parts}
    assert by_name["boot"] == PartitionType.PHYSICAL
    assert by_name["init_boot"] == PartitionType.PHYSICAL
    assert by_name["vbmeta"] == PartitionType.PHYSICAL
    for logical_name in (
        "system",
        "system_ext",
        "product",
        "vendor",
        "odm",
        "mi_ext",
        "system_dlkm",
        "vendor_dlkm",
        "odm_dlkm",
        "my_product",
    ):
        assert by_name[logical_name] == PartitionType.LOGICAL


def test_parse_payload_dumper_list_output_formats() -> None:
    comma_output = """
    Payload Version: 2
    Payload Manifest Length: 190342
    Found partitions:
    boot (100 MB), dtbo (25 MB), init_boot (8.4 MB), system (3.2 GB), vbmeta (8.2 KB)
    """
    parsed = parse_payload_dumper_list_output(comma_output)
    names = [n for n, _ in parsed]
    assert names == ["boot", "dtbo", "init_boot", "system", "vbmeta"]
    assert parsed[0][1] == 100_000_000
    assert parsed[3][1] == 3_200_000_000

    multiline_output = """
    \x1b[32mboot\x1b[0m: 104857600
    vendor: 1.5 GiB
    odm    209715200
    """
    parsed2 = parse_payload_dumper_list_output(multiline_output)
    assert dict(parsed2) == {
        "boot": 104857600,
        "vendor": int(1.5 * 1024**3),
        "odm": 209715200,
    }


def test_extract_metadata_summary_hyperos() -> None:
    raw = """
    ota-type=AB
    pre-device=corot,corot_global
    post-build=Xiaomi/corot_global/corot:14/UP1A.231005.007/OS1.0.12.0.UMLMIXM:user/release-keys
    post-build-incremental=OS1.0.12.0.UMLMIXM
    post-sdk-level=34
    post-security-patch-level=2025-02-01
    """
    meta = parse_key_value_text(raw)
    codename, allowed, ver, android_ver, sdk, patch = extract_metadata_summary(meta)
    assert codename == "corot"
    assert allowed == ["corot", "corot_global"]
    assert ver == "OS1.0.12.0.UMLMIXM"
    assert android_ver == "14"
    assert sdk == "34"
    assert patch == "2025-02-01"


def test_inspect_rom_zip_rejects_missing_payload_bin(tmp_path: Path) -> None:
    bad_zip = tmp_path / "legacy_non_ab.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("META-INF/com/android/metadata", "pre-device=sweet\n")
        zf.writestr("system.new.dat.br", b"dummy")

    with pytest.raises(InvalidRomError, match="payload.bin"):
        inspect_rom_zip(bad_zip, payload_dumper_exe=None)


def test_inspect_rom_zip_raises_missing_dumper_when_payload_present(tmp_path: Path) -> None:
    valid_zip = tmp_path / "hyperos_corot.zip"
    with zipfile.ZipFile(valid_zip, "w") as zf:
        zf.writestr("payload.bin", b"CrAU" + b"\x00" * 32)
        zf.writestr("META-INF/com/android/metadata", "pre-device=corot\n")

    with pytest.raises(MissingDumperError):
        inspect_rom_zip(valid_zip, payload_dumper_exe=None)
