"""Android vendor_boot.img (v3/v4) inspector, diff comparator, AVB/dm-verity fstab bypass patcher & verifier.

Implements the complete `/vendor-boot-noavb` workflow producing bit-for-bit parity with
reference Xiaomi HyperOS VNDRBOOT v3/v4 `vendor_boot_noavb.img` builds:
1. Inspect: parse VNDRBOOT v3/v4 header, cmdline, DTB (FDT count & SHA-256), bootconfig,
   kernel `.ko` vermagic, ramdisk compression & CPIO entries, `fstab*` AVB/encryption flags,
   and AVB0/AVBf descriptors + hash validity.
2. Patch: strip AVB/dm-verity flags (`avb`, `avb=...`, `avb_keys=...`, `verify`, `verify=...`,
   `verifyatboot`) from column 5 (`fs_mgr_flags`) of `fstab*` while preserving encryption
   (`fileencryption`, `metadata_encryption`), clean CPIO 4-byte boundary trailer, recompress
   LZ4 Legacy HC-12 (8 MiB blocks), and rebuild unsigned AOSP `avbtool 1.4.0` AVB0 hash footer.
3. Verify: confirm 0 AVB flags remain in `fstab*`, encryption flags intact, and AVB0 HASH valid.
4. Diff: compare two `vendor_boot.img` images (vermagic match/mismatch, DTB, bootconfig,
   `.ko` modules changed vs identical, non-`.ko` changed files, and unified `fstab*` text diff).
"""

from __future__ import annotations

import difflib
import gzip
import hashlib
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal


VNDRBOOT_MAGIC = b"VNDRBOOT"
AVB_MAGIC = b"AVB0"
AVB_FOOTER_MAGIC = b"AVBf"
AVB_FOOTER_SIZE = 64
AVB_VBMETA_HEADER_SIZE = 256
AVB_TAG_PROP = 0
AVB_TAG_HASH = 2

LZ4_LEGACY_MAGIC = b"\x02\x21\x4c\x18"
LZ4_FRAME_MAGIC = b"\x04\x22\x4d\x18"
GZIP_MAGIC = b"\x1f\x8b"
LZ4_LEGACY_BLOCK_SIZE = 8 * 1024 * 1024  # 8 MiB standard Linux kernel legacy LZ4 chunk

CPIO_MAGICS = (b"070701", b"070702")

# Matches leading whitespace + first 4 columns + whitespace + 5th column (fs_mgr_flags)
FSTAB_LINE_RE = re.compile(r"^(\s*\S+\s+\S+\s+\S+\s+\S+\s+)(\S+)(.*)$")


class VendorBootPatchError(RuntimeError):
    """Raised when vendor_boot.img cannot be parsed, verified, or patched safely."""


@dataclass
class VendorBootFstabInfo:
    path: str
    size: int
    avb_flag_count: int
    has_encryption: bool
    content: str = ""


@dataclass
class VendorBootRamdiskInfo:
    index: int
    fmt: str
    compressed_size: int
    cpio_size: int
    trailing_zeros: int
    entry_count: int
    fstabs: List[VendorBootFstabInfo] = field(default_factory=list)


@dataclass
class VendorBootAvbHashInfo:
    partition: str
    hash_alg: str
    image_size: int
    salt_hex: str
    digest_hex: str
    hash_valid: bool
    flags: int = 0


@dataclass
class VendorBootAvbInfo:
    footer_ver: str
    orig_image_size: int
    vbmeta_offset: int
    vbmeta_size: int
    alg_type: int
    flags: int
    rollback_index: int
    release: str
    pk_off: int
    pkm_off: int
    desc_sz: int
    hashes: List[VendorBootAvbHashInfo] = field(default_factory=list)
    props: Dict[str, str] = field(default_factory=dict)

    @property
    def all_hashes_valid(self) -> bool:
        return bool(self.hashes) and all(h.hash_valid for h in self.hashes)


