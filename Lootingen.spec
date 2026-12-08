# -*- mode: python ; coding: utf-8 -*-
"""
Lootingen - Çapraz Platform PyInstaller Paketleme Spesifikasyonu (Lootingen.spec)
Windows (`dist/Lootingen/`) ve macOS (`dist/Lootingen.app`) için onedir derleme üretir.
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT_DIR = Path(SPECPATH) if "SPECPATH" in globals() else Path.cwd()

datas = collect_data_files("customtkinter")

bin_dir = ROOT_DIR / "bin"
if bin_dir.is_dir():
    for entry in sorted(bin_dir.iterdir()):
        if entry.is_file():
            datas.append((str(entry), "bin"))

hiddenimports = [
    "PIL._tkinter_finder",
    "av",
    "cv2",
    "customtkinter",
    "ui",
    "ui.pages",
    "runtime_paths",
]

a = Analysis(
    ["gui.py"],
    pathex=[str(ROOT_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Lootingen",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Lootingen",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Lootingen.app",
        icon=None,
        bundle_identifier="com.lootingen.app",
    )
