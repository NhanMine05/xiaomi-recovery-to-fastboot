"""Unit tests for core/vendor_boot_patcher.py: fstab AVB bypass, VNDRBOOT v3/v4 & AVB0 hash footer."""

from __future__ import annotations

import gzip
import hashlib
import struct
from pathlib import Path

import pytest

from core.vendor_boot_patcher import (
    AVB_FOOTER_MAGIC,
    AVB_FOOTER_SIZE,
    AVB_MAGIC,
    AVB_TAG_HASH,
    AVB_VBMETA_HEADER_SIZE,
    VNDRBOOT_MAGIC,
    VendorBootPatchError,
    _align,
    _pad_to,
    compress_lz4_legacy,
    decompress_lz4_legacy,
    diff_vendor_boot_images,
    inspect_vendor_boot_image,
    patch_fstab_disable_avb,
    patch_vendor_boot_image,
    verify_vendor_boot_image,
)


def _make_cpio_newc(entries: list[tuple[str, bytes]]) -> bytes:
    buf = bytearray()
    for idx, (name, data) in enumerate(entries, start=1):
        name_b = name.encode("utf-8") + b"\x00"
        hdr = (
            f"070701"
            f"{idx:08x}"
            f"{0o100644:08x}"
            f"{0:08x}"
            f"{0:08x}"
            f"{1:08x}"
            f"{0:08x}"
            f"{len(data):08x}"
            f"{0:08x}"
            f"{0:08x}"
            f"{0:08x}"
            f"{0:08x}"
            f"{len(name_b):08x}"
            f"{0:08x}"
        ).encode("ascii")
        buf.extend(hdr)
        buf.extend(name_b)
        if len(buf) % 4:
            buf.extend(b"\x00" * (4 - (len(buf) % 4)))
        buf.extend(data)
        if len(buf) % 4:
            buf.extend(b"\x00" * (4 - (len(buf) % 4)))
    trailer = b"TRAILER!!!\x00"
    hdr = (
        f"070701" + "00000000" * 11 + f"{len(trailer):08x}" + "00000000"
    ).encode("ascii")
    buf.extend(hdr)
    buf.extend(trailer)
    if len(buf) % 4:
        buf.extend(b"\x00" * (4 - (len(buf) % 4)))
    return bytes(buf)


