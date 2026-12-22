"""Core data models, constants, and path utilities."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional


APP_NAME = "Xiaomi Recovery-to-Fastboot Studio"
APP_VERSION = "1.2.0"

IS_WINDOWS = os.name == "nt"
IS_LINUX = sys.platform.startswith("linux")
EXE_SUFFIX = ".exe" if IS_WINDOWS else ""

# Fallback logical partition names when dynamic_partitions_info.txt is missing or empty.
DEFAULT_LOGICAL_PARTITIONS: frozenset[str] = frozenset(
    {
        "system",
        "system_ext",
        "product",
        "vendor",
        "odm",
        "mi_ext",
        "system_dlkm",
        "vendor_dlkm",
        "odm_dlkm",
        "my_product",
    }
)

STRICT_DECIMAL_INT_RE = re.compile(r"^\d+$")
STRICT_HEX_INT_RE = re.compile(r"^0[xX][0-9a-fA-F]+$")

MODEM_BASE_NAMES: frozenset[str] = frozenset({"modem", "modemfirmware"})

# Standard Android SDK level -> Android marketing version mapping.
SDK_TO_ANDROID_VERSION: Dict[str, str] = {
    "30": "11",
    "31": "12",
    "32": "12L",
    "33": "13",
    "34": "14",
    "35": "15",
    "36": "16",
}

DEFAULT_SUPER_METADATA_SIZE = 65536
DEFAULT_SUPER_METADATA_SLOTS = 2
DEFAULT_SUPER_GROUP_OVERHEAD = 4 * 1024 * 1024  # 4 MiB reserved for super metadata/alignment
LPMAKE_BLOCK_SIZE = 4096


class ConversionMode(str, Enum):
    HYBRID_FASTBOOTD = "hybrid_fastbootd"
    MIFLASH_SUPER = "miflash_super"


class ArchiveFormat(str, Enum):
    NONE = "none"
    ZIP = "zip"
    TGZ = "tgz"


class FlashMode(str, Enum):
    UPDATE_KEEP_DATA = "update_keep_data"
    CLEAN_WIPE_DATA = "clean_wipe_data"


class PartitionType(str, Enum):
    PHYSICAL = "physical"
    LOGICAL = "logical"


class RebootTarget(str, Enum):
    SYSTEM = "system"
    BOOTLOADER = "bootloader"
    FASTBOOTD = "fastbootd"
    RECOVERY = "recovery"
    EDL = "edl"


class SlotTarget(str, Enum):
    DEFAULT = "default"
    SLOT_A = "a"
    SLOT_B = "b"
    BOTH = "both"


def _get_xdg_data_dir() -> Path:
    """Return per-user writable data directory on Linux/POSIX (respects XDG_DATA_HOME)."""
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    target = base / "xiaomi-recovery-to-fastboot"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _is_dir_writable(path: Path) -> bool:
    try:
        return path.is_dir() and os.access(path, os.W_OK)
    except OSError:
        return False


def get_app_root() -> Path:
    """Return writable base directory (beside binary when writable, else XDG user data dir on Linux)."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if IS_WINDOWS or _is_dir_writable(exe_dir):
            return exe_dir
        return _get_xdg_data_dir()

    src_root = Path(__file__).resolve().parent.parent
    if IS_WINDOWS or _is_dir_writable(src_root):
        return src_root
    return _get_xdg_data_dir()


