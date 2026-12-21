#!/usr/bin/env python3
"""Standalone CLI to inspect, diff, patch (no-AVB), and verify Android vendor_boot.img (v3/v4).

Produces bit-for-bit identical output to reference Xiaomi HyperOS 4 vendor_boot_noavb.img builds:
- Strips AVB/dm-verity flags from fs_mgr_flags (column 5) of first_stage_ramdisk/fstab*
- Preserves fileencryption/metadata_encryption, mount flags, DTB, bootconfig, .ko modules, and CPIO metadata
- Ends rebuilt CPIO cleanly on a 4-byte boundary after TRAILER!!! (drops stale 512-byte zero padding)
- Recompresses LZ4 Legacy using 8 MiB blocks at HC level 12 (LZ4HC_CLEVEL_MAX)
- Updates VNDRBOOT v3/v4 header + v4 ramdisk table + AVB0 HashDescriptor (avbtool 1.4.0 layout) + AVBf footer
"""

from __future__ import annotations

import argparse
import difflib
import gzip
import hashlib
import re
import struct
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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
LZ4_LEGACY_BLOCK_SIZE = 8 * 1024 * 1024  # 8 MiB Linux kernel legacy LZ4 block
CPIO_MAGICS = (b"070701", b"070702")

FSTAB_LINE_RE = re.compile(r"^(\s*\S+\s+\S+\s+\S+\s+\S+\s+)(\S+)(.*)$")


