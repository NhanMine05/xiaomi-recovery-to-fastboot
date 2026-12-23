"""Complete engine ported from K100ProMax_Tool_1.31_VI (k100pm_tool.bat + helpers).

Covers all 17 main menu items, all [15] submenu utilities, CVE-2026-98260 & CVE-2026-64560
temporary root exploits, Fake-Relock/Unlock/Restore workflows, partition backup, KSU APK &
module batch install, scrcpy presets, wireless ADB, screenshot/record, OTA toggle, diagnostics,
self-test (SHA-256 payload verification), process release, red-exclamation rescue guide, and
manual command console with destructive-command confirmation guard.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal

from core.models import IS_WINDOWS, get_app_root, get_resource_path, get_subprocess_creation_flags

PROFILES_FILENAME = "unlock_profiles.json"


def get_default_k100_root() -> Path:
    """Return bundled vendor/k100pm directory (PyInstaller _MEIPASS-safe) or fallback path."""
    bundled = get_resource_path("vendor", "k100pm")
    if bundled.is_dir():
        return bundled
    return Path(r"c:\Users\nhan\Downloads\Telegram Desktop\K100ProMax_Tool_1.31_VI")


DEFAULT_K100_ROOT = get_default_k100_root()
DEFAULT_UNLOCK_DATA_DIR = DEFAULT_K100_ROOT / "bin"


def get_k100_work_dir(k100_root: Optional[Path] = None) -> Path:
    """Return writable directory for logs, _tmp, _out, _backup (beside .exe when using bundled assets)."""
    if k100_root is None:
        return get_app_root() / "k100_data"
    root = normalize_k100_root(k100_root)
    bundled = get_resource_path("vendor", "k100pm")
    try:
        if root.resolve() == bundled.resolve():
            return get_app_root() / "k100_data"
    except OSError:
        pass
    if "_mei" in str(root).lower():
        return get_app_root() / "k100_data"
    return root

TOOL_VERSION_LABEL = "1.31 VI"
AUTHOR_INFO = "CoolApk LZShuiJun · QQ: 2601459714"
BLK_PREFIX = "/dev/block/by-name"
OTA_PACKAGE = "com.android.updater"
KSU_PACKAGE = "me.weishu.kernelsu"

# Exact timeouts/rounds from k100pm_tool.bat
T_WAIT_ADB = 300
T_WAIT_FB = 300
T_WAIT_BOOT = 600
T_WAIT_BACK = 300
T_R404_ROUNDS = 10
T_R404_POLL = 15
T_R404_MAX = 1500
T_R404_STALL = 6

WANT_KERNEL_404_405 = "6.12.69-android16-6-g0a1dc0413ec7-ab16271006-4k"

# Expected payload sizes & SHA-256 hashes from :CHK_PAYLOAD in k100pm_tool.bat
PAYLOAD_SPECS: Dict[str, Tuple[int, str]] = {
    "elf_306.bin": (2269272, "a845e1aab8eb32edcd124576147eb7a024c6ab05b372ac7284275e2c35bb39fe"),
    "elf_404.bin": (182336, "2e83dfb876a47584fb342964bd9139ef37aa28383f12979858e285365089589d"),
    "elf_405.bin": (182336, "898c414f60f9ce0e652d3fdac7a4a817c9fc6f764de87998b70b77d52021b85f"),
    "timer_songyuan": (1450672, "b0a70e195d1037b4a41fea786184f203fc8611d7849f6ae73d771a9c773758f3"),
    "timer_songyuan310": (1450672, "8e424612606e582dd3959a8e46ac61531406d4b56f6e991611a2df0dcd9716ba"),
    "timer_athens307": (1450656, "d2d7e8005b1272b2772c50a523bfdc528a7b97ad1bd2d6b1d7464935fc71f868"),
    "timer_songyuan409": (1450672, "5d0dc6a8a89be445107c1941e232b85f446c4dedf28879fd8de5cfa6fac47f26"),
}

# Required tool files relative to K100 root (from :F7 selftest)
REQUIRED_TOOL_FILES: Tuple[str, ...] = (
    "bin/adb.exe",
    "bin/fastboot.exe",
    "bin/AdbWinApi.dll",
    "bin/AdbWinUsbApi.dll",
    "bin/getroot.bat",
    "bin/su",
    "bin/tp",
    "bin/images.manifest",
    "bin/b.sh",
    "bin/fake/abl_fake.img",
    "bin/fake/efisp_fake.img",
    "bin/fake/efisp_fake_athens.img",
    "bin/unlock/abl_unlock.img",
    "bin/unlock/efisp_unlock.efi",
    "bin/unlock/efisp_unlock_athens.efi",
    "bin/alarm.wav",
    "bin/_say.vbs",
    "bin/_alarm.vbs",
    "bin/_kill.vbs",
    "bin/k100pm_play.bat",
    "bin/k100pm_diag.bat",
    "bin/k100pm_apk.bat",
    "bin/k100pm_module.bat",
    "bin/p98260/timer_songyuan",
    "bin/p98260/timer_songyuan310",
    "bin/p98260/timer_athens307",
    "bin/p98260/timer_songyuan409",
    "bin/p98260/b2.sh",
    "KernelSU_v3.3.1_32680-release.apk",
)

# Gate error explanations from :GATE_WHY / :GATE_WHY404
GATE_ERROR_REASONS: Tuple[Tuple[str, str], ...] = (
    ("BOOTID_WRITE_MISS", "Giai đoạn 1 thử 40 lần đều không ghi vào được (vòng trước chưa reboot, kernel bẩn)."),
    ("STAGE0_RESTORE_GATE_FAIL", "Trạng thái tồn đọng của kernel chưa phục hồi (cần khởi động lại)."),
    ("TARGET_PROFILE_GATE_FAIL", "Dòng máy / dấu vân tay kernel không khớp với hằng số payload."),
    ("TARGET_CPU_GATE_FAIL", "Số lượng CPU không khớp (TARGET_CPU_GATE_FAIL)."),
    ("MISC_BRIDGE_RW_FAIL", "Kiểm tra đọc/ghi cầu nối không đạt (bố cục bộ nhớ vòng này sai)."),
    ("MISC_BRIDGE_MISS", "Giai đoạn cầu nối không trúng (đã dùng hết 40 lần)."),
    ("PIPE_RECLAIM_FAIL", "Pipe reclaim không chiếm được trang mục tiêu."),
    ("PIPE_CACHE_GATE", "Bộ nhớ đệm pipe không khớp (PIPE_CACHE_GATE)."),
    ("PHYS_LAYOUT_FAIL", "Bố cục bộ nhớ vật lý không khớp (PHYS_LAYOUT_FAIL)."),
    ("PREFLIGHT_FAIL", "Kiểm tra chỉ đọc không đạt (PREFLIGHT_FAIL)."),
)

# Version detection patterns from :DETECT
VERSION_PATTERNS: Tuple[Tuple[str, str], ...] = (
    ("3.0.306.0", "306"),
    ("3.0.307.0", "307"),
    ("3.0.308.0", "308"),
    ("3.0.310.0", "310"),
    ("310.0.WGNCNXM", "310"),
    ("4.0.4.0", "404"),
    ("4.0.5.0", "405"),
    ("4.0.6.0", "406"),
    ("4.0.7.0", "407"),
    ("4.0.8.0", "408"),
    ("4.0.9.0", "409"),
)

# Dangerous manual command tokens requiring double confirmation (from 手动命令.bat)
DANGEROUS_CMD_TOKENS: Tuple[str, ...] = (
    "flash ",
    "erase ",
    "flashing lock",
    "oem lock",
    "format",
    " -w",
)

BACKUP_EXPECTED_SIZES: Dict[str, int] = {
    "abl_a": 335872,
    "abl_b": 335872,
    "init_boot_a": 8388608,
    "init_boot_b": 8388608,
    "efisp": 3145728,
}

REDBANG_GUIDE_TEXT = (
    "Tự cứu lỗi Chấm than đỏ / \"The system has been destroyed\"\n"
    "──────────────────────────────────────────────\n"
    "• Bản chất: Không qua kiểm tra AVB (phân vùng đã sửa nhưng BL chưa mở khóa), KHÔNG phải hỏng phần cứng.\n"
    "  Chỉ cần vẫn vào được Fastboot là cứu được.\n"
    "• Nguyên nhân thường gặp nhất: máy tính chưa có driver Fastboot.\n\n"
    "Bước 1 — Tắt nguồn cưỡng bức:\n"
    "  Nhấn giữ [Nguồn] 15 giây cho đến khi màn hình tắt đen.\n\n"
    "Bước 2 — Vào Fastboot thủ công:\n"
    "  1) Nhấn giữ [Giảm âm lượng] không thả, rồi nhấn giữ [Nguồn] cùng lúc 10 giây.\n"
    "  2) Chưa được thì lặp lại bước trên và cắm sẵn cáp USB.\n"
    "  Dấu hiệu thành công: hiện chữ FASTBOOT màu cam (không phải chấm than đỏ).\n\n"
    "Bước 3 — Không vào được Fastboot:\n"
    "  Mở Device Manager kiểm tra thiết bị lỗi / chấm than vàng, cài driver Android, đổi cổng USB sau main.\n\n"
    "Bước 4 — Chạy [5] Gỡ giả khóa BL:\n"
    "  Công cụ sẽ bổ sung unlock (nếu cần), flash lại abl gốc + erase efisp + xóa dữ liệu.\n"
    "  Có thể chạy lại [5] nhiều lần nếu bị gián đoạn giữa chừng.\n\n"
    f"Bước 5 — Hỗ trợ kỹ thuật từ xa (dịch vụ trả phí từ tác giả gốc): {AUTHOR_INFO}"
)

REMOTE_SUPPORT_TEXT = (
    f"Công cụ K100 Pro / Pro Max v{TOOL_VERSION_LABEL}\n"
    "──────────────────────────────────────────────\n"
    "• Tác giả gốc: CoolApk LZShuiJun (phát hành miễn phí, không bao gồm hỗ trợ 1-1 miễn phí).\n"
    "• Nếu cần hỗ trợ từ xa up ROM / cài driver / xử lý lỗi / sửa hệ thống đều là dịch vụ trả phí của tác giả gốc.\n"
    "• Liên hệ tác giả QQ: 2601459714"
)

MANUAL_COMMAND_PRESETS: Tuple[Tuple[str, str], ...] = (
    ("Tra cứu: adb devices", "adb devices"),
    ("Tra cứu: fastboot devices", "fastboot devices"),
    ("Tra cứu: fastboot getvar unlocked", "fastboot getvar unlocked"),
    ("Tra cứu: fastboot oem device-info", "fastboot oem device-info"),
    ("Tra cứu: getprop flash.locked", "adb shell getprop ro.boot.flash.locked"),
    ("Tra cứu: getprop incremental", "adb shell getprop ro.build.version.incremental"),
    ("Reboot: adb reboot bootloader", "adb reboot bootloader"),
    ("Reboot: fastboot reboot", "fastboot reboot"),
    ("Reboot: fastboot reboot bootloader", "fastboot reboot bootloader"),
    ("Reboot: fastboot reboot recovery", "fastboot reboot recovery"),
    ("Unlock: fastboot flashing unlock", "fastboot flashing unlock"),
    ("Unlock: fastboot flashing unlock_critical", "fastboot flashing unlock_critical"),
    ("Module: liệt kê /data/adb/modules", "adb shell \"su -c 'ls /data/adb/modules'\""),
    ("KSU: kiểm tra allow_shell", "adb shell \"cat /sys/module/kernelsu/parameters/allow_shell\""),
)

LogCallback = Callable[[str, str], None]
ConfirmCallback = Callable[[str, str], bool]


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def normalize_k100_root(path_like: Path | str) -> Path:
    """Accept either K100 tool root or its bin/ subfolder and return the tool root."""
    p = Path(path_like)
    if p.name.lower() == "bin" and (p.parent / "k100pm_tool.bat").exists():
        return p.parent
    return p


def _env_with_adb_log(k100_root: Optional[Path] = None) -> Dict[str, str]:
    """Isolate ANDROID_ADB_LOG_PATH into _tmp/ to prevent platform-tools 35+ TEMP write crash."""
    env = dict(os.environ)
    base = get_k100_work_dir(k100_root) / "_tmp"
    try:
        base.mkdir(parents=True, exist_ok=True)
        env["ANDROID_ADB_LOG_PATH"] = str(base / "adb.log")
    except OSError:
        pass
    return env


def _run_cmd(
    cmd: List[str],
    timeout: int = 120,
    log: Optional[LogCallback] = None,
    env: Optional[Dict[str, str]] = None,
    cwd: Optional[Path] = None,
) -> Tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            cwd=str(cwd) if cwd else None,
            creationflags=get_subprocess_creation_flags(),
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        if log:
            log(f"Timeout sau {timeout}s: {' '.join(cmd)}", "WARN")
        return -1, f"Timeout after {timeout}s"
    except OSError as exc:
        if log:
            log(f"Lỗi thực thi lệnh: {exc}", "ERROR")
        return -1, str(exc)


def _run_cmd_bytes(
    cmd: List[str],
    timeout: int = 60,
    env: Optional[Dict[str, str]] = None,
) -> Tuple[int, bytes, bytes]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            env=env,
            creationflags=get_subprocess_creation_flags(),
        )
        return proc.returncode, proc.stdout or b"", proc.stderr or b""
    except (subprocess.TimeoutExpired, OSError) as exc:
        return -1, b"", str(exc).encode("utf-8", errors="replace")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


# =====================================================================
# Extensible Unlock Profile Store (device dropdown + Add/Edit/Delete)
# =====================================================================
@dataclass
class UnlockProfile:
    """Extensible unlock / fake-relock / boot-patch profile for a Xiaomi device."""

    codename: str
    display_name: str
    versions: List[str] = field(default_factory=list)
    unlock_abl: str = "unlock/abl_unlock.img"
    unlock_efisp: str = "unlock/efisp_unlock.efi"
    fake_abl: str = "fake/abl_fake.img"
    fake_efisp: str = "fake/efisp_fake.img"
    version_dir_pattern: str = "{codename}/{version}"
    abl_pattern: str = "abl{version}.img"
    init_boot_pattern: str = "init_boot{version}.img"
    ksu_init_boot_pattern: str = "kernelsu_patched_{version}.img"
    unlock_command: str = "flashing unlock"
    notes: str = ""
    base_dir: str = ""

    def resolve_path(self, relative_or_abs: str, fallback_base: Optional[Path] = None) -> Path:
        p = Path(relative_or_abs)
        if p.is_absolute():
            return p
        base = Path(self.base_dir) if self.base_dir else (fallback_base or DEFAULT_UNLOCK_DATA_DIR)
        return base / p

    def version_files(self, version: str, fallback_base: Optional[Path] = None) -> Dict[str, Path]:
        sub = self.version_dir_pattern.format(codename=self.codename, version=version)
        return {
            "abl": self.resolve_path(f"{sub}/{self.abl_pattern.format(codename=self.codename, version=version)}", fallback_base),
            "init_boot": self.resolve_path(f"{sub}/{self.init_boot_pattern.format(codename=self.codename, version=version)}", fallback_base),
            "ksu_init_boot": self.resolve_path(f"{sub}/{self.ksu_init_boot_pattern.format(codename=self.codename, version=version)}", fallback_base),
        }


def default_profiles() -> List[UnlockProfile]:
    """Built-in profiles ported from K100ProMax_Tool_1.31_VI."""
    return [
        UnlockProfile(
            codename="athens",
            display_name="Redmi K100 Pro (athens)",
            versions=["306", "307", "404", "405", "406", "407"],
            unlock_abl="unlock/abl_unlock.img",
            unlock_efisp="unlock/efisp_unlock_athens.efi",
            fake_abl="fake/abl_fake.img",
            fake_efisp="fake/efisp_fake_athens.img",
            notes="Hỗ trợ OS 306 / 307 / 404 / 405 / 406 / 407. (301 / 402 đã ngừng hỗ trợ).",
        ),
        UnlockProfile(
            codename="songyuan",
            display_name="Redmi K100 Pro Max (songyuan)",
            versions=["306", "308", "310", "404", "405", "407", "408", "409"],
            unlock_abl="unlock/abl_unlock.img",
            unlock_efisp="unlock/efisp_unlock.efi",
            fake_abl="fake/abl_fake.img",
            fake_efisp="fake/efisp_fake.img",
            notes="Hỗ trợ OS 306 / 308 / 310 / 404 / 405 / 407 / 408 / 409. (301 / 402 đã ngừng hỗ trợ).",
        ),
    ]


class UnlockProfileStore:
    """Persists extensible device unlock profiles in JSON beside the app/exe."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (get_app_root() / "data" / PROFILES_FILENAME)
        self.profiles: List[UnlockProfile] = []
        self.load()

    def load(self) -> List[UnlockProfile]:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                items = raw.get("profiles", []) if isinstance(raw, dict) else raw
                loaded: List[UnlockProfile] = []
                for item in items:
                    if isinstance(item, dict) and item.get("codename"):
                        loaded.append(
                            UnlockProfile(
                                **{
                                    k: v
                                    for k, v in item.items()
                                    if k in UnlockProfile.__dataclass_fields__
                                }
                            )
                        )
                if loaded:
                    self.profiles = loaded
                    return self.profiles
            except (OSError, json.JSONDecodeError, TypeError):
                pass
        self.profiles = default_profiles()
        self.save()
        return self.profiles

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"profiles": [asdict(p) for p in self.profiles]}
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def get(self, codename: str) -> Optional[UnlockProfile]:
        key = codename.strip().lower()
        for p in self.profiles:
            if p.codename.lower() == key:
                return p
        return None

    def upsert(self, profile: UnlockProfile) -> None:
        key = profile.codename.strip().lower()
        for idx, existing in enumerate(self.profiles):
            if existing.codename.lower() == key:
                self.profiles[idx] = profile
                self.save()
                return
        self.profiles.append(profile)
        self.save()

    def remove(self, codename: str) -> bool:
        key = codename.strip().lower()
        before = len(self.profiles)
        self.profiles = [p for p in self.profiles if p.codename.lower() != key]
        if len(self.profiles) != before:
            self.save()
            return True
        return False


