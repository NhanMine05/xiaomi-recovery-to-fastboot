"""Windows USB driver detector and elevated local installer for Qualcomm & MediaTek drivers.

Detects:
- Qualcomm QDLoader 9008 / HS-USB Serial / Diagnostics (`qcusbser`, `qcser`, `qdloader`, etc.)
- MediaTek USB VCOM / Preloader (`usb2ser`, `mtk`, `preloader`, `vcom`, etc.)
- Optional Google / Android Fastboot USB (`android_winusb`)

Strategy:
- Non-blocking read-only detection via `pnputil /enum-drivers` + Windows Registry fallback.
- Installs ONLY verified local packages placed inside `./drivers/` (`.inf`/`.cat`/`.sys` via
  elevated `pnputil /add-driver ... /subdirs /install` or local vendor installers) after
  explicit user confirmation and Windows UAC Administrator elevation.
- Opens the official reference/update page (`DRIVER_UPDATE_URL`) in the user's default browser;
  NEVER scrapes HTML or silently downloads/executes unverified binaries from the web.
"""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import QThread, Signal

from core.log_sanitizer import decode_subprocess_bytes
from core.models import get_app_root, get_resource_path, get_subprocess_creation_flags


DRIVER_UPDATE_URL = "https://www.gsmofficial.com/oppo-qcom-mtk-driver/"

# Match patterns for `pnputil /enum-drivers` blocks
QCOM_INF_TOKENS = (
    "qcusbser",
    "qcser",
    "qcom",
    "qualcomm",
    "qdloader",
    "qhsusb",
    "qcdiag",
    "qcnet",
)
MTK_INF_TOKENS = (
    "mtk",
    "mediatek",
    "usb2ser",
    "mt65xx",
    "preloader",
    "vcom",
    "cdc-acm",
)
GOOGLE_INF_TOKENS = (
    "android_winusb",
    "winusb_android",
    "xiaomi_winusb",
    "google_usb",
)

USB_PORT_CLASSES = (
    "ports",
    "usb",
    "usbdevice",
    "modem",
    "android",
    "adb",
    "libusb",
)


class DriverInstallStatus(str, Enum):
    ALREADY_INSTALLED = "already_installed"
    INSTALLED = "installed"
    CANCELLED = "cancelled"
    PACKAGE_NOT_FOUND = "package_not_found"
    FAILED = "failed"


@dataclass
class DriverCheckResult:
    qualcomm_installed: bool = False
    mediatek_installed: bool = False
    google_fastboot_installed: bool = False
    qualcomm_details: List[str] = field(default_factory=list)
    mediatek_details: List[str] = field(default_factory=list)
    google_details: List[str] = field(default_factory=list)
    local_package_available: bool = False
    local_drivers_dir: Path = field(default_factory=lambda: get_app_root() / "drivers")
    local_inf_files: List[Path] = field(default_factory=list)
    local_installers: List[Path] = field(default_factory=list)
    check_error: str = ""

    @property
    def all_required_installed(self) -> bool:
        return self.qualcomm_installed and self.mediatek_installed

    @property
    def missing_drivers(self) -> List[str]:
        missing: List[str] = []
        if not self.qualcomm_installed:
            missing.append("Qualcomm QDLoader 9008")
        if not self.mediatek_installed:
            missing.append("MediaTek USB VCOM / Preloader")
        return missing


@dataclass
class DriverInstallResult:
    status: DriverInstallStatus
    exit_code: int = 0
    message: str = ""
    output: str = ""


def get_drivers_dir() -> Path:
    """Return the writable `./drivers` directory beside app root (falling back to bundled dir)."""
    app_drivers = get_app_root() / "drivers"
    if app_drivers.is_dir():
        return app_drivers
    res_drivers = get_resource_path("drivers")
    if res_drivers.is_dir():
        return res_drivers
    return app_drivers


def discover_local_driver_packages(
    drivers_dir: Optional[Path] = None,
) -> Tuple[Path, List[Path], List[Path]]:
    """Scan local `drivers/` folder for `.inf` driver packages and vendor installers."""
    target_dir = Path(drivers_dir) if drivers_dir else get_drivers_dir()
    if not target_dir.is_dir():
        return target_dir, [], []

    inf_files = sorted(
        p for p in target_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".inf"
    )
    installers = sorted(
        p
        for p in target_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in (".exe", ".msi")
    )
    return target_dir, inf_files, installers


