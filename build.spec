# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for Xiaomi Recovery-to-Fastboot Studio (Windows .exe & Linux ELF)."""

import sys
from pathlib import Path

block_cipher = None
project_root = Path(SPECPATH)
is_windows = sys.platform.startswith("win")

datas = [
    (str(project_root / "locales" / "vi.json"), "locales"),
    (str(project_root / "locales" / "en.json"), "locales"),
    (str(project_root / "ui" / "assets" / "check.svg"), "ui/assets"),
    (str(project_root / "ui" / "assets" / "minus.svg"), "ui/assets"),
    (str(project_root / "ui" / "assets" / "chevron_down.svg"), "ui/assets"),
    (str(project_root / "ui" / "assets" / "app_icon.ico"), "ui/assets"),
]

# Bundle local Qualcomm / MediaTek / Google USB driver packages from ./drivers/ on Windows only
if is_windows:
    drivers_dir = project_root / "drivers"
    if drivers_dir.is_dir():
        for drv_file in drivers_dir.rglob("*"):
            if drv_file.is_file():
                rel_parent = drv_file.parent.relative_to(project_root).as_posix()
                datas.append((str(drv_file), rel_parent))

# Bundle complete K100ProMax_Tool_1.31_VI runtime assets so the built .exe works standalone
k100_vendor_dir = project_root / "vendor" / "k100pm"
if k100_vendor_dir.is_dir():
    for k100_file in k100_vendor_dir.rglob("*"):
        if k100_file.is_file():
            rel_parent = k100_file.parent.relative_to(project_root).as_posix()
            datas.append((str(k100_file), rel_parent))

a = Analysis(
    ["main.py"],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "PySide6.QtSvg",
        "PySide6.QtXml",
        "lz4",
        "lz4.block",
        "lz4.frame",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore",
        "PySide6.QtMultimedia",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "tkinter",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="XiaomiRecoveryToFastbootStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_root / "ui" / "assets" / "app_icon.ico") if is_windows else None,
)
