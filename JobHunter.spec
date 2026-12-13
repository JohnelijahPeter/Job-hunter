# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)
WEB_DIR = ROOT / "web"
if not WEB_DIR.is_dir():
    WEB_DIR = ROOT / "dist"
if not WEB_DIR.is_dir():
    WEB_DIR = ROOT / "jobhunter" / "web"

datas = []
if WEB_DIR.is_dir():
    datas.append((str(WEB_DIR), "web"))

for pkg in ("webview", "certifi"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

hidden = [
    "pystray",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "sqlite3",
    "xml.etree.ElementTree",
    "webview",
    "certifi",
    "clr_loader",
    "pythonnet",
]
try:
    hidden += collect_submodules("webview")
except Exception:
    pass

a = Analysis(
    [str(ROOT / "jobhunter" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JobHunter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="JobHunter",
)
