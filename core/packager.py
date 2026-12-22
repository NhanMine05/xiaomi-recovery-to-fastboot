"""Platform-tools bundler and optional .zip / .tgz Fastboot ROM archiver."""

from __future__ import annotations

import os
import shutil
import tarfile
import threading
import zipfile
from pathlib import Path
from typing import Callable, List, Optional

from core.models import ArchiveFormat, IS_WINDOWS
from core.tool_manager import OPTIONAL_PLATFORM_TOOLS_FILES, REQUIRED_PLATFORM_TOOLS_FILES


class PackagingError(RuntimeError):
    """Raised when bundling platform-tools or creating an archive fails."""


class PackagingCancelled(RuntimeError):
    """Raised when packaging is cancelled by the user."""


def bundle_platform_tools(
    platform_tools_dir: Optional[Path],
    output_dir: Path,
    log_cb: Optional[Callable[[str, str], None]] = None,
) -> Path:
    """Copy fastboot.exe and required DLLs into <output_dir>/platform-tools/."""
    if not platform_tools_dir or not platform_tools_dir.is_dir():
        raise PackagingError(
            "Android Platform-Tools directory not found. Download it in the Tools tab before packaging."
        )

    missing = [
        name for name in REQUIRED_PLATFORM_TOOLS_FILES if not (platform_tools_dir / name).is_file()
    ]
    if missing:
        raise PackagingError(
            f"Platform-Tools is incomplete; missing: {', '.join(missing)}"
        )

    dest_dir = output_dir / "platform-tools"
    dest_dir.mkdir(parents=True, exist_ok=True)

    copied: List[str] = []
    for name in REQUIRED_PLATFORM_TOOLS_FILES + OPTIONAL_PLATFORM_TOOLS_FILES:
        src = platform_tools_dir / name
        if src.is_file():
            dst = dest_dir / name
            shutil.copy2(src, dst)
            if not IS_WINDOWS and not name.endswith(".conf"):
                try:
                    os.chmod(dst, dst.stat().st_mode | 0o755)
                except OSError:
                    pass
            copied.append(name)

    if log_cb:
        log_cb("OK", f"Bundled platform-tools ({len(copied)} files) -> {dest_dir}")
    return dest_dir


def archive_output_folder(
    output_dir: Path,
    archive_format: ArchiveFormat,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    log_cb: Optional[Callable[[str, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Optional[Path]:
    """Compress the generated Fastboot ROM folder into .zip or .tgz with progress reporting."""
    if archive_format == ArchiveFormat.NONE:
        return None

    output_dir = Path(output_dir).resolve()
    files = sorted([p for p in output_dir.rglob("*") if p.is_file()])
    total_bytes = sum(p.stat().st_size for p in files) or 1
    processed_bytes = 0

    suffix = ".zip" if archive_format == ArchiveFormat.ZIP else ".tgz"
    archive_path = output_dir.parent / f"{output_dir.name}{suffix}"
    part_path = output_dir.parent / f"{output_dir.name}{suffix}.part"

    if log_cb:
        log_cb("INFO", f"Creating {archive_format.value.upper()} archive: {archive_path.name}")

    try:
        if archive_format == ArchiveFormat.ZIP:
            with zipfile.ZipFile(
                part_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1
            ) as zf:
                for file_path in files:
                    if cancel_event and cancel_event.is_set():
                        raise PackagingCancelled("Archiving cancelled by user.")
                    rel_name = f"{output_dir.name}/{file_path.relative_to(output_dir).as_posix()}"
                    zf.write(file_path, arcname=rel_name)
                    processed_bytes += file_path.stat().st_size
                    pct = min(100, int((processed_bytes / total_bytes) * 100))
                    if progress_cb:
                        progress_cb(pct, f"Archiving {file_path.name}")
        elif archive_format == ArchiveFormat.TGZ:
            with tarfile.open(part_path, "w:gz", compresslevel=1) as tf:
                for file_path in files:
                    if cancel_event and cancel_event.is_set():
                        raise PackagingCancelled("Archiving cancelled by user.")
                    rel_name = f"{output_dir.name}/{file_path.relative_to(output_dir).as_posix()}"
                    tf.add(file_path, arcname=rel_name)
                    processed_bytes += file_path.stat().st_size
                    pct = min(100, int((processed_bytes / total_bytes) * 100))
                    if progress_cb:
                        progress_cb(pct, f"Archiving {file_path.name}")
        else:
            return None

        if archive_path.exists():
            archive_path.unlink()
        part_path.replace(archive_path)

        if log_cb:
            log_cb("OK", f"Archive created: {archive_path}")
        return archive_path

    except PackagingCancelled:
        part_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        part_path.unlink(missing_ok=True)
        raise PackagingError(f"Failed to create archive {archive_path.name}: {exc}") from exc
