# -*- mode: python ; coding: utf-8 -*-
import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = SPECPATH
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)


def _collect(package: str):
    try:
        return collect_all(package)
    except Exception as exc:  # 某些依赖在不同平台结构不同，缺省时仍允许继续分析
        print(f"[MusicSorter.spec] collect_all({package}) skipped: {exc}")
        return ([], [], [])


datas = []
binaries = []
hiddenimports = []

for pkg in ("music_sorter", "qqmusic_api", "niquests"):
    d, b, h = _collect(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += [
    "cryptography",
    "segno",
    "pydantic",
    "pydantic_core",
    "requests",
    "urllib3",
    "certifi",
    "charset_normalizer",
    "idna",
    "PySide6.QtMultimedia",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtPositioning",
]

a = Analysis(
    [os.path.join("packaging", "entry.py")],
    pathex=[SRC, ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "pytest"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

manifest_file = os.path.join(ROOT, "packaging", "MusicSorter.manifest")


exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MusicSorter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=(sys.platform != "win32"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    manifest=manifest_file if sys.platform == "win32" and os.path.exists(manifest_file) else None,
    icon=os.path.join(ROOT, "packaging", "MusicSorter.ico") if sys.platform == "win32" else None,
)