# =====================================================================
# Root mode persistence ([15-6]: 98260 default / 64560 fallback)
# =====================================================================
def get_root_mode(k100_root: Path) -> str:
    mode_file = get_k100_work_dir(k100_root) / "logs" / ".rootmode"
    if mode_file.exists():
        try:
            val = mode_file.read_text(encoding="utf-8", errors="ignore").strip()
            if val == "64560":
                return "64560"
        except OSError:
            pass
    return "98260"


def set_root_mode(k100_root: Path, mode: str) -> str:
    chosen = "64560" if mode.strip() == "64560" else "98260"
    logs_dir = get_k100_work_dir(k100_root) / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / ".rootmode").write_text(chosen + "\n", encoding="utf-8")
    return chosen


def select_98260_payload(codename: str, version: str) -> str:
    """Exact payload mapping from :ROOT_98260 in k100pm_tool.bat."""
    dev = codename.strip().lower()
    ver = version.strip()
    if ver in ("306", "307", "308"):
        return "timer_athens307"
    if ver == "310":
        return "timer_songyuan310"
    if ver == "409" or (dev == "athens" and ver == "407"):
        return "timer_songyuan409"
    return "timer_songyuan"


def select_64560_payload(version: str) -> str:
    ver = version.strip()
    if ver == "405":
        return "elf_405.bin"
    if ver in ("306", "307", "308"):
        return "elf_306.bin"
    return "elf_404.bin"


def check_payload_integrity(payload_path: Path) -> Tuple[bool, str]:
    """Validate payload file existence, byte size, and SHA-256 against :CHK_PAYLOAD table."""
    if not payload_path.is_file():
        return False, f"Không tìm thấy payload: {payload_path}"
    spec = PAYLOAD_SPECS.get(payload_path.name)
    size = payload_path.stat().st_size
    if not spec:
        return True, f"{payload_path.name} ({size} byte, chưa đăng ký hash)"
    exp_size, exp_hash = spec
    if size != exp_size:
        return False, f"{payload_path.name} sai kích thước ({size} != {exp_size} byte)"
    actual_hash = sha256_file(payload_path)
    if actual_hash != exp_hash:
        return False, f"{payload_path.name} sai SHA-256 ({actual_hash[:16]}... != {exp_hash[:16]}...)"
    return True, f"{payload_path.name} OK ({size} byte, SHA-256 khớp)"


def parse_version_from_incremental(incr: str) -> str:
    for pattern, ver in VERSION_PATTERNS:
        if pattern in incr:
            return ver
    return ""


def parse_codename_from_props(device_prop: str, vendor_dev: str, sku: str, model: str) -> str:
    for cand in (device_prop, vendor_dev, sku):
        c = cand.strip().lower()
        if c in ("athens", "songyuan"):
            return c
    m = model.lower()
    if "pro max" in m or "promax" in m:
        return "songyuan"
    if "k100 pro" in m or "k100pro" in m:
        return "athens"
    return device_prop.strip().lower()


def classify_gate_error(log_text: str) -> str:
    for token, reason in GATE_ERROR_REASONS:
        if token in log_text:
            return f"{token}: {reason}"
    return ""


def is_dangerous_manual_command(cmd_text: str) -> bool:
    low = cmd_text.lower()
    return any(tok in low for tok in DANGEROUS_CMD_TOKENS)


# =====================================================================
# Live Device Detection (:DETECT, :FIND_SU, :DETECT_FAKELOCK, :DEVINFO)
# =====================================================================
@dataclass
class K100DeviceStatus:
    serial: str = ""
    transport: str = "none"  # "adb" | "fastboot" | "none"
    adb_state: str = ""
    codename: str = ""
    model: str = ""
    version: str = ""
    incremental: str = ""
    kernel: str = ""
    selinux: str = ""
    posix_timers: str = ""
    su_path: str = ""
    su_source: str = ""
    lock_label: str = "Không rõ"
    is_unlocked: Optional[bool] = None
    is_critical_unlocked: Optional[bool] = None
    is_fakelock: bool = False
    is_fastbootd: bool = False


def list_adb_devices(adb_exe: str, env: Optional[Dict[str, str]] = None) -> List[Tuple[str, str]]:
    rc, out = _run_cmd([adb_exe, "devices"], timeout=15, env=env)
    devices: List[Tuple[str, str]] = []
    if rc != 0:
        return devices
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    return devices


def list_fastboot_devices(fb_exe: str, env: Optional[Dict[str, str]] = None) -> List[str]:
    rc, out = _run_cmd([fb_exe, "devices"], timeout=15, env=env)
    serials: List[str] = []
    if rc != 0:
        return serials
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and "fastboot" in parts[1].lower():
            serials.append(parts[0])
    return serials


def _adb_base(adb_exe: str, serial: Optional[str]) -> List[str]:
    return [adb_exe] + (["-s", serial] if serial else [])


def _fb_base(fb_exe: str, serial: Optional[str]) -> List[str]:
    return [fb_exe] + (["-s", serial] if serial else [])


def find_su_binary(adb_exe: str, serial: Optional[str], env: Optional[Dict[str, str]] = None) -> Tuple[str, str]:
    """Exact :FIND_SU probe order from k100pm_tool.bat."""
    candidates = [
        ("/system/bin/su", "KernelSU"),
        ("/data/local/tmp/su", "Tạm thời"),
        ("/debug_ramdisk/su", "Magisk"),
        ("/sbin/su", "Magisk"),
    ]
    base = _adb_base(adb_exe, serial)
    for path, source in candidates:
        rc, out = _run_cmd(base + ["shell", f"timeout 3 {path} -c id 2>/dev/null"], timeout=8, env=env)
        if "uid=0" in out:
            return path, source
        if any(k in out.lower() for k in ("not found", "inaccessible", "no such file", "can't execute")):
            rc2, out2 = _run_cmd(base + ["shell", f"{path} -c id 2>/dev/null"], timeout=8, env=env)
            if "uid=0" in out2:
                return path, source
    return "", ""


