"""Fast pre-extraction Recovery ROM (.zip) metadata and payload.bin partition inspector."""

from __future__ import annotations

import re
import subprocess
import threading
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal

from core.log_sanitizer import decode_subprocess_bytes
from core.models import (
    DEFAULT_LOGICAL_PARTITIONS,
    DynamicPartitionInfo,
    PartitionInfo,
    PartitionType,
    RomInfo,
    SDK_TO_ANDROID_VERSION,
    get_subprocess_creation_flags,
    parse_size_bytes,
)


ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
ANDROID_FINGERPRINT_RE = re.compile(r"^[^/]+/[^/]+/[^:]+:(\d+(?:\.\d+)?)/[^/]+/([^:]+)")
PAREN_PART_RE = re.compile(
    r"([a-zA-Z0-9_.\-]+)\s*\(\s*([0-9][0-9.,]*\s*(?:TiB|GiB|MiB|KiB|TB|GB|MB|KB|B|bytes)?)\s*\)",
    re.IGNORECASE,
)
COLON_PART_RE = re.compile(
    r"^\s*([a-zA-Z0-9_.\-]+)\s*:\s*([0-9][0-9.,]*\s*(?:TiB|GiB|MiB|KiB|TB|GB|MB|KB|B|bytes)?)\s*$",
    re.IGNORECASE,
)
SPACE_PART_RE = re.compile(
    r"^\s*([a-zA-Z0-9_.\-]+)\s{2,}([0-9][0-9.,]*\s*(?:TiB|GiB|MiB|KiB|TB|GB|MB|KB|B|bytes)?)\s*$",
    re.IGNORECASE,
)


class RomInspectionError(RuntimeError):
    """Base error for ROM inspection failures."""


class InvalidRomError(RomInspectionError):
    """Raised when the ZIP is invalid or does not contain payload.bin."""


class MissingDumperError(RomInspectionError):
    """Raised when payload-dumper-go.exe is missing."""


def parse_key_value_text(text: str) -> Dict[str, str]:
    """Parse Android key=value metadata files safely."""
    result: Dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip()
    return result


def parse_dynamic_partitions_info(text: str) -> DynamicPartitionInfo:
    """Parse dynamic_partitions_info.txt from an Android A/B or VAB Recovery ROM."""
    kv = parse_key_value_text(text)
    groups_raw = kv.get("super_partition_groups", "").strip()
    group_names = [g for g in re.split(r"[\s,]+", groups_raw) if g]

    primary_group = group_names[0] if group_names else "qti_dynamic_partitions"
    all_groups: Dict[str, int] = {}
    partitions: List[str] = []
    seen: set[str] = set()

    for grp in group_names:
        size_raw = kv.get(f"super_{grp}_group_size", "")
        if size_raw:
            try:
                all_groups[grp] = parse_size_bytes(size_raw)
            except ValueError:
                pass
        plist_raw = kv.get(f"super_{grp}_partition_list", "")
        for part in re.split(r"[\s,]+", plist_raw.strip()):
            if part and part not in seen:
                seen.add(part)
                partitions.append(part)

    # Also catch any super_*_partition_list keys even if super_partition_groups was omitted
    if not group_names:
        for key, value in kv.items():
            m = re.match(r"^super_(.+)_partition_list$", key)
            if m:
                grp = m.group(1)
                primary_group = grp
                for part in re.split(r"[\s,]+", value.strip()):
                    if part and part not in seen:
                        seen.add(part)
                        partitions.append(part)
            m_sz = re.match(r"^super_(.+)_group_size$", key)
            if m_sz:
                try:
                    all_groups[m_sz.group(1)] = parse_size_bytes(value)
                except ValueError:
                    pass

    group_size = all_groups.get(primary_group)
    super_dev_size: Optional[int] = None
    for dev_key in ("super_super_device_size", "super_block_device_size"):
        if dev_key in kv:
            try:
                super_dev_size = parse_size_bytes(kv[dev_key])
                break
            except ValueError:
                pass

    return DynamicPartitionInfo(
        group_name=primary_group,
        group_size=group_size,
        super_device_size=super_dev_size,
        partition_list=partitions,
        virtual_ab=kv.get("virtual_ab", "").lower() == "true",
        virtual_ab_compression=kv.get("virtual_ab_compression", "").lower() == "true",
        all_groups=all_groups,
    )