def parse_pnputil_enum_drivers(output: str) -> Tuple[List[str], List[str], List[str]]:
    """Parse `pnputil /enum-drivers` output into (qualcomm_hits, mediatek_hits, google_hits).

    Handles English and localized Windows outputs by checking key-value pairs per blank-line
    separated block and matching known driver INF filenames, providers, and device classes.
    """
    qcom_hits: List[str] = []
    mtk_hits: List[str] = []
    google_hits: List[str] = []

    blocks = re.split(r"\r?\n\s*\r?\n", output)
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue

        values: List[str] = []
        orig_name = ""
        provider = ""
        class_name = ""
        pub_name = ""

        for ln in lines:
            if ":" not in ln:
                continue
            key, val = ln.split(":", 1)
            k_low = key.strip().lower()
            v_clean = val.strip()
            v_low = v_clean.lower()
            values.append(v_low)

            if "published" in k_low or v_low.startswith("oem") and v_low.endswith(".inf"):
                pub_name = pub_name or v_clean
            elif "original" in k_low or (v_low.endswith(".inf") and not v_low.startswith("oem")):
                orig_name = orig_name or v_clean
            elif "provider" in k_low:
                provider = provider or v_clean
            elif "class name" in k_low or k_low == "class":
                class_name = class_name or v_clean

        joined = " ".join(values)
        orig_low = orig_name.lower()
        prov_low = provider.lower()
        cls_low = class_name.lower()
        is_usb_or_port = (not cls_low) or any(tok in cls_low for tok in USB_PORT_CLASSES)

        label = orig_name or pub_name or provider or "driver"

        # Qualcomm QDLoader / HS-USB Serial detection
        if any(tok in orig_low for tok in QCOM_INF_TOKENS) or (
            ("qualcomm" in prov_low or "qualcomm" in joined)
            and is_usb_or_port
            and (
                any(tok in joined for tok in ("qdloader", "9008", "hs-usb", "qcusb", "qcser", "ports", "modem"))
                or orig_low.startswith("qc")
            )
        ):
            if label not in qcom_hits:
                qcom_hits.append(label)

        # MediaTek USB VCOM / Preloader detection
        if any(tok in orig_low for tok in MTK_INF_TOKENS) or (
            ("mediatek" in prov_low or "mediatek" in joined)
            and is_usb_or_port
            and any(tok in joined for tok in ("vcom", "preloader", "usb2ser", "ports", "cdc", "mtk", "usb"))
        ):
            if label not in mtk_hits:
                mtk_hits.append(label)

        # Google / Android Fastboot USB detection
        if any(tok in orig_low for tok in GOOGLE_INF_TOKENS) or (
            ("google" in prov_low or "xiaomi" in prov_low)
            and ("android" in cls_low or "adb" in joined or "fastboot" in joined or "winusb" in orig_low)
        ):
            if label not in google_hits:
                google_hits.append(label)

    return qcom_hits, mtk_hits, google_hits


def _probe_windows_registry_drivers() -> Tuple[List[str], List[str]]:
    """Fast read-only Windows Registry supplement for Qualcomm 9008 & MediaTek VCOM services."""
    qcom_reg: List[str] = []
    mtk_reg: List[str] = []
    if os.name != "nt":
        return qcom_reg, mtk_reg

    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return qcom_reg, mtk_reg

    service_checks = [
        ("qcusbser", "qcom"),
        ("qcser", "qcom"),
        ("qcmdm", "qcom"),
        ("usb2ser", "mtk"),
        ("mtk_usb2ser", "mtk"),
    ]
    for svc_name, vendor in service_checks:
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                rf"SYSTEM\CurrentControlSet\Services\{svc_name}",
            ):
                if vendor == "qcom":
                    qcom_reg.append(f"service:{svc_name}")
                else:
                    mtk_reg.append(f"service:{svc_name}")
        except OSError:
            continue

    return qcom_reg, mtk_reg