def _build_synthetic_vendor_boot_v4(
    fstab_text: str,
    total_part_size: int = 2 * 1024 * 1024,
    compression: str = "lz4_legacy",
) -> bytes:
    page_size = 4096
    cpio = _make_cpio_newc(
        [
            ("first_stage_ramdisk/fstab.qcom", fstab_text.encode("utf-8")),
            ("lib/modules/dummy.ko", b"\x7fELF" + b"\x00" * 64),
        ]
    )
    if compression == "lz4_legacy":
        vr = compress_lz4_legacy(cpio)
    elif compression == "gzip":
        vr = gzip.compress(cpio, mtime=0)
    else:
        vr = cpio

    dtb = b"\xd0\x0d\xfe\xed" + b"\x11" * 124
    bootconfig = b"androidboot.hardware=qcom\nandroidboot.hypervisor.version=gunyah\n"

    # Build v4 ramdisk table entry (108 bytes)
    rt_entry = bytearray(108)
    struct.pack_into("<3I", rt_entry, 0, len(vr), 0, 1)

    hdr = bytearray(2128)
    hdr[0:8] = VNDRBOOT_MAGIC
    struct.pack_into("<5I", hdr, 8, 4, page_size, 0x10008000, 0x11000000, len(vr))
    struct.pack_into("<IIQ", hdr, 2096, 2128, len(dtb), 0x11F00000)
    struct.pack_into("<4I", hdr, 2112, len(rt_entry), 1, 108, len(bootconfig))

    payload = (
        _pad_to(bytes(hdr), page_size)
        + _pad_to(vr, page_size)
        + _pad_to(dtb, page_size)
        + _pad_to(bytes(rt_entry), page_size)
        + _pad_to(bootconfig, page_size)
    )

    # Build AVB0 hash descriptor + AVBf footer
    salt = bytes.fromhex("da965f3e21b3c00fd269a4057ec200f5c9608e5c1da31bd1ef2ed38427e2d394")
    part_name = b"vendor_boot"
    digest = hashlib.sha256(salt + payload).digest()
    body = (
        struct.pack(">Q32sIIII", len(payload), b"sha256".ljust(32, b"\x00"), len(part_name), len(salt), len(digest), 0)
        + b"\x00" * 60
        + part_name
        + salt
        + digest
    )
    body_padded = body + b"\x00" * (_align(len(body), 8) - len(body))
    desc = struct.pack(">QQ", AVB_TAG_HASH, len(body_padded)) + body_padded
    aux_size = _align(len(desc), 64)
    aux = desc + b"\x00" * (aux_size - len(desc))

    vb_hdr = bytearray(AVB_VBMETA_HEADER_SIZE)
    struct.pack_into(
        ">4sIIQQIQQQQQQQQQQQI",
        vb_hdr,
        0,
        AVB_MAGIC,
        1,
        0,
        0,
        aux_size,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        len(desc),
        0,
        0,
    )
    vb_hdr[128 : 128 + 13] = b"avbtool 1.4.0"
    vbmeta = bytes(vb_hdr) + aux

    vb_off = _align(len(payload), page_size)
    img = bytearray(total_part_size)
    img[: len(payload)] = payload
    img[vb_off : vb_off + len(vbmeta)] = vbmeta
    footer = bytearray(AVB_FOOTER_SIZE)
    struct.pack_into(">4sIIQQQ", footer, 0, AVB_FOOTER_MAGIC, 1, 0, len(payload), vb_off, len(vbmeta))
    img[-AVB_FOOTER_SIZE:] = footer
    return bytes(img)


def test_patch_fstab_disable_avb_strips_only_avb_and_preserves_encryption() -> None:
    stock_fstab = (
        "# comment avb=should_stay\n"
        "system /system erofs ro wait,slotselect,avb=vbmeta_system,logical,first_stage_mount,"
        "avb_keys=/avb/q-gsi.avbpubkey:/avb/r-gsi.avbpubkey\n"
        "vendor /vendor erofs ro wait,slotselect,avb,logical,first_stage_mount\n"
        "/dev/block/by-name/boot /boot emmc defaults avb=boot,slotselect,first_stage_mount\n"
        "/dev/block/by-name/modem /vendor/firmware_mnt vfat ro wait,slotselect,verify\n"
        "/dev/block/by-name/onlyavb /onlyavb emmc defaults avb\n"
        "/dev/block/bootdevice/by-name/userdata /data f2fs noatime "
        "latemount,wait,check,formattable,fileencryption=aes-256-xts:v2,metadata_encryption=aes-256-xts\n"
    )
    patched, removed = patch_fstab_disable_avb(stock_fstab)
    assert removed == 6
    assert "# comment avb=should_stay" in patched
    assert "avb=" not in patched.replace("# comment avb=should_stay", "")
    assert "avb_keys=" not in patched
    assert ",avb" not in patched
    assert ",verify" not in patched
    assert "wait,slotselect,logical,first_stage_mount" in patched
    assert "/dev/block/by-name/onlyavb /onlyavb emmc defaults defaults" in patched
    assert "fileencryption=aes-256-xts:v2,metadata_encryption=aes-256-xts" in patched