def extract_metadata_summary(meta: Dict[str, str]) -> Tuple[str, List[str], str, str, str, str]:
    """Return (codename, allowed_codenames, miui_ver, android_ver, sdk_level, security_patch)."""
    pre_device_raw = meta.get("pre-device", "").strip()
    allowed_codenames = [
        tok.strip() for tok in re.split(r"[,|;/\s]+", pre_device_raw) if tok.strip()
    ]
    codename = allowed_codenames[0] if allowed_codenames else ""

    post_build = meta.get("post-build", "").strip()
    incremental = meta.get("post-build-incremental", "").strip()
    sdk_level = meta.get("post-sdk-level", "").strip()
    security_patch = meta.get("post-security-patch-level", "").strip()

    android_ver = ""
    if post_build:
        m = ANDROID_FINGERPRINT_RE.match(post_build)
        if m:
            android_ver = m.group(1)
            if not incremental:
                incremental = m.group(2)
        if not codename:
            # Extract device from Brand/Product/Device:Android/...
            parts = post_build.split("/")
            if len(parts) >= 3:
                dev = parts[2].split(":")[0].strip()
                if dev:
                    codename = dev
                    allowed_codenames = [dev]

    if not android_ver and sdk_level in SDK_TO_ANDROID_VERSION:
        android_ver = SDK_TO_ANDROID_VERSION[sdk_level]

    return codename, allowed_codenames, incremental, android_ver, sdk_level, security_patch


def _parse_dumper_size(raw: str) -> int:
    cleaned = raw.strip().replace(",", "")
    if cleaned.lower().endswith("bytes"):
        cleaned = cleaned[:-5].strip()
    try:
        return parse_size_bytes(cleaned)
    except ValueError:
        return 0


def parse_payload_dumper_list_output(output: str) -> List[Tuple[str, int]]:
    """Parse stdout/stderr of `payload-dumper-go -l <rom_zip>` into [(name, size_bytes)]."""
    cleaned = ANSI_ESCAPE_RE.sub("", output)
    results: List[Tuple[str, int]] = []
    seen: set[str] = set()

    def _add(name: str, size_str: str) -> None:
        key = name.strip()
        if not key or key.lower() in {"payload.bin", "found", "partitions", "total"}:
            return
        if key not in seen:
            seen.add(key)
            results.append((key, _parse_dumper_size(size_str)))

    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("payload version") or low.startswith("file ") or low.startswith("please"):
            continue
        if low.startswith("found partitions"):
            # Handle inline list after "Found partitions: boot (100 MB), ..."
            after = line.split(":", 1)[1] if ":" in line else ""
            for m in PAREN_PART_RE.finditer(after):
                _add(m.group(1), m.group(2))
            continue

        paren_matches = list(PAREN_PART_RE.finditer(line))
        if paren_matches:
            for m in paren_matches:
                _add(m.group(1), m.group(2))
            continue

        m_colon = COLON_PART_RE.match(line)
        if m_colon:
            _add(m_colon.group(1), m_colon.group(2))
            continue

        m_space = SPACE_PART_RE.match(line)
        if m_space:
            _add(m_space.group(1), m_space.group(2))
            continue

    return results


def classify_partitions(
    raw_partitions: List[Tuple[str, int]],
    dynamic_info: DynamicPartitionInfo,
) -> Tuple[List[PartitionInfo], bool]:
    """Classify each partition as Logical or Physical.

    Uses dynamic_partitions_info.txt partition_list primarily; falls back to
    DEFAULT_LOGICAL_PARTITIONS if the dynamic partition list is empty.
    """
    if dynamic_info.partition_list:
        logical_set = set(dynamic_info.partition_list)
        used_fallback = False
    else:
        logical_set = set(DEFAULT_LOGICAL_PARTITIONS)
        used_fallback = True

    classified: List[PartitionInfo] = []
    for name, size_bytes in raw_partitions:
        ptype = PartitionType.LOGICAL if name in logical_set else PartitionType.PHYSICAL
        classified.append(
            PartitionInfo(
                name=name,
                size_bytes=size_bytes,
                partition_type=ptype,
                selected=True,
            )
        )
    return classified, used_fallback


def _read_zip_text_entry(zf: zipfile.ZipFile, candidates: Tuple[str, ...]) -> Optional[str]:
    names_map = {n.lower(): n for n in zf.namelist()}
    for candidate in candidates:
        real = names_map.get(candidate.lower())
        if real:
            try:
                return zf.read(real).decode("utf-8", errors="replace")
            except Exception:
                return None
    return None


