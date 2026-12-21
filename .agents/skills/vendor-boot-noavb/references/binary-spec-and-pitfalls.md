# Binary Specification & Forensic Pitfalls (`vendor_boot.img` v4 / HyperOS)

## 1. VNDRBOOT v4 Layout

All sections are padded up to `page_size` (typically `4096` bytes):

| Section | Offset / Size Formula | Key Fields to Update |
| :--- | :--- | :--- |
| **Header** | `0x0000`, `align(header_size, page_size)` (`header_size = 2128`) | `vendor_ramdisk_size` (`uint32_le` at **`0x18`**) |
| **Vendor Ramdisk** | `align(header_size, page_size)` | Concatenated compressed ramdisk slice(s) |
| **DTB** | `off_vr + align(vendor_ramdisk_size, page_size)` | Copy verbatim (HyperOS `myron` has 12 FDTs, no `fstab` node) |
| **v4 Ramdisk Table** | `off_dtb + align(dtb_size, page_size)` (`108 B` / entry) | Entry `ramdisk_size` (`+0x00`) & `ramdisk_offset` (`+0x04`) |
| **Bootconfig** | `off_rt + align(rt_size, page_size)` | Copy verbatim |
| **AVB0 VBMeta** | `align(payload_end, 4096)` | Recalculated `AvbHashDescriptor` + header offsets |
| **Zero Padding** | Between VBMeta end and `total_size - 64` | Pad back to original partition size (e.g. `100,663,296 B`) |
| **AVBf Footer** | Last `64` bytes of partition image | `orig_image_size` (`+0x0C`), `vbmeta_offset` (`+0x14`), `vbmeta_size` (`+0x1C`) |

## 2. Three Details Required for 100% Bit-for-Bit Parity

Verified against stock HyperOS 4 Global (`OS4.0.4.0.XPMMI`) → reference `vendor_boot_noavb.img` (`SHA256 = d02bb1430f9afc3ce30285289dd2b96a4f06c8bf256ca3dcd3096fe907c16bf6`):

1. **LZ4 Legacy HC Level 12 (`LZ4HC_CLEVEL_MAX`)**:
   - Stream starts with 4-byte magic `02 21 4C 18`, followed by repeating `[uint32_le comp_len][comp_block]` chunks of `8 MiB` (`8,388,608 B`) uncompressed data.
   - Using `compression=9` inflates a 54 MiB ramdisk by ~91 KB (+23 pages), shifting DTB/VBMeta offsets. Both Xiaomi stock builds and reference `noavb` builds use **`compression=12`**.
2. **CPIO `070701` Header Formatting & Clean Trailer**:
   - Hex fields are lowercase 8-char ASCII (`%08x`); preserve `ino`, `mode`, `uid`, `gid`, `nlink`, `mtime`, and entry order.
   - Stock CPIO often ends with 512-byte block zero padding (e.g., 76 or 188 zero bytes after `TRAILER!!!`). Do **not** blindly copy those stale zero bytes onto a shrunk CPIO; drop trailing all-zero bytes after `TRAILER!!!` so the archive ends cleanly on a 4-byte boundary (`TRAILER!!!\x00\x00\x00\x00`).
3. **AOSP `avbtool 1.4.0` Unsigned AVB0 Header Offsets**:
   - In `AvbVBMetaImageHeader` (256 bytes, big-endian), even when `algorithm_type = 0` (`NONE`) and `public_key_size = 0`, `avbtool` writes:
     - `descriptors_offset = 0`, `descriptors_size = desc_sz`
     - `public_key_offset = desc_sz`, `public_key_size = 0`
     - `public_key_metadata_offset = desc_sz`, `public_key_metadata_size = 0`
   - Inside `AvbHashDescriptor` (tag `2`), keep the original `salt`, update `image_size = len(new_payload)`, and recompute `digest = hash_alg(salt + new_payload)`.

## 3. `fstab` Patching Rules

Only strip AVB/dm-verity tokens from column 5 (`fs_mgr_flags`) of non-comment lines:
- Remove: `avb`, `avb=*` (e.g., `avb=vbmeta`, `avb=vbmeta_system`), `avb_keys=*`, `verify`, `verify=*`, `verifyatboot`.
- **Never remove**: `fileencryption=*`, `metadata_encryption=*`, `keydirectory=*`, `slotselect`, `logical`, `first_stage_mount`, `wait`, `nofail`, `checkpoint=*`.
- If all flags in column 5 were removed, substitute `defaults`.

## 4. Real-World Case Study (`myron` / HyperOS 4)

| Build | Fingerprint | Kernel `vermagic` | Notes |
| :--- | :--- | :--- | :--- |
| HyperOS 4 CN Stock | `Redmi/myron` `OS4.0.6.0.XPMCN` | `6.12.69-android16-6-4k` | All 460 `.ko` + DTB differ from Global; `fstab.qcom` is identical to Global stock |
| HyperOS 4 Global Stock | `POCO/myron_global` `OS4.0.4.0.XPMMI` | `6.12.69-android16-6-maybe-dirty-4k` | Exact base of reference `vendor_boot_noavb.img` |
| HyperOS 4.0.2 Global Patched | `POCO/myron_global` `OS4.0.2.0.XPMMI` | `6.12.69-android16-6-maybe-dirty-4k` | Same patched `fstab.qcom` (13,229 B); differs from 4.0.4 only in `os_cpu_qs.ko` + DTB |

**Takeaway:** Never flash a Global `vendor_boot_noavb.img` onto a China kernel (or vice versa) because kernel `vermagic` mismatch prevents all 460 vendor `.ko` modules from loading. Always run the patcher directly on the stock `vendor_boot.img` matching the target ROM.