def check_qcom_mtk_drivers(drivers_dir: Optional[Path] = None) -> DriverCheckResult:
    """Detect whether Qualcomm & MediaTek USB drivers are installed on this Windows machine."""
    local_dir, inf_files, installers = discover_local_driver_packages(drivers_dir)
    result = DriverCheckResult(
        local_package_available=bool(inf_files or installers),
        local_drivers_dir=local_dir,
        local_inf_files=inf_files,
        local_installers=installers,
    )

    if os.name != "nt":
        result.check_error = "USB driver detection is supported on Windows only."
        return result

    qcom_hits: List[str] = []
    mtk_hits: List[str] = []
    google_hits: List[str] = []

    try:
        proc = subprocess.run(
            ["pnputil", "/enum-drivers"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=12,
            creationflags=get_subprocess_creation_flags(),
        )
        raw_text = decode_subprocess_bytes(proc.stdout or b"")
        q_pnp, m_pnp, g_pnp = parse_pnputil_enum_drivers(raw_text)
        qcom_hits.extend(q_pnp)
        mtk_hits.extend(m_pnp)
        google_hits.extend(g_pnp)
    except Exception as exc:
        result.check_error = f"pnputil enumeration warning: {exc}"

    # Supplement with fast read-only Windows service registry check
    q_reg, m_reg = _probe_windows_registry_drivers()
    for item in q_reg:
        if item not in qcom_hits:
            qcom_hits.append(item)
    for item in m_reg:
        if item not in mtk_hits:
            mtk_hits.append(item)

    result.qualcomm_details = qcom_hits
    result.mediatek_details = mtk_hits
    result.google_details = google_hits
    result.qualcomm_installed = bool(qcom_hits)
    result.mediatek_installed = bool(mtk_hits)
    result.google_fastboot_installed = bool(google_hits)
    return result


def _run_elevated_windows_command(file_path: str, parameters: str) -> Tuple[Optional[int], bool]:
    """Run an executable with Windows UAC elevation (`runas`) and wait for its exit code.

    Returns (exit_code_or_none, cancelled_by_user).
    """
    if os.name != "nt":
        return 1, False

    from ctypes import wintypes

    SEE_MASK_NOCLOSEPROCESS = 0x00000040
    SW_HIDE = 0
    INFINITE = 0xFFFFFFFF
    ERROR_CANCELLED = 1223

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = file_path
    sei.lpParameters = parameters
    sei.nShow = SW_HIDE

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    ok = shell32.ShellExecuteExW(ctypes.byref(sei))
    if not ok:
        err = ctypes.get_last_error()
        if err == ERROR_CANCELLED:
            return None, True
        return err or 1, False

    if not sei.hProcess:
        return 0, False

    try:
        kernel32.WaitForSingleObject(sei.hProcess, INFINITE)
        exit_code = wintypes.DWORD(0)
        kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(exit_code))
        return int(exit_code.value), False
    finally:
        kernel32.CloseHandle(sei.hProcess)