@dataclass
class VendorBootInspectResult:
    path: Path
    total_size: int
    sha256: str
    version: int
    page_size: int
    header_size: int
    cmdline: str
    vermagic: str
    dtb_size: int
    dtb_fdt_count: int
    dtb_sha256: str
    bootconfig_size: int
    bootconfig_sha256: str
    ramdisks: List[VendorBootRamdiskInfo] = field(default_factory=list)
    avb: Optional[VendorBootAvbInfo] = None

    @property
    def total_avb_flags(self) -> int:
        return sum(f.avb_flag_count for rd in self.ramdisks for f in rd.fstabs)

    @property
    def all_fstabs(self) -> List[VendorBootFstabInfo]:
        return [f for rd in self.ramdisks for f in rd.fstabs]

    @property
    def has_any_encryption(self) -> bool:
        return any(f.has_encryption for f in self.all_fstabs)


@dataclass
class VendorBootVerifyResult:
    path: Path
    ok: bool
    version: int
    fstab_count: int
    remaining_avb_flags: int
    encryption_present: bool
    avb_present: bool
    avb_hash_valid: bool
    sha256: str
    errors: List[str] = field(default_factory=list)


@dataclass
class VendorBootDiffResult:
    path_a: Path
    path_b: Path
    cmdline_a: str
    cmdline_b: str
    vermagic_a: str
    vermagic_b: str
    vermagic_match: bool
    dtb_match: bool
    bootconfig_match: bool
    only_in_a: List[str] = field(default_factory=list)
    only_in_b: List[str] = field(default_factory=list)
    ko_changed_count: int = 0
    ko_identical_count: int = 0
    non_ko_changed: List[str] = field(default_factory=list)
    text_diffs: Dict[str, str] = field(default_factory=dict)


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
    old_ramdisk_size: int = 0
    new_ramdisk_size: int = 0
    sha256: str = ""
    verify_result: Optional[VendorBootVerifyResult] = None


