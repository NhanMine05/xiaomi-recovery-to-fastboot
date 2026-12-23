"""Unit tests for the complete K100ProMax_Tool_1.31_VI integration."""

from __future__ import annotations

from pathlib import Path

from core.k100_toolkit import (
    DEFAULT_K100_ROOT,
    PAYLOAD_SPECS,
    UnlockProfile,
    UnlockProfileStore,
    check_payload_integrity,
    classify_gate_error,
    get_default_k100_root,
    get_k100_work_dir,
    get_root_mode,
    is_dangerous_manual_command,
    normalize_k100_root,
    parse_codename_from_props,
    parse_version_from_incremental,
    select_64560_payload,
    select_98260_payload,
    set_root_mode,
)


def test_select_payload_mapping_matches_bat() -> None:
    assert select_98260_payload("athens", "306") == "timer_athens307"
    assert select_98260_payload("athens", "307") == "timer_athens307"
    assert select_98260_payload("songyuan", "308") == "timer_athens307"
    assert select_98260_payload("songyuan", "310") == "timer_songyuan310"
    assert select_98260_payload("athens", "407") == "timer_songyuan409"
    assert select_98260_payload("songyuan", "409") == "timer_songyuan409"
    assert select_98260_payload("songyuan", "408") == "timer_songyuan"
    assert select_98260_payload("athens", "404") == "timer_songyuan"

    assert select_64560_payload("405") == "elf_405.bin"
    assert select_64560_payload("404") == "elf_404.bin"
    assert select_64560_payload("306") == "elf_306.bin"


def test_version_and_codename_parsers() -> None:
    assert parse_version_from_incremental("OS3.0.307.0.WNACNXM") == "307"
    assert parse_version_from_incremental("OS4.0.9.0.WGNCNXM") == "409"
    assert parse_version_from_incremental("310.0.WGNCNXM") == "310"
    assert parse_version_from_incremental("OS3.0.301.0.WNACNXM") == ""

    assert parse_codename_from_props("athens", "", "", "") == "athens"
    assert parse_codename_from_props("", "songyuan", "", "") == "songyuan"
    assert parse_codename_from_props("", "", "", "Redmi K100 Pro Max") == "songyuan"
    assert parse_codename_from_props("", "", "", "Redmi K100 Pro") == "athens"


def test_gate_error_and_dangerous_cmd_detection() -> None:
    assert "TARGET_PROFILE_GATE_FAIL" in classify_gate_error("err: TARGET_PROFILE_GATE_FAIL xxx")
    assert classify_gate_error("all good") == ""

    assert is_dangerous_manual_command("fastboot flash abl_a abl.img") is True
    assert is_dangerous_manual_command("fastboot erase efisp") is True
    assert is_dangerous_manual_command("fastboot oem lock") is True
    assert is_dangerous_manual_command("fastboot getvar unlocked") is False


def test_unlock_profile_store_crud_and_root_mode(tmp_path: Path) -> None:
    store = UnlockProfileStore(path=tmp_path / "unlock_profiles.json")
    assert store.get("athens") is not None
    assert store.get("songyuan") is not None

    custom = UnlockProfile(codename="myron", display_name="Test Myron", versions=["101", "102"])
    store.upsert(custom)
    reloaded = UnlockProfileStore(path=tmp_path / "unlock_profiles.json")
    assert reloaded.get("myron") is not None
    assert reloaded.get("myron").versions == ["101", "102"]

    assert reloaded.remove("myron") is True
    assert reloaded.get("myron") is None

    assert get_root_mode(tmp_path) == "98260"
    set_root_mode(tmp_path, "64560")
    assert get_root_mode(tmp_path) == "64560"
    assert normalize_k100_root(DEFAULT_K100_ROOT / "bin") == DEFAULT_K100_ROOT


def test_real_k100_payload_sha256_integrity() -> None:
    bundled = get_default_k100_root()
    assert bundled.is_dir(), f"Missing bundled K100 dir: {bundled}"
    assert "vendor" in str(bundled) and "k100pm" in str(bundled)
    work_dir = get_k100_work_dir(bundled)
    assert work_dir != bundled
    for name in PAYLOAD_SPECS:
        p = (bundled / "bin" / "p98260" / name) if name.startswith("timer_") else (bundled / "bin" / name)
        ok, msg = check_payload_integrity(p)
        assert ok, msg