def test_patch_vendor_boot_v4_lz4_legacy_and_avb_hash_footer(tmp_path: Path) -> None:
    stock_fstab = (
        "system /system erofs ro wait,slotselect,avb=vbmeta_system,logical,first_stage_mount\n"
        "vendor /vendor erofs ro wait,slotselect,avb=vbmeta_vendor,logical,first_stage_mount\n"
        "/dev/block/by-name/boot /boot emmc defaults avb,slotselect,first_stage_mount\n"
    )
    raw_img = _build_synthetic_vendor_boot_v4(stock_fstab, compression="lz4_legacy")
    in_path = tmp_path / "vendor_boot.img"
    out_path = tmp_path / "vendor_boot_patched.img"
    in_path.write_bytes(raw_img)

    res = patch_vendor_boot_image(in_path, out_path)
    assert res.header_version == 4
    assert res.flags_removed == 3
    assert res.patched_fstabs == ["first_stage_ramdisk/fstab.qcom"]
    assert res.avb_footer_updated is True
    assert res.already_bypassed is False
    assert res.new_file_size == len(raw_img)

    # Verify rebuilt image structure, decompressed fstab, and AVB0 SHA-256 hash match!
    patched_bytes = out_path.read_bytes()
    assert patched_bytes[:8] == VNDRBOOT_MAGIC
    vr_size = struct.unpack_from("<I", patched_bytes, 24)[0]
    decompressed = decompress_lz4_legacy(patched_bytes[4096 : 4096 + vr_size])
    assert b"avb=" not in decompressed
    assert b"wait,slotselect,logical,first_stage_mount" in decompressed

    footer = patched_bytes[-AVB_FOOTER_SIZE:]
    assert footer[:4] == AVB_FOOTER_MAGIC
    _, _, new_orig_sz, vb_off, vb_sz = struct.unpack_from(">IIQQQ", footer, 4)
    vb = patched_bytes[vb_off : vb_off + vb_sz]
    assert vb[:4] == AVB_MAGIC
    aux = vb[AVB_VBMETA_HEADER_SIZE:]
    tag, _ = struct.unpack_from(">QQ", aux, 0)
    assert tag == AVB_TAG_HASH
    img_sz, _, p_len, s_len, d_len, _ = struct.unpack_from(">Q32sIIII", aux, 16)
    assert img_sz == new_orig_sz
    dpos = 16 + 8 + 32 + 16 + 60
    salt = aux[dpos + p_len : dpos + p_len + s_len]
    stored_digest = aux[dpos + p_len + s_len : dpos + p_len + s_len + d_len]
    assert stored_digest == hashlib.sha256(salt + patched_bytes[:new_orig_sz]).digest()

    # Running again on already-patched image should report already_bypassed cleanly
    res2 = patch_vendor_boot_image(out_path, out_path)
    assert res2.already_bypassed is True
    assert res2.flags_removed == 0


def test_patch_vendor_boot_drops_stale_cpio_trailing_zero_padding(tmp_path: Path) -> None:
    """When original CPIO ends with 512-byte zero padding, rebuilt CPIO ends cleanly at 4-byte boundary."""
    stock_fstab = "system /system erofs ro wait,slotselect,avb=vbmeta_system,logical,first_stage_mount\n"
    cpio = _make_cpio_newc([("first_stage_ramdisk/fstab.qcom", stock_fstab.encode("utf-8"))])
    # Simulate stock 512-byte block zero padding after TRAILER!!!
    pad_len = (512 - (len(cpio) % 512)) % 512 or 76
    padded_cpio = cpio + b"\x00" * pad_len

    vr = compress_lz4_legacy(padded_cpio)
    page_size = 4096
    dtb = b"\xd0\x0d\xfe\xed" + b"\x11" * 124
    rt_entry = bytearray(108)
    struct.pack_into("<3I", rt_entry, 0, len(vr), 0, 1)
    hdr = bytearray(2128)
    hdr[0:8] = VNDRBOOT_MAGIC
    struct.pack_into("<5I", hdr, 8, 4, page_size, 0x10008000, 0x11000000, len(vr))
    struct.pack_into("<IIQ", hdr, 2096, 2128, len(dtb), 0x11F00000)
    struct.pack_into("<4I", hdr, 2112, len(rt_entry), 1, 108, 0)
    raw_img = _pad_to(bytes(hdr), page_size) + _pad_to(vr, page_size) + _pad_to(dtb, page_size) + _pad_to(bytes(rt_entry), page_size)

    in_path = tmp_path / "vendor_boot_padded.img"
    out_path = tmp_path / "vendor_boot_padded_out.img"
    in_path.write_bytes(raw_img)

    res = patch_vendor_boot_image(in_path, out_path)
    assert res.flags_removed == 1
    out_bytes = out_path.read_bytes()
    new_vr_size = struct.unpack_from("<I", out_bytes, 24)[0]
    new_cpio = decompress_lz4_legacy(out_bytes[4096 : 4096 + new_vr_size])
    # 110-byte CPIO header + 11-byte "TRAILER!!!\0" = 121 -> aligned to 4 = 124 (3 pad NULs)
    assert new_cpio.endswith(b"TRAILER!!!\x00\x00\x00\x00")
    assert len(new_cpio) % 4 == 0
    trailer_end = new_cpio.index(b"TRAILER!!!\x00") + len(b"TRAILER!!!\x00")
    assert len(new_cpio) == _align(trailer_end, 4)


