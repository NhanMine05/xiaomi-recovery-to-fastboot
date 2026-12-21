"""Android vendor_boot.img (v3/v4) AVB/dm-verity fstab bypass patcher with AVB0 hash footer update.

Workflow:
1. Parse VNDRBOOT v3 or v4 header, ramdisk(s), DTB, v4 ramdisk table, bootconfig, and AVBf/AVB0 footer.
2. Decompress each ramdisk entry (LZ4 Legacy 0x184C2102, LZ4 Frame 0x184D2204, GZIP 0x1F8B, or raw CPIO).
3. Patch every `fstab*` entry inside the CPIO archive by removing AVB/dm-verity flags
   (`avb`, `avb=...`, `avb_keys=...`, `verify`, `verify=...`, `verifyatboot`) while preserving
   encryption (`fileencryption=...`, `metadata_encryption=...`), mount options, and all other entries.
4. Recompress modified ramdisk(s) in their exact original format, rebuild VNDRBOOT header & v4 ramdisk table.
5. Recalculate the unsigned AVB0 SHA-256/SHA-1 hash descriptor + AVBf footer and pad back to exact image size.
"""

from __future__ import annotations

import gzip
import hashlib
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal


VNDRBOOT_MAGIC = b"VNDRBOOT"
AVB_MAGIC = b"AVB0"
AVB_FOOTER_MAGIC = b"AVBf"
AVB_FOOTER_SIZE = 64
AVB_VBMETA_HEADER_SIZE = 256
AVB_TAG_HASH = 2

LZ4_LEGACY_MAGIC = b"\x02\x21\x4c\x18"
LZ4_FRAME_MAGIC = b"\x04\x22\x4d\x18"
GZIP_MAGIC = b"\x1f\x8b"
LZ4_LEGACY_BLOCK_SIZE = 8 * 1024 * 1024  # 8 MiB standard Linux kernel legacy LZ4 chunk

CPIO_MAGICS = (b"070701", b"070702")

# Matches leading whitespace + first 4 columns + whitespace + 5th column (fs_mgr_flags)
FSTAB_LINE_RE = re.compile(r"^(\s*\S+\s+\S+\s+\S+\s+\S+\s+)(\S+)(.*)$")


class VendorBootPatchError(RuntimeError):
    """Raised when vendor_boot.img cannot be parsed or patched safely."""


@dataclass
class VendorBootPatchResult:
    output_path: Path
    header_version: int
    patched_fstabs: List[str] = field(default_factory=list)
    flags_removed: int = 0
    avb_footer_updated: bool = False
    already_bypassed: bool = False
    original_file_size: int = 0
    new_file_size: int = 0