def detect_fakelock_sfb1(
    adb_exe: str,
    serial: Optional[str],
    su_path: str,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    """Exact :DETECT_FAKELOCK check: read block 767 (bs=4096) of efisp and scan for 'SFB1'."""
    if not su_path:
        return False
    base = _adb_base(adb_exe, serial)
    remote = f"/data/local/tmp/ef_{int(time.time())}.bin"
    _run_cmd(base + ["shell", f"rm -f {remote}; touch {remote}; chmod 666 {remote}"], timeout=10, env=env)
    _run_cmd(base + ["shell", f"{su_path} -c 'dd if={BLK_PREFIX}/efisp of={remote} bs=4096 skip=767 count=1 2>/dev/null'"], timeout=15, env=env)
    tmp_file = Path(tempfile.gettempdir()) / f"k100_ef_{os.getpid()}.bin"
    try:
        rc, _ = _run_cmd(base + ["pull", remote, str(tmp_file)], timeout=15, env=env)
        if rc == 0 and tmp_file.exists():
            return b"SFB1" in tmp_file.read_bytes()
    finally:
        _run_cmd(base + ["shell", f"rm -f {remote}"], timeout=10, env=env)
        tmp_file.unlink(missing_ok=True)
    return False


def query_fastboot_device_info(fb_exe: str, serial: Optional[str] = None) -> Tuple[Optional[bool], Optional[bool], str, bool]:
    """Query fastboot oem device-info + getvar unlocked/product/is-userspace."""
    base = _fb_base(fb_exe, serial)
    _, out_info = _run_cmd(base + ["oem", "device-info"], timeout=15)
    _, out_unl = _run_cmd(base + ["getvar", "unlocked"], timeout=10)
    _, out_prod = _run_cmd(base + ["getvar", "product"], timeout=10)
    _, out_user = _run_cmd(base + ["getvar", "is-userspace"], timeout=10)

    is_unl: Optional[bool] = None
    is_crit: Optional[bool] = None
    low_info = out_info.lower()
    if "device unlocked: true" in low_info:
        is_unl = True
    elif "device unlocked: false" in low_info:
        is_unl = False
    if "device critical unlocked: true" in low_info:
        is_crit = True
    elif "device critical unlocked: false" in low_info:
        is_crit = False
    if is_unl is None:
        m = re.search(r"unlocked:\s*(yes|no|true|false)", out_unl, re.I)
        if m:
            is_unl = m.group(1).lower() in ("yes", "true")

    prod = ""
    mp = re.search(r"product:\s*(\S+)", out_prod, re.I)
    if mp:
        prod = mp.group(1).strip().lower()
    is_userspace = "yes" in out_user.lower()
    return is_unl, is_crit, prod, is_userspace


def detect_k100_device(
    adb_exe: Optional[str],
    fb_exe: Optional[str],
    k100_root: Optional[Path] = None,
) -> K100DeviceStatus:
    """Full :DETECT implementation covering ADB, root su, fake-lock, and Fastboot."""
    env = _env_with_adb_log(k100_root)
    st = K100DeviceStatus()

    if adb_exe:
        _run_cmd([adb_exe, "start-server"], timeout=15, env=env)
        devs = list_adb_devices(adb_exe, env=env)
        online = [s for s, state in devs if state == "device"]
        if online:
            st.serial = online[0]
            st.transport = "adb"
            st.adb_state = "device"
            base = _adb_base(adb_exe, st.serial)

            def prop(name: str) -> str:
                _, out = _run_cmd(base + ["shell", "getprop", name], timeout=10, env=env)
                return out.strip()

            p_dev = prop("ro.product.device")
            p_vdev = prop("ro.product.vendor.device")
            p_sku = prop("ro.boot.product.hardware.sku")
            st.model = prop("ro.product.model")
            st.codename = parse_codename_from_props(p_dev, p_vdev, p_sku, st.model)
            st.incremental = prop("ro.build.version.incremental") or prop("ro.system.build.version.incremental")
            st.version = parse_version_from_incremental(st.incremental)
            _, st.kernel = _run_cmd(base + ["shell", "uname", "-r"], timeout=10, env=env)
            st.kernel = st.kernel.strip()
            _, st.selinux = _run_cmd(base + ["shell", "getenforce"], timeout=10, env=env)
            st.selinux = st.selinux.strip()
            _, slab = _run_cmd(base + ["shell", "grep posix_timers /proc/slabinfo 2>/dev/null"], timeout=10, env=env)
            parts = slab.split()
            if len(parts) >= 2:
                st.posix_timers = parts[1]

            st.su_path, st.su_source = find_su_binary(adb_exe, st.serial, env=env)
            locked_prop = prop("ro.boot.flash.locked")
            if locked_prop == "1":
                st.is_unlocked = False
                if st.su_path and detect_fakelock_sfb1(adb_exe, st.serial, st.su_path, env=env):
                    st.is_fakelock = True
                    st.lock_label = "Đã giả khóa (SFB1)"
                else:
                    st.lock_label = "Đã khóa"
            elif locked_prop == "0":
                st.is_unlocked = True
                st.lock_label = "Chưa khóa (Unlocked)"
            return st
        if devs:
            st.serial, st.adb_state = devs[0]
            st.transport = "adb"
            st.lock_label = f"ADB ({st.adb_state})"
            return st

    if fb_exe:
        fbs = list_fastboot_devices(fb_exe, env=env)
        if fbs:
            st.serial = fbs[0]
            st.transport = "fastboot"
            st.is_unlocked, st.is_critical_unlocked, prod, st.is_fastbootd = query_fastboot_device_info(fb_exe, st.serial)
            st.codename = prod
            if st.is_unlocked is True:
                crit_txt = " / Critical OK" if st.is_critical_unlocked else (" / Critical KHÓA" if st.is_critical_unlocked is False else "")
                st.lock_label = f"Đã mở khóa{crit_txt}"
            elif st.is_unlocked is False:
                st.lock_label = "Đã khóa (Fastboot)"
            else:
                st.lock_label = "Fastboot (Không rõ BL)"
    return st


# =====================================================================
# Wait / Push / Verify / DD / Fastboot core primitives
# =====================================================================
def _check_cancel(cancel_event: Optional[threading.Event]) -> None:
    if cancel_event and cancel_event.is_set():
        raise RuntimeError("Đã hủy tác vụ theo yêu cầu người dùng.")


def wait_for_adb(
    adb_exe: str,
    timeout_s: int,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
    env: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _check_cancel(cancel_event)
        devs = list_adb_devices(adb_exe, env=env)
        online = [s for s, st in devs if st == "device"]
        if online:
            return online[0]
        time.sleep(2)
    log(f"Hết thời gian chờ thiết bị ADB ({timeout_s}s).", "ERROR")
    return None


def wait_for_boot_completed(
    adb_exe: str,
    serial: str,
    timeout_s: int = 120,
    cancel_event: Optional[threading.Event] = None,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    deadline = time.time() + timeout_s
    base = _adb_base(adb_exe, serial)
    while time.time() < deadline:
        _check_cancel(cancel_event)
        _, out = _run_cmd(base + ["shell", "getprop", "sys.boot_completed"], timeout=10, env=env)
        if out.strip() == "1":
            return True
        time.sleep(2)
    return False


def wait_for_fastboot(
    fb_exe: str,
    timeout_s: int,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Optional[str]:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _check_cancel(cancel_event)
        fbs = list_fastboot_devices(fb_exe)
        if fbs:
            return fbs[0]
        time.sleep(2)
    log(f"Hết thời gian chờ thiết bị Fastboot ({timeout_s}s).", "ERROR")
    return None


def wait_leave_fastboot(fb_exe: str, timeout_s: int = 60, cancel_event: Optional[threading.Event] = None) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        _check_cancel(cancel_event)
        if not list_fastboot_devices(fb_exe):
            return
        time.sleep(1.5)


def push_and_verify_hash(
    adb_exe: str,
    serial: str,
    local_file: Path,
    remote_path: str,
    label: str,
    log: LogCallback,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    """Exact :PUSH_V + :VHASH: push file and verify remote SHA-256 (or MD5) matches local."""
    if not local_file.is_file():
        log(f"Thiếu file nguồn {label}: {local_file}", "ERROR")
        return False
    base = _adb_base(adb_exe, serial)
    rc, out = _run_cmd(base + ["push", str(local_file), remote_path], timeout=120, log=log, env=env)
    if rc != 0:
        log(f"Push {label} thất bại: {out}", "ERROR")
        return False
    local_sha = sha256_file(local_file)
    rc_h, out_h = _run_cmd(base + ["shell", f"sha256sum {remote_path} 2>/dev/null"], timeout=30, env=env)
    remote_sha = out_h.split()[0].lower() if rc_h == 0 and out_h.split() else ""
    if len(remote_sha) == 64:
        if remote_sha != local_sha:
            log(f"Hash SHA-256 lệch ở {label}! local={local_sha[:16]} remote={remote_sha[:16]}", "ERROR")
            return False
        log(f"[OK] {label}: SHA-256 khớp ({local_sha[:16]}...)", "OK")
        return True
    local_md5 = md5_file(local_file)
    rc_m, out_m = _run_cmd(base + ["shell", f"md5sum {remote_path} 2>/dev/null"], timeout=30, env=env)
    remote_md5 = out_m.split()[0].lower() if rc_m == 0 and out_m.split() else ""
    if len(remote_md5) == 32 and remote_md5 != local_md5:
        log(f"Hash MD5 lệch ở {label}! local={local_md5[:16]} remote={remote_md5[:16]}", "ERROR")
        return False
    log(f"[OK] {label}: đã đẩy và xác minh xong.", "OK")
    return True


def dd_write_partition(
    adb_exe: str,
    serial: str,
    su_path: str,
    src_remote: str,
    part_name: str,
    log: LogCallback,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    """Exact :DD_ONE: write via su dd bs=4096 and verify 'records out' with zero error words."""
    base = _adb_base(adb_exe, serial)
    target = f"{BLK_PREFIX}/{part_name}"
    log(f"dd {src_remote} -> {target}", "CMD")
    rc, out = _run_cmd(
        base + ["shell", f"{su_path} -c 'dd if={src_remote} of={target} bs=4096 2>&1'"],
        timeout=90,
        log=log,
        env=env,
    )
    if out:
        log(out, "INFO")
    low = out.lower()
    if rc != 0 or "records out" not in low:
        log(f"Ghi dd {part_name} chưa xác nhận thành công (không thấy records out).", "ERROR")
        return False
    for err_word in ("error", "denied", "no space", "no such", "read-only", "cannot", "fail"):
        if err_word in low:
            log(f"Ghi dd {part_name} báo lỗi ({err_word}).", "ERROR")
            return False
    log(f"[OK] dd {part_name}", "OK")
    return True


def fb_flash_partition(
    fb_exe: str,
    serial: Optional[str],
    partition: str,
    image_path: Path,
    log: LogCallback,
) -> bool:
    if not image_path.is_file():
        log(f"Thiếu file ảnh flash {partition}: {image_path}", "ERROR")
        return False
    base = _fb_base(fb_exe, serial)
    log(f"fastboot flash {partition} {image_path.name}", "CMD")
    rc, out = _run_cmd(base + ["flash", partition, str(image_path)], timeout=90, log=log)
    if out:
        log(out, "INFO" if rc == 0 else "ERROR")
    if rc != 0 or "failed" in out.lower():
        log(f"Flash {partition} thất bại!", "ERROR")
        return False
    log(f"[OK] flash {partition}", "OK")
    return True


def fb_erase_partition(fb_exe: str, serial: Optional[str], partition: str, log: LogCallback) -> bool:
    base = _fb_base(fb_exe, serial)
    log(f"fastboot erase {partition}", "CMD")
    rc, out = _run_cmd(base + ["erase", partition], timeout=60, log=log)
    if out:
        log(out, "INFO" if rc == 0 else "ERROR")
    if rc != 0 or "failed" in out.lower():
        log(f"Erase {partition} thất bại!", "ERROR")
        return False
    log(f"[OK] erase {partition}", "OK")
    return True


def fb_clear_data(fb_exe: str, serial: Optional[str], log: LogCallback) -> bool:
    """Exact :CLEAR_DATA_FB: erase metadata and userdata (fallback -w)."""
    ok1 = fb_erase_partition(fb_exe, serial, "metadata", log)
    ok2 = fb_erase_partition(fb_exe, serial, "userdata", log)
    if not ok1:
        log("erase metadata không thành công (một số máy không có phân vùng này).", "WARN")
    return ok2


# =====================================================================
# Root Exploits: CVE-2026-98260 & CVE-2026-64560 + getroot 306
# =====================================================================
def run_root_98260(
    adb_exe: str,
    k100_root: Path,
    codename: str,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
    max_rounds: int = T_R404_ROUNDS,
) -> Tuple[bool, str]:
    """Full 6-step :ROOT_98260 workflow ported from k100pm_tool.bat."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    logs_dir = get_k100_work_dir(root) / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    p98_dir = root / "bin" / "p98260"
    su_src = root / "bin" / "su"
    b2_src = p98_dir / "b2.sh"

    exe_name = select_98260_payload(codename, version)
    payload_path = p98_dir / exe_name
    ok, msg = check_payload_integrity(payload_path)
    if not ok:
        return False, msg
    log(f"[Payload] {msg}", "OK")
    if not su_src.is_file() or not b2_src.is_file():
        return False, "Thiếu bin/su hoặc bin/p98260/b2.sh."

    serial = wait_for_adb(adb_exe, 15, log, cancel_event, env=env)
    if not serial:
        return False, "Không phát hiện thiết bị ADB đã cấp quyền."

    # Gate: check kernel string for 404/405 using shared timer_songyuan
    base = _adb_base(adb_exe, serial)
    _, krel = _run_cmd(base + ["shell", "uname", "-r"], timeout=10, env=env)
    krel = krel.strip()
    log(f"Dòng máy: {codename} | Phiên bản: {version} | Kernel: {krel} | Payload: {exe_name}", "INFO")
    if version in ("404", "405") and exe_name == "timer_songyuan" and "0a1dc0413ec7" not in krel:
        return False, f"Kernel không phải 0a1dc0413ec7 ({krel}). Chuyển sang 64560 hoặc kiểm tra phiên bản."

    # Step 1/6: Check kernel clean
    log("== Bước 1/6: Kiểm tra trạng thái kernel sạch...", "INFO")
    _, enf = _run_cmd(base + ["shell", "getenforce"], timeout=10, env=env)
    _, slab = _run_cmd(base + ["shell", "grep posix_timers /proc/slabinfo 2>/dev/null"], timeout=10, env=env)
    pt_val = int(slab.split()[1]) if len(slab.split()) >= 2 and slab.split()[1].isdigit() else 0
    enf = enf.strip()
    log(f"SELinux: {enf or '?'} | posix_timers: {pt_val or '?'} (khởi động sạch ~256)", "INFO")
    dirty = enf.lower() == "permissive" or pt_val > 400
    clean_checked = bool(enf or pt_val)
    if dirty or not clean_checked:
        log("Kernel chưa sạch hoặc không đọc được, khởi động lại về trạng thái sạch...", "WARN")
        _run_cmd(base + ["reboot"], timeout=15, env=env)
        time.sleep(5)
        serial = wait_for_adb(adb_exe, T_WAIT_BACK, log, cancel_event, env=env)
        if not serial:
            return False, "Thiết bị không kết nối lại sau khi reboot."
        wait_for_boot_completed(adb_exe, serial, 120, cancel_event, env=env)
        base = _adb_base(adb_exe, serial)

    # Step 2/6: Push payload + su
    log("== Bước 2/6: Đẩy payload + su...", "INFO")
    _run_cmd(base + ["shell", "mkdir -p /data/local/tmp/p98260"], timeout=15, env=env)
    rc1, _ = _run_cmd(base + ["push", str(payload_path), "/data/local/tmp/p98260/timer_songyuan"], timeout=90, log=log, env=env)
    rc2, _ = _run_cmd(base + ["push", str(su_src), "/data/local/tmp/p98260/su_new"], timeout=90, log=log, env=env)
    _run_cmd(base + ["shell", "cd /data/local/tmp/p98260 && chmod 755 timer_songyuan su_new"], timeout=15, env=env)
    if rc1 != 0 or rc2 != 0:
        return False, "Đẩy payload hoặc su thất bại."

    # Step 3/6: Generate stage.sh (LF endings)
    log("== Bước 3/6: Tạo stage.sh tự cài su daemon sau khi hạ cánh...", "INFO")
    stage_lines = [
        "echo CMD_SCRIPT_START",
        "pkill -x su 2>/dev/null",
        "rm -f /data/local/temp_su.sock",
        "rm -f /data/local/tmp/su",
        "cp /data/local/tmp/p98260/su_new /data/local/tmp/su",
        "chmod 755 /data/local/tmp/su",
        "(setsid /data/local/tmp/su --daemon </dev/null >/dev/null 2>&1 || /data/local/tmp/su --daemon </dev/null >/dev/null 2>&1) &",
        "sleep 2",
        "/data/local/tmp/su -c id",
        "id",
        "echo CMD_SCRIPT_DONE",
    ]
    stage_local = Path(tempfile.gettempdir()) / f"p98260_stage_{os.getpid()}.sh"
    stage_local.write_bytes(("\n".join(stage_lines) + "\n").encode("utf-8"))

    # Step 4/6: Read-only preflight (ids mode)
    log("== Bước 4/6: Kiểm tra chỉ đọc (timer_songyuan ids)...", "INFO")
    rc_pf, pf_out = _run_cmd(base + ["shell", "cd /data/local/tmp/p98260 && ./timer_songyuan ids 2>&1"], timeout=30, env=env)
    (logs_dir / f"pf98260_{_timestamp()}.log").write_text(pf_out, encoding="utf-8")
    if rc_pf != 0 or "[ids]" not in pf_out:
        return False, "Kiểm tra chỉ đọc không đạt (thiếu [ids]). Có thể kernel không khớp hoặc shell khác uid=2000."
    log("[OK] Preflight đạt (kernel_writes=0).", "OK")

    # Step 5/6 & 6/6: Rounds loop with boot_id & stall detection
    log(f"== Bước 6/6: Bắt đầu lấy quyền 98260 (tối đa {max_rounds} vòng, mỗi vòng ~15-80s)...", "INFO")
    try:
        for round_idx in range(1, max_rounds + 1):
            _check_cancel(cancel_event)
            log(f"** Vòng {round_idx}/{max_rounds}", "INFO")
            base = _adb_base(adb_exe, serial)
            _, boot0 = _run_cmd(base + ["shell", "cat /proc/sys/kernel/random/boot_id"], timeout=10, env=env)
            boot0 = boot0.strip()

            _run_cmd(base + ["push", str(stage_local), "/data/local/tmp/p98260/stage.sh"], timeout=20, env=env)
            _run_cmd(base + ["shell", "cd /data/local/tmp/p98260 && tr -d '\\r' < stage.sh > s2 && mv s2 stage.sh && chmod 755 stage.sh"], timeout=15, env=env)
            _run_cmd(base + ["push", str(b2_src), "/data/local/tmp/p98260/b2.sh"], timeout=20, env=env)
            _run_cmd(base + ["shell", "cd /data/local/tmp/p98260 && tr -d '\\r' < b2.sh > b3 && mv b3 b2.sh && chmod 755 b2.sh"], timeout=15, env=env)
            rlog = "/data/local/tmp/p98260/run.log"
            _run_cmd(base + ["shell", f"rm -f {rlog} 2>/dev/null"], timeout=10, env=env)
            _, start_out = _run_cmd(base + ["shell", f"sh /data/local/tmp/p98260/b2.sh /data/local/tmp/p98260 {rlog}"], timeout=20, env=env)
            if "STARTED" not in start_out:
                log(f"Khởi chạy b2.sh không trả về STARTED: {start_out}", "WARN")
                continue

            waited = 0
            last_sz = -1
            stall = 0
            offline_seen = False
            run_tail = ""
            while waited < T_R404_MAX:
                _check_cancel(cancel_event)
                time.sleep(T_R404_POLL)
                waited += T_R404_POLL
                devs = list_adb_devices(adb_exe, env=env)
                online = [s for s, st in devs if st == "device"]
                if not online:
                    offline_seen = True
                    log(f"... {waited}s: thiết bị tạm ngoại tuyến (đang reboot hoặc tuột cáp)...", "WARN")
                    continue
                serial = online[0]
                base = _adb_base(adb_exe, serial)
                if offline_seen:
                    _, bootn = _run_cmd(base + ["shell", "cat /proc/sys/kernel/random/boot_id"], timeout=10, env=env)
                    if boot0 and bootn.strip() and bootn.strip() != boot0:
                        log("Phát hiện boot_id thay đổi — điện thoại đã reboot giữa vòng.", "WARN")
                        break
                    offline_seen = False

                _, sz_out = _run_cmd(base + ["shell", f"wc -c < {rlog} 2>/dev/null"], timeout=10, env=env)
                cur_sz = int(sz_out.strip()) if sz_out.strip().isdigit() else -1
                _, run_tail = _run_cmd(base + ["shell", f"tail -c 8192 {rlog} 2>/dev/null"], timeout=15, env=env)
                log(f"... {waited}s | log={cur_sz} byte", "INFO")

                if "CMD_SCRIPT_DONE" in run_tail or "HOLD_BOUNDED" in run_tail:
                    break
                if waited >= 120 and cur_sz >= 0:
                    stall = stall + 1 if cur_sz == last_sz else 0
                    last_sz = cur_sz
                    if stall >= T_R404_STALL:
                        log("Log đứng yên quá 90s — coi như payload đã dừng.", "WARN")
                        break

            (logs_dir / f"p98260_{_timestamp()}_r{round_idx}.log").write_text(run_tail, encoding="utf-8")
            su_path, su_src_name = find_su_binary(adb_exe, serial, env=env)
            if su_path:
                return True, f"Lấy quyền 98260 THÀNH CÔNG ở vòng {round_idx}! su={su_path} ({su_src_name})"

            why = classify_gate_error(run_tail)
            if why:
                log(f"Nguyên nhân vòng {round_idx}: {why}", "WARN")
            if round_idx < max_rounds:
                log("Chưa có root, tự động reboot để chạy lại vòng tiếp theo...", "WARN")
                _run_cmd(base + ["reboot"], timeout=15, env=env)
                time.sleep(5)
                serial = wait_for_adb(adb_exe, T_WAIT_BACK, log, cancel_event, env=env) or serial
                wait_for_boot_completed(adb_exe, serial, 120, cancel_event, env=env)
    finally:
        stage_local.unlink(missing_ok=True)
    return False, f"Đã chạy {max_rounds} vòng 98260 nhưng chưa lấy được root."


def run_root_64560(
    adb_exe: str,
    k100_root: Path,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
    max_rounds: int = T_R404_ROUNDS,
) -> Tuple[bool, str]:
    """Full 6-step :ROOT_404 (CVE-2026-64560) workflow ported from k100pm_tool.bat."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    logs_dir = get_k100_work_dir(root) / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    b_sh_src = root / "bin" / "b.sh"
    su_src = root / "bin" / "su"
    payload_name = select_64560_payload(version)
    payload_path = root / "bin" / payload_name

    ok, msg = check_payload_integrity(payload_path)
    if not ok:
        return False, msg
    log(f"[Payload] {msg}", "OK")
    if not su_src.is_file() or not b_sh_src.is_file():
        return False, "Thiếu bin/su hoặc bin/b.sh."

    serial = wait_for_adb(adb_exe, 15, log, cancel_event, env=env)
    if not serial:
        return False, "Không phát hiện thiết bị ADB đã cấp quyền."
    base = _adb_base(adb_exe, serial)
    _, krel = _run_cmd(base + ["shell", "uname", "-r"], timeout=10, env=env)
    krel = krel.strip()
    log(f"Phiên bản: {version} | Kernel: {krel} | Payload: {payload_name}", "INFO")
    if version in ("404", "405") and krel != WANT_KERNEL_404_405:
        log(f"Cảnh báo: Kernel khác kỳ vọng ({WANT_KERNEL_404_405}).", "WARN")

    for round_idx in range(1, max_rounds + 1):
        _check_cancel(cancel_event)
        tag = f"{int(time.time())}{round_idx}"
        r_exe = f"/data/local/tmp/x_{tag}"
        r_su = f"/data/local/tmp/su_{tag}"
        r_sh = f"/data/local/tmp/c_{tag}.sh"
        r_bsh = f"/data/local/tmp/b_{tag}.sh"
        r_log = f"/data/local/tmp/r_{tag}.log"
        base = _adb_base(adb_exe, serial)

        log(f"** Vòng {round_idx}/{max_rounds} (64560)", "INFO")
        _, enf = _run_cmd(base + ["shell", "getenforce"], timeout=10, env=env)
        _, slab = _run_cmd(base + ["shell", "grep posix_timers /proc/slabinfo 2>/dev/null"], timeout=10, env=env)
        pt_val = int(slab.split()[1]) if len(slab.split()) >= 2 and slab.split()[1].isdigit() else 0
        if enf.strip().lower() == "permissive" or pt_val > 400:
            log("Kernel bẩn, reboot trước khi thử vòng mới...", "WARN")
            _run_cmd(base + ["reboot"], timeout=15, env=env)
            time.sleep(5)
            serial = wait_for_adb(adb_exe, T_WAIT_BACK, log, cancel_event, env=env) or serial
            wait_for_boot_completed(adb_exe, serial, 120, cancel_event, env=env)
            base = _adb_base(adb_exe, serial)

        if not push_and_verify_hash(adb_exe, serial, payload_path, r_exe, payload_name, log, env=env):
            continue
        if not push_and_verify_hash(adb_exe, serial, su_src, r_su, "su", log, env=env):
            continue
        _run_cmd(base + ["shell", f"chmod 755 {r_exe} {r_su}"], timeout=15, env=env)

        cmd_lines = [
            "echo CMD_SCRIPT_START",
            "pkill -x su 2>/dev/null",
            "rm -f /data/local/temp_su.sock",
            "rm -f /data/local/tmp/su",
            f"cp {r_su} /data/local/tmp/su",
            "chmod 755 /data/local/tmp/su",
            "(setsid /data/local/tmp/su --daemon </dev/null >/dev/null 2>&1 || /data/local/tmp/su --daemon </dev/null >/dev/null 2>&1) &",
            "sleep 2",
            "/data/local/tmp/su -c id",
            "id",
            "echo CMD_SCRIPT_DONE",
            "sleep 1",
            "kill -9 $$",
        ]
        tmp_sh = Path(tempfile.gettempdir()) / f"k100_c_{tag}.sh"
        try:
            tmp_sh.write_bytes(("\n".join(cmd_lines) + "\n").encode("utf-8"))
            _run_cmd(base + ["push", str(tmp_sh), r_sh], timeout=20, env=env)
            _run_cmd(base + ["push", str(b_sh_src), r_bsh], timeout=20, env=env)
            _run_cmd(base + ["shell", f"tr -d '\\r' < {r_sh} > {r_sh}.lf && mv {r_sh}.lf {r_sh} && tr -d '\\r' < {r_bsh} > {r_bsh}.lf && mv {r_bsh}.lf {r_bsh} && chmod 755 {r_sh} {r_bsh}"], timeout=15, env=env)
        finally:
            tmp_sh.unlink(missing_ok=True)

        _, pf_out = _run_cmd(base + ["shell", f"FG_EVID_OFF=1 {r_exe} --preflight 2>&1"], timeout=30, env=env)
        (logs_dir / f"pf_{_timestamp()}_r{round_idx}.log").write_text(pf_out, encoding="utf-8")
        if "PREFLIGHT_PASS" not in pf_out:
            log("Preflight không đạt (PREFLIGHT_PASS missing).", "WARN")
            continue

        log("== Fresh reboot trước khi chạy exploit...", "INFO")
        _run_cmd(base + ["reboot"], timeout=15, env=env)
        time.sleep(5)
        serial = wait_for_adb(adb_exe, T_WAIT_BACK, log, cancel_event, env=env)
        if not serial:
            return False, "Mất kết nối sau fresh reboot."
        wait_for_boot_completed(adb_exe, serial, 120, cancel_event, env=env)
        base = _adb_base(adb_exe, serial)

        _, boot0 = _run_cmd(base + ["shell", "cat /proc/sys/kernel/random/boot_id"], timeout=10, env=env)
        boot0 = boot0.strip()
        _, start_out = _run_cmd(base + ["shell", f"sh {r_bsh} {r_exe} {r_sh} {r_log}"], timeout=20, env=env)
        if "STARTED" not in start_out:
            log(f"Không khởi chạy được b.sh: {start_out}", "WARN")
            continue

        waited = 0
        last_sz = -1
        stall = 0
        tail = ""
        while waited < T_R404_MAX:
            _check_cancel(cancel_event)
            time.sleep(T_R404_POLL)
            waited += T_R404_POLL
            devs = list_adb_devices(adb_exe, env=env)
            online = [s for s, st in devs if st == "device"]
            if not online:
                log(f"... {waited}s: đang ngoại tuyến...", "WARN")
                continue
            serial = online[0]
            base = _adb_base(adb_exe, serial)
            _, bootn = _run_cmd(base + ["shell", "cat /proc/sys/kernel/random/boot_id"], timeout=10, env=env)
            if boot0 and bootn.strip() and bootn.strip() != boot0:
                log("Thiết bị đã reboot giữa vòng 64560.", "WARN")
                break
            _, sz_out = _run_cmd(base + ["shell", f"wc -c < {r_log} 2>/dev/null"], timeout=10, env=env)
            cur_sz = int(sz_out.strip()) if sz_out.strip().isdigit() else -1
            _, tail = _run_cmd(base + ["shell", f"tail -c 8192 {r_log} 2>/dev/null"], timeout=15, env=env)
            log(f"... {waited}s | log={cur_sz} byte", "INFO")
            if "CMD_SCRIPT_DONE" in tail or "HOLD_BOUNDED" in tail:
                break
            if waited >= 120 and cur_sz >= 0:
                stall = stall + 1 if cur_sz == last_sz else 0
                last_sz = cur_sz
                if stall >= T_R404_STALL:
                    break

        (logs_dir / f"root404_{_timestamp()}_r{round_idx}.log").write_text(tail, encoding="utf-8")
        su_path, su_src_name = find_su_binary(adb_exe, serial, env=env)
        if su_path:
            return True, f"Lấy quyền 64560 THÀNH CÔNG ở vòng {round_idx}! su={su_path} ({su_src_name})"
        why = classify_gate_error(tail)
        if why:
            log(f"Nguyên nhân vòng {round_idx}: {why}", "WARN")
    return False, f"Đã chạy {max_rounds} vòng 64560 nhưng chưa lấy được root."


def run_getroot_auto(
    adb_exe: str,
    k100_root: Path,
    codename: str,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
    mode_override: Optional[str] = None,
) -> Tuple[bool, str]:
    """Exact :ROOT_LOOP dispatch: checks existing su, enforces 98260 for 310/406/407/408/409."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    serial = wait_for_adb(adb_exe, 15, log, cancel_event, env=env)
    if not serial:
        return False, "Không phát hiện thiết bị ADB."
    su_path, su_src_name = find_su_binary(adb_exe, serial, env=env)
    if su_path:
        return True, f"Thiết bị đã có root: {su_path} ({su_src_name}), không cần chạy exploit."
    mode = mode_override or get_root_mode(root)
    if version in ("310", "406", "407", "408", "409"):
        if mode != "98260":
            log(f"Phiên bản {version} chỉ hỗ trợ 98260, tự chuyển sang 98260.", "WARN")
        mode = "98260"
    if mode == "98260":
        return run_root_98260(adb_exe, root, codename, version, log, cancel_event)
    return run_root_64560(adb_exe, root, version, log, cancel_event)


# =====================================================================
# Partition Backup ([6]), Fake-Relock / Unlock / Restore ([1]-[5], [10], [12], [13])
# =====================================================================
def backup_partitions(
    adb_exe: str,
    k100_root: Path,
    serial: str,
    version: str,
    su_path: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """Exact :BACKUP / :DUMP: dump abl_a, abl_b, init_boot_a, init_boot_b, efisp and check sizes."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bser = serial.replace(":", "_")
    bdir = get_k100_work_dir(root) / "_backup" / f"dev_{bser}_{version or 'unk'}_{_timestamp()}"
    bdir.mkdir(parents=True, exist_ok=True)
    base = _adb_base(adb_exe, serial)
    errors: List[str] = []

    for part in ("abl_a", "abl_b", "init_boot_a", "init_boot_b", "efisp"):
        _check_cancel(cancel_event)
        remote = f"/data/local/tmp/o_{part}.img"
        local = bdir / f"{part}.img"
        log(f"Đang sao lưu {part} -> {local.name}...", "INFO")
        _run_cmd(base + ["shell", f"rm -f {remote}; touch {remote}; chmod 666 {remote}"], timeout=10, env=env)
        rc, out = _run_cmd(
            base + ["shell", f"{su_path} -c 'dd if={BLK_PREFIX}/{part} of={remote} bs=4096 2>&1'"],
            timeout=60,
            env=env,
        )
        if rc != 0 or "records out" not in out.lower():
            errors.append(f"{part}: dd lỗi")
            log(f"Sao lưu {part} lỗi: {out}", "ERROR")
            _run_cmd(base + ["shell", f"rm -f {remote}"], timeout=10, env=env)
            continue
        rc_p, out_p = _run_cmd(base + ["pull", remote, str(local)], timeout=60, env=env)
        _run_cmd(base + ["shell", f"rm -f {remote}"], timeout=10, env=env)
        if rc_p != 0 or not local.exists():
            errors.append(f"{part}: pull lỗi")
            log(f"Kéo {part} về thất bại: {out_p}", "ERROR")
            continue
        sz = local.stat().st_size
        exp = BACKUP_EXPECTED_SIZES.get(part)
        if exp and sz != exp and part != "abl_a" and part != "abl_b":
            errors.append(f"{part}: sai kích thước ({sz} != {exp})")
            log(f"{part} kích thước bất thường: {sz} byte (kỳ vọng {exp})", "WARN")
        else:
            log(f"[OK] {local.name} ({sz} byte)", "OK")

    if errors:
        return False, f"Sao lưu chưa trọn vẹn ({', '.join(errors)}). Thư mục: {bdir}"
    return True, f"Sao lưu hoàn tất 5 phân vùng: {bdir}"


def _push_and_dd_set(
    adb_exe: str,
    serial: str,
    su_path: str,
    abl_local: Path,
    efisp_local: Path,
    ksu_local: Path,
    log: LogCallback,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    tag = str(int(time.time()))
    fa_abl = f"/data/local/tmp/a_{tag}.img"
    fa_efisp = f"/data/local/tmp/e_{tag}.img"
    fa_ksu = f"/data/local/tmp/k_{tag}.img"
    if not (
        push_and_verify_hash(adb_exe, serial, abl_local, fa_abl, abl_local.name, log, env=env)
        and push_and_verify_hash(adb_exe, serial, efisp_local, fa_efisp, efisp_local.name, log, env=env)
        and push_and_verify_hash(adb_exe, serial, ksu_local, fa_ksu, ksu_local.name, log, env=env)
    ):
        return False
    if not dd_write_partition(adb_exe, serial, su_path, fa_abl, "abl_a", log, env=env):
        return False
    if not dd_write_partition(adb_exe, serial, su_path, fa_abl, "abl_b", log, env=env):
        return False
    ok_rest = (
        dd_write_partition(adb_exe, serial, su_path, fa_efisp, "efisp", log, env=env)
        and dd_write_partition(adb_exe, serial, su_path, fa_ksu, "init_boot_a", log, env=env)
        and dd_write_partition(adb_exe, serial, su_path, fa_ksu, "init_boot_b", log, env=env)
    )
    base = _adb_base(adb_exe, serial)
    _run_cmd(base + ["shell", "sync"], timeout=15, env=env)
    _run_cmd(base + ["shell", f"rm -f {fa_abl} {fa_efisp} {fa_ksu}"], timeout=15, env=env)
    return ok_rest


def _restore_core(
    fb_exe: str,
    fb_serial: Optional[str],
    stock_abl: Path,
    log: LogCallback,
    wipe_data: bool = True,
) -> Tuple[bool, str]:
    is_unl, is_crit, _, _ = query_fastboot_device_info(fb_exe, fb_serial)
    if is_crit is False:
        return False, "Phân vùng quan trọng chưa mở khóa (Device critical unlocked: false), đã dừng để bảo vệ máy."
    if is_unl is False:
        return False, "Bootloader chưa mở khóa, đã dừng."
    if not fb_flash_partition(fb_exe, fb_serial, "abl_a", stock_abl, log):
        return False, "Khôi phục abl_a thất bại."
    if not fb_flash_partition(fb_exe, fb_serial, "abl_b", stock_abl, log):
        return False, "Khôi phục abl_b thất bại."
    if not fb_erase_partition(fb_exe, fb_serial, "efisp", log):
        return False, "Xóa efisp thất bại."
    if wipe_data:
        if not fb_clear_data(fb_exe, fb_serial, log):
            return False, "Xóa dữ liệu userdata/metadata chưa thành công."
    return True, "Đã khôi phục abl gốc + erase efisp" + (" + xóa dữ liệu." if wipe_data else ".")


def _unlock_all_white(
    fb_exe: str,
    fb_serial: Optional[str],
    log: LogCallback,
    is_f10: bool = False,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """Exact :UNLOCK_ALL: flashing unlock -> wait leave -> re-enter white -> flashing unlock_critical."""
    base = _fb_base(fb_exe, fb_serial)
    log("Đang gửi: fastboot flashing unlock", "CMD")
    rc, out = _run_cmd(base + ["flashing", "unlock"], timeout=180, log=log)
    if out:
        log(out, "INFO" if rc == 0 else "WARN")
    already_unl = False
    if rc != 0:
        if "already" in out.lower() and "unlocked" in out.lower():
            is_u, _, _, _ = query_fastboot_device_info(fb_exe, fb_serial)
            if is_u is True:
                already_unl = True
                log("BL đã mở khóa sẵn, chuyển tiếp sang unlock_critical...", "INFO")
            else:
                return False, "flashing unlock báo already unlocked nhưng device-info không xác nhận."
        else:
            return False, f"flashing unlock thất bại: {out}"

    if not already_unl:
        wait_leave_fastboot(fb_exe, 60, cancel_event)
        log("Giữ phím [Giảm âm lượng] khi hiện chữ trắng để vào lại Superfastboot trắng...", "WARN")
        fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
        if not fb_serial:
            return False, "Không quay lại được Superfastboot trắng sau flashing unlock."
        base = _fb_base(fb_exe, fb_serial)

    log("Đang gửi: fastboot flashing unlock_critical", "CMD")
    rc2, out2 = _run_cmd(base + ["flashing", "unlock_critical"], timeout=180, log=log)
    if out2:
        log(out2, "INFO" if rc2 == 0 else "WARN")
    if rc2 != 0:
        if is_f10:
            return True, "Phân vùng quan trọng đã mở khóa sẵn (lặp lại) — không cần gửi lại."
        if "already" in out2.lower() and "unlocked" in out2.lower():
            return True, "unlock_critical báo already unlocked — sẽ kiểm tra lại ở fastboot cam."
        return False, f"flashing unlock_critical thất bại: {out2}"
    return True, "Hoàn tất flashing unlock + flashing unlock_critical!"


def run_f1_auto(
    adb_exe: str,
    fb_exe: str,
    k100_root: Path,
    profile: UnlockProfile,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """[1-1] Standard Unlock (Auto mode — orange fastboot + oem unlock + restore stock abl)."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bin_dir = root / "bin"
    ok_root, msg_root = run_getroot_auto(adb_exe, root, profile.codename, version, log, cancel_event)
    if not ok_root:
        return False, msg_root
    serial = wait_for_adb(adb_exe, 15, log, cancel_event, env=env)
    if not serial:
        return False, "Mất kết nối ADB."
    su_path, _ = find_su_binary(adb_exe, serial, env=env)
    if not su_path:
        return False, "Không tìm thấy su sau khi lấy quyền."

    files = profile.version_files(version, bin_dir)
    abl_unl = profile.resolve_path(profile.unlock_abl, bin_dir)
    efisp_unl = profile.resolve_path(profile.unlock_efisp, bin_dir)
    if not _push_and_dd_set(adb_exe, serial, su_path, abl_unl, efisp_unl, files["ksu_init_boot"], log, env=env):
        return False, "Ghi abl_unlock/efisp_unlock/ksu thất bại."

    log("Đang reboot vào Fastboot cam...", "INFO")
    _run_cmd(_adb_base(adb_exe, serial) + ["reboot", "bootloader"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không vào được Fastboot cam."

    log("Đang gửi fastboot oem unlock...", "CMD")
    rc, out = _run_cmd(_fb_base(fb_exe, fb_serial) + ["oem", "unlock"], timeout=180, log=log)
    if out:
        log(out, "INFO" if rc == 0 else "WARN")
    wait_leave_fastboot(fb_exe, 30, cancel_event)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không quay lại được Fastboot sau oem unlock."

    ok_res, msg_res = _restore_core(fb_exe, fb_serial, files["abl"], log, wipe_data=True)
    if not ok_res:
        return False, msg_res
    _run_cmd(_fb_base(fb_exe, fb_serial) + ["reboot"], timeout=15)
    return True, "Hoàn tất [1-1] Mở khóa tự động + KernelSU + trả abl gốc + xóa dữ liệu."


def run_f1_key(
    adb_exe: str,
    fb_exe: str,
    k100_root: Path,
    profile: UnlockProfile,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """[1-2] Standard Unlock (Hardware-key Superfastboot mode — recommended)."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bin_dir = root / "bin"
    ok_root, msg_root = run_getroot_auto(adb_exe, root, profile.codename, version, log, cancel_event)
    if not ok_root:
        return False, msg_root
    serial = wait_for_adb(adb_exe, 15, log, cancel_event, env=env)
    if not serial:
        return False, "Mất kết nối ADB."
    su_path, _ = find_su_binary(adb_exe, serial, env=env)
    if not su_path:
        return False, "Không tìm thấy su."

    files = profile.version_files(version, bin_dir)
    abl_fake = profile.resolve_path(profile.fake_abl, bin_dir)
    efisp_fake = profile.resolve_path(profile.fake_efisp, bin_dir)
    if not _push_and_dd_set(adb_exe, serial, su_path, abl_fake, efisp_fake, files["ksu_init_boot"], log, env=env):
        return False, "Ghi giả khóa thất bại."

    log("Reboot — vui lòng giữ phím [Giảm âm lượng] khi hiện chữ trắng để vào Superfastboot!", "WARN")
    _run_cmd(_adb_base(adb_exe, serial) + ["reboot"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không vào được Superfastboot trắng."

    ok_unl, msg_unl = _unlock_all_white(fb_exe, fb_serial, log, is_f10=False, cancel_event=cancel_event)
    if not ok_unl:
        return False, msg_unl

    log("Chờ thiết bị khởi động về hệ thống rồi vào Fastboot cam...", "INFO")
    time.sleep(5)
    adb_back = wait_for_adb(adb_exe, T_WAIT_BOOT, log, cancel_event, env=env)
    if adb_back:
        _run_cmd(_adb_base(adb_exe, adb_back) + ["reboot", "bootloader"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không vào được Fastboot cam để khôi phục abl gốc (chạy [5] để tiếp tục)."

    ok_res, msg_res = _restore_core(fb_exe, fb_serial, files["abl"], log, wipe_data=True)
    if not ok_res:
        return False, msg_res
    _run_cmd(_fb_base(fb_exe, fb_serial) + ["reboot"], timeout=15)
    return True, "Hoàn tất [1-2] Mở khóa chuẩn + KernelSU + trả abl gốc + xóa dữ liệu."


def run_f2_fake_lock_keep_data(
    adb_exe: str,
    k100_root: Path,
    profile: UnlockProfile,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """[2] Install Fake-Relock + KernelSU (locked device, keep data)."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bin_dir = root / "bin"
    ok_root, msg_root = run_getroot_auto(adb_exe, root, profile.codename, version, log, cancel_event)
    if not ok_root:
        return False, msg_root
    serial = wait_for_adb(adb_exe, 15, log, cancel_event, env=env)
    if not serial:
        return False, "Mất kết nối ADB."
    su_path, _ = find_su_binary(adb_exe, serial, env=env)
    if not su_path:
        return False, "Không tìm thấy su."
    files = profile.version_files(version, bin_dir)
    if not _push_and_dd_set(
        adb_exe,
        serial,
        su_path,
        profile.resolve_path(profile.fake_abl, bin_dir),
        profile.resolve_path(profile.fake_efisp, bin_dir),
        files["ksu_init_boot"],
        log,
        env=env,
    ):
        return False, "Ghi giả khóa thất bại."
    _run_cmd(_adb_base(adb_exe, serial) + ["reboot"], timeout=15, env=env)
    return True, "Hoàn tất [2] Giả khóa + KernelSU (Giữ dữ liệu). Đang khởi động lại."


def run_f3_fake_lock_and_unlock(
    adb_exe: str,
    fb_exe: str,
    k100_root: Path,
    profile: UnlockProfile,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """[3] Fake-Relock + Unlock via Superfastboot white (keep data)."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bin_dir = root / "bin"
    ok_root, msg_root = run_getroot_auto(adb_exe, root, profile.codename, version, log, cancel_event)
    if not ok_root:
        return False, msg_root
    serial = wait_for_adb(adb_exe, 15, log, cancel_event, env=env)
    if not serial:
        return False, "Mất kết nối ADB."
    su_path, _ = find_su_binary(adb_exe, serial, env=env)
    if not su_path:
        return False, "Không tìm thấy su."
    files = profile.version_files(version, bin_dir)
    if not _push_and_dd_set(
        adb_exe,
        serial,
        su_path,
        profile.resolve_path(profile.fake_abl, bin_dir),
        profile.resolve_path(profile.fake_efisp, bin_dir),
        files["ksu_init_boot"],
        log,
        env=env,
    ):
        return False, "Ghi giả khóa thất bại."
    log("Reboot — giữ phím [Giảm âm lượng] khi hiện chữ trắng để vào Superfastboot!", "WARN")
    _run_cmd(_adb_base(adb_exe, serial) + ["reboot"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không vào được Superfastboot trắng (dùng [10] để mở khóa bổ sung)."
    ok_unl, msg_unl = _unlock_all_white(fb_exe, fb_serial, log, is_f10=False, cancel_event=cancel_event)
    if not ok_unl:
        return False, msg_unl
    return True, "Hoàn tất [3] Giả khóa + Mở khóa Superfastboot (Giữ dữ liệu)."


def run_f4_fbflash_fake_wipe(
    adb_exe: str,
    fb_exe: str,
    k100_root: Path,
    profile: UnlockProfile,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """[4] Already unlocked -> fastboot flash fake-lock + KSU + wipe data."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bin_dir = root / "bin"
    fbs = list_fastboot_devices(fb_exe)
    if not fbs:
        adb_devs = [s for s, st in list_adb_devices(adb_exe, env=env) if st == "device"]
        if adb_devs:
            log("Đang reboot sang Fastboot cam...", "INFO")
            _run_cmd(_adb_base(adb_exe, adb_devs[0]) + ["reboot", "bootloader"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không vào được Fastboot cam."
    is_unl, is_crit, _, _ = query_fastboot_device_info(fb_exe, fb_serial)
    if is_crit is False or is_unl is False:
        return False, "Chưa mở khóa BL / phân vùng quan trọng. Hãy chạy [10] trước."

    files = profile.version_files(version, bin_dir)
    if not (
        fb_flash_partition(fb_exe, fb_serial, "abl_a", profile.resolve_path(profile.fake_abl, bin_dir), log)
        and fb_flash_partition(fb_exe, fb_serial, "abl_b", profile.resolve_path(profile.fake_abl, bin_dir), log)
        and fb_flash_partition(fb_exe, fb_serial, "efisp", profile.resolve_path(profile.fake_efisp, bin_dir), log)
        and fb_flash_partition(fb_exe, fb_serial, "init_boot_a", files["ksu_init_boot"], log)
        and fb_flash_partition(fb_exe, fb_serial, "init_boot_b", files["ksu_init_boot"], log)
    ):
        return False, "Flash giả khóa thất bại."
    if not fb_clear_data(fb_exe, fb_serial, log):
        return False, "Đã ghi giả khóa nhưng xóa dữ liệu chưa xong (chưa reboot)."
    _run_cmd(_fb_base(fb_exe, fb_serial) + ["reboot"], timeout=15)
    return True, "Hoàn tất [4] Cài giả khóa + KernelSU + xóa dữ liệu."


def run_f5_remove_fakelock(
    adb_exe: str,
    fb_exe: str,
    k100_root: Path,
    profile: UnlockProfile,
    version: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """[5] Remove Fake-Relock / resume interrupted unlock (restore stock abl + erase efisp + wipe)."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bin_dir = root / "bin"
    fbs = list_fastboot_devices(fb_exe)
    if not fbs:
        adb_devs = [s for s, st in list_adb_devices(adb_exe, env=env) if st == "device"]
        if adb_devs:
            log("Đang reboot sang Fastboot cam...", "INFO")
            _run_cmd(_adb_base(adb_exe, adb_devs[0]) + ["reboot", "bootloader"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không vào được Fastboot cam."
    files = profile.version_files(version, bin_dir)
    ok_res, msg_res = _restore_core(fb_exe, fb_serial, files["abl"], log, wipe_data=True)
    if not ok_res:
        return False, msg_res
    _run_cmd(_fb_base(fb_exe, fb_serial) + ["reboot"], timeout=15)
    return True, "Hoàn tất [5] Gỡ giả khóa BL + khôi phục abl gốc + erase efisp + xóa dữ liệu."


def run_f10_unlock_only(
    adb_exe: str,
    fb_exe: str,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
    k100_root: Optional[Path] = None,
) -> Tuple[bool, str]:
    """[10] Superfastboot unlock only (no partition flash, keep data)."""
    env = _env_with_adb_log(k100_root)
    if not list_fastboot_devices(fb_exe):
        adb_devs = [s for s, st in list_adb_devices(adb_exe, env=env) if st == "device"]
        if adb_devs:
            log("Đang reboot — hãy giữ phím [Giảm âm lượng] khi hiện chữ trắng để vào Superfastboot!", "WARN")
            _run_cmd(_adb_base(adb_exe, adb_devs[0]) + ["reboot"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không vào được Superfastboot."
    return _unlock_all_white(fb_exe, fb_serial, log, is_f10=True, cancel_event=cancel_event)


def run_f12_or_f13_init_boot(
    adb_exe: str,
    fb_exe: str,
    k100_root: Path,
    profile: UnlockProfile,
    version: str,
    patched: bool,
    log: LogCallback,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """[12] Auto Root 1-click (patched=True) or [13] Auto Unroot 1-click (patched=False)."""
    root = normalize_k100_root(k100_root)
    env = _env_with_adb_log(root)
    bin_dir = root / "bin"
    files = profile.version_files(version, bin_dir)
    img = files["ksu_init_boot"] if patched else files["init_boot"]
    if not img.is_file():
        return False, f"Không tìm thấy file ảnh: {img}"

    fbs = list_fastboot_devices(fb_exe)
    if not fbs:
        serial = wait_for_adb(adb_exe, 30, log, cancel_event, env=env)
        if not serial:
            return False, "Không phát hiện thiết bị ADB/Fastboot."
        log("== Bước 1/4: Khởi động lại vào Fastboot...", "INFO")
        _run_cmd(_adb_base(adb_exe, serial) + ["reboot", "bootloader"], timeout=15, env=env)
    fb_serial = wait_for_fastboot(fb_exe, T_WAIT_FB, log, cancel_event)
    if not fb_serial:
        return False, "Không chờ được Fastboot."

    log("== Bước 2/4: Xác nhận bootloader đã mở khóa...", "INFO")
    is_unl, _, _, _ = query_fastboot_device_info(fb_exe, fb_serial)
    if is_unl is False:
        return False, "Bootloader chưa mở khóa! Hãy mở khóa trước."

    log(f"== Bước 3/4: Flash init_boot_a & init_boot_b ({img.name})...", "INFO")
    if not fb_flash_partition(fb_exe, fb_serial, "init_boot_a", img, log):
        return False, "Flash init_boot_a thất bại (chưa reboot)."
    if not fb_flash_partition(fb_exe, fb_serial, "init_boot_b", img, log):
        return False, "Flash init_boot_b thất bại (chưa reboot)."

    log("== Bước 4/4: Khởi động lại về hệ thống...", "INFO")
    _run_cmd(_fb_base(fb_exe, fb_serial) + ["reboot"], timeout=15)
    time.sleep(5)
    adb_back = wait_for_adb(adb_exe, T_WAIT_BOOT, log, cancel_event, env=env)
    if adb_back:
        wait_for_boot_completed(adb_exe, adb_back, 120, cancel_event, env=env)
        if patched:
            install_ksu_apk(adb_exe, root, adb_back, log, env=env)
        else:
            log("Đang gỡ trình quản lý KernelSU...", "INFO")
            _run_cmd(_adb_base(adb_exe, adb_back) + ["uninstall", KSU_PACKAGE], timeout=30, env=env)
    label = "Root 1 chạm [12]" if patched else "Gỡ Root 1 chạm [13]"
    return True, f"{label} hoàn tất với {img.name}."


# =====================================================================
# KSU Manager APK, allow_shell, APK & Module batch installers
# =====================================================================
def find_ksu_apk(k100_root: Path) -> Optional[Path]:
    root = normalize_k100_root(k100_root)
    preferred = root / "KernelSU_v3.3.1_32680-release.apk"
    if preferred.is_file():
        return preferred
    matches = sorted(root.glob("KernelSU*.apk"))
    return matches[0] if matches else None


def install_ksu_apk(
    adb_exe: str,
    k100_root: Path,
    serial: Optional[str],
    log: LogCallback,
    env: Optional[Dict[str, str]] = None,
) -> Tuple[bool, str]:
    apk = find_ksu_apk(k100_root)
    if not apk:
        return False, "Không tìm thấy KernelSU*.apk trong thư mục K100."
    if serial:
        wait_for_boot_completed(adb_exe, serial, 90, env=env)
    unlock_adb_install_restrictions(adb_exe, serial, log, env=env)
    ok, msg = install_apk_file(adb_exe, apk, serial, log, env=env, allow_downgrade=False)
    if not ok and "update_incompatible" in msg.lower():
        log("Xung đột chữ ký KernelSU (UPDATE_INCOMPATIBLE), tự gỡ và cài lại...", "WARN")
        _run_cmd(_adb_base(adb_exe, serial) + ["uninstall", KSU_PACKAGE], timeout=30, env=env)
        ok, msg = install_apk_file(adb_exe, apk, serial, log, env=env, allow_downgrade=False)
    return ok, (f"Đã cài {apk.name}" if ok else f"Cài KernelSU thất bại: {msg}")


def fix_ksu_allow_shell(
    adb_exe: str,
    serial: Optional[str],
    log: LogCallback,
    k100_root: Optional[Path] = None,
) -> Tuple[bool, str]:
    """Exact [15-5] :F_ALLOWSHELL: write 1 into /sys/module/kernelsu/parameters/allow_shell."""
    env = _env_with_adb_log(k100_root)
    su_path, src = find_su_binary(adb_exe, serial, env=env)
    if not su_path:
        return False, "Không tìm thấy su khả dụng trên thiết bị."
    base = _adb_base(adb_exe, serial)
    _, before = _run_cmd(base + ["shell", "cat /sys/module/kernelsu/parameters/allow_shell 2>/dev/null || echo 'Khong doc duoc'"], timeout=10, env=env)
    log(f"su: {su_path} ({src}) | allow_shell trước: {before.strip()}", "INFO")
    _run_cmd(base + ["shell", f"{su_path} -c 'printf 1 | dd of=/sys/module/kernelsu/parameters/allow_shell'"], timeout=15, env=env)
    _, after = _run_cmd(base + ["shell", f"{su_path} -c id"], timeout=10, env=env)
    ok = "uid=0" in after
    return ok, f"Đã ghi allow_shell=1. Kết quả su -c id: {after.strip()}"


def collect_files(paths: List[str], extensions: Tuple[str, ...]) -> List[Path]:
    exts = {e.lower() for e in extensions}
    found: List[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in exts:
                    found.append(child)
        elif p.is_file() and p.suffix.lower() in exts:
            found.append(p)
    return found


def unlock_adb_install_restrictions(
    adb_exe: str,
    serial: Optional[str] = None,
    log: Optional[LogCallback] = None,
    env: Optional[Dict[str, str]] = None,
) -> None:
    base = _adb_base(adb_exe, serial)
    for ns, key, val in (
        ("global", "verifier_verify_adb_installs", "0"),
        ("global", "package_verifier_enable", "0"),
        ("secure", "install_non_market_apps", "1"),
        ("global", "adb_install_need_confirm", "0"),
    ):
        _run_cmd(base + ["shell", "settings", "put", ns, key, val], timeout=15, env=env)
    if log:
        log("Đã tắt 4 cờ chặn kiểm tra cài đặt APK qua USB trên ROM.", "INFO")


def install_apk_file(
    adb_exe: str,
    apk_path: Path,
    serial: Optional[str] = None,
    log: Optional[LogCallback] = None,
    env: Optional[Dict[str, str]] = None,
    allow_downgrade: bool = True,
) -> Tuple[bool, str]:
    base = _adb_base(adb_exe, serial)
    ext = apk_path.suffix.lower()
    flags = ["-r", "-g"] + (["-d"] if allow_downgrade else [])

    if ext == ".apk":
        remote = f"/data/local/tmp/k100_{_timestamp()}.apk"
        if log:
            log(f"Đang đẩy {apk_path.name} -> {remote}", "INFO")
        rc, out = _run_cmd(base + ["push", str(apk_path), remote], timeout=120, log=log, env=env)
        if rc != 0:
            return False, f"Push thất bại: {out}"
        rc, out = _run_cmd(base + ["shell", "pm", "install"] + flags + [remote], timeout=180, log=log, env=env)
        ok = rc == 0 and "success" in out.lower()
        if not ok:
            if log:
                log("pm install chưa thành công, thử fallback adb install...", "WARN")
            rc2, out2 = _run_cmd(base + ["install"] + flags + [str(apk_path)], timeout=180, log=log, env=env)
            ok = rc2 == 0 and "success" in out2.lower()
            out = out2 if out2 else out
        _run_cmd(base + ["shell", "rm", "-f", remote], timeout=15, env=env)
        return ok, out

    if ext in (".apks", ".xapk", ".apkm"):
        tmp_dir = Path(tempfile.mkdtemp(prefix="k100_split_"))
        try:
            with zipfile.ZipFile(apk_path, "r") as zf:
                zf.extractall(tmp_dir)
            parts = sorted(p for p in tmp_dir.rglob("*.apk") if p.is_file())
            if not parts:
                return False, "Không tìm thấy tệp .apk nào bên trong gói chia tách."
            if log:
                log(f"Giải nén gói chia tách: {len(parts)} tệp .apk", "INFO")
            rc, cr_out = _run_cmd(
                base + ["shell", "pm", "install-create", "-r", "-d", "-g", "--user", "0"],
                timeout=30,
                log=log,
                env=env,
            )
            m = re.search(r"\[(\d+)\]", cr_out)
            if rc != 0 or not m:
                return False, f"Tạo phiên pm install-create thất bại: {cr_out}"
            sid = m.group(1)
            write_failed = False
            for idx, part in enumerate(parts, start=1):
                remote = f"/data/local/tmp/k100_s{idx}.apk"
                _run_cmd(base + ["push", str(part), remote], timeout=120, log=log, env=env)
                wrc, wout = _run_cmd(
                    base + ["shell", "pm", "install-write", sid, f"s{idx}.apk", remote],
                    timeout=60,
                    log=log,
                    env=env,
                )
                _run_cmd(base + ["shell", "rm", "-f", remote], timeout=15, env=env)
                if wrc != 0 or "success" not in wout.lower():
                    write_failed = True
                    break
            if not write_failed:
                crc, cout = _run_cmd(base + ["shell", "pm", "install-commit", sid], timeout=180, log=log, env=env)
                if crc == 0 and "success" in cout.lower():
                    return True, cout
            _run_cmd(base + ["shell", "pm", "install-abandon", sid], timeout=15, env=env)
            rc2, out2 = _run_cmd(
                base + ["install-multiple", "-r", "-d", "-g"] + [str(p) for p in parts],
                timeout=240,
                log=log,
                env=env,
            )
            return (rc2 == 0 and "success" in out2.lower()), out2
        except (OSError, zipfile.BadZipFile) as exc:
            return False, str(exc)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    return False, f"Định dạng không hỗ trợ: {ext}"


def detect_root_manager(
    adb_exe: str,
    serial: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    base = _adb_base(adb_exe, serial)
    for path, name, cmd in (
        ("/data/adb/ksud", "KernelSU / SukiSU", "ksud module install"),
        ("/data/adb/apd", "APatch", "apd module install"),
        ("/data/adb/magisk.db", "Magisk", "magisk --install-module"),
    ):
        rc, out = _run_cmd(base + ["shell", f"su -c 'ls {path} 2>/dev/null'"], timeout=15, env=env)
        if rc == 0 and path in out:
            return name, cmd
    return None, None


def install_module_zip(
    adb_exe: str,
    zip_path: Path,
    install_cmd: str,
    serial: Optional[str] = None,
    log: Optional[LogCallback] = None,
    env: Optional[Dict[str, str]] = None,
) -> Tuple[bool, str]:
    base = _adb_base(adb_exe, serial)
    remote = "/data/local/tmp/kmod.zip"
    if log:
        log(f"Đang đẩy module {zip_path.name}...", "INFO")
    _, before = _run_cmd(base + ["shell", "su -c 'ls /data/adb/modules 2>/dev/null'"], timeout=15, env=env)
    rc, out = _run_cmd(base + ["push", str(zip_path), remote], timeout=120, log=log, env=env)
    if rc != 0:
        return False, f"Push thất bại: {out}"
    rc, out = _run_cmd(base + ["shell", f"su -c '{install_cmd} {remote}'"], timeout=180, log=log, env=env)
    if rc != 0:
        rc, out = _run_cmd(base + ["shell", f"su -mm -c '{install_cmd} {remote}'"], timeout=180, log=log, env=env)
    _run_cmd(base + ["shell", f"su -c 'rm -f {remote}'"], timeout=15, env=env)
    ok = any(k in out.lower() for k in ("success", "done", "installed", "inflating", "extracting"))
    if not ok:
        _, after = _run_cmd(base + ["shell", "su -c 'ls /data/adb/modules 2>/dev/null'"], timeout=15, env=env)
        ok = bool(after.strip() and after.strip() != before.strip())
    return ok, out


# =====================================================================
# k100pm_play.bat utilities ([15-1] scrcpy, [15-2] wifi ADB, [15-3] shot/rec, [15-4] OTA)
# =====================================================================
def launch_k100_scrcpy(
    scrcpy_exe: Path,
    adb_exe: str,
    serial: Optional[str],
    quality: str,
    read_only: bool,
    turn_screen_off: bool,
    record_to: Optional[Path],
    log: LogCallback,
) -> Tuple[bool, str]:
    args = [str(scrcpy_exe)]
    if serial:
        args += ["-s", serial]
    if quality == "smooth":
        args += ["--max-size=1280", "--video-bit-rate=4M", "--max-fps=30"]
    elif quality == "sharp":
        args += ["--max-size=0", "--video-bit-rate=16M"]
    else:
        args += ["--max-size=1920", "--video-bit-rate=8M"]
    if read_only:
        args.append("--no-control")
    if turn_screen_off:
        args += ["--turn-screen-off", "--stay-awake"]
    if record_to:
        record_to.parent.mkdir(parents=True, exist_ok=True)
        args.append(f"--record={record_to}")
    env = dict(os.environ)
    env["ADB"] = adb_exe
    log(f"Khởi chạy: {' '.join(args)}", "CMD")
    try:
        subprocess.Popen(args, cwd=str(scrcpy_exe.parent), env=env, creationflags=get_subprocess_creation_flags())
        return True, "Đã khởi chạy cửa sổ Scrcpy."
    except OSError as exc:
        return False, f"Không chạy được Scrcpy: {exc}"


def wifi_adb_pair_and_connect(adb_exe: str, pair_addr: str, pair_code: str, connect_addr: str, k100_root: Path, log: LogCallback) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    rc1, out1 = _run_cmd([adb_exe, "pair", pair_addr.strip(), pair_code.strip()], timeout=30, log=log, env=env)
    log(out1, "INFO" if rc1 == 0 else "ERROR")
    if connect_addr.strip():
        rc2, out2 = _run_cmd([adb_exe, "connect", connect_addr.strip()], timeout=30, log=log, env=env)
        log(out2, "INFO" if rc2 == 0 else "ERROR")
        if rc2 == 0:
            tmp = get_k100_work_dir(k100_root) / "_tmp"
            tmp.mkdir(parents=True, exist_ok=True)
            (tmp / "wifi_dev.txt").write_text(connect_addr.strip(), encoding="utf-8")
        return rc2 == 0, out2
    return rc1 == 0, out1


def wifi_adb_tcpip(adb_exe: str, serial: Optional[str], k100_root: Path, log: LogCallback) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    base = _adb_base(adb_exe, serial)
    _, route = _run_cmd(base + ["shell", "ip", "route"], timeout=15, env=env)
    m = re.search(r"\bsrc\s+(\d+\.\d+\.\d+\.\d+)", route)
    if not m:
        return False, "Không đọc được IP điện thoại (kiểm tra máy đã kết nối WiFi chưa)."
    ip = m.group(1)
    log(f"IP điện thoại: {ip}", "INFO")
    _run_cmd(base + ["tcpip", "5555"], timeout=15, env=env)
    time.sleep(2)
    rc, out = _run_cmd([adb_exe, "connect", f"{ip}:5555"], timeout=20, env=env)
    if rc == 0:
        tmp = get_k100_work_dir(k100_root) / "_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        (tmp / "wifi_dev.txt").write_text(f"{ip}:5555", encoding="utf-8")
    return rc == 0, f"Kết nối {ip}:5555 -> {out}"


def wifi_adb_disconnect(adb_exe: str, k100_root: Path, log: LogCallback) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    wf = get_k100_work_dir(k100_root) / "_tmp" / "wifi_dev.txt"
    if wf.exists():
        addr = wf.read_text(encoding="utf-8", errors="ignore").strip()
        if addr:
            rc, out = _run_cmd([adb_exe, "disconnect", addr], timeout=15, log=log, env=env)
            return rc == 0, out or f"Đã ngắt {addr}"
    rc, out = _run_cmd([adb_exe, "disconnect"], timeout=15, log=log, env=env)
    return rc == 0, out or "Đã ngắt kết nối ADB không dây."


def wifi_adb_usb(adb_exe: str, serial: Optional[str], k100_root: Path, log: LogCallback) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    rc, out = _run_cmd(_adb_base(adb_exe, serial) + ["usb"], timeout=15, log=log, env=env)
    return rc == 0, out or "Đã chuyển ADB về chế độ USB."


def capture_screenshot_png(adb_exe: str, output_dir: Path, serial: Optional[str], k100_root: Path) -> Tuple[bool, str]:
    """Use exec-out screencap -p to preserve raw PNG bytes (zero CRLF corruption)."""
    env = _env_with_adb_log(k100_root)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_file = output_dir / f"shot_{_timestamp()}.png"
    rc, data, err = _run_cmd_bytes(_adb_base(adb_exe, serial) + ["exec-out", "screencap", "-p"], timeout=30, env=env)
    if rc == 0 and data.startswith(b"\x89PNG"):
        out_file.write_bytes(data)
        return True, f"Đã chụp màn hình: {out_file} ({len(data)} byte)"
    return False, f"Chụp màn hình thất bại: {err.decode('utf-8', errors='replace')}"


def record_screen_mp4(adb_exe: str, output_dir: Path, seconds: int, serial: Optional[str], k100_root: Path, log: LogCallback) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    sec = max(1, min(180, seconds))
    ts = _timestamp()
    remote = f"/sdcard/k100_{ts}.mp4"
    output_dir.mkdir(parents=True, exist_ok=True)
    local = output_dir / f"rec_{ts}.mp4"
    base = _adb_base(adb_exe, serial)
    log(f"Đang quay màn hình {sec}s (8Mbps)...", "INFO")
    _run_cmd(base + ["shell", "screenrecord", "--time-limit", str(sec), "--bit-rate", "8000000", remote], timeout=sec + 30, env=env)
    rc, out = _run_cmd(base + ["pull", remote, str(local)], timeout=60, env=env)
    _run_cmd(base + ["shell", f"rm -f {remote}"], timeout=15, env=env)
    if rc == 0 and local.exists():
        return True, f"Đã lưu video: {local} ({local.stat().st_size} byte)"
    return False, f"Quay màn hình thất bại: {out}"


def ota_status(adb_exe: str, serial: Optional[str], k100_root: Path) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    base = _adb_base(adb_exe, serial)
    _, pkgs = _run_cmd(base + ["shell", f"pm list packages {OTA_PACKAGE}"], timeout=15, env=env)
    if OTA_PACKAGE not in pkgs:
        _, cand = _run_cmd(base + ["shell", "pm list packages | grep -iE 'ota|update|fota'"], timeout=15, env=env)
        return False, f"Không thấy {OTA_PACKAGE}. Gói liên quan:\n{cand}"
    _, dis = _run_cmd(base + ["shell", f"pm list packages -d {OTA_PACKAGE}"], timeout=15, env=env)
    if OTA_PACKAGE in dis:
        return True, f"{OTA_PACKAGE}: ĐÃ TẮT (an toàn tránh OTA mất root)"
    return True, f"{OTA_PACKAGE}: ĐANG BẬT"


def ota_set_enabled(adb_exe: str, serial: Optional[str], enable: bool, k100_root: Path) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    cmd = ["shell", "pm", "enable", OTA_PACKAGE] if enable else ["shell", "pm", "disable-user", "--user", "0", OTA_PACKAGE]
    rc, out = _run_cmd(_adb_base(adb_exe, serial) + cmd, timeout=20, env=env)
    return rc == 0, out or ("Đã bật lại OTA." if enable else "Đã tắt cập nhật OTA.")


# =====================================================================
# Self-test ([7]), Diagnostics ([15-7]), Release ([14]), Manual Console
# =====================================================================
def run_selftest(adb_exe: Optional[str], k100_root: Path, log: LogCallback) -> Tuple[bool, str]:
    """Exact :F7 read-only self-test: tool files, 7 payload SHA-256 hashes, _tmp write, adb, port 5037."""
    root = normalize_k100_root(k100_root)
    missing = 0
    bad_payload = 0
    log("== [1/4] Kiểm tra danh sách tệp công cụ K100...", "INFO")
    for rel in REQUIRED_TOOL_FILES:
        p = root / rel
        if p.exists():
            log(f"  [OK] {rel}", "OK")
        else:
            missing += 1
            log(f"  [THIẾU] {rel}", "ERROR")

    log("== [2/4] Kiểm tra kích thước & SHA-256 cả 7 payload...", "INFO")
    for name in PAYLOAD_SPECS:
        path = (root / "bin" / "p98260" / name) if name.startswith("timer_") else (root / "bin" / name)
        ok, msg = check_payload_integrity(path)
        if ok:
            log(f"  [OK] {msg}", "OK")
        else:
            bad_payload += 1
            log(f"  [LỖI] {msg}", "ERROR")

    log("== [3/4] Kiểm tra quyền ghi thư mục _tmp & ANDROID_ADB_LOG_PATH...", "INFO")
    tmp_dir = get_k100_work_dir(root) / "_tmp"
    writable = False
    try:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        probe = tmp_dir / "_sc.tmp"
        probe.write_text("1", encoding="utf-8")
        probe.unlink(missing_ok=True)
        writable = True
        log(f"  [OK] Ghi được {tmp_dir}", "OK")
    except OSError as exc:
        log(f"  [LỖI] Không ghi được {tmp_dir}: {exc}", "ERROR")

    log("== [4/4] Kiểm tra ADB server & cổng 5037...", "INFO")
    adb_ok = False
    if adb_exe:
        rc, out = _run_cmd([adb_exe, "devices"], timeout=15, env=_env_with_adb_log(root))
        adb_ok = rc == 0 and "List of devices attached" in out
        log(f"  {'[OK]' if adb_ok else '[LỖI]'} ADB server: {out.splitlines()[0] if out else 'no output'}", "OK" if adb_ok else "ERROR")
    if IS_WINDOWS:
        _, net = _run_cmd(["netstat", "-ano"], timeout=10)
        holders = [ln.strip() for ln in net.splitlines() if "127.0.0.1:5037" in ln and "LISTENING" in ln]
        for h in holders:
            log(f"  Cổng 5037: {h}", "INFO")

    ok_all = (missing == 0 and bad_payload == 0 and writable and adb_ok)
    return ok_all, f"Tự kiểm tra xong — Thiếu: {missing} file | Lỗi payload: {bad_payload} | _tmp: {'OK' if writable else 'LỖI'} | ADB: {'OK' if adb_ok else 'LỖI'}"


def collect_crash_bundle(
    adb_exe: str,
    output_dir: Path,
    serial: Optional[str] = None,
    log: Optional[LogCallback] = None,
    k100_root: Optional[Path] = None,
) -> Path:
    env = _env_with_adb_log(k100_root)
    base = _adb_base(adb_exe, serial)
    bundle_dir = output_dir / f"crash_{_timestamp()}"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    for filename, args in (
        ("crash_buffer.txt", ["shell", "logcat", "-b", "crash", "-d", "-v", "threadtime"]),
        ("dropbox.txt", ["shell", "dumpsys", "dropbox", "--print"]),
        ("dmesg.txt", ["shell", "dmesg"]),
        ("anr_list.txt", ["shell", "ls", "-l", "/data/anr"]),
    ):
        if log:
            log(f"Đang thu thập {filename}...", "INFO")
        _, out = _run_cmd(base + args, timeout=60, log=log, env=env)
        (bundle_dir / filename).write_text(out or "(empty)", encoding="utf-8")
    return bundle_dir


def capture_logcat_snapshot(
    adb_exe: str,
    output_dir: Path,
    serial: Optional[str] = None,
    log: Optional[LogCallback] = None,
    k100_root: Optional[Path] = None,
) -> Path:
    env = _env_with_adb_log(k100_root)
    base = _adb_base(adb_exe, serial)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_file = output_dir / f"logcat_{_timestamp()}.log"
    if log:
        log(f"Đang lưu logcat -> {out_file.name}", "INFO")
    _, out = _run_cmd(base + ["logcat", "-b", "all", "-d", "-v", "threadtime"], timeout=60, log=log, env=env)
    out_file.write_text(out or "(empty)", encoding="utf-8")
    return out_file


def repair_adb_daemon(
    adb_exe: str,
    log: Optional[LogCallback] = None,
    k100_root: Optional[Path] = None,
) -> Tuple[bool, str]:
    env = _env_with_adb_log(k100_root)
    if log:
        log("[1/3] Đang dừng adb server...", "INFO")
    _run_cmd([adb_exe, "kill-server"], timeout=15, env=env)
    if IS_WINDOWS:
        _run_cmd(["taskkill", "/f", "/im", "adb.exe"], timeout=10)
    if log:
        log("[2/3] Khởi động lại ADB trên cổng 5037...", "INFO")
    _run_cmd([adb_exe, "start-server"], timeout=20, env=env)
    rc, out = _run_cmd([adb_exe, "devices"], timeout=15, env=env)
    if rc == 0 and "List of devices attached" in out:
        return True, f"Cổng 5037 hoạt động bình thường.\n{out}"
    if log:
        log("[3/3] Cổng 5037 không lên, thử cổng 5038...", "WARN")
    _run_cmd([adb_exe, "-P", "5038", "start-server"], timeout=20, env=env)
    rc2, out2 = _run_cmd([adb_exe, "-P", "5038", "devices"], timeout=15, env=env)
    if rc2 == 0 and "List of devices attached" in out2:
        return True, f"Cổng 5038 khả dụng (dùng thêm -P 5038 nếu gọi thủ công).\n{out2}"
    return False, f"Không thể khởi động ADB daemon.\n{out2 or out}"


def release_k100_processes(adb_exe: Optional[str], k100_root: Path, log: LogCallback) -> Tuple[bool, str]:
    """Exact [14] :F14: stop adb server, kill lingering adb/fastboot under K100 dir, verify _tmp unlocked."""
    root = normalize_k100_root(k100_root)
    if adb_exe:
        _run_cmd([adb_exe, "kill-server"], timeout=15, env=_env_with_adb_log(root))
    killed = 0
    if IS_WINDOWS:
        _run_cmd(["taskkill", "/f", "/im", "adb.exe"], timeout=10)
        _run_cmd(["taskkill", "/f", "/im", "fastboot.exe"], timeout=10)
        killed = 1
    tmp_dir = get_k100_work_dir(root) / "_tmp"
    free_dir = get_k100_work_dir(root) / "_tmp_free"
    locked = False
    if tmp_dir.exists():
        try:
            tmp_dir.rename(free_dir)
            free_dir.rename(tmp_dir)
        except OSError:
            locked = True
    log(f"Giải phóng tiến trình xong (killed={killed}, _tmp_locked={locked}).", "WARN" if locked else "OK")
    return not locked, ("Thư mục đã giải phóng, có thể di chuyển/xóa." if not locked else "Vẫn còn tiến trình khóa _tmp/. Kiểm tra Task Manager.")


def run_manual_command(
    raw_cmd: str,
    adb_exe: Optional[str],
    fb_exe: Optional[str],
    k100_root: Path,
    log: LogCallback,
) -> Tuple[bool, str]:
    """Execute a manual adb/fastboot command from 手动命令.bat safely."""
    tokens = shlex.split(raw_cmd.strip(), posix=not IS_WINDOWS)
    if not tokens:
        return False, "Lệnh rỗng."
    head = tokens[0].lower()
    if head in ("adb", "adb.exe") and adb_exe:
        tokens[0] = adb_exe
    elif head in ("fastboot", "fastboot.exe") and fb_exe:
        tokens[0] = fb_exe
    log(f">>> {raw_cmd}", "CMD")
    rc, out = _run_cmd(tokens, timeout=180, log=log, env=_env_with_adb_log(k100_root))
    if out:
        log(out, "INFO" if rc == 0 else "ERROR")
    return rc == 0, (f"Hoàn tất (exit={rc})." if rc == 0 else f"Lệnh lỗi (exit={rc}).")


class ToolkitWorker(QThread):
    """Background worker with cancellation event support."""

    log_line = Signal(str, str)
    finished_task = Signal(bool, str)

    def __init__(
        self,
        task_fn: Callable[[LogCallback, threading.Event], Tuple[bool, str]],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._task_fn = task_fn
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            ok, summary = self._task_fn(self.log_line.emit, self.cancel_event)
            self.finished_task.emit(ok, summary)
        except Exception as exc:
            self.log_line.emit(str(exc), "ERROR")
            self.finished_task.emit(False, str(exc))
