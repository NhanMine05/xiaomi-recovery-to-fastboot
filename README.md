# Xiaomi Recovery-to-Fastboot Studio

[![Test & Build Windows EXE](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/actions/workflows/build-windows.yml/badge.svg)](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/actions/workflows/build-windows.yml)

A Windows desktop workstation built with **Python 3.11+ and PySide6 (Qt6)** that converts Xiaomi / Redmi / POCO Recovery ROMs (`.zip` containing `payload.bin`, MIUI 13-14+ / HyperOS on A/B & Virtual A/B devices) into ready-to-flash Fastboot ROMs — complete with live Fastboot device querying, `vendor_boot.img` AVB fstab bypass patching, external binary management, and a safe built-in direct flasher.

## Key Capabilities

- **Fast Pre-Extraction ROM Inspector**: Reads `META-INF/com/android/metadata`, `payload_properties.txt`, and `dynamic_partitions_info.txt` directly inside the `.zip` archive and runs `payload-dumper-go.exe -l` to list every partition and exact byte size before extracting anything.
- **Interactive Partition Table & Storage Telemetry**: Classifies **Logical / Dynamic** vs **Physical / Bootloader** partitions from `dynamic_partitions_info.txt` (with automatic fallback list), offers per-partition checkboxes, search/type filters, and a live segmented storage & `super.img` budget bar.
- **Dual Conversion Pipelines**:
  - **Hybrid Fastboot (`fastbootd`) — Default**: Fast, lower disk overhead, flashes physical partitions in bootloader and logical partitions in userspace `fastbootd`.
  - **MiFlash `super.img` (`lpmake`) — Advanced**: Repacks selected logical partitions into a sparse `images/super.img` (`--sparse`, A/B `_a`/`_b` metadata slots) with pre-flight overflow validation and optional cleanup of intermediate logical `.img` files.
- **`vendor_boot.img` AVB Bypass Patcher (VNDRBOOT v3/v4)**:
  - Unpacks `vendor_boot.img` ramdisks (LZ4 Legacy / LZ4 Frame / GZIP / Raw CPIO), strips `avb`, `avb=...`, `avb_keys=...`, and `verify` flags from `fstab.*` while preserving `userdata` encryption, rebuilds headers + `vendor_ramdisk_table`, and recalculates the `AVB0` SHA-256 hash descriptor & `AVBf` footer (tested against HyperOS / Redmi K90 Pro Max / POCO F8 Ultra v4 images).
  - Supports both automatic patching during ROM conversion and 1-click standalone `vendor_boot.img` patching.
- **Live Fastboot Device Reader**: Queries `product`, `partition-size:super`, `slot-count`, `current-slot`, `unlocked`, and `anti`, auto-populates `super.img` parameters, and alerts prominently on codename mismatch.
- **Strict Anti-Brick Safety Architecture**:
  - **Never generates `flash_all_lock.bat`** or any `fastboot oem lock` / `flashing lock` command.
  - Every generated `flash_all.bat` and `flash_all_except_data.bat` embeds an exact `fastboot getvar product` codename check (non-skippable) and interactive Skip / Retry / Abort handling for individual partition errors.
  - Optional **Disable AVB / dm-verity** toggle adds `--disable-verity --disable-verification` for `vbmeta`, `vbmeta_system`, and `vbmeta_vendor`.
  - Disk space pre-check before starting multi-GB extractions.
- **Built-in Direct Flasher**:
  - Automated 3-layer pre-flight checks (Fastboot connected, Bootloader unlocked, Codename match) and explicit double confirmation (with extra destructive warning + codename entry for Clean Flash).
  - Optional **Skip `abl`**, **Skip `init_boot`**, and **Auto-reboot after flashing** toggle.
  - Sequential non-blocking `QProcess` execution with automatic `fastbootd` transition handling and interactive **Skip / Retry / Stop** prompt whenever a partition fails (with extra bootloop warning for critical boot/system partitions).
- **Managed External Tools (`./bin/`)**: Auto-detects `payload-dumper-go.exe`, `platform-tools/` (`fastboot.exe`, `AdbWinApi.dll`, `AdbWinUsbApi.dll`), and statically linked Windows `lpmake.exe`, with 1-click Auto-Download, integrity checks, and manual local binary overrides.
- **Bilingual UI (Vietnamese default / English)**: Instant switcher backed by `locales/vi.json` and `locales/en.json`.

## Setup & Running from Source

Requires **Windows 10/11** and **Python 3.11+**.

```powershell
git clone https://github.com/NhanMine05/xiaomi-recovery-to-fastboot.git
cd xiaomi-recovery-to-fastboot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## Quick Usage Guide

1. **Install External Binaries**: Open **Tools & Binaries** (`Công cụ & Binary`) and click **Download All Missing** (or browse to existing local binaries). `payload-dumper-go.exe` and `platform-tools/` are required for core conversion; `lpmake.exe` is only needed for MiFlash `super.img` mode.
2. **Inspect & Convert ROM**:
   - Drag and drop a Xiaomi Recovery `.zip` (must contain `payload.bin`) onto the **Convert ROM** tab.
   - Verify the detected device codename, HyperOS/MIUI version, and partition table.
   - Choose **Hybrid Fastboot (`fastbootd`)** (recommended) or **MiFlash `super.img` (`lpmake`)**.
   - Optionally enable **Disable AVB (`vbmeta*`)**, **Patch `vendor_boot.img` AVB bypass**, or `.zip`/`.tgz` archive export, then click **Start Conversion**.
3. **Flash Directly (Optional)**:
   - Click **Open in Flash Tab** after conversion (or browse any Fastboot ROM folder).
   - Connect your unlocked Xiaomi device in Fastboot mode and click **Read from Connected Device**.
   - Configure optional **Skip `abl`**, **Skip `init_boot`**, and **Auto-reboot** toggles, choose **Update (Keep Data)** or **Clean Flash (Format Data)**, and complete the double confirmation dialog.

## Running Automated Unit Tests

```powershell
pytest -v
```

## Building a Standalone Windows `.exe` (PyInstaller)

```powershell
pip install -r requirements.txt
pyinstaller --clean --noconfirm build.spec
```

The standalone executable will be generated at `dist\XiaomiRecoveryToFastbootStudio.exe`. GitHub Actions also runs `pytest` and builds the `.exe` automatically on every push to `main` and publishes a GitHub Release on `v*` tags.