def inspect_rom_zip(
    zip_path: Path,
    payload_dumper_exe: Optional[Path],
    cancel_event: Optional[threading.Event] = None,
) -> RomInfo:
    """Inspect a Xiaomi Recovery ROM .zip without extracting the archive.

    1. Validates ZIP integrity and payload.bin presence.
    2. Reads META-INF/com/android/metadata, payload_properties.txt, dynamic_partitions_info.txt.
    3. Runs `payload-dumper-go.exe -l <zip_path>` to list partitions and sizes.
    """
    zip_path = Path(zip_path)
    if not zip_path.is_file():
        raise InvalidRomError(f"ROM file not found: {zip_path}")

    zip_size = zip_path.stat().st_size
    warnings: List[str] = []

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = {i.filename.lower(): i for i in zf.infolist()}
            payload_entry = infos.get("payload.bin")
            if payload_entry is None:
                raise InvalidRomError(
                    "Invalid Recovery ROM: 'payload.bin' was not found inside this .zip archive. "
                    "Only payload.bin-based Recovery ROMs (MIUI 13-14+ / HyperOS A/B & VAB) are supported."
                )
            payload_size = payload_entry.file_size

            meta_text = _read_zip_text_entry(
                zf, ("META-INF/com/android/metadata", "metadata")
            )
            props_text = _read_zip_text_entry(zf, ("payload_properties.txt",))
            dyn_text = _read_zip_text_entry(zf, ("dynamic_partitions_info.txt",))
    except InvalidRomError:
        raise
    except zipfile.BadZipFile as exc:
        raise InvalidRomError(
            f"Corrupt or unreadable .zip archive: {zip_path.name}"
        ) from exc
    except OSError as exc:
        raise InvalidRomError(f"Unable to open {zip_path.name}: {exc}") from exc

    meta = parse_key_value_text(meta_text) if meta_text else {}
    if not meta_text:
        warnings.append("META-INF/com/android/metadata not found; codename may require manual check.")

    payload_props = parse_key_value_text(props_text) if props_text else {}
    if dyn_text:
        dynamic_info = parse_dynamic_partitions_info(dyn_text)
    else:
        dynamic_info = DynamicPartitionInfo()
        warnings.append(
            "dynamic_partitions_info.txt not found; using built-in logical partition fallback list."
        )

    codename, allowed_codenames, miui_ver, android_ver, sdk_level, sec_patch = (
        extract_metadata_summary(meta)
    )

    if not payload_dumper_exe or not payload_dumper_exe.is_file():
        raise MissingDumperError(
            "payload-dumper-go.exe is missing. Open the Tools tab to download it automatically."
        )

    if cancel_event and cancel_event.is_set():
        raise RomInspectionError("Inspection cancelled.")

    cmd = [str(payload_dumper_exe), "-l", str(zip_path)]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=get_subprocess_creation_flags(),
        )
        output_chunks: List[bytes] = []
        assert proc.stdout is not None
        while True:
            if cancel_event and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise RomInspectionError("Inspection cancelled.")
            chunk = proc.stdout.read(4096)
            if not chunk and proc.poll() is not None:
                break
            if chunk:
                output_chunks.append(chunk)
        rc = proc.wait()
        combined_output = decode_subprocess_bytes(b"".join(output_chunks))
    except RomInspectionError:
        raise
    except OSError as exc:
        raise RomInspectionError(f"Failed to execute payload-dumper-go.exe: {exc}") from exc

    if rc != 0:
        raise RomInspectionError(
            f"payload-dumper-go -l failed (exit {rc}): {combined_output.strip()[:300]}"
        )

    raw_partitions = parse_payload_dumper_list_output(combined_output)
    if not raw_partitions:
        raise RomInspectionError(
            "payload-dumper-go succeeded but no partitions could be parsed from its output."
        )

    partitions, used_fallback = classify_partitions(raw_partitions, dynamic_info)

    return RomInfo(
        zip_path=zip_path,
        zip_size_bytes=zip_size,
        codename=codename,
        allowed_codenames=allowed_codenames,
        miui_or_hyperos_version=miui_ver,
        android_version=android_ver,
        sdk_level=sdk_level,
        security_patch=sec_patch,
        post_build=meta.get("post-build", ""),
        ota_type=meta.get("ota-type", ""),
        payload_size_bytes=payload_size,
        payload_properties=payload_props,
        dynamic_info=dynamic_info,
        partitions=partitions,
        used_logical_fallback=used_fallback,
        inspection_warnings=warnings,
    )


class RomInspectorWorker(QThread):
    """Non-blocking Qt worker running ROM inspection off the main UI thread."""

    finished_ok = Signal(object)  # RomInfo
    failed = Signal(str, str)  # error_type, message
    log_message = Signal(str, str)

    def __init__(
        self,
        zip_path: Path,
        payload_dumper_exe: Optional[Path],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.zip_path = Path(zip_path)
        self.payload_dumper_exe = payload_dumper_exe
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        self.log_message.emit("INFO", f"Inspecting Recovery ROM: {self.zip_path.name}")
        try:
            info = inspect_rom_zip(
                self.zip_path,
                self.payload_dumper_exe,
                cancel_event=self._cancel_event,
            )
            self.log_message.emit(
                "OK",
                f"Detected device={info.codename or 'unknown'}, "
                f"{len(info.partitions)} partitions "
                f"({len(info.logical_partitions)} logical, {len(info.physical_partitions)} physical).",
            )
            self.finished_ok.emit(info)
        except InvalidRomError as exc:
            self.log_message.emit("ERROR", str(exc))
            self.failed.emit("invalid_rom", str(exc))
        except MissingDumperError as exc:
            self.log_message.emit("ERROR", str(exc))
            self.failed.emit("missing_tool", str(exc))
        except RomInspectionError as exc:
            self.log_message.emit("WARN", str(exc))
            self.failed.emit("inspection_error", str(exc))
        except Exception as exc:
            self.log_message.emit("ERROR", f"Unexpected inspection error: {exc}")
            self.failed.emit("unexpected", str(exc))