def align_up(value: int, align: int) -> int:
    if align <= 1:
        return value
    return ((value + align - 1) // align) * align


def pad_to(data: bytes, page_size: int) -> bytes:
    aligned = align_up(len(data), page_size)
    return data if aligned == len(data) else data + b"\x00" * (aligned - len(data))


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_avb_or_verity_flag(flag: str) -> bool:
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
    removed_count = 0
    out_lines: List[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            out_lines.append(line)
            continue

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
        kept = [fl for fl in flags if not is_avb_or_verity_flag(fl)]
        removed = len(flags) - len(kept)
        if removed > 0:
            removed_count += removed
            new_flags = ",".join(kept) if kept else "defaults"
            out_lines.append(f"{prefix}{new_flags}{suffix}{eol}")
        else:
            out_lines.append(line)
    return "".join(out_lines), removed_count


# ================= COMPRESSION =================
def decompress_lz4_legacy(data: bytes) -> Tuple[bytes, List[Tuple[int, int]]]:
    import lz4.block  # type: ignore[import-untyped]

    out = bytearray()
    blocks: List[Tuple[int, int]] = []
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
                dec = lz4.block.decompress(blk, uncompressed_size=LZ4_LEGACY_BLOCK_SIZE)
                blocks.append((blk_sz, len(dec)))
                out.extend(dec)
        else:
            break
    return bytes(out), blocks


def compress_lz4_legacy(data: bytes, compression: int = 12) -> bytes:
    import lz4.block  # type: ignore[import-untyped]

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


def detect_and_decompress_ramdisk(blob: bytes) -> Tuple[str, bytes]:
    if blob.startswith(LZ4_LEGACY_MAGIC):
        dec, _ = decompress_lz4_legacy(blob)
        return "lz4_legacy", dec
    if blob.startswith(LZ4_FRAME_MAGIC):
        import lz4.frame  # type: ignore[import-untyped]

        return "lz4_frame", lz4.frame.decompress(blob)
    if blob.startswith(GZIP_MAGIC):
        return "gzip", gzip.decompress(blob)
    if blob[:6] in CPIO_MAGICS:
        return "raw", blob
    return "unknown", blob


def recompress_ramdisk(fmt: str, raw: bytes, lz4_level: int = 12) -> bytes:
    if fmt == "lz4_legacy":
        return compress_lz4_legacy(raw, compression=lz4_level)
    if fmt == "lz4_frame":
        import lz4.frame  # type: ignore[import-untyped]

        return lz4.frame.compress(raw)
    if fmt == "gzip":
        return gzip.compress(raw, compresslevel=6, mtime=0)
    return raw


# ================= CPIO NEWC =================
def parse_cpio_entries(cpio_data: bytes) -> Tuple[List[Dict[str, object]], int]:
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
        data_start = align_up(name_end, 4)
        data_end = data_start + filesize
        fdata = cpio_data[data_start:data_end]
        next_entry = align_up(data_end, 4)
        entries.append(
            {
                "name": name,
                "size": filesize,
                "content": fdata,
                "sha256": sha256_hex(fdata),
            }
        )
        i = next_entry
        if name == "TRAILER!!!":
            if i < n and not any(cpio_data[i:]):
                trailing_zeros = n - i
            break
    return entries, trailing_zeros


def patch_cpio_fstabs(cpio_data: bytes) -> Tuple[bytes, List[str], int]:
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

        data_start = align_up(name_end, 4)
        data_end = data_start + filesize
        fdata = cpio_data[data_start:data_end]
        next_entry = align_up(data_end, 4)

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
            if i < n and any(cpio_data[i:]):
                out.extend(cpio_data[i:])
            break

    return bytes(out), patched_files, total_removed


# ================= VNDRBOOT + AVB PARSING =================
def parse_avb_info(data: bytes) -> Optional[Dict[str, object]]:
    if len(data) < AVB_FOOTER_SIZE:
        return None
    footer = data[-AVB_FOOTER_SIZE:]
    if footer[:4] != AVB_FOOTER_MAGIC:
        return None
    f_maj, f_min, orig_sz, vb_off, vb_sz = struct.unpack_from(">IIQQQ", footer, 4)
    vb = data[vb_off : vb_off + vb_sz]
    if len(vb) < AVB_VBMETA_HEADER_SIZE or vb[:4] != AVB_MAGIC:
        return None
    (
        _magic,
        req_maj,
        req_min,
        auth_sz,
        aux_sz,
        algo,
        _h_off,
        _h_sz,
        _s_off,
        _s_sz,
        pk_off,
        pk_sz,
        pkm_off,
        pkm_sz,
        desc_off,
        desc_sz,
        rollback_idx,
        flags,
    ) = struct.unpack_from(">4sIIQQIQQQQQQQQQQQI", vb, 0)
    release = vb[128:176].rstrip(b"\x00").decode("ascii", errors="replace")

    aux = vb[AVB_VBMETA_HEADER_SIZE + auth_sz : AVB_VBMETA_HEADER_SIZE + auth_sz + aux_sz]
    pos = desc_off
    desc_end = desc_off + desc_sz
    descriptors: List[Dict[str, object]] = []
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
            calc = hashlib.new(halgo, salt + data[:img_sz]).digest()
            descriptors.append(
                {
                    "type": "HASH",
                    "image_size": img_sz,
                    "hash_alg": halgo,
                    "partition": pname,
                    "salt": salt.hex(),
                    "digest": digest.hex(),
                    "hash_valid": digest == calc,
                    "flags": hflags,
                }
            )
        elif tag == AVB_TAG_PROP and len(body) >= 16:
            ksz, vsz = struct.unpack_from(">QQ", body, 0)
            key = body[16 : 16 + ksz].decode("utf-8", errors="replace")
            val = body[16 + ksz + 1 : 16 + ksz + 1 + vsz].decode("utf-8", errors="replace")
            descriptors.append({"type": "PROP", "key": key, "val": val})
        pos += 16 + nbf

    return {
        "footer_ver": f"{f_maj}.{f_min}",
        "orig_image_size": orig_sz,
        "vbmeta_offset": vb_off,
        "vbmeta_size": vb_sz,
        "alg_type": algo,
        "flags": flags,
        "rollback_index": rollback_idx,
        "release": release,
        "pk_off": pk_off,
        "pkm_off": pkm_off,
        "desc_sz": desc_sz,
        "descriptors": descriptors,
    }


def parse_vendor_boot(path: Path) -> Dict[str, object]:
    data = path.read_bytes()
    if len(data) < 2128 or data[:8] != VNDRBOOT_MAGIC:
        raise ValueError(f"'{path}' is not a valid VNDRBOOT image.")

    ver, page_size, k_addr, r_addr, vr_size = struct.unpack_from("<5I", data, 8)
    if ver not in (3, 4):
        raise ValueError(f"Unsupported VNDRBOOT header version: {ver}")
    cmdline = data[28 : 28 + 2048].rstrip(b"\x00").decode("ascii", errors="replace")
    hdr_size, dtb_size, dtb_addr = struct.unpack_from("<IIQ", data, 2096)

    off_vr = align_up(hdr_size, page_size)
    off_dtb = off_vr + align_up(vr_size, page_size)
    vr_blob = data[off_vr : off_vr + vr_size]
    dtb_blob = data[off_dtb : off_dtb + dtb_size]

    rt_entries: List[bytearray] = []
    rt_size = 0
    bc_size = 0
    bc_blob = b""
    if ver >= 4:
        rt_size, rt_num, rt_entry_sz, bc_size = struct.unpack_from("<4I", data, 2112)
        off_rt = off_dtb + align_up(dtb_size, page_size)
        off_bc = off_rt + align_up(rt_size, page_size)
        rt_blob = data[off_rt : off_rt + rt_size]
        bc_blob = data[off_bc : off_bc + bc_size]
        for idx in range(rt_num):
            start = idx * rt_entry_sz
            rt_entries.append(bytearray(rt_blob[start : start + rt_entry_sz]))

    slices: List[bytes] = []
    if ver >= 4 and rt_entries:
        for entry in rt_entries:
            r_sz, r_off = struct.unpack_from("<2I", entry, 0)
            slices.append(vr_blob[r_off : r_off + r_sz])
    else:
        slices.append(vr_blob)

    ramdisks: List[Dict[str, object]] = []
    for slc in slices:
        fmt, cpio_raw = detect_and_decompress_ramdisk(slc)
        entries, trailing_zeros = parse_cpio_entries(cpio_raw) if fmt != "unknown" else ([], 0)
        ramdisks.append(
            {
                "fmt": fmt,
                "compressed_size": len(slc),
                "cpio_size": len(cpio_raw),
                "trailing_zeros": trailing_zeros,
                "entries": entries,
                "by_name": {e["name"]: e for e in entries if e["name"] != "TRAILER!!!"},
            }
        )

    vermagic = "N/A"
    for rd in ramdisks:
        for e in rd["entries"]:
            name = str(e["name"])
            if name.endswith(".ko"):
                content: bytes = e["content"]
                idx = content.find(b"vermagic=")
                if idx != -1:
                    end = content.find(b"\x00", idx)
                    vermagic = content[idx:end].decode("ascii", errors="replace")
                    break
        if vermagic != "N/A":
            break

    return {
        "path": path,
        "raw": data,
        "total_size": len(data),
        "version": ver,
        "page_size": page_size,
        "header_size": hdr_size,
        "cmdline": cmdline,
        "vr_size": vr_size,
        "dtb_blob": dtb_blob,
        "rt_size": rt_size,
        "rt_entries": rt_entries,
        "bootconfig": bc_blob,
        "ramdisks": ramdisks,
        "vermagic": vermagic,
        "avb": parse_avb_info(data),
    }


def rebuild_avb_hash_footer(original_data: bytes, new_payload: bytes, target_size: int) -> Optional[bytes]:
    if len(original_data) < AVB_FOOTER_SIZE:
        return None
    footer = original_data[-AVB_FOOTER_SIZE:]
    if footer[:4] != AVB_FOOTER_MAGIC:
        return None
    f_maj, f_min, _old_orig, old_vb_off, old_vb_sz = struct.unpack_from(">IIQQQ", footer, 4)
    old_vb = original_data[old_vb_off : old_vb_off + old_vb_sz]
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
    pos = desc_off
    desc_end = desc_off + desc_sz
    while pos + 16 <= desc_end and pos + 16 <= len(old_aux):
        tag, nbf = struct.unpack_from(">QQ", old_aux, pos)
        if tag == AVB_TAG_HASH and pos + 16 + 116 <= len(old_aux):
            _, halgo_raw, plen, slen, dlen, _ = struct.unpack_from(">Q32sIIII", old_aux, pos + 16)
            halgo = halgo_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").lower()
            data_pos = pos + 16 + 116
            salt = bytes(old_aux[data_pos + plen : data_pos + plen + slen])
            new_digest = hashlib.new(halgo, salt + new_payload).digest()
            if len(new_digest) != dlen:
                raise ValueError(f"AVB digest length mismatch: {len(new_digest)} != {dlen}")
            struct.pack_into(">Q", old_aux, pos + 16, new_orig_size)
            old_aux[data_pos + plen + slen : data_pos + plen + slen + dlen] = new_digest
        pos += 16 + nbf

    new_desc = bytes(old_aux[desc_off : desc_off + desc_sz])
    new_aux_size = align_up(len(new_desc), 64)
    new_aux = new_desc + b"\x00" * (new_aux_size - len(new_desc))

    new_vb_hdr = bytearray(old_vb[:AVB_VBMETA_HEADER_SIZE])
    struct.pack_into(
        ">4sIIQQIQQQQQQQQQQQI",
        new_vb_hdr,
        0,
        AVB_MAGIC,
        req_maj,
        req_min,
        0,
        new_aux_size,
        0,
        0,
        0,
        0,
        0,
        desc_sz,
        0,
        desc_sz,
        0,
        0,
        desc_sz,
        rollback_idx,
        flags,
    )
    new_vbmeta = bytes(new_vb_hdr) + new_aux
    vb_off = align_up(new_orig_size, 4096)
    min_needed = vb_off + len(new_vbmeta) + AVB_FOOTER_SIZE
    if target_size > 0 and min_needed > target_size:
        raise ValueError(f"Patched image ({min_needed} B) exceeds partition size ({target_size} B).")

    final_size = max(target_size, align_up(min_needed, 4096))
    out = bytearray(final_size)
    out[:new_orig_size] = new_payload
    out[vb_off : vb_off + len(new_vbmeta)] = new_vbmeta
    new_footer = bytearray(AVB_FOOTER_SIZE)
    struct.pack_into(">4sIIQQQ", new_footer, 0, AVB_FOOTER_MAGIC, f_maj, f_min, new_orig_size, vb_off, len(new_vbmeta))
    out[-AVB_FOOTER_SIZE:] = new_footer
    return bytes(out)


# ================= COMMANDS =================
def cmd_inspect(path: Path) -> int:
    info = parse_vendor_boot(path)
    print(f"File:       {path} ({info['total_size']:,} bytes, SHA256={sha256_hex(info['raw'])})")
    print(f"Header:     VNDRBOOT v{info['version']} page_size={info['page_size']} header_size={info['header_size']}")
    print(f"Cmdline:    {info['cmdline']}")
    print(f"Vermagic:   {info['vermagic']}")
    dtb: bytes = info["dtb_blob"]
    fdt_cnt = dtb.count(b"\xd0\x0d\xfe\xed")
    print(f"DTB:        {len(dtb):,} bytes, FDTs={fdt_cnt}, SHA256={sha256_hex(dtb)[:16]}...")
    print(f"Bootconfig: {len(info['bootconfig'])} bytes, SHA256={sha256_hex(info['bootconfig'])[:16]}...")
    for idx, rd in enumerate(info["ramdisks"]):
        print(
            f"Ramdisk[{idx}]: fmt={rd['fmt']} compressed={rd['compressed_size']:,} B "
            f"cpio={rd['cpio_size']:,} B trailing_zeros={rd['trailing_zeros']} entries={len(rd['entries'])}"
        )
        for e in rd["entries"]:
            name = str(e["name"])
            if Path(name).name.lower().startswith("fstab") and int(e["size"]) > 0:
                txt = e["content"].decode("utf-8", errors="replace")
                _, avb_cnt = patch_fstab_disable_avb(txt)
                has_enc = "fileencryption=" in txt or "metadata_encryption=" in txt
                print(f"  fstab:    {name} ({e['size']} B) -> avb_flags={avb_cnt}, has_encryption={has_enc}")
    avb = info["avb"]
    if avb:
        print(
            f"AVB Footer: v{avb['footer_ver']} orig_size={avb['orig_image_size']:,} "
            f"vb_off=0x{avb['vbmeta_offset']:X} vb_size={avb['vbmeta_size']} "
            f"alg={avb['alg_type']} release='{avb['release']}'"
        )
        for d in avb["descriptors"]:
            if d["type"] == "HASH":
                print(
                    f"  HASH:     part={d['partition']} alg={d['hash_alg']} "
                    f"salt={d['salt'][:16]}... valid={d['hash_valid']}"
                )
            elif d["type"] == "PROP":
                print(f"  PROP:     {d['key']}={d['val']}")
    else:
        print("AVB Footer: ABSENT")
    return 0


def cmd_diff(path_a: Path, path_b: Path) -> int:
    a = parse_vendor_boot(path_a)
    b = parse_vendor_boot(path_b)
    print(f"A: {path_a} ({a['cmdline']})")
    print(f"B: {path_b} ({b['cmdline']})")
    print(f"Vermagic match:   {a['vermagic'] == b['vermagic']}")
    if a["vermagic"] != b["vermagic"]:
        print(f"  A: {a['vermagic']}")
        print(f"  B: {b['vermagic']}")
    print(f"DTB match:        {sha256_hex(a['dtb_blob']) == sha256_hex(b['dtb_blob'])}")
    print(f"Bootconfig match: {sha256_hex(a['bootconfig']) == sha256_hex(b['bootconfig'])}")

    a_map = a["ramdisks"][0]["by_name"]
    b_map = b["ramdisks"][0]["by_name"]
    only_a = sorted(set(a_map) - set(b_map))
    only_b = sorted(set(b_map) - set(a_map))
    ko_diff = 0
    ko_same = 0
    non_ko_diff: List[str] = []
    for k in sorted(set(a_map) & set(b_map)):
        same = a_map[k]["sha256"] == b_map[k]["sha256"]
        if k.endswith(".ko"):
            ko_same += 1 if same else 0
            ko_diff += 0 if same else 1
        elif not same:
            non_ko_diff.append(k)
    print(f"Ramdisk[0] only in A: {len(only_a)}, only in B: {len(only_b)}")
    print(f"Kernel modules (.ko): {ko_diff} changed, {ko_same} identical")
    print(f"Non-.ko changed ({len(non_ko_diff)}): {non_ko_diff}")
    for k in non_ko_diff:
        try:
            ta = a_map[k]["content"].decode("utf-8")
            tb = b_map[k]["content"].decode("utf-8")
            if "\x00" in ta or "\x00" in tb:
                continue
            print(f"\n--- Diff {k} ---")
            print("".join(difflib.unified_diff(ta.splitlines(True), tb.splitlines(True), fromfile=f"A/{k}", tofile=f"B/{k}", n=1)))
        except UnicodeDecodeError:
            pass
    return 0


def cmd_verify(path: Path) -> int:
    info = parse_vendor_boot(path)
    errors: List[str] = []
    fstab_found = 0
    for idx, rd in enumerate(info["ramdisks"]):
        if rd["fmt"] == "unknown":
            continue
        for e in rd["entries"]:
            name = str(e["name"])
            if Path(name).name.lower().startswith("fstab") and int(e["size"]) > 0:
                fstab_found += 1
                txt = e["content"].decode("utf-8", errors="replace")
                _, remaining = patch_fstab_disable_avb(txt)
                if remaining > 0:
                    errors.append(f"Ramdisk[{idx}]/{name} still has {remaining} AVB/verity flag(s).")
    if fstab_found == 0:
        errors.append("No fstab* file found in ramdisk.")
    avb = info["avb"]
    if avb:
        for d in avb["descriptors"]:
            if d["type"] == "HASH" and not d["hash_valid"]:
                errors.append(f"AVB0 HASH descriptor invalid for partition '{d['partition']}'.")
    if errors:
        print("VERIFY FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(
        f"VERIFY OK: {path.name} (VNDRBOOT v{info['version']}, {fstab_found} fstab clean, "
        f"AVB0 valid={bool(avb)}, SHA256={sha256_hex(info['raw'])})"
    )
    return 0


def cmd_patch(in_path: Path, out_path: Path, lz4_level: int = 12, verify: bool = False) -> int:
    info = parse_vendor_boot(in_path)
    data: bytes = info["raw"]
    ver: int = info["version"]
    page_size: int = info["page_size"]
    hdr_size: int = info["header_size"]
    rt_entries: List[bytearray] = info["rt_entries"]

    off_vr = align_up(hdr_size, page_size)
    vr_blob = data[off_vr : off_vr + info["vr_size"]]
    slices: List[bytes] = []
    if ver >= 4 and rt_entries:
        for entry in rt_entries:
            r_sz, r_off = struct.unpack_from("<2I", entry, 0)
            slices.append(vr_blob[r_off : r_off + r_sz])
    else:
        slices.append(vr_blob)

    new_slices: List[bytes] = []
    patched_fstabs: List[str] = []
    total_removed = 0
    for slc in slices:
        fmt, raw_cpio = detect_and_decompress_ramdisk(slc)
        if fmt == "unknown" or raw_cpio[:6] not in CPIO_MAGICS:
            new_slices.append(slc)
            continue
        patched_cpio, files, removed = patch_cpio_fstabs(raw_cpio)
        if removed > 0:
            new_slices.append(recompress_ramdisk(fmt, patched_cpio, lz4_level=lz4_level))
            patched_fstabs.extend(files)
            total_removed += removed
        else:
            new_slices.append(slc)

    if total_removed == 0:
        if out_path != in_path:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(data)
        print(f"SKIP: {in_path.name} already has 0 AVB/verity flags in fstab.")
        return cmd_verify(out_path) if verify else 0

    new_vr_buf = bytearray()
    if ver >= 4 and rt_entries:
        for entry, slc in zip(rt_entries, new_slices):
            struct.pack_into("<2I", entry, 0, len(slc), len(new_vr_buf))
            new_vr_buf.extend(slc)
    else:
        new_vr_buf.extend(new_slices[0])
    new_vr = bytes(new_vr_buf)

    new_hdr = bytearray(data[:hdr_size])
    struct.pack_into("<I", new_hdr, 24, len(new_vr))

    parts = [pad_to(bytes(new_hdr), page_size), pad_to(new_vr, page_size), pad_to(info["dtb_blob"], page_size)]
    if ver >= 4:
        if info["rt_size"] > 0:
            parts.append(pad_to(b"".join(bytes(e) for e in rt_entries), page_size))
        if len(info["bootconfig"]) > 0:
            parts.append(pad_to(info["bootconfig"], page_size))
    new_payload = b"".join(parts)

    rebuilt = rebuild_avb_hash_footer(data, new_payload, len(data))
    if rebuilt is not None:
        final_bytes = rebuilt
        avb_msg = "AVB0 SHA-256 updated"
    else:
        final_bytes = new_payload + b"\x00" * max(0, len(data) - len(new_payload))
        avb_msg = "no AVB footer"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".patching")
    tmp_path.write_bytes(final_bytes)
    tmp_path.replace(out_path)

    print(
        f"PATCHED: {out_path} ({len(final_bytes):,} B, ramdisk {info['vr_size']:,} -> {len(new_vr):,} B, "
        f"removed {total_removed} AVB flag(s) in {', '.join(patched_fstabs)}, {avb_msg}, "
        f"SHA256={sha256_hex(final_bytes)})"
    )
    return cmd_verify(out_path) if verify else 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect, diff, patch (no-AVB), and verify Android vendor_boot.img.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect VNDRBOOT header, ramdisk, fstab, vermagic, and AVB0 footer.")
    p_ins.add_argument("image", type=Path)

    p_diff = sub.add_parser("diff", help="Compare two vendor_boot.img files.")
    p_diff.add_argument("image_a", type=Path)
    p_diff.add_argument("image_b", type=Path)

    p_patch = sub.add_parser("patch", help="Strip AVB/dm-verity flags from fstab* and update AVB0 hash footer.")
    p_patch.add_argument("input_image", type=Path)
    p_patch.add_argument("output_image", type=Path)
    p_patch.add_argument("--level", type=int, default=12, help="LZ4 HC compression level (default: 12).")
    p_patch.add_argument("--verify", action="store_true", help="Verify output image immediately after patching.")

    p_ver = sub.add_parser("verify", help="Verify a patched vendor_boot.img has 0 AVB flags and valid AVB0 hash.")
    p_ver.add_argument("image", type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "inspect":
        return cmd_inspect(args.image)
    if args.cmd == "diff":
        return cmd_diff(args.image_a, args.image_b)
    if args.cmd == "patch":
        return cmd_patch(args.input_image, args.output_image, lz4_level=args.level, verify=args.verify)
    if args.cmd == "verify":
        return cmd_verify(args.image)
    return 2


if __name__ == "__main__":
    sys.exit(main())
