# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Python 3.11+ with PySide6 (Qt6) for Windows Desktop, packaged via PyInstaller.

## Users

Xiaomi, Redmi, and POCO power users, ROM maintainers, and service technicians on Windows PCs converting Recovery ROM `.zip` packages (`payload.bin`, MIUI 13-14+ / HyperOS on A/B & VAB devices) into ready-to-flash Fastboot ROMs and flashing them safely.

## Product Purpose

Eliminate fragile manual CLI pipelines (`payload-dumper-go`, `lpmake`, hand-edited `.bat` scripts, raw `fastboot` commands) by giving Windows users a single reliable desktop workstation to inspect Recovery ROM metadata and partitions, convert to Hybrid `fastbootd` or MiFlash `super.img` Fastboot ROMs, manage required CLI binaries, verify connected Fastboot devices, and execute safe direct flashing.

## Positioning

Combines fast pre-extraction `.zip` inspection, dual conversion pipelines (universal Hybrid `fastbootd` and MiFlash-compatible sparse `super.img` with live `fastboot getvar` auto-fill and overflow pre-flight validation), and a strict anti-brick safety architecture that never emits bootloader relock commands and enforces codename guards in every generated script.

## Operating Context

Windows desktop workstation with USB-connected Xiaomi/Redmi/POCO handsets in Fastboot/fastbootd mode, multi-gigabyte ROM archives on local storage, and bundled CLI tools under `./bin/` (`payload-dumper-go.exe`, `platform-tools/`, `lpmake.exe`). Bilingual workflow defaulting to Vietnamese with instant switch to English.

## Capabilities and Constraints

- Inspect Recovery `.zip` archives (`META-INF/com/android/metadata`, `payload_properties.txt`, `dynamic_partitions_info.txt`, `payload-dumper-go -l`) without full extraction.
- Convert selected partitions in Hybrid `fastbootd` mode (default) or MiFlash `super.img` (`lpmake --sparse`) mode.
- Strict safety rule: never generate `flash_all_lock.bat` or any `fastboot oem lock` command.
- Every generated `.bat` script checks `fastboot getvar product` against the ROM codename and aborts on mismatch.
- Optional AVB/dm-verity disable flags (`--disable-verity --disable-verification`) for `vbmeta*`.
- Disk space pre-check before conversion (~2.5x for `fastbootd`, ~3.5x+ for `super.img`/archiving).
- Live Fastboot device reader (`product`, `partition-size:super`, `slot-count`, `current-slot`, `unlocked`, `anti`) with prominent codename mismatch warning.
- Built-in direct flasher with automated pre-flight checks (Fastboot connected, bootloader unlocked, codename match) and explicit double confirmation (extra destructive warning for Clean Flash / format data).
- Tools manager detecting `./bin/` binaries with 1-click auto-download and manual local binary override.
- Non-blocking background execution (`QThread` / `QProcess`) with real-time progress, live colored log streaming, and clean Cancel/Abort terminating child processes.
- Instant Vietnamese (default) / English language switch backed by `locales/vi.json` and `locales/en.json`.

## Product Principles

- **Safety before speed**: Codename guards, unlocked-bootloader checks, disk/super-size validation, double confirmation for data wipe, and zero bootloader-relock code paths.
- **Inspect before committing disk I/O**: Surface device codename, build version, dynamic group, and exact partition sizes before extracting multi-GB payloads.
- **Transparency at every step**: Real-time subprocess logs, exact fastboot/lpmake commands, clear step indicators, and actionable recovery messages on every error.
- **Responsive under heavy I/O**: Never freeze the Qt event loop; always support safe cancellation.

## Accessibility & Inclusion

Bilingual Vietnamese (default) and English UI, full keyboard navigation with visible focus states, WCAG AA contrast (>=4.5:1) in dark mode, status never conveyed by color alone (always paired with crisp SVG icon and explicit label), and non-truncated tabular numeric data for partition sizes and hex values.