def _align(value: int, page_size: int) -> int:
    if page_size <= 1:
        return value
    return ((value + page_size - 1) // page_size) * page_size


def _pad_to(data: bytes, page_size: int) -> bytes:
    aligned = _align(len(data), page_size)
    if aligned == len(data):
        return data
    return data + b"\x00" * (aligned - len(data))


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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

    level = max(1, min(12, int(compression)))
    out = bytearray(LZ4_LEGACY_MAGIC)
    for start in range(0, len(data), LZ4_LEGACY_BLOCK_SIZE):
        chunk = data[start : start + LZ4_LEGACY_BLOCK_SIZE]
        comp = lz4.block.compress(
            chunk,
            mode="high_compression",
            compression=level,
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


def _recompress_ramdisk(fmt: str, raw: bytes, lz4_level: int = 12) -> bytes:
    if fmt == "lz4_legacy":
        return compress_lz4_legacy(raw, compression=lz4_level)
    if fmt == "lz4_frame":
        import lz4.frame  # type: ignore[import-untyped]

        return lz4.frame.compress(raw)
    if fmt == "gzip":
        return gzip.compress(raw, compresslevel=6, mtime=0)
    return raw


# ================= CPIO NEWC PARSER / REBUILDER =================
def _parse_cpio_entries(cpio_data: bytes) -> Tuple[List[Dict[str, object]], int]:
    """Parse all entries from a CPIO newc/crc archive and return (entries, trailing_zeros)."""
    entries: List[Dict[str, object]] = []
    i = 0
    n = len(cpio_data)
    trailing_zeros = 0
    while i + 110 <= n and cpio_data[i : i + 6] in CPIO_MAGICS:
        hdr = cpio_data[i : i + 110]
        filesize = int(hdr[54:62], 16)
        namesize = int(hdr[94:102], 16)
        name_end = i + 110 + namesize
        name = cpio_data[i + 110 : name_end].rstrip(b"\x00").decode("utf-8", errors="replace")
        data_start = _align(name_end, 4)
        data_end = data_start + filesize
        fdata = cpio_data[data_start:data_end]
        next_entry = _align(data_end, 4)
        entries.append(
            {
                "name": name,
                "size": filesize,
                "content": fdata,
                "sha256": _sha256_hex(fdata),
            }
        )
        i = next_entry
        if name == "TRAILER!!!":
            if i < n and not any(cpio_data[i:]):
                trailing_zeros = n - i
            break
    return entries, trailing_zeros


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


# ================= AVB0 VBMETA & AVBf PARSER / UPDATER =================
def parse_avb_info(data: bytes) -> Optional[VendorBootAvbInfo]:
    """Parse AVBf footer and AVB0 VBMeta header/descriptors, verifying hash integrity."""
    if len(data) < AVB_FOOTER_SIZE:
        return None
    footer = data[-AVB_FOOTER_SIZE:]
    if footer[:4] != AVB_FOOTER_MAGIC:
        return None

    f_maj, f_min, orig_sz, vb_off, vb_sz = struct.unpack_from(">IIQQQ", footer, 4)
    if vb_off + vb_sz > len(data) - AVB_FOOTER_SIZE:
        return None
    vb = data[vb_off : vb_off + vb_sz]
    if len(vb) < AVB_VBMETA_HEADER_SIZE or vb[:4] != AVB_MAGIC:
        return None

    (
        _magic,
        _req_maj,
        _req_min,
        auth_sz,
        aux_sz,
        algo,
        _h_off,
        _h_sz,
        _s_off,
        _s_sz,
        pk_off,
        _pk_sz,
        pkm_off,
        _pkm_sz,
        desc_off,
        desc_sz,
        rollback_idx,
        flags,
    ) = struct.unpack_from(">4sIIQQIQQQQQQQQQQQI", vb, 0)
    release = vb[128:176].rstrip(b"\x00").decode("ascii", errors="replace")

    aux = vb[AVB_VBMETA_HEADER_SIZE + auth_sz : AVB_VBMETA_HEADER_SIZE + auth_sz + aux_sz]
    pos = desc_off
    desc_end = desc_off + desc_sz
    hashes: List[VendorBootAvbHashInfo] = []
    props: Dict[str, str] = {}

    while pos + 16 <= desc_end and pos + 16 <= len(aux):
        tag, nbf = struct.unpack_from(">QQ", aux, pos)
        body = aux[pos + 16 : pos + 16 + nbf]
        if tag == AVB_TAG_HASH and len(body) >= 116:
            img_sz, halgo_raw, plen, slen, dlen, hflags = struct.unpack_from(">Q32sIIII", body, 0)
            halgo = halgo_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").lower()
            off = 116
            pname = body[off : off + plen].decode("utf-8", errors="replace")
            off += plen
            salt = body[off : off + slen]
            off += slen
            digest = body[off : off + dlen]
            valid = False
            try:
                calc = hashlib.new(halgo, salt + data[:img_sz]).digest()
                valid = digest == calc
            except ValueError:
                valid = False
            hashes.append(
                VendorBootAvbHashInfo(
                    partition=pname,
                    hash_alg=halgo,
                    image_size=img_sz,
                    salt_hex=salt.hex(),
                    digest_hex=digest.hex(),
                    hash_valid=valid,
                    flags=hflags,
                )
            )
        elif tag == AVB_TAG_PROP and len(body) >= 16:
            ksz, vsz = struct.unpack_from(">QQ", body, 0)
            key = body[16 : 16 + ksz].decode("utf-8", errors="replace")
            val = body[16 + ksz + 1 : 16 + ksz + 1 + vsz].decode("utf-8", errors="replace")
            props[key] = val
        pos += 16 + nbf

    return VendorBootAvbInfo(
        footer_ver=f"{f_maj}.{f_min}",
        orig_image_size=orig_sz,
        vbmeta_offset=vb_off,
        vbmeta_size=vb_sz,
        alg_type=algo,
        flags=flags,
        rollback_index=rollback_idx,
        release=release,
        pk_off=pk_off,
        pkm_off=pkm_off,
        desc_sz=desc_sz,
        hashes=hashes,
        props=props,
    )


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


# ================= INTERNAL PARSER FOR INSPECT / DIFF / VERIFY =================
def _parse_vendor_boot_raw(path: Path) -> Dict[str, object]:
    path = Path(path)
    if not path.is_file():
        raise VendorBootPatchError(f"vendor_boot.img not found: {path}")
    data = path.read_bytes()
    orig_file_size = len(data)
    if orig_file_size < 2128 or data[:8] != VNDRBOOT_MAGIC:
        raise VendorBootPatchError(
            f"'{path.name}' is not a valid Android VNDRBOOT image (missing VNDRBOOT magic)."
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

    cmdline = data[28 : 28 + 2048].rstrip(b"\x00").decode("ascii", errors="replace")
    header_size, dtb_size, _dtb_addr = struct.unpack_from("<IIQ", data, 2096)

    off_vr = _align(header_size, page_size)
    off_dtb = off_vr + _align(vendor_ramdisk_size, page_size)
    if off_dtb + dtb_size > orig_file_size:
        raise VendorBootPatchError("Corrupt vendor_boot.img: section sizes exceed file length.")

    vr_blob = data[off_vr : off_vr + vendor_ramdisk_size]
    dtb_blob = data[off_dtb : off_dtb + dtb_size]

    rt_size = 0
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

    slices: List[bytes] = []
    if header_version >= 4 and rt_entries:
        for entry in rt_entries:
            r_sz, r_off = struct.unpack_from("<2I", entry, 0)
            slices.append(vr_blob[r_off : r_off + r_sz])
    else:
        slices.append(vr_blob)

    ramdisk_dicts: List[Dict[str, object]] = []
    vermagic = "N/A"
    for idx, slc in enumerate(slices):
        fmt, cpio_raw = _detect_and_decompress_ramdisk(slc)
        entries, trailing_zeros = _parse_cpio_entries(cpio_raw) if fmt != "unknown" else ([], 0)
        fstabs: List[VendorBootFstabInfo] = []
        for e in entries:
            ename = str(e["name"])
            esize = int(e["size"])
            econtent: bytes = e["content"]  # type: ignore[assignment]
            if vermagic == "N/A" and ename.endswith(".ko"):
                vm_idx = econtent.find(b"vermagic=")
                if vm_idx != -1:
                    vm_end = econtent.find(b"\x00", vm_idx)
                    if vm_end == -1:
                        vm_end = vm_idx + 128
                    vermagic = econtent[vm_idx:vm_end].decode("ascii", errors="replace")
            if Path(ename).name.lower().startswith("fstab") and esize > 0 and ename != "TRAILER!!!":
                txt = econtent.decode("utf-8", errors="replace")
                _, avb_cnt = patch_fstab_disable_avb(txt)
                has_enc = "fileencryption=" in txt or "metadata_encryption=" in txt
                fstabs.append(
                    VendorBootFstabInfo(
                        path=ename,
                        size=esize,
                        avb_flag_count=avb_cnt,
                        has_encryption=has_enc,
                        content=txt,
                    )
                )
        ramdisk_dicts.append(
            {
                "index": idx,
                "fmt": fmt,
                "compressed_size": len(slc),
                "cpio_size": len(cpio_raw),
                "trailing_zeros": trailing_zeros,
                "entries": entries,
                "by_name": {str(e["name"]): e for e in entries if e["name"] != "TRAILER!!!"},
                "fstabs": fstabs,
            }
        )

    return {
        "path": path,
        "raw": data,
        "total_size": orig_file_size,
        "version": header_version,
        "page_size": page_size,
        "header_size": header_size,
        "cmdline": cmdline,
        "vr_size": vendor_ramdisk_size,
        "dtb_blob": dtb_blob,
        "rt_size": rt_size,
        "rt_entries": rt_entries,
        "bootconfig": bootconfig_blob,
        "ramdisks": ramdisk_dicts,
        "vermagic": vermagic,
        "avb": parse_avb_info(data),
    }


# ================= INSPECT / VERIFY / DIFF PUBLIC APIS =================
def inspect_vendor_boot_image(path: Path) -> VendorBootInspectResult:
    """Inspect a vendor_boot.img (VNDRBOOT v3/v4) and return structured metadata & AVB status."""
    raw = _parse_vendor_boot_raw(path)
    dtb_blob: bytes = raw["dtb_blob"]  # type: ignore[assignment]
    bc_blob: bytes = raw["bootconfig"]  # type: ignore[assignment]
    ramdisk_objs: List[VendorBootRamdiskInfo] = []
    for rd in raw["ramdisks"]:  # type: ignore[attr-defined]
        ramdisk_objs.append(
            VendorBootRamdiskInfo(
                index=int(rd["index"]),
                fmt=str(rd["fmt"]),
                compressed_size=int(rd["compressed_size"]),
                cpio_size=int(rd["cpio_size"]),
                trailing_zeros=int(rd["trailing_zeros"]),
                entry_count=len(rd["entries"]),
                fstabs=list(rd["fstabs"]),
            )
        )

    return VendorBootInspectResult(
        path=Path(path),
        total_size=int(raw["total_size"]),
        sha256=_sha256_hex(raw["raw"]),  # type: ignore[arg-type]
        version=int(raw["version"]),
        page_size=int(raw["page_size"]),
        header_size=int(raw["header_size"]),
        cmdline=str(raw["cmdline"]),
        vermagic=str(raw["vermagic"]),
        dtb_size=len(dtb_blob),
        dtb_fdt_count=dtb_blob.count(b"\xd0\x0d\xfe\xed"),
        dtb_sha256=_sha256_hex(dtb_blob),
        bootconfig_size=len(bc_blob),
        bootconfig_sha256=_sha256_hex(bc_blob),
        ramdisks=ramdisk_objs,
        avb=raw["avb"],  # type: ignore[arg-type]
    )


def verify_vendor_boot_image(path: Path) -> VendorBootVerifyResult:
    """Verify a vendor_boot.img has 0 remaining AVB flags in fstab* and a valid AVB0 hash footer."""
    info = inspect_vendor_boot_image(path)
    errors: List[str] = []
    fstabs = info.all_fstabs

    if not fstabs:
        errors.append("No fstab* file found inside vendor_boot ramdisk.")

    remaining_total = 0
    for rd in info.ramdisks:
        for fs in rd.fstabs:
            if fs.avb_flag_count > 0:
                remaining_total += fs.avb_flag_count
                errors.append(
                    f"Ramdisk[{rd.index}]/{fs.path} still has {fs.avb_flag_count} AVB/verity flag(s)."
                )

    avb_present = info.avb is not None
    avb_hash_valid = True
    if info.avb:
        for h in info.avb.hashes:
            if not h.hash_valid:
                avb_hash_valid = False
                errors.append(
                    f"AVB0 HASH descriptor mismatch for partition '{h.partition}' ({h.hash_alg})."
                )

    return VendorBootVerifyResult(
        path=Path(path),
        ok=len(errors) == 0,
        version=info.version,
        fstab_count=len(fstabs),
        remaining_avb_flags=remaining_total,
        encryption_present=info.has_any_encryption,
        avb_present=avb_present,
        avb_hash_valid=avb_hash_valid,
        sha256=info.sha256,
        errors=errors,
    )


def diff_vendor_boot_images(path_a: Path, path_b: Path) -> VendorBootDiffResult:
    """Compare two vendor_boot.img files across vermagic, DTB, bootconfig, .ko modules, and fstab*."""
    a = _parse_vendor_boot_raw(path_a)
    b = _parse_vendor_boot_raw(path_b)

    dtb_match = _sha256_hex(a["dtb_blob"]) == _sha256_hex(b["dtb_blob"])  # type: ignore[arg-type]
    bc_match = _sha256_hex(a["bootconfig"]) == _sha256_hex(b["bootconfig"])  # type: ignore[arg-type]

    a_ramdisks: List[Dict[str, object]] = a["ramdisks"]  # type: ignore[assignment]
    b_ramdisks: List[Dict[str, object]] = b["ramdisks"]  # type: ignore[assignment]
    a_map: Dict[str, Dict[str, object]] = a_ramdisks[0]["by_name"] if a_ramdisks else {}  # type: ignore[assignment]
    b_map: Dict[str, Dict[str, object]] = b_ramdisks[0]["by_name"] if b_ramdisks else {}  # type: ignore[assignment]

    only_a = sorted(set(a_map) - set(b_map))
    only_b = sorted(set(b_map) - set(a_map))

    ko_diff = 0
    ko_same = 0
    non_ko_changed: List[str] = []
    text_diffs: Dict[str, str] = {}

    for key in sorted(set(a_map) & set(b_map)):
        same = a_map[key]["sha256"] == b_map[key]["sha256"]
        if key.endswith(".ko"):
            if same:
                ko_same += 1
            else:
                ko_diff += 1
        elif not same:
            non_ko_changed.append(key)
            try:
                ta = bytes(a_map[key]["content"]).decode("utf-8")  # type: ignore[arg-type]
                tb = bytes(b_map[key]["content"]).decode("utf-8")  # type: ignore[arg-type]
                if "\x00" not in ta and "\x00" not in tb:
                    diff_txt = "".join(
                        difflib.unified_diff(
                            ta.splitlines(True),
                            tb.splitlines(True),
                            fromfile=f"A/{key}",
                            tofile=f"B/{key}",
                            n=2,
                        )
                    )
                    if diff_txt.strip():
                        text_diffs[key] = diff_txt
            except UnicodeDecodeError:
                pass

    return VendorBootDiffResult(
        path_a=Path(path_a),
        path_b=Path(path_b),
        cmdline_a=str(a["cmdline"]),
        cmdline_b=str(b["cmdline"]),
        vermagic_a=str(a["vermagic"]),
        vermagic_b=str(b["vermagic"]),
        vermagic_match=str(a["vermagic"]) == str(b["vermagic"]),
        dtb_match=dtb_match,
        bootconfig_match=bc_match,
        only_in_a=only_a,
        only_in_b=only_b,
        ko_changed_count=ko_diff,
        ko_identical_count=ko_same,
        non_ko_changed=non_ko_changed,
        text_diffs=text_diffs,
    )


# ================= MAIN PATCH ENTRY POINT =================
def patch_vendor_boot_image(
    input_path: Path,
    output_path: Optional[Path] = None,
    log_cb: Optional[Callable[[str, str], None]] = None,
    lz4_level: int = 12,
    auto_verify: bool = False,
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
                    f"vendor_boot ramdisk[{idx}] ({fmt}, HC-{lz4_level}): stripped {removed} AVB flag(s) in {', '.join(files)}",
                )
            new_slices.append(_recompress_ramdisk(fmt, patched_cpio, lz4_level=lz4_level))
            patched_fstabs.extend(files)
            total_removed += removed
        else:
            new_slices.append(slc)

    if total_removed == 0:
        if out_path != input_path:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(data)
        if log_cb:
            log_cb(
                "INFO",
                f"vendor_boot.img (v{header_version}) already has no AVB/verity flags in fstab.",
            )
        verify_res = verify_vendor_boot_image(out_path) if auto_verify else None
        return VendorBootPatchResult(
            output_path=out_path,
            header_version=header_version,
            patched_fstabs=[],
            flags_removed=0,
            avb_footer_updated=False,
            already_bypassed=True,
            original_file_size=orig_file_size,
            new_file_size=orig_file_size,
            old_ramdisk_size=vendor_ramdisk_size,
            new_ramdisk_size=vendor_ramdisk_size,
            sha256=_sha256_hex(data),
            verify_result=verify_res,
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

    out_sha = _sha256_hex(final_bytes)
    if log_cb:
        log_cb(
            "OK",
            f"Patched {out_path.name} (VNDRBOOT v{header_version}): removed {total_removed} AVB flag(s) "
            f"from {', '.join(patched_fstabs)}"
            + (" + updated AVB0 SHA-256 hash footer." if avb_updated else "."),
        )

    verify_res = None
    if auto_verify:
        verify_res = verify_vendor_boot_image(out_path)
        if log_cb:
            if verify_res.ok:
                log_cb(
                    "OK",
                    f"Auto-verify PASSED: {verify_res.fstab_count} fstab clean, "
                    f"AVB0 hash valid={verify_res.avb_hash_valid}, SHA256={out_sha[:16]}...",
                )
            else:
                for err in verify_res.errors:
                    log_cb("ERROR", f"Auto-verify issue: {err}")

    return VendorBootPatchResult(
        output_path=out_path,
        header_version=header_version,
        patched_fstabs=patched_fstabs,
        flags_removed=total_removed,
        avb_footer_updated=avb_updated,
        already_bypassed=False,
        original_file_size=orig_file_size,
        new_file_size=len(final_bytes),
        old_ramdisk_size=vendor_ramdisk_size,
        new_ramdisk_size=len(new_vr_bytes),
        sha256=out_sha,
        verify_result=verify_res,
    )


# ================= NON-BLOCKING QT WORKERS =================
class VendorBootPatchWorker(QThread):
    """Non-blocking Qt worker for standalone vendor_boot.img AVB bypass patching."""

    log_message = Signal(str, str)
    finished_ok = Signal(object)  # VendorBootPatchResult
    failed = Signal(str)

    def __init__(
        self,
        input_path: Path,
        output_path: Path,
        lz4_level: int = 12,
        auto_verify: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.input_path = Path(input_path)
        self.output_path = Path(output_path)
        self.lz4_level = lz4_level
        self.auto_verify = auto_verify

    def run(self) -> None:
        try:
            self.log_message.emit(
                "INFO",
                f"Patching vendor_boot (LZ4 HC-{self.lz4_level}): {self.input_path.name}...",
            )
            res = patch_vendor_boot_image(
                self.input_path,
                self.output_path,
                log_cb=lambda lvl, msg: self.log_message.emit(lvl, msg),
                lz4_level=self.lz4_level,
                auto_verify=self.auto_verify,
            )
            self.finished_ok.emit(res)
        except Exception as exc:
            self.log_message.emit("ERROR", f"vendor_boot patch failed: {exc}")
            self.failed.emit(str(exc))


class VendorBootInspectWorker(QThread):
    """Non-blocking Qt worker for inspecting a vendor_boot.img image."""

    log_message = Signal(str, str)
    finished_ok = Signal(object)  # VendorBootInspectResult
    failed = Signal(str)

    def __init__(self, image_path: Path, parent=None) -> None:
        super().__init__(parent)
        self.image_path = Path(image_path)

    def run(self) -> None:
        try:
            self.log_message.emit("INFO", f"Inspecting vendor_boot: {self.image_path.name}...")
            res = inspect_vendor_boot_image(self.image_path)
            self.log_message.emit(
                "OK",
                f"VNDRBOOT v{res.version} · page={res.page_size} · vermagic={res.vermagic} · "
                f"AVB flags={res.total_avb_flags}",
            )
            self.finished_ok.emit(res)
        except Exception as exc:
            self.log_message.emit("ERROR", f"vendor_boot inspect failed: {exc}")
            self.failed.emit(str(exc))


class VendorBootVerifyWorker(QThread):
    """Non-blocking Qt worker for verifying a vendor_boot_noavb.img image."""

    log_message = Signal(str, str)
    finished_ok = Signal(object)  # VendorBootVerifyResult
    failed = Signal(str)

    def __init__(self, image_path: Path, parent=None) -> None:
        super().__init__(parent)
        self.image_path = Path(image_path)

    def run(self) -> None:
        try:
            self.log_message.emit("INFO", f"Verifying vendor_boot: {self.image_path.name}...")
            res = verify_vendor_boot_image(self.image_path)
            if res.ok:
                self.log_message.emit(
                    "OK",
                    f"VERIFY OK: {self.image_path.name} (VNDRBOOT v{res.version}, "
                    f"{res.fstab_count} fstab clean, AVB0 valid={res.avb_hash_valid})",
                )
            else:
                for err in res.errors:
                    self.log_message.emit("ERROR", f"VERIFY FAILED: {err}")
            self.finished_ok.emit(res)
        except Exception as exc:
            self.log_message.emit("ERROR", f"vendor_boot verify failed: {exc}")
            self.failed.emit(str(exc))


class VendorBootDiffWorker(QThread):
    """Non-blocking Qt worker for comparing two vendor_boot.img images."""

    log_message = Signal(str, str)
    finished_ok = Signal(object)  # VendorBootDiffResult
    failed = Signal(str)

    def __init__(self, path_a: Path, path_b: Path, parent=None) -> None:
        super().__init__(parent)
        self.path_a = Path(path_a)
        self.path_b = Path(path_b)

    def run(self) -> None:
        try:
            self.log_message.emit(
                "INFO",
                f"Comparing vendor_boot A ({self.path_a.name}) vs B ({self.path_b.name})...",
            )
            res = diff_vendor_boot_images(self.path_a, self.path_b)
            lvl = "OK" if res.vermagic_match else "WARN"
            self.log_message.emit(
                lvl,
                f"Diff complete: vermagic_match={res.vermagic_match}, DTB_match={res.dtb_match}, "
                f".ko changed={res.ko_changed_count}/{res.ko_changed_count + res.ko_identical_count}, "
                f"non-.ko changed={len(res.non_ko_changed)}",
            )
            self.finished_ok.emit(res)
        except Exception as exc:
            self.log_message.emit("ERROR", f"vendor_boot diff failed: {exc}")
            self.failed.emit(str(exc))
