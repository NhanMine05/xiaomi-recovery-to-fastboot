"""Persistent JSON configuration storage for user settings and custom tool overrides."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict

from core.models import IS_WINDOWS, get_app_root


LEGACY_DEAD_LPMAKE_URLS = (
    "https://api.github.com/repos/affggh/lpmake_win/releases/latest",
    "https://api.github.com/repos/thka2016/lpunpack_and_lpmake_cmake/releases/latest",
)

DEFAULT_WINDOWS_LPMAKE_URL = (
    "https://raw.githubusercontent.com/Rprop/aosp15_partition_tools/main/windows_x86/lpmake.exe"
)
DEFAULT_LINUX_LPMAKE_URL = (
    "https://raw.githubusercontent.com/Rprop/aosp15_partition_tools/main/linux_glibc_x86_64/lpmake"
)
DEFAULT_LPMAKE_URL = DEFAULT_WINDOWS_LPMAKE_URL if IS_WINDOWS else DEFAULT_LINUX_LPMAKE_URL

DEFAULT_PAYLOAD_DUMPER_API_URL = (
    "https://api.github.com/repos/ssut/payload-dumper-go/releases/latest"
)

DEFAULT_WINDOWS_PLATFORM_TOOLS_URL = (
    "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"
)
DEFAULT_LINUX_PLATFORM_TOOLS_URL = (
    "https://dl.google.com/android/repository/platform-tools-latest-linux.zip"
)
DEFAULT_PLATFORM_TOOLS_URL = (
    DEFAULT_WINDOWS_PLATFORM_TOOLS_URL if IS_WINDOWS else DEFAULT_LINUX_PLATFORM_TOOLS_URL
)

DEFAULT_SCRCPY_API_URL = (
    "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
)


@dataclass
class AppSettings:
    language: str = "vi"
    default_output_dir: str = ""
    extraction_concurrency: int = 4
    cleanup_logical_after_super: bool = True
    payload_dumper_override: str = ""
    platform_tools_override: str = ""
    lpmake_override: str = ""
    scrcpy_override: str = ""
    lpmake_download_url: str = DEFAULT_LPMAKE_URL
    payload_dumper_api_url: str = DEFAULT_PAYLOAD_DUMPER_API_URL
    platform_tools_url: str = DEFAULT_PLATFORM_TOOLS_URL
    scrcpy_api_url: str = DEFAULT_SCRCPY_API_URL
    last_rom_dir: str = ""
    last_converted_dir: str = ""
    extra: Dict[str, str] = field(default_factory=dict)


class ConfigStore:
    """Loads and persists AppSettings to config.json beside the app root."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path or (get_app_root() / "config.json")
        self.settings = self.load()

    def load(self) -> AppSettings:
        defaults = AppSettings(
            default_output_dir=str(get_app_root() / "output"),
            extraction_concurrency=max(2, min(8, os.cpu_count() or 4)),
        )
        if not self.config_path.exists():
            return defaults
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return defaults
            data = asdict(defaults)
            for key, value in raw.items():
                if key in data and value is not None:
                    data[key] = value
            if data.get("lpmake_download_url", "").strip() in LEGACY_DEAD_LPMAKE_URLS:
                data["lpmake_download_url"] = DEFAULT_LPMAKE_URL
            if not IS_WINDOWS:
                if data.get("lpmake_download_url", "").strip() == DEFAULT_WINDOWS_LPMAKE_URL:
                    data["lpmake_download_url"] = DEFAULT_LINUX_LPMAKE_URL
                if data.get("platform_tools_url", "").strip() == DEFAULT_WINDOWS_PLATFORM_TOOLS_URL:
                    data["platform_tools_url"] = DEFAULT_LINUX_PLATFORM_TOOLS_URL
            return AppSettings(**data)
        except Exception:
            return defaults

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.config_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(asdict(self.settings), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp_path.replace(self.config_path)