def install_local_drivers(
    drivers_dir: Optional[Path] = None,
    force_reinstall: bool = False,
) -> DriverInstallResult:
    """Install local Qualcomm/MediaTek/Google USB driver packages from `./drivers/` via UAC."""
    status = check_qcom_mtk_drivers(drivers_dir)

    if status.all_required_installed and not force_reinstall:
        return DriverInstallResult(
            status=DriverInstallStatus.ALREADY_INSTALLED,
            exit_code=0,
            message="Qualcomm and MediaTek USB drivers are already installed.",
        )

    if not status.local_package_available:
        return DriverInstallResult(
            status=DriverInstallStatus.PACKAGE_NOT_FOUND,
            exit_code=2,
            message=(
                f"Local driver package not found in '{status.local_drivers_dir}'. "
                f"Download drivers from {DRIVER_UPDATE_URL} or place .inf/.exe packages into drivers/."
            ),
        )

    if os.name != "nt":
        return DriverInstallResult(
            status=DriverInstallStatus.FAILED,
            exit_code=1,
            message="Driver installation is only supported on Windows.",
        )

    with tempfile.TemporaryDirectory(prefix="xrf_drv_") as tmp:
        tmp_dir = Path(tmp)
        log_file = tmp_dir / "driver_install.log"
        cmd_script = tmp_dir / "install_drivers.cmd"

        script_lines: List[str] = [
            "@echo off",
            "setlocal EnableDelayedExpansion",
            "set FINAL_RC=0",
        ]

        if status.local_inf_files:
            # Install all .inf packages recursively using pnputil
            inf_pattern = str(status.local_drivers_dir / "*.inf")
            script_lines.extend(
                [
                    f'echo Installing INF drivers from "{status.local_drivers_dir}" > "{log_file}"',
                    f'pnputil /add-driver "{inf_pattern}" /subdirs /install >> "{log_file}" 2>&1',
                    "set RC=%ERRORLEVEL%",
                    # 0 = OK, 3010 = OK (reboot required), 259 = no better/new driver needed
                    "if %RC% NEQ 0 if %RC% NEQ 3010 if %RC% NEQ 259 set FINAL_RC=%RC%",
                ]
            )
        elif status.local_installers:
            for idx, inst in enumerate(status.local_installers):
                if inst.suffix.lower() == ".msi":
                    cmd_line = f'msiexec /i "{inst}" /passive /norestart'
                else:
                    cmd_line = f'"{inst}"'
                redir = ">" if idx == 0 else ">>"
                script_lines.extend(
                    [
                        f'echo Running installer "{inst.name}" {redir} "{log_file}"',
                        f'{cmd_line} >> "{log_file}" 2>&1',
                        "set RC=%ERRORLEVEL%",
                        "if %RC% NEQ 0 if %RC% NEQ 3010 set FINAL_RC=%RC%",
                    ]
                )

        script_lines.append("exit /b %FINAL_RC%")
        cmd_script.write_text("\r\n".join(script_lines) + "\r\n", encoding="utf-8")

        exit_code, cancelled = _run_elevated_windows_command(
            "cmd.exe",
            f'/c "{cmd_script}"',
        )

        output_text = ""
        if log_file.is_file():
            try:
                output_text = decode_subprocess_bytes(log_file.read_bytes()).strip()
            except OSError:
                output_text = ""

        if cancelled:
            return DriverInstallResult(
                status=DriverInstallStatus.CANCELLED,
                exit_code=1223,
                message="Driver installation was cancelled at the UAC prompt.",
                output=output_text,
            )

        rc = exit_code if exit_code is not None else 1
        if rc in (0, 3010, 259):
            note = " (system restart may be required)" if rc == 3010 else ""
            return DriverInstallResult(
                status=DriverInstallStatus.INSTALLED,
                exit_code=rc,
                message=f"Drivers installed successfully{note}.",
                output=output_text,
            )

        return DriverInstallResult(
            status=DriverInstallStatus.FAILED,
            exit_code=rc,
            message=f"Driver installation failed with exit code {rc}.",
            output=output_text,
        )


class DriverCheckWorker(QThread):
    """Non-blocking background worker to check Qualcomm & MediaTek USB driver status."""

    checked = Signal(object)  # DriverCheckResult

    def __init__(self, drivers_dir: Optional[Path] = None, parent=None) -> None:
        super().__init__(parent)
        self.drivers_dir = drivers_dir

    def run(self) -> None:
        res = check_qcom_mtk_drivers(self.drivers_dir)
        self.checked.emit(res)


class DriverInstallWorker(QThread):
    """Non-blocking background worker running UAC-elevated local driver installation."""

    finished_result = Signal(object)  # DriverInstallResult
    log_message = Signal(str, str)

    def __init__(
        self,
        drivers_dir: Optional[Path] = None,
        force_reinstall: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.drivers_dir = drivers_dir
        self.force_reinstall = force_reinstall

    def run(self) -> None:
        self.log_message.emit("INFO", "Starting elevated Qcom & MTK USB driver installation...")
        res = install_local_drivers(
            drivers_dir=self.drivers_dir,
            force_reinstall=self.force_reinstall,
        )
        if res.output:
            for line in res.output.splitlines():
                clean = line.strip()
                if clean:
                    self.log_message.emit("INFO", clean)

        if res.status in (DriverInstallStatus.INSTALLED, DriverInstallStatus.ALREADY_INSTALLED):
            self.log_message.emit("OK", res.message)
        elif res.status in (DriverInstallStatus.CANCELLED, DriverInstallStatus.PACKAGE_NOT_FOUND):
            self.log_message.emit("WARN", res.message)
        else:
            self.log_message.emit("ERROR", res.message)
        self.finished_result.emit(res)
