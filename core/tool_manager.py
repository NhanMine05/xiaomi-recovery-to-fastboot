"""External CLI tool detection, path overrides, and 1-click auto-downloader for ./bin/."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import ssl
import subprocess
import tarfile
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal

from core.config_store import (
    AppSettings,
    DEFAULT_LPMAKE_URL,
    DEFAULT_PAYLOAD_DUMPER_API_URL,
    DEFAULT_PLATFORM_TOOLS_URL,
    DEFAULT_SCRCPY_API_URL,
)
from core.log_sanitizer import decode_subprocess_bytes
from core.models import EXE_SUFFIX, IS_WINDOWS, ToolStatus, get_bin_dir, get_subprocess_creation_flags


PAYLOAD_DUMPER_BIN = f"payload-dumper-go{EXE_SUFFIX}"
FASTBOOT_BIN = f"fastboot{EXE_SUFFIX}"
ADB_BIN = f"adb{EXE_SUFFIX}"
LPMAKE_BIN = f"lpmake{EXE_SUFFIX}"
SCRCPY_BIN = f"scrcpy{EXE_SUFFIX}"

REQUIRED_PLATFORM_TOOLS_FILES = (
    ("fastboot.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll")
    if IS_WINDOWS
    else ("fastboot",)
)

OPTIONAL_PLATFORM_TOOLS_FILES = (
    (
        "adb.exe",
        "libwinpthread-1.dll",
        "make_f2fs.exe",
        "make_f2fs_casefold.exe",
        "mke2fs.exe",
        "mke2fs.conf",
    )
    if IS_WINDOWS
    else (
        "adb",
        "make_f2fs",
        "make_f2fs_casefold",
        "mke2fs",
        "mke2fs.conf",
        "etc1tool",
        "hprof-conv",
        "sqlite3",
    )
)

REQUIRED_SCRCPY_FILES = (
    SCRCPY_BIN,
    "scrcpy-server",
)

USER_AGENT = "XiaomiRecoveryToFastbootStudio/1.2 (+https://github.com)"


class ToolDownloadError(RuntimeError):
    """Raised when downloading or verifying an external binary fails."""


class ToolDownloadCancelled(RuntimeError):
    """Raised when the user cancels a tool download."""


def is_valid_pe_executable(path: Path) -> bool:
    """Verify file exists, is non-empty, and starts with Windows PE 'MZ' header."""
    try:
        if not path.is_file() or path.stat().st_size < 64:
            return False
        with path.open("rb") as fh:
            return fh.read(2) == b"MZ"
    except OSError:
        return False


def is_valid_elf_executable(path: Path) -> bool:
    """Verify file exists, is non-empty, and starts with Linux ELF or script shebang header."""
    try:
        if not path.is_file() or path.stat().st_size < 16:
            return False
        with path.open("rb") as fh:
            magic = fh.read(4)
            return magic == b"\x7fELF" or magic[:2] == b"#!"
    except OSError:
        return False


def is_valid_executable(path: Path) -> bool:
    """Verify file is a valid executable for the current host OS (PE on Windows, ELF/script on Linux)."""
    return is_valid_pe_executable(path) if IS_WINDOWS else is_valid_elf_executable(path)


def _ensure_executable(path: Path) -> None:
    """Ensure POSIX executable permission bits are set on Linux/macOS binaries."""
    if IS_WINDOWS or not path.is_file():
        return
    try:
        mode = path.stat().st_mode
        os.chmod(path, mode | 0o755)
    except OSError:
        pass


def _build_ssl_context() -> Optional[ssl.SSLContext]:
    """Use the host CA bundle on Linux/PyInstaller where bundled OpenSSL lacks default cert paths."""
    if IS_WINDOWS:
        return None
    for candidate in (
        os.environ.get("SSL_CERT_FILE", ""),
        "/etc/ssl/certs/ca-bundle.crt",
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
    ):
        if candidate and os.path.isfile(candidate):
            try:
                return ssl.create_default_context(cafile=candidate)
            except OSError:
                continue
    return None


def _probe_binary_version(exe: Path, args: List[str]) -> str:
    """Run a quick non-blocking version probe with short timeout."""
    try:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            timeout=3,
            creationflags=get_subprocess_creation_flags(),
        )
        stdout_txt = decode_subprocess_bytes(proc.stdout or b"")
        stderr_txt = decode_subprocess_bytes(proc.stderr or b"")
        combined = (stdout_txt + "\n" + stderr_txt).strip()
        for line in combined.splitlines():
            clean = line.strip()
            if not clean:
                continue
            low = clean.lower()
            if low.startswith("usage of ") or low.startswith("usage:"):
                continue
            if "version" in low or "fastboot" in low or "lpmake" in low or "scrcpy" in low:
                clean = clean.split(" (http")[0].strip()
                return clean[:96]
        return ""
    except Exception:
        pass
    return ""


class ToolManager:
    """Detects ./bin/ tools, resolves overrides, and downloads missing tools safely."""

    def __init__(self, settings: AppSettings, bin_dir: Optional[Path] = None) -> None:
        self.settings = settings
        self.bin_dir = bin_dir or get_bin_dir()

    @property
    def default_payload_dumper_path(self) -> Path:
        return self.bin_dir / PAYLOAD_DUMPER_BIN

    @property
    def default_platform_tools_dir(self) -> Path:
        return self.bin_dir / "platform-tools"

    @property
    def default_lpmake_path(self) -> Path:
        return self.bin_dir / LPMAKE_BIN

    @property
    def default_scrcpy_dir(self) -> Path:
        return self.bin_dir / "scrcpy"

    def resolve_payload_dumper(self) -> Tuple[Optional[Path], bool]:
        override = self.settings.payload_dumper_override.strip()
        if override:
            candidate = Path(override)
            if candidate.is_file():
                return candidate, True
        if self.default_payload_dumper_path.is_file():
            return self.default_payload_dumper_path, False
        return None, False

    def resolve_platform_tools_dir(self) -> Tuple[Optional[Path], bool, List[str]]:
        override = self.settings.platform_tools_override.strip()
        if override:
            candidate = Path(override)
            if candidate.is_file() and candidate.name.lower() in ("fastboot.exe", "fastboot"):
                candidate = candidate.parent
            if candidate.is_dir():
                missing = [
                    f for f in REQUIRED_PLATFORM_TOOLS_FILES if not (candidate / f).is_file()
                ]
                return candidate, True, missing

        default_dir = self.default_platform_tools_dir
        if default_dir.is_dir():
            missing = [
                f for f in REQUIRED_PLATFORM_TOOLS_FILES if not (default_dir / f).is_file()
            ]
            return default_dir, False, missing

        return None, False, list(REQUIRED_PLATFORM_TOOLS_FILES)

    def resolve_fastboot_exe(self) -> Optional[Path]:
        pt_dir, _, missing = self.resolve_platform_tools_dir()
        if pt_dir and FASTBOOT_BIN not in missing:
            return pt_dir / FASTBOOT_BIN
        # Check system PATH as read-only fallback for device querying if user hasn't downloaded yet
        sys_fb = shutil.which("fastboot")
        if sys_fb:
            return Path(sys_fb)
        return None

    def resolve_adb_exe(self) -> Optional[Path]:
        pt_dir, _, _ = self.resolve_platform_tools_dir()
        if pt_dir and (pt_dir / ADB_BIN).is_file():
            return pt_dir / ADB_BIN
        sys_adb = shutil.which("adb")
        if sys_adb:
            return Path(sys_adb)
        return None

    def resolve_lpmake(self) -> Tuple[Optional[Path], bool]:
        override = self.settings.lpmake_override.strip()
        if override:
            candidate = Path(override)
            if candidate.is_file():
                return candidate, True
        if self.default_lpmake_path.is_file():
            return self.default_lpmake_path, False
        return None, False

    def resolve_scrcpy_dir(self) -> Tuple[Optional[Path], bool, List[str]]:
        override = self.settings.scrcpy_override.strip()
        if override:
            candidate = Path(override)
            if candidate.is_file() and candidate.name.lower() in ("scrcpy.exe", "scrcpy"):
                candidate = candidate.parent
            if candidate.is_dir():
                missing = [
                    f for f in REQUIRED_SCRCPY_FILES if not (candidate / f).is_file()
                ]
                return candidate, True, missing

        default_dir = self.default_scrcpy_dir
        if default_dir.is_dir():
            missing = [
                f for f in REQUIRED_SCRCPY_FILES if not (default_dir / f).is_file()
            ]
            return default_dir, False, missing

        return None, False, list(REQUIRED_SCRCPY_FILES)

    def resolve_scrcpy_exe(self) -> Optional[Path]:
        sc_dir, _, missing = self.resolve_scrcpy_dir()
        if sc_dir and SCRCPY_BIN not in missing:
            return sc_dir / SCRCPY_BIN
        sys_sc = shutil.which("scrcpy")
        if sys_sc:
            return Path(sys_sc)
        return None

    def find_system_platform_tools_dir(self) -> Optional[Path]:
        """Locate platform-tools on system PATH if present (for optional quick import)."""
        sys_fb = shutil.which("fastboot")
        if not sys_fb:
            return None
        folder = Path(sys_fb).resolve().parent
        if all((folder / f).is_file() for f in REQUIRED_PLATFORM_TOOLS_FILES):
            return folder
        return None

    def get_all_statuses(self, probe_versions: bool = False) -> Dict[str, ToolStatus]:
        statuses: Dict[str, ToolStatus] = {}

        pd_path, pd_custom = self.resolve_payload_dumper()
        pd_ver = _probe_binary_version(pd_path, ["-h"]) if (probe_versions and pd_path) else ""
        statuses["payload_dumper"] = ToolStatus(
            key="payload_dumper",
            display_name=PAYLOAD_DUMPER_BIN,
            found=pd_path is not None and is_valid_executable(pd_path),
            path=pd_path,
            is_custom_override=pd_custom,
            version_info=pd_ver,
            missing_files=[] if pd_path else [PAYLOAD_DUMPER_BIN],
            required_for="core",
            download_url=self.settings.payload_dumper_api_url or DEFAULT_PAYLOAD_DUMPER_API_URL,
        )

        pt_dir, pt_custom, pt_missing = self.resolve_platform_tools_dir()
        fb_exe = (pt_dir / FASTBOOT_BIN) if (pt_dir and FASTBOOT_BIN not in pt_missing) else None
        pt_ver = (
            _probe_binary_version(fb_exe, ["--version"])
            if (probe_versions and fb_exe)
            else ""
        )
        statuses["platform_tools"] = ToolStatus(
            key="platform_tools",
            display_name="Android Platform-Tools",
            found=pt_dir is not None and len(pt_missing) == 0,
            path=pt_dir,
            is_custom_override=pt_custom,
            version_info=pt_ver,
            missing_files=pt_missing,
            required_for="core",
            download_url=self.settings.platform_tools_url or DEFAULT_PLATFORM_TOOLS_URL,
        )

        lp_path, lp_custom = self.resolve_lpmake()
        lp_ver = _probe_binary_version(lp_path, ["--help"]) if (probe_versions and lp_path) else ""
        statuses["lpmake"] = ToolStatus(
            key="lpmake",
            display_name=LPMAKE_BIN,
            found=lp_path is not None and is_valid_executable(lp_path),
            path=lp_path,
            is_custom_override=lp_custom,
            version_info=lp_ver,
            missing_files=[] if lp_path else [LPMAKE_BIN],
            required_for="super_mode",
            download_url=self.settings.lpmake_download_url or DEFAULT_LPMAKE_URL,
        )

        sc_dir, sc_custom, sc_missing = self.resolve_scrcpy_dir()
        sc_exe = (sc_dir / SCRCPY_BIN) if (sc_dir and SCRCPY_BIN not in sc_missing) else None
        sc_ver = (
            _probe_binary_version(sc_exe, ["--version"])
            if (probe_versions and sc_exe)
            else ""
        )
        statuses["scrcpy"] = ToolStatus(
            key="scrcpy",
            display_name="scrcpy",
            found=(
                sc_dir is not None
                and len(sc_missing) == 0
                and sc_exe is not None
                and is_valid_executable(sc_exe)
            ),
            path=sc_dir,
            is_custom_override=sc_custom,
            version_info=sc_ver,
            missing_files=sc_missing,
            required_for="scrcpy",
            download_url=self.settings.scrcpy_api_url or DEFAULT_SCRCPY_API_URL,
        )

        return statuses

    def import_system_platform_tools(self) -> Path:
        """Copy required platform-tools files from system PATH into ./bin/platform-tools/."""
        src_dir = self.find_system_platform_tools_dir()
        if not src_dir:
            raise ToolDownloadError("No complete platform-tools installation found on system PATH.")
        dest_dir = self.default_platform_tools_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        for name in REQUIRED_PLATFORM_TOOLS_FILES + OPTIONAL_PLATFORM_TOOLS_FILES:
            src_file = src_dir / name
            if src_file.is_file():
                dst = dest_dir / name
                shutil.copy2(src_file, dst)
                if not name.endswith(".conf"):
                    _ensure_executable(dst)
        return dest_dir

    def download_tool(
        self,
        tool_key: str,
        progress_cb: Optional[Callable[[int, int, str], None]] = None,
        log_cb: Optional[Callable[[str, str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Path:
        """Download, verify, and install a binary into ./bin/."""
        self.bin_dir.mkdir(parents=True, exist_ok=True)

        if tool_key == "payload_dumper":
            url = self.settings.payload_dumper_api_url.strip() or DEFAULT_PAYLOAD_DUMPER_API_URL
            return self._download_payload_dumper(url, progress_cb, log_cb, cancel_event)
        if tool_key == "platform_tools":
            url = self.settings.platform_tools_url.strip() or DEFAULT_PLATFORM_TOOLS_URL
            return self._download_platform_tools(url, progress_cb, log_cb, cancel_event)
        if tool_key == "lpmake":
            url = self.settings.lpmake_download_url.strip() or DEFAULT_LPMAKE_URL
            return self._download_lpmake(url, progress_cb, log_cb, cancel_event)
        if tool_key == "scrcpy":
            url = self.settings.scrcpy_api_url.strip() or DEFAULT_SCRCPY_API_URL
            return self._download_scrcpy(url, progress_cb, log_cb, cancel_event)
        raise ToolDownloadError(f"Unknown tool key: {tool_key}")

    def _emit_log(self, log_cb: Optional[Callable[[str, str], None]], level: str, msg: str) -> None:
        if log_cb:
            log_cb(level, msg)

    def _check_cancel(self, cancel_event: Optional[threading.Event]) -> None:
        if cancel_event and cancel_event.is_set():
            raise ToolDownloadCancelled("Download cancelled by user.")

    def _fetch_json(self, url: str, cancel_event: Optional[threading.Event]) -> dict:
        self._check_cancel(cancel_event)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/vnd.github+json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20, context=_build_ssl_context()) as resp:
                data = resp.read().decode("utf-8", errors="replace")
            return json.loads(data)
        except urllib.error.HTTPError as exc:
            raise ToolDownloadError(f"HTTP {exc.code} fetching {url}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise ToolDownloadError(f"Network error fetching {url}: {exc.reason}") from exc

    def _stream_download(
        self,
        url: str,
        dest_file: Path,
        progress_cb: Optional[Callable[[int, int, str], None]],
        cancel_event: Optional[threading.Event],
    ) -> str:
        """Stream a URL to dest_file while calculating SHA-256 and reporting progress."""
        self._check_cancel(cancel_event)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        sha = hashlib.sha256()
        part_file = dest_file.with_suffix(dest_file.suffix + ".part")

        try:
            with urllib.request.urlopen(req, timeout=30, context=_build_ssl_context()) as resp:
                total_header = resp.headers.get("Content-Length")
                total_bytes = int(total_header) if total_header and total_header.isdigit() else 0
                downloaded = 0
                with part_file.open("wb") as out:
                    while True:
                        self._check_cancel(cancel_event)
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out.write(chunk)
                        sha.update(chunk)
                        downloaded += len(chunk)
                        if progress_cb:
                            progress_cb(downloaded, total_bytes, f"Downloading {dest_file.name}")

            if part_file.stat().st_size == 0:
                raise ToolDownloadError(f"Downloaded file is empty: {url}")

            part_file.replace(dest_file)
            return sha.hexdigest()
        except ToolDownloadCancelled:
            part_file.unlink(missing_ok=True)
            raise
        except Exception as exc:
            part_file.unlink(missing_ok=True)
            if isinstance(exc, ToolDownloadError):
                raise
            raise ToolDownloadError(f"Download failed for {url}: {exc}") from exc

    def _resolve_github_release_asset(
        self,
        api_url: str,
        preferred_patterns: Tuple[str, ...],
        log_cb: Optional[Callable[[str, str], None]],
        cancel_event: Optional[threading.Event],
    ) -> Tuple[str, str, Optional[str]]:
        """Query GitHub Releases API and return (asset_name, download_url, expected_sha256)."""
        self._emit_log(log_cb, "INFO", f"Querying release metadata: {api_url}")
        release = self._fetch_json(api_url, cancel_event)
        assets = release.get("assets", [])
        if not assets:
            raise ToolDownloadError(f"No release assets found at {api_url}")

        chosen = None
        for pattern in preferred_patterns:
            for asset in assets:
                name = str(asset.get("name", "")).lower()
                if all(tok in name for tok in pattern.split()):
                    chosen = asset
                    break
            if chosen:
                break

        if not chosen:
            # Fallback: OS-appropriate release asset
            for asset in assets:
                name = str(asset.get("name", "")).lower()
                if IS_WINDOWS:
                    if "win" in name or name.endswith(".exe") or name.endswith(".zip"):
                        chosen = asset
                        break
                else:
                    if "linux" in name and ("amd64" in name or "x86_64" in name or "64" in name):
                        chosen = asset
                        break

        if not chosen:
            os_label = "Windows" if IS_WINDOWS else "Linux x86_64"
            raise ToolDownloadError(
                f"No compatible {os_label} release asset found in {release.get('tag_name', 'latest')}."
            )

        asset_name = str(chosen["name"])
        download_url = str(chosen["browser_download_url"])

        # Optional SHA-256 checksum lookup if release ships checksums file
        expected_sha: Optional[str] = None
        for asset in assets:
            name = str(asset.get("name", "")).lower()
            if "checksum" in name or "sha256" in name or name.endswith(".sha256"):
                try:
                    req = urllib.request.Request(
                        str(asset["browser_download_url"]),
                        headers={"User-Agent": USER_AGENT},
                    )
                    with urllib.request.urlopen(req, timeout=15, context=_build_ssl_context()) as resp:
                        text = resp.read().decode("utf-8", errors="replace")
                    for line in text.splitlines():
                        parts = line.strip().split()
                        if len(parts) >= 2 and asset_name.lower() in parts[-1].lower():
                            if len(parts[0]) == 64:
                                expected_sha = parts[0].lower()
                                break
                except Exception:
                    pass
                break

        return asset_name, download_url, expected_sha

    def _extract_single_binary(
        self,
        archive_path: Path,
        binary_name: str,
        dest_exe: Path,
        log_cb: Optional[Callable[[str, str], None]],
    ) -> Path:
        """Extract a target executable safely from .zip, .tar.gz/.tgz, or direct binary download."""
        lower_name = archive_path.name.lower()

        is_archive = lower_name.endswith((".zip", ".tar.gz", ".tgz"))
        if not is_archive:
            if not is_valid_executable(archive_path):
                os_label = "Windows PE" if IS_WINDOWS else "Linux ELF"
                raise ToolDownloadError(
                    f"Downloaded file is not a valid {os_label} executable: {archive_path.name}"
                )
            shutil.copy2(archive_path, dest_exe)
            _ensure_executable(dest_exe)
            return dest_exe

        with tempfile.TemporaryDirectory(prefix="xrf_extract_") as tmp:
            tmp_dir = Path(tmp)
            extracted_candidate: Optional[Path] = None

            if lower_name.endswith(".zip"):
                with zipfile.ZipFile(archive_path, "r") as zf:
                    bad = zf.testzip()
                    if bad is not None:
                        raise ToolDownloadError(f"Corrupt ZIP archive (failed CRC on {bad}).")
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        base = Path(info.filename).name
                        base_low = base.lower()
                        if base_low == binary_name.lower():
                            out_path = tmp_dir / binary_name
                            with zf.open(info, "r") as src, out_path.open("wb") as dst:
                                shutil.copyfileobj(src, dst)
                            extracted_candidate = out_path
                        elif IS_WINDOWS and base_low.endswith(".dll"):
                            dll_out = dest_exe.parent / base
                            with zf.open(info, "r") as src, dll_out.open("wb") as dst:
                                shutil.copyfileobj(src, dst)

            elif lower_name.endswith(".tar.gz") or lower_name.endswith(".tgz"):
                with tarfile.open(archive_path, "r:gz") as tf:
                    for member in tf.getmembers():
                        if not member.isfile():
                            continue
                        base = Path(member.name).name
                        base_low = base.lower()
                        if base_low == binary_name.lower():
                            out_path = tmp_dir / binary_name
                            src = tf.extractfile(member)
                            if src is not None:
                                with src, out_path.open("wb") as dst:
                                    shutil.copyfileobj(src, dst)
                                extracted_candidate = out_path
                        elif IS_WINDOWS and base_low.endswith(".dll"):
                            src = tf.extractfile(member)
                            if src is not None:
                                with src, (dest_exe.parent / base).open("wb") as dst:
                                    shutil.copyfileobj(src, dst)
            else:
                raise ToolDownloadError(f"Unsupported archive format: {archive_path.name}")

            if not extracted_candidate or not is_valid_executable(extracted_candidate):
                raise ToolDownloadError(
                    f"Could not find a valid {binary_name} inside {archive_path.name}."
                )

            bin_kind = "Windows PE" if IS_WINDOWS else "Linux ELF"
            self._emit_log(log_cb, "OK", f"Verified {bin_kind} executable: {binary_name}")
            shutil.copy2(extracted_candidate, dest_exe)
            _ensure_executable(dest_exe)
            return dest_exe

    def _download_payload_dumper(
        self,
        url: str,
        progress_cb: Optional[Callable[[int, int, str], None]],
        log_cb: Optional[Callable[[str, str], None]],
        cancel_event: Optional[threading.Event],
    ) -> Path:
        expected_sha: Optional[str] = None
        if "api.github.com" in url:
            patterns = (
                ("windows amd64 .tar.gz", "windows amd64 .zip", "windows_amd64", "windows x86_64")
                if IS_WINDOWS
                else ("linux_amd64.tar.gz", "linux amd64 .tar.gz", "linux_amd64", "linux x86_64")
            )
            asset_name, dl_url, expected_sha = self._resolve_github_release_asset(
                url,
                patterns,
                log_cb,
                cancel_event,
            )
        else:
            dl_url = url
            asset_name = Path(url.split("?")[0]).name or "payload-dumper-go.tar.gz"

        with tempfile.TemporaryDirectory(prefix="xrf_pd_") as tmp:
            archive_path = Path(tmp) / asset_name
            self._emit_log(log_cb, "INFO", f"Downloading {dl_url}")
            actual_sha = self._stream_download(dl_url, archive_path, progress_cb, cancel_event)
            if expected_sha and actual_sha.lower() != expected_sha.lower():
                raise ToolDownloadError(
                    f"SHA-256 integrity check failed for {asset_name} "
                    f"(expected {expected_sha[:12]}..., got {actual_sha[:12]}...)."
                )
            if expected_sha:
                self._emit_log(log_cb, "OK", f"SHA-256 verified: {actual_sha[:16]}...")
            dest = self._extract_single_binary(
                archive_path, PAYLOAD_DUMPER_BIN, self.default_payload_dumper_path, log_cb
            )
            self._emit_log(log_cb, "OK", f"Installed {PAYLOAD_DUMPER_BIN} -> {dest}")
            return dest

    def _download_platform_tools(
        self,
        url: str,
        progress_cb: Optional[Callable[[int, int, str], None]],
        log_cb: Optional[Callable[[str, str], None]],
        cancel_event: Optional[threading.Event],
    ) -> Path:
        with tempfile.TemporaryDirectory(prefix="xrf_pt_") as tmp:
            zip_name = "platform-tools-latest-windows.zip" if IS_WINDOWS else "platform-tools-latest-linux.zip"
            archive_path = Path(tmp) / zip_name
            self._emit_log(log_cb, "INFO", f"Downloading Android Platform-Tools from {url}")
            self._stream_download(url, archive_path, progress_cb, cancel_event)

            self._emit_log(log_cb, "INFO", "Verifying ZIP integrity...")
            dest_dir = self.default_platform_tools_dir
            dest_dir.mkdir(parents=True, exist_ok=True)
            wanted = {
                name.lower(): name
                for name in (REQUIRED_PLATFORM_TOOLS_FILES + OPTIONAL_PLATFORM_TOOLS_FILES)
            }

            with zipfile.ZipFile(archive_path, "r") as zf:
                bad = zf.testzip()
                if bad is not None:
                    raise ToolDownloadError(f"Corrupt platform-tools ZIP (CRC failure on {bad}).")
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    base = Path(info.filename).name.lower()
                    if base in wanted:
                        out_file = dest_dir / wanted[base]
                        with zf.open(info, "r") as src, out_file.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                        if not wanted[base].endswith(".conf"):
                            _ensure_executable(out_file)

            missing = [f for f in REQUIRED_PLATFORM_TOOLS_FILES if not (dest_dir / f).is_file()]
            if missing:
                raise ToolDownloadError(
                    f"Extracted platform-tools archive is missing required files: {', '.join(missing)}"
                )
            if not is_valid_executable(dest_dir / FASTBOOT_BIN):
                raise ToolDownloadError(f"Extracted {FASTBOOT_BIN} failed executable integrity check.")

            self._emit_log(log_cb, "OK", f"Installed Android Platform-Tools -> {dest_dir}")
            return dest_dir

    def _download_lpmake(
        self,
        url: str,
        progress_cb: Optional[Callable[[int, int, str], None]],
        log_cb: Optional[Callable[[str, str], None]],
        cancel_event: Optional[threading.Event],
    ) -> Path:
        expected_sha: Optional[str] = None
        companion_dlls: List[Tuple[str, str]] = []

        if "api.github.com" in url:
            self._emit_log(log_cb, "INFO", f"Querying release metadata: {url}")
            release = self._fetch_json(url, cancel_event)
            assets = release.get("assets", [])
            if not assets:
                raise ToolDownloadError(f"No release assets found at {url}")

            chosen = None
            for asset in assets:
                if str(asset.get("name", "")).lower() == LPMAKE_BIN.lower():
                    chosen = asset
                    break
            if not chosen:
                patterns = (
                    ("lpmake win .zip", "lpmake windows .zip", "lpmake .zip", "win .zip", "lpmake .exe")
                    if IS_WINDOWS
                    else ("lpmake linux", "linux x86_64", "linux amd64")
                )
                asset_name, dl_url, expected_sha = self._resolve_github_release_asset(
                    url,
                    patterns,
                    log_cb,
                    cancel_event,
                )
            else:
                asset_name = str(chosen["name"])
                dl_url = str(chosen["browser_download_url"])

            if IS_WINDOWS:
                for asset in assets:
                    a_name = str(asset.get("name", ""))
                    if a_name.lower().endswith(".dll"):
                        companion_dlls.append((a_name, str(asset["browser_download_url"])))
        else:
            dl_url = url
            asset_name = Path(url.split("?")[0]).name or LPMAKE_BIN

        with tempfile.TemporaryDirectory(prefix="xrf_lp_") as tmp:
            archive_path = Path(tmp) / asset_name
            self._emit_log(log_cb, "INFO", f"Downloading {asset_name} from {dl_url}")
            actual_sha = self._stream_download(dl_url, archive_path, progress_cb, cancel_event)
            if expected_sha and actual_sha.lower() != expected_sha.lower():
                raise ToolDownloadError(f"SHA-256 verification failed for {asset_name}.")
            dest = self._extract_single_binary(
                archive_path, LPMAKE_BIN, self.default_lpmake_path, log_cb
            )

            for dll_name, dll_url in companion_dlls:
                dll_tmp = Path(tmp) / dll_name
                self._emit_log(log_cb, "INFO", f"Downloading companion runtime {dll_name}...")
                self._stream_download(dll_url, dll_tmp, progress_cb, cancel_event)
                if not is_valid_pe_executable(dll_tmp):
                    raise ToolDownloadError(f"Downloaded {dll_name} failed PE header verification.")
                shutil.copy2(dll_tmp, self.bin_dir / dll_name)
                self._emit_log(log_cb, "OK", f"Installed companion runtime -> {self.bin_dir / dll_name}")

            self._emit_log(log_cb, "OK", f"Installed {LPMAKE_BIN} -> {dest}")
            return dest

    def _download_scrcpy(
        self,
        url: str,
        progress_cb: Optional[Callable[[int, int, str], None]],
        log_cb: Optional[Callable[[str, str], None]],
        cancel_event: Optional[threading.Event],
    ) -> Path:
        expected_sha: Optional[str] = None
        if "api.github.com" in url:
            patterns = (
                ("scrcpy win64 .zip", "win64 .zip", "win32 .zip")
                if IS_WINDOWS
                else ("scrcpy linux x86_64 .tar.gz", "linux-x86_64 .tar.gz", "linux x86_64")
            )
            asset_name, dl_url, expected_sha = self._resolve_github_release_asset(
                url,
                patterns,
                log_cb,
                cancel_event,
            )
        else:
            dl_url = url
            default_name = "scrcpy-win64.zip" if IS_WINDOWS else "scrcpy-linux-x86_64.tar.gz"
            asset_name = Path(url.split("?")[0]).name or default_name

        with tempfile.TemporaryDirectory(prefix="xrf_scrcpy_") as tmp:
            archive_path = Path(tmp) / asset_name
            self._emit_log(log_cb, "INFO", f"Downloading {asset_name} from {dl_url}")
            actual_sha = self._stream_download(dl_url, archive_path, progress_cb, cancel_event)
            if expected_sha and actual_sha.lower() != expected_sha.lower():
                raise ToolDownloadError(
                    f"SHA-256 integrity check failed for {asset_name} "
                    f"(expected {expected_sha[:12]}..., got {actual_sha[:12]}...)."
                )
            if expected_sha:
                self._emit_log(log_cb, "OK", f"SHA-256 verified: {actual_sha[:16]}...")

            self._emit_log(log_cb, "INFO", "Verifying and extracting scrcpy archive...")
            stage_dir = Path(tmp) / "extracted"
            stage_dir.mkdir(parents=True, exist_ok=True)
            lower_asset = archive_path.name.lower()

            if lower_asset.endswith(".zip"):
                with zipfile.ZipFile(archive_path, "r") as zf:
                    bad = zf.testzip()
                    if bad is not None:
                        raise ToolDownloadError(f"Corrupt scrcpy ZIP archive (CRC failure on {bad}).")
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        base = Path(info.filename).name
                        if not base:
                            continue
                        out_file = stage_dir / base
                        with zf.open(info, "r") as src, out_file.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
            elif lower_asset.endswith((".tar.gz", ".tgz")):
                with tarfile.open(archive_path, "r:gz") as tf:
                    for member in tf.getmembers():
                        if not member.isfile():
                            continue
                        base = Path(member.name).name
                        if not base:
                            continue
                        src = tf.extractfile(member)
                        if src is not None:
                            out_file = stage_dir / base
                            with src, out_file.open("wb") as dst:
                                shutil.copyfileobj(src, dst)
            else:
                raise ToolDownloadError(f"Unsupported scrcpy archive format: {archive_path.name}")

            missing = [f for f in REQUIRED_SCRCPY_FILES if not (stage_dir / f).is_file()]
            if missing:
                raise ToolDownloadError(
                    f"Extracted scrcpy archive is missing required files: {', '.join(missing)}"
                )
            if not is_valid_executable(stage_dir / SCRCPY_BIN):
                raise ToolDownloadError(f"Extracted {SCRCPY_BIN} failed executable integrity check.")

            dest_dir = self.default_scrcpy_dir
            dest_dir.mkdir(parents=True, exist_ok=True)
            for item in stage_dir.iterdir():
                if item.is_file():
                    dst = dest_dir / item.name
                    shutil.copy2(item, dst)
                    if item.name in (SCRCPY_BIN, ADB_BIN, "adb"):
                        _ensure_executable(dst)

            self._emit_log(log_cb, "OK", f"Installed scrcpy -> {dest_dir}")
            return dest_dir


class ToolDownloadWorker(QThread):
    """Non-blocking Qt worker for downloading one or multiple tools with cancel support."""

    progress = Signal(str, int, int, str)  # tool_key, downloaded, total, status
    log_message = Signal(str, str)  # level, text
    tool_finished = Signal(str, bool, str)  # tool_key, ok, message
    all_finished = Signal(bool)

    def __init__(self, tool_manager: ToolManager, tool_keys: List[str], parent=None) -> None:
        super().__init__(parent)
        self.tool_manager = tool_manager
        self.tool_keys = list(tool_keys)
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        all_ok = True
        for key in self.tool_keys:
            if self._cancel_event.is_set():
                all_ok = False
                self.tool_finished.emit(key, False, "Cancelled")
                break
            try:
                path = self.tool_manager.download_tool(
                    key,
                    progress_cb=lambda d, t, s, k=key: self.progress.emit(k, d, t, s),
                    log_cb=lambda lvl, msg: self.log_message.emit(lvl, msg),
                    cancel_event=self._cancel_event,
                )
                self.tool_finished.emit(key, True, str(path))
            except ToolDownloadCancelled:
                all_ok = False
                self.log_message.emit("WARN", f"Download cancelled for {key}.")
                self.tool_finished.emit(key, False, "Cancelled")
                break
            except Exception as exc:
                all_ok = False
                self.log_message.emit("ERROR", f"Failed to download {key}: {exc}")
                self.tool_finished.emit(key, False, str(exc))
        self.all_finished.emit(all_ok)