def _align(value: int, page_size: int) -> int:
    if page_size <= 1:
        return value
    return ((value + page_size - 1) // page_size) * page_size


def _pad_to(data: bytes, page_size: int) -> bytes:
    aligned = _align(len(data), page_size)
    if aligned == len(data):
        return data
    return data + b"\x00" * (aligned - len(data))


def _is_avb_or_verity_flag(flag: str) -> bool:
    low = flag.strip().lower()
    if not low:
        return False
    return (
        low == "avb"
        or low.startswith("avb=")
        or low.startswith("avb_keys=")
        or low == "verify"
        or low.startswith("verify=")
        or low == "verifyatboot"
    )


def patch_fstab_disable_avb(text: str) -> Tuple[str, int]:
    """Remove AVB and dm-verity flags from fs_mgr_flags (column 5) of an Android fstab file.

    Preserves all other mount options, fileencryption/metadata_encryption flags, comments, and layout.
    Returns (patched_text, number_of_removed_flags).
    """
    removed_count = 0
    out_lines: List[str] = []

    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            out_lines.append(line)
            continue

        # Separate trailing newline cleanly
        eol = ""
        body = line
        if body.endswith("\r\n"):
            eol = "\r\n"
            body = body[:-2]
        elif body.endswith("\n"):
            eol = "\n"
            body = body[:-1]

        match = FSTAB_LINE_RE.match(body)
        if not match:
            out_lines.append(line)
            continue

        prefix, fs_mgr_flags, suffix = match.group(1), match.group(2), match.group(3)
        flags = fs_mgr_flags.split(",")
        kept: List[str] = []
        line_removed = 0
        for flag in flags:
            if _is_avb_or_verity_flag(flag):
                line_removed += 1
            else:
                kept.append(flag)

        if line_removed > 0:
            removed_count += line_removed
            new_flags = ",".join(kept) if kept else "defaults"
            out_lines.append(f"{prefix}{new_flags}{suffix}{eol}")
        else:
            out_lines.append(line)

    return "".join(out_lines), removed_count


# ================= COMPRESSION HELPERS =================
def _decompress_lz4_block_pure(src: bytes) -> bytes:
    out = bytearray()
    i = 0
    n = len(src)
    while i < n:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while i < n:
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        out.extend(src[i : i + lit_len])
        i += lit_len
        if i >= n:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            raise VendorBootPatchError("Corrupt LZ4 block offset while decompressing vendor_boot.")
        match_len = (token & 0x0F) + 4
        if (token & 0x0F) == 15:
            while i < n:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        pos = len(out) - offset
        for _ in range(match_len):
            out.append(out[pos])
            pos += 1
    return bytes(out)


def decompress_lz4_legacy(data: bytes) -> bytes:
    """Decompress a Linux kernel LZ4 legacy stream (magic 0x184C2102)."""
    try:
        import lz4.block  # type: ignore[import-untyped]
    except ImportError:
        lz4 = None  # type: ignore[assignment]
    else:
        lz4 = lz4.block

    out = bytearray()
    i = 0
    n = len(data)
    while i + 4 <= n:
        if data[i : i + 4] == LZ4_LEGACY_MAGIC:
            i += 4
            while i + 4 <= n:
                if data[i : i + 4] == LZ4_LEGACY_MAGIC:
                    break
                blk_sz = struct.unpack_from("<I", data, i)[0]
                if blk_sz == 0 or i + 4 + blk_sz > n:
                    break
                i += 4
                blk = data[i : i + blk_sz]
                i += blk_sz
                if lz4 is not None:
                    out.extend(lz4.decompress(blk, uncompressed_size=LZ4_LEGACY_BLOCK_SIZE))
                else:
                    out.extend(_decompress_lz4_block_pure(blk))
        else:
            break
    return bytes(out)


def compress_lz4_legacy(data: bytes, compression: int = 12) -> bytes:
    """Compress raw CPIO bytes into a Linux kernel LZ4 legacy stream (8 MiB blocks, HC level 12)."""
    try:
        import lz4.block  # type: ignore[import-untyped]
    except ImportError as exc:
        raise VendorBootPatchError(
            "Python package 'lz4' is required to recompress LZ4 vendor_boot ramdisks. "
            "Run: pip install lz4"
        ) from exc

    out = bytearray(LZ4_LEGACY_MAGIC)
    for start in range(0, len(data), LZ4_LEGACY_BLOCK_SIZE):
        chunk = data[start : start + LZ4_LEGACY_BLOCK_SIZE]
        comp = lz4.block.compress(
            chunk,
            mode="high_compression",
            compression=compression,
            store_size=False,
        )
        out.extend(struct.pack("<I", len(comp)))
        out.extend(comp)
    return bytes(out)


def _detect_and_decompress_ramdisk(blob: bytes) -> Tuple[str, bytes]:
    if blob.startswith(LZ4_LEGACY_MAGIC):
        return "lz4_legacy", decompress_lz4_legacy(blob)
    if blob.startswith(LZ4_FRAME_MAGIC):
        try:
            import lz4.frame  # type: ignore[import-untyped]
        except ImportError as exc:
            raise VendorBootPatchError("Python package 'lz4' is required for LZ4 frame ramdisks.") from exc
        return "lz4_frame", lz4.frame.decompress(blob)
    if blob.startswith(GZIP_MAGIC):
        return "gzip", gzip.decompress(blob)
    if blob[:6] in CPIO_MAGICS:
        return "raw", blob
    return "unknown", blob


def _recompress_ramdisk(fmt: str, raw: bytes) -> bytes:
    if fmt == "lz4_legacy":
        return compress_lz4_legacy(raw)
    if fmt == "lz4_frame":
        import lz4.frame  # type: ignore[import-untyped]

        return lz4.frame.compress(raw)
    if fmt == "gzip":
        return gzip.compress(raw, compresslevel=6, mtime=0)
    return raw


# ================= CPIO NEWC PARSER / REBUILDER =================
def _patch_cpio_fstabs(cpio_data: bytes) -> Tuple[bytes, List[str], int]:
    """Iterate through a CPIO newc archive and patch all `fstab*` entries in place."""
    if len(cpio_data) < 110 or cpio_data[:6] not in CPIO_MAGICS:
        return cpio_data, [], 0

    out = bytearray()
    patched_files: List[str] = []
    total_removed = 0
    i = 0
    n = len(cpio_data)

    while i + 110 <= n and cpio_data[i : i + 6] in CPIO_MAGICS:
        hdr = cpio_data[i : i + 110]
        filesize = int(hdr[54:62], 16)
        namesize = int(hdr[94:102], 16)
        name_end = i + 110 + namesize
        name_bytes = cpio_data[i + 110 : name_end]
        name = name_bytes.rstrip(b"\x00").decode("utf-8", errors="replace")

        data_start = _align(name_end, 4)
        data_end = data_start + filesize
        fdata = cpio_data[data_start:data_end]
        next_entry = _align(data_end, 4)

        base_name = Path(name).name.lower()
        is_fstab = base_name.startswith("fstab") and filesize > 0 and name != "TRAILER!!!"

        if is_fstab:
            text = fdata.decode("utf-8", errors="replace")
            patched_text, removed = patch_fstab_disable_avb(text)
            if removed > 0:
                new_fdata = patched_text.encode("utf-8")
                patched_files.append(name)
                total_removed += removed
                # Update filesize field (offset 54..62 in CPIO newc header) and clear check field if 070702
                new_hdr = bytearray(hdr)
                new_hdr[54:62] = f"{len(new_fdata):08x}".encode("ascii")
                if hdr[:6] == b"070702":
                    chksum = sum(new_fdata) & 0xFFFFFFFF
                    new_hdr[102:110] = f"{chksum:08x}".encode("ascii")
                out.extend(new_hdr)
                out.extend(name_bytes)
                if len(out) % 4:
                    out.extend(b"\x00" * (4 - (len(out) % 4)))
                out.extend(new_fdata)
                if len(out) % 4:
                    out.extend(b"\x00" * (4 - (len(out) % 4)))
            else:
                out.extend(cpio_data[i:next_entry])
        else:
            out.extend(cpio_data[i:next_entry])

        i = next_entry
        if name == "TRAILER!!!":
            # Drop stale trailing 512-byte zero padding after TRAILER!!! so the rebuilt
            # CPIO ends cleanly on a 4-byte boundary (matching reference noavb builds).
            # Only preserve trailing bytes if non-zero (e.g. concatenated CPIO archives).
            if i < n and any(cpio_data[i:]):
                out.extend(cpio_data[i:])
            break

    return bytes(out), patched_files, total_removed


# ================= AVB0 VBMETA & AVBf FOOTER UPDATER =================
def _rebuild_avb_hash_footer(
    original_data: bytes,
    new_payload: bytes,
    target_partition_size: int,
) -> Optional[bytes]:
    """If original_data ends with an AVBf footer + AVB0 VBMeta, rebuild it with updated SHA-256 hash.

    Returns the complete padded image with updated AVB0 + AVBf footer, or None if no AVBf footer existed.
    """
    if len(original_data) < AVB_FOOTER_SIZE:
        return None
    footer = original_data[-AVB_FOOTER_SIZE:]
    if footer[:4] != AVB_FOOTER_MAGIC:
        return None

    f_ver_maj, f_ver_min, _orig_img_size, old_vbmeta_off, old_vbmeta_size = struct.unpack_from(
        ">IIQQQ", footer, 4
    )
    if old_vbmeta_off + old_vbmeta_size > len(original_data) - AVB_FOOTER_SIZE:
        return None

    old_vb = original_data[old_vbmeta_off : old_vbmeta_off + old_vbmeta_size]
    if len(old_vb) < AVB_VBMETA_HEADER_SIZE or old_vb[:4] != AVB_MAGIC:
        return None

    (
        _magic,
        req_maj,
        req_min,
        auth_sz,
        aux_sz,
        _algo,
        _h_off,
        _h_sz,
        _s_off,
        _s_sz,
        _pk_off,
        _pk_sz,
        _pkm_off,
        _pkm_sz,
        desc_off,
        desc_sz,
        rollback_idx,
        flags,
    ) = struct.unpack_from(">4sIIQQIQQQQQQQQQQQI", old_vb, 0)

    old_aux = bytearray(old_vb[AVB_VBMETA_HEADER_SIZE + auth_sz : AVB_VBMETA_HEADER_SIZE + auth_sz + aux_sz])
    new_orig_size = len(new_payload)

    # Walk descriptors inside auxiliary data to update AvbHashDescriptor(s) in-place
    pos = desc_off
    desc_end = desc_off + desc_sz
    while pos + 16 <= desc_end and pos + 16 <= len(old_aux):
        tag, nbf = struct.unpack_from(">QQ", old_aux, pos)
        if tag == AVB_TAG_HASH and pos + 16 + 116 <= len(old_aux):
            _, hash_algo_raw, part_len, salt_len, dig_len, _hflags = struct.unpack_from(
                ">Q32sIIII", old_aux, pos + 16
            )
            algo_name = hash_algo_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").lower()
            data_pos = pos + 16 + 8 + 32 + 16 + 60  # skip reserved[60]
            salt_start = data_pos + part_len
            dig_start = salt_start + salt_len
            salt = bytes(old_aux[salt_start : salt_start + salt_len])

            if algo_name == "sha256":
                new_digest = hashlib.sha256(salt + new_payload).digest()
            elif algo_name == "sha1":
                new_digest = hashlib.sha1(salt + new_payload).digest()
            elif algo_name == "sha512":
                new_digest = hashlib.sha512(salt + new_payload).digest()
            else:
                raise VendorBootPatchError(f"Unsupported AVB hash algorithm in vendor_boot: {algo_name}")

            if len(new_digest) != dig_len:
                raise VendorBootPatchError(
                    f"AVB digest length mismatch ({len(new_digest)} != {dig_len})."
                )
            # Update image_size & digest inside AvbHashDescriptor
            struct.pack_into(">Q", old_aux, pos + 16, new_orig_size)
            old_aux[dig_start : dig_start + dig_len] = new_digest
        pos += 16 + nbf

    # Keep only descriptors block (drop any old RSA public key since algorithm_type=0 unsigned hash footer)
    new_desc_bytes = bytes(old_aux[desc_off : desc_off + desc_sz])
    new_aux_size = _align(len(new_desc_bytes), 64)
    new_aux = new_desc_bytes + b"\x00" * (new_aux_size - len(new_desc_bytes))

    # Build clean unsigned AVB0 VBMeta header (algo=0, auth_size=0, preserving release string & flags)
    new_vb_hdr = bytearray(old_vb[:AVB_VBMETA_HEADER_SIZE])
    struct.pack_into(
        ">4sIIQQIQQQQQQQQQQQI",
        new_vb_hdr,
        0,
        AVB_MAGIC,
        req_maj,
        req_min,
        0,  # authentication_data_block_size = 0 (unsigned hash footer)
        new_aux_size,
        0,  # algorithm_type = AVB_ALGORITHM_TYPE_NONE
        0,
        0,  # hash_offset, hash_size
        0,
        0,  # signature_offset, signature_size
        desc_sz,
        0,  # public_key_offset (= desc_sz, AOSP avbtool convention), public_key_size
        desc_sz,
        0,  # public_key_metadata_offset (= desc_sz), public_key_metadata_size
        0,  # descriptors_offset
        desc_sz,
        rollback_idx,
        flags,
    )
    new_vbmeta = bytes(new_vb_hdr) + new_aux

    vbmeta_offset = _align(new_orig_size, 4096)
    min_needed = vbmeta_offset + len(new_vbmeta) + AVB_FOOTER_SIZE
    final_size = max(target_partition_size, _align(min_needed, 4096))
    if target_partition_size > 0 and min_needed > target_partition_size:
        raise VendorBootPatchError(
            f"Patched vendor_boot ({min_needed:,} B) exceeds original partition size "
            f"({target_partition_size:,} B)."
        )

    out = bytearray(final_size)
    out[:new_orig_size] = new_payload
    out[vbmeta_offset : vbmeta_offset + len(new_vbmeta)] = new_vbmeta

    # Build updated 64-byte AVBf footer at end of image
    new_footer = bytearray(AVB_FOOTER_SIZE)
    struct.pack_into(
        ">4sIIQQQ",
        new_footer,
        0,
        AVB_FOOTER_MAGIC,
        f_ver_maj,
        f_ver_min,
        new_orig_size,
        vbmeta_offset,
        len(new_vbmeta),
    )
    out[-AVB_FOOTER_SIZE:] = new_footer
    return bytes(out)


# ================= MAIN PATCH ENTRY POINT =================
def patch_vendor_boot_image(
    input_path: Path,
    output_path: Optional[Path] = None,
    log_cb: Optional[Callable[[str, str], None]] = None,
) -> VendorBootPatchResult:
    """Patch a Xiaomi/Android vendor_boot.img (v3/v4) to disable AVB/dm-verity in fstab.*."""
    input_path = Path(input_path)
    out_path = Path(output_path) if output_path else input_path

    if not input_path.is_file():
        raise VendorBootPatchError(f"vendor_boot.img not found: {input_path}")

    data = input_path.read_bytes()
    orig_file_size = len(data)
    if orig_file_size < 2128 or data[:8] != VNDRBOOT_MAGIC:
        raise VendorBootPatchError(
            f"'{input_path.name}' is not a valid Android VNDRBOOT image (missing VNDRBOOT magic)."
        )

    header_version, page_size, _k_addr, _r_addr, vendor_ramdisk_size = struct.unpack_from(
        "<5I", data, 8
    )
    if header_version not in (3, 4):
        raise VendorBootPatchError(
            f"Unsupported vendor_boot header version {header_version} (supported: v3, v4)."
        )
    if page_size == 0 or (page_size & (page_size - 1)) != 0:
        raise VendorBootPatchError(f"Invalid vendor_boot page size: {page_size}")

    # Common v3/v4 fields after cmdline(2048) + tags_addr(4) + name(16) = offset 2096
    header_size, dtb_size, _dtb_addr = struct.unpack_from("<IIQ", data, 2096)

    off_vr = _align(header_size, page_size)
    off_dtb = off_vr + _align(vendor_ramdisk_size, page_size)
    if off_dtb + dtb_size > orig_file_size:
        raise VendorBootPatchError("Corrupt vendor_boot.img: section sizes exceed file length.")

    vr_blob = data[off_vr : off_vr + vendor_ramdisk_size]
    dtb_blob = data[off_dtb : off_dtb + dtb_size]

    rt_size = 0
    rt_num = 0
    rt_entry_size = 0
    bootconfig_size = 0
    rt_entries: List[bytearray] = []
    bootconfig_blob = b""

    if header_version >= 4:
        rt_size, rt_num, rt_entry_size, bootconfig_size = struct.unpack_from("<4I", data, 2112)
        off_rt = off_dtb + _align(dtb_size, page_size)
        off_bc = off_rt + _align(rt_size, page_size)
        if off_bc + bootconfig_size > orig_file_size:
            raise VendorBootPatchError("Corrupt vendor_boot v4: ramdisk table/bootconfig out of bounds.")
        rt_blob = data[off_rt : off_rt + rt_size]
        bootconfig_blob = data[off_bc : off_bc + bootconfig_size]
        if rt_num > 0 and rt_entry_size >= 12:
            for idx in range(rt_num):
                start = idx * rt_entry_size
                rt_entries.append(bytearray(rt_blob[start : start + rt_entry_size]))

    # Extract individual ramdisk slices (v4 multi-ramdisk aware; single slice for v3)
    ramdisk_slices: List[bytes] = []
    if header_version >= 4 and rt_entries:
        for entry in rt_entries:
            r_sz, r_off = struct.unpack_from("<2I", entry, 0)
            ramdisk_slices.append(vr_blob[r_off : r_off + r_sz])
    else:
        ramdisk_slices.append(vr_blob)

    new_slices: List[bytes] = []
    patched_fstabs: List[str] = []
    total_removed = 0

    for idx, slc in enumerate(ramdisk_slices):
        fmt, raw_cpio = _detect_and_decompress_ramdisk(slc)
        if fmt == "unknown" or raw_cpio[:6] not in CPIO_MAGICS:
            new_slices.append(slc)
            continue

        patched_cpio, files, removed = _patch_cpio_fstabs(raw_cpio)
        if removed > 0:
            if log_cb:
                log_cb(
                    "INFO",
                    f"vendor_boot ramdisk[{idx}] ({fmt}): stripped {removed} AVB flag(s) in {', '.join(files)}",
                )
            new_slices.append(_recompress_ramdisk(fmt, patched_cpio))
            patched_fstabs.extend(files)
            total_removed += removed
        else:
            new_slices.append(slc)

    if total_removed == 0:
        if out_path != input_path:
            out_path.write_bytes(data)
        if log_cb:
            log_cb(
                "INFO",
                f"vendor_boot.img (v{header_version}) already has no AVB/verity flags in fstab.",
            )
        return VendorBootPatchResult(
            output_path=out_path,
            header_version=header_version,
            patched_fstabs=[],
            flags_removed=0,
            avb_footer_updated=False,
            already_bypassed=True,
            original_file_size=orig_file_size,
            new_file_size=orig_file_size,
        )

    # Concatenate rebuilt ramdisk slices and update v4 ramdisk table entries
    new_vr_buf = bytearray()
    if header_version >= 4 and rt_entries:
        for entry, slc in zip(rt_entries, new_slices):
            new_off = len(new_vr_buf)
            new_sz = len(slc)
            struct.pack_into("<2I", entry, 0, new_sz, new_off)
            new_vr_buf.extend(slc)
    else:
        new_vr_buf.extend(new_slices[0])

    new_vr_bytes = bytes(new_vr_buf)
    new_hdr = bytearray(data[:header_size])
    struct.pack_into("<I", new_hdr, 24, len(new_vr_bytes))  # vendor_ramdisk_size at offset 24

    # Assemble core VNDRBOOT payload
    payload_parts = [
        _pad_to(bytes(new_hdr), page_size),
        _pad_to(new_vr_bytes, page_size),
        _pad_to(dtb_blob, page_size),
    ]
    if header_version >= 4:
        new_rt_bytes = b"".join(bytes(e) for e in rt_entries) if rt_entries else b""
        if rt_size > 0:
            payload_parts.append(_pad_to(new_rt_bytes, page_size))
        if bootconfig_size > 0:
            payload_parts.append(_pad_to(bootconfig_blob, page_size))

    new_payload = b"".join(payload_parts)

    # Rebuild AVB0 hash descriptor & AVBf footer if present in original image
    rebuilt_with_avb = _rebuild_avb_hash_footer(data, new_payload, orig_file_size)
    if rebuilt_with_avb is not None:
        final_bytes = rebuilt_with_avb
        avb_updated = True
    else:
        if len(new_payload) <= orig_file_size:
            final_bytes = new_payload + b"\x00" * (orig_file_size - len(new_payload))
        else:
            final_bytes = new_payload
        avb_updated = False

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_path.with_suffix(out_path.suffix + ".patching")
    tmp_out.write_bytes(final_bytes)
    tmp_out.replace(out_path)

    if log_cb:
        log_cb(
            "OK",
            f"Patched {out_path.name} (VNDRBOOT v{header_version}): removed {total_removed} AVB flag(s) "
            f"from {', '.join(patched_fstabs)}"
            + (" + updated AVB0 SHA-256 hash footer." if avb_updated else "."),
        )

    return VendorBootPatchResult(
        output_path=out_path,
        header_version=header_version,
        patched_fstabs=patched_fstabs,
        flags_removed=total_removed,
        avb_footer_updated=avb_updated,
        already_bypassed=False,
        original_file_size=orig_file_size,
        new_file_size=len(final_bytes),
    )


class VendorBootPatchWorker(QThread):
    """Non-blocking Qt worker for standalone vendor_boot.img AVB bypass patching."""

    log_message = Signal(str, str)
    finished_ok = Signal(object)  # VendorBootPatchResult
    failed = Signal(str)

    def __init__(self, input_path: Path, output_path: Path, parent=None) -> None:
        super().__init__(parent)
        self.input_path = Path(input_path)
        self.output_path = Path(output_path)

    def run(self) -> None:
        try:
            self.log_message.emit("INFO", f"Patching standalone vendor_boot: {self.input_path.name}...")
            res = patch_vendor_boot_image(
                self.input_path,
                self.output_path,
                log_cb=lambda lvl, msg: self.log_message.emit(lvl, msg),
            )
            self.finished_ok.emit(res)
        except Exception as exc:
            self.log_message.emit("ERROR", f"vendor_boot patch failed: {exc}")
            self.failed.emit(str(exc))