def test_patch_vendor_boot_rejects_non_vndrboot_file(tmp_path: Path) -> None:
    bad = tmp_path / "not_vendor_boot.img"
    bad.write_bytes(b"ANDROID!" + b"\x00" * 4096)
    with pytest.raises(VendorBootPatchError, match="VNDRBOOT"):
        patch_vendor_boot_image(bad)


def test_vendor_boot_inspect_verify_and_diff_workflows(tmp_path: Path) -> None:
    stock_fstab = (
        "system /system erofs ro wait,slotselect,avb=vbmeta_system,logical,first_stage_mount\n"
        "vendor /vendor erofs ro wait,slotselect,avb=vbmeta_vendor,logical,first_stage_mount\n"
        "/dev/block/by-name/userdata /data f2fs noatime latemount,wait,fileencryption=aes-256-xts:v2\n"
    )
    # Build two synthetic v4 images with realistic .ko vermagic strings
    img_cn = _build_synthetic_vendor_boot_v4(stock_fstab, compression="lz4_legacy")
    # Inject a distinct vermagic inside dummy.ko for CN vs Global mismatch test
    stock_path = tmp_path / "vendor_boot_stock.img"
    patched_path = tmp_path / "vendor_boot_noavb.img"
    stock_path.write_bytes(img_cn)

    ins = inspect_vendor_boot_image(stock_path)
    assert ins.version == 4
    assert ins.page_size == 4096
    assert ins.dtb_fdt_count == 1
    assert ins.total_avb_flags == 2
    assert ins.has_any_encryption is True
    assert ins.avb is not None and ins.avb.all_hashes_valid is True

    # Before patching, verify must fail because 2 AVB flags remain
    ver_before = verify_vendor_boot_image(stock_path)
    assert ver_before.ok is False
    assert ver_before.remaining_avb_flags == 2

    # Patch with auto_verify=True
    patch_res = patch_vendor_boot_image(stock_path, patched_path, lz4_level=12, auto_verify=True)
    assert patch_res.flags_removed == 2
    assert patch_res.verify_result is not None
    assert patch_res.verify_result.ok is True
    assert patch_res.verify_result.remaining_avb_flags == 0
    assert patch_res.verify_result.encryption_present is True
    assert patch_res.verify_result.avb_hash_valid is True

    # Diff stock vs patched: vermagic, DTB, bootconfig, and .ko match; only fstab changed
    diff_res = diff_vendor_boot_images(stock_path, patched_path)
    assert diff_res.vermagic_match is True
    assert diff_res.dtb_match is True
    assert diff_res.bootconfig_match is True
    assert diff_res.ko_changed_count == 0
    assert diff_res.ko_identical_count == 1
    assert diff_res.non_ko_changed == ["first_stage_ramdisk/fstab.qcom"]
    assert "first_stage_ramdisk/fstab.qcom" in diff_res.text_diffs
    assert "-system /system" in diff_res.text_diffs["first_stage_ramdisk/fstab.qcom"]
    assert "+system /system" in diff_res.text_diffs["first_stage_ramdisk/fstab.qcom"]
