---
name: vendor-boot-noavb
description: >-
  Use this skill when inspecting, comparing (diffing), patching, or verifying Android/Xiaomi
  HyperOS vendor_boot.img (VNDRBOOT v3/v4) images to strip AVB/dm-verity flags from
  first_stage_ramdisk/fstab* ("vendor_boot_noavb") and recalculate the unsigned AVB0 hash footer.
  Activate for requests involving vendor_boot.img analysis, CN vs Global vendor_boot differences,
  noavb patching, LZ4 Legacy HC-12 ramdisk repacking, or AVB0/AVBf footer verification.
---

# Vendor Boot No-AVB Patching & Analysis

Procedure for inspecting, diffing, patching, and verifying Android/Xiaomi HyperOS `vendor_boot.img` (`VNDRBOOT` v3/v4) images with **100% bit-for-bit parity** against reference HyperOS `vendor_boot_noavb.img` builds.

> **Prerequisite & Scope:** Patched `vendor_boot.img` images contain an unsigned AVB0 hash footer (`algorithm_type = 0`) and are intended strictly for devices with an **unlocked bootloader** (custom/ported ROM workflows). Never cross-flash a `vendor_boot.img` across mismatched kernel `vermagic` builds (for example, HyperOS China `-6-4k` vs Global `-6-maybe-dirty-4k`); always patch the stock `vendor_boot.img` from the matching ROM build.

## Environment

The helper script [patch_vendor_boot.py](./scripts/patch_vendor_boot.py) uses only the Python standard library plus `lz4`.

- In this workspace, prefer the preconfigured venv:
  `C:\antigravity\xiaomi-recovery-to-fastboot\.venv\Scripts\python.exe`
- Otherwise use any Python 3.10+ environment with `pip install lz4`.
- Note: If the user points to `.img` files outside the workspace (e.g., `Downloads`), stage a copy into the scratch directory once or obtain explicit access before running analysis/patching.

## Workflow

### 1. Inspect a `vendor_boot.img`

Check header version, `cmdline`/fingerprint, kernel `vermagic`, ramdisk compression, `fstab*` AVB flag count, DTB hash, and AVB0 hash validity:

```powershell
& 'C:\antigravity\xiaomi-recovery-to-fastboot\.venv\Scripts\python.exe' `
  'c:\antigravity\.agents\skills\vendor-boot-noavb\scripts\patch_vendor_boot.py' `
  inspect <path\to\vendor_boot.img>
```

Check the output for:
- `VNDRBOOT` version (`3` or `4`) and `page_size` (typically `4096`).
- `swinfo.fingerprint` and AVB property `com.android.build.vendor_boot.fingerprint` (do not rely on filename alone).
- `vermagic` extracted from `.ko` modules inside the ramdisk.
- `fstab` status: remaining AVB/verity flag count and whether `fileencryption` is present.
- `AVB0` hash descriptor `hash_valid: True`.

### 2. Compare Two `vendor_boot.img` Files (Stock vs Patched, or CN vs Global)

```powershell
& 'C:\antigravity\xiaomi-recovery-to-fastboot\.venv\Scripts\python.exe' `
  'c:\antigravity\.agents\skills\vendor-boot-noavb\scripts\patch_vendor_boot.py' `
  diff <path\to\base.img> <path\to\target.img>
```

Confirm:
- Whether `vermagic` and DTB match (must match to be compatible with the same `boot.img`/kernel).
- Which non-`.ko` files changed (a clean no-AVB patch modifies **only** `first_stage_ramdisk/fstab.*`).
- How many `.ko` modules differ (if all `.ko` differ, the two images belong to different kernel builds).

### 3. Patch `vendor_boot.img` to Remove AVB / dm-verity

```powershell
& 'C:\antigravity\xiaomi-recovery-to-fastboot\.venv\Scripts\python.exe' `
  'c:\antigravity\.agents\skills\vendor-boot-noavb\scripts\patch_vendor_boot.py' `
  patch <path\to\stock_vendor_boot.img> <path\to\vendor_boot_noavb.img> --verify
```

What the patcher does:
1. Parses `VNDRBOOT` v3/v4 header, ramdisk slice(s), DTB, v4 ramdisk table, bootconfig, and `AVBf`/`AVB0`.
2. Decompresses ramdisk(s) (`lz4_legacy`, `lz4_frame`, `gzip`, or raw CPIO).
3. Edits every `fstab*` entry in CPIO (`070701`/`070702`), stripping only AVB/verity flags (`avb`, `avb=*`, `avb_keys=*`, `verify`, `verify=*`, `verifyatboot`) from column 5 (`fs_mgr_flags`) while preserving `fileencryption`, `metadata_encryption`, mount options, comments, and all other entries.
4. Rebuilds CPIO with lowercase hex (`%08x`), preserving entry order/metadata, and drops stale trailing 512-byte zero padding after `TRAILER!!!` so it terminates cleanly on a 4-byte boundary.
5. Recompresses LZ4 Legacy using **8 MiB blocks at HC level 12** (`mode="high_compression", compression=12`), matching Xiaomi stock & reference patched builds byte-for-byte.
6. Updates `vendor_ramdisk_size` in both header offset `0x18` and v4 ramdisk table, re-aligns all sections to `page_size` (handling page-count shifts safely), and recalculates the unsigned `AVB0` `AvbHashDescriptor` (`SHA256(salt + payload)`) + `AVBf` footer using AOSP `avbtool 1.4.0` offsets (`public_key_offset = public_key_metadata_offset = descriptors_size`).

### 4. Validate the Patched Image

`patch --verify` automatically runs verification, or run standalone:

```powershell
& 'C:\antigravity\xiaomi-recovery-to-fastboot\.venv\Scripts\python.exe' `
  'c:\antigravity\.agents\skills\vendor-boot-noavb\scripts\patch_vendor_boot.py' `
  verify <path\to\vendor_boot_noavb.img>
```

A valid patched image must pass all checks:
- Valid `VNDRBOOT` v3/v4 header and section bounds within original partition size.
- Decompressed CPIO parses cleanly to `TRAILER!!!` with `0` remaining AVB/verity flags in `fstab*`.
- Encryption flags (`fileencryption` / `metadata_encryption`) remain intact when present in stock.
- `AVB0` `AvbHashDescriptor` digest matches `hash(salt + payload[:orig_image_size])` (`hash_valid: True`).
- Output file size equals input partition size (e.g., `100,663,296` bytes for 96 MiB).

## Reference & App Integration

- For exact byte offsets, AVB0/CPIO/LZ4 HC-12 rules, and HyperOS 4 (`myron`) CN vs Global forensic notes, read [binary-spec-and-pitfalls.md](./references/binary-spec-and-pitfalls.md).
- For the GUI/pipeline implementation inside the local converter project, keep changes synchronized with [vendor_boot_patcher.py](file:///C:/antigravity/xiaomi-recovery-to-fastboot/core/vendor_boot_patcher.py) and its tests in [test_vendor_boot_patcher.py](file:///C:/antigravity/xiaomi-recovery-to-fastboot/tests/test_vendor_boot_patcher.py).