def get_resource_path(*parts: str) -> Path:
    """Return path to bundled read-only resources (locales, assets)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        candidate = base.joinpath(*parts)
        if candidate.exists():
            return candidate
    src_candidate = Path(__file__).resolve().parent.parent.joinpath(*parts)
    if src_candidate.exists():
        return src_candidate
    return get_app_root().joinpath(*parts)


def get_bin_dir() -> Path:
    """Return ./bin directory under the application root."""
    return get_app_root() / "bin"


def format_bytes(num_bytes: int) -> str:
    """Format byte counts into clean human-readable units."""
    if num_bytes < 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(num_bytes)
    idx = 0
    while value >= 1024.0 and idx < len(units) - 1:
        value /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(value)} B"
    if value >= 100:
        return f"{value:.1f} {units[idx]}"
    return f"{value:.2f} {units[idx]}"


def parse_size_bytes(raw: str, assume_hex_if_plain: bool = False) -> int:
    """Parse a byte size from decimal ('9126805504'), hex ('0x220000000'), or suffixed text.

    Raises ValueError if the input cannot be parsed as a non-negative integer.
    """
    text = raw.strip().replace(",", "").replace("_", "").replace(" ", "")
    if not text:
        raise ValueError("Empty size string")

    lower = text.lower()
    if lower.startswith("0x"):
        val = int(lower, 16)
        if val < 0:
            raise ValueError("Size must be non-negative")
        return val

    if assume_hex_if_plain and all(c in "0123456789abcdef" for c in lower):
        val = int(lower, 16)
        if val < 0:
            raise ValueError("Size must be non-negative")
        return val

    # Handle explicit hex letters without 0x prefix
    if any(c in "abcdef" for c in lower) and all(c in "0123456789abcdef" for c in lower):
        val = int(lower, 16)
        if val < 0:
            raise ValueError("Size must be non-negative")
        return val

    # Handle optional size suffixes like MB, MiB, GB, GiB, KB, KiB, B
    suffix_multipliers = [
        ("tib", 1024**4),
        ("gib", 1024**3),
        ("mib", 1024**2),
        ("kib", 1024),
        ("tb", 1000**4),
        ("gb", 1000**3),
        ("mb", 1000**2),
        ("kb", 1000),
        ("b", 1),
    ]
    for suffix, mult in suffix_multipliers:
        if lower.endswith(suffix) and len(lower) > len(suffix):
            num_part = lower[: -len(suffix)]
            val = int(round(float(num_part) * mult))
            if val < 0:
                raise ValueError("Size must be non-negative")
            return val

    val = int(lower, 10)
    if val < 0:
        raise ValueError("Size must be non-negative")
    return val


def parse_strict_super_size(raw: str) -> int:
    """Strictly parse a positive super partition size: base-10 integer bytes or 0x-prefixed hex.

    Rejects empty values, zero/negative numbers, suffixes (e.g. '9GB'), and plain hex without '0x'.
    """
    text = raw.strip()
    if not text:
        raise ValueError("Super partition size is required.")

    if STRICT_DECIMAL_INT_RE.match(text):
        val = int(text, 10)
    elif STRICT_HEX_INT_RE.match(text):
        val = int(text, 16)
    else:
        raise ValueError(
            "Invalid format. Enter a positive integer in bytes (e.g. 9126805504) "
            "or a 0x-prefixed hex value (e.g. 0x220000000)."
        )

    if val <= 0:
        raise ValueError("Super partition size must be greater than 0 bytes.")
    return val


def normalize_partition_base_name(name: str) -> str:
    """Normalize a partition or .img filename to its lowercase slot-less base name."""
    base = name.strip().lower()
    if base.endswith(".img"):
        base = base[:-4]
    for suffix in ("_ab", "_a", "_b"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    return base


def is_modem_partition(name: str) -> bool:
    """Return True if name matches modem / modemfirmware (including _a / _b / _ab slot variants)."""
    return normalize_partition_base_name(name) in MODEM_BASE_NAMES


def is_boot_partition(name: str) -> bool:
    """Return True ONLY for boot / boot.img (and boot_a / boot_b), never init_boot or vendor_boot."""
    return normalize_partition_base_name(name) == "boot"


def align_up(size: int, alignment: int = LPMAKE_BLOCK_SIZE) -> int:
    """Round size up to the next multiple of alignment."""
    if alignment <= 1:
        return size
    return ((size + alignment - 1) // alignment) * alignment


def get_subprocess_creation_flags() -> int:
    """Return CREATE_NO_WINDOW on Windows so subprocesses never flash console windows."""
    if os.name == "nt":
        return 0x08000000  # subprocess.CREATE_NO_WINDOW
    return 0


@dataclass
class PartitionInfo:
    name: str
    size_bytes: int
    partition_type: PartitionType = PartitionType.PHYSICAL
    selected: bool = True

    @property
    def is_logical(self) -> bool:
        return self.partition_type == PartitionType.LOGICAL

    @property
    def formatted_size(self) -> str:
        return format_bytes(self.size_bytes)


@dataclass
class DynamicPartitionInfo:
    group_name: str = "qti_dynamic_partitions"
    group_size: Optional[int] = None
    super_device_size: Optional[int] = None
    partition_list: List[str] = field(default_factory=list)
    virtual_ab: bool = False
    virtual_ab_compression: bool = False
    all_groups: Dict[str, int] = field(default_factory=dict)


@dataclass
class RomInfo:
    zip_path: Path
    zip_size_bytes: int
    codename: str = ""
    allowed_codenames: List[str] = field(default_factory=list)
    miui_or_hyperos_version: str = ""
    android_version: str = ""
    sdk_level: str = ""
    security_patch: str = ""
    post_build: str = ""
    ota_type: str = ""
    payload_size_bytes: int = 0
    payload_properties: Dict[str, str] = field(default_factory=dict)
    dynamic_info: DynamicPartitionInfo = field(default_factory=DynamicPartitionInfo)
    partitions: List[PartitionInfo] = field(default_factory=list)
    used_logical_fallback: bool = False
    inspection_warnings: List[str] = field(default_factory=list)

    @property
    def logical_partitions(self) -> List[PartitionInfo]:
        return [p for p in self.partitions if p.is_logical]

    @property
    def physical_partitions(self) -> List[PartitionInfo]:
        return [p for p in self.partitions if not p.is_logical]

    @property
    def total_extracted_bytes(self) -> int:
        return sum(p.size_bytes for p in self.partitions if p.selected)

    @property
    def selected_logical_bytes(self) -> int:
        return sum(p.size_bytes for p in self.partitions if p.selected and p.is_logical)

    @property
    def selected_physical_bytes(self) -> int:
        return sum(p.size_bytes for p in self.partitions if p.selected and not p.is_logical)


@dataclass
class DeviceInfo:
    serial: str = ""
    connection_mode: str = ""  # "fastboot", "fastbootd", "adb", "adb_recovery", "adb_sideload", "adb_unauthorized"
    product: str = ""
    super_size_bytes: Optional[int] = None
    super_size_raw: str = ""
    slot_count: Optional[int] = None
    current_slot: str = ""
    unlocked: Optional[bool] = None
    unlocked_raw: str = ""
    anti: str = ""
    is_userspace: Optional[bool] = None
    raw_vars: Dict[str, str] = field(default_factory=dict)
    transport: str = "fastboot"  # "fastboot" | "adb"
    adb_state: str = ""  # "device" | "recovery" | "sideload" | "unauthorized" | "offline"
    model: str = ""
    android_version: str = ""

    @property
    def is_connected(self) -> bool:
        return bool(self.serial)

    @property
    def is_fastboot(self) -> bool:
        return self.is_connected and self.transport == "fastboot"

    @property
    def is_adb(self) -> bool:
        return self.is_connected and self.transport == "adb"

    @property
    def is_fastbootd(self) -> bool:
        return self.is_fastboot and (
            self.is_userspace is True or self.connection_mode.lower() == "fastbootd"
        )


@dataclass
class SuperBuildConfig:
    super_size_bytes: int
    group_name: str = "qti_dynamic_partitions"
    group_size_bytes: Optional[int] = None
    metadata_size: int = DEFAULT_SUPER_METADATA_SIZE
    metadata_slots: int = DEFAULT_SUPER_METADATA_SLOTS
    cleanup_logical_images: bool = True
    super_size_raw: Optional[str] = None

    @property
    def effective_group_size(self) -> int:
        if self.group_size_bytes and self.group_size_bytes > 0:
            return self.group_size_bytes
        return max(0, self.super_size_bytes - DEFAULT_SUPER_GROUP_OVERHEAD)


@dataclass
class ConversionConfig:
    rom_info: RomInfo
    output_dir: Path
    mode: ConversionMode = ConversionMode.HYBRID_FASTBOOTD
    selected_partitions: List[str] = field(default_factory=list)
    patch_vendor_boot_avb: bool = False
    skip_modem: bool = False
    skip_boot: bool = False
    archive_format: ArchiveFormat = ArchiveFormat.NONE
    super_config: Optional[SuperBuildConfig] = None
    concurrency: int = 4
    skip_disk_check: bool = False


@dataclass
class ToolStatus:
    key: str
    display_name: str
    found: bool
    path: Optional[Path] = None
    is_custom_override: bool = False
    version_info: str = ""
    missing_files: List[str] = field(default_factory=list)
    required_for: str = ""
    download_url: str = ""


@dataclass
class FlashStep:
    index: int
    phase: str  # "bootloader", "transition", "fastbootd", "finalize"
    label: str
    args: List[str]
    partition_name: str = ""
    is_destructive: bool = False
    wait_for_fastbootd: bool = False


@dataclass
class FlashPlan:
    rom_dir: Path
    codename: str
    allowed_codenames: List[str]
    conversion_mode: ConversionMode
    flash_mode: FlashMode
    steps: List[FlashStep] = field(default_factory=list)
    fastboot_exe: Optional[Path] = None
    warnings: List[str] = field(default_factory=list)
    skipped_by_option: List[str] = field(default_factory=list)
    auto_reboot: bool = True
