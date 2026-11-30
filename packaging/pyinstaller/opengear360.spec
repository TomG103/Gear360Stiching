# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for OpenGear360."""

import os
from pathlib import Path
import sys

SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parents[1]
ENTRY_SCRIPT = str(REPO_ROOT / "src" / "opengear360" / "__main__.py")
ICON_PNG = str(REPO_ROOT / "assets" / "icons" / "opengear360.png")
ICON_ICO = str(REPO_ROOT / "assets" / "icons" / "opengear360.ico")
ICON_ICNS = str(REPO_ROOT / "assets" / "icons" / "opengear360.icns")

ONEFILE = os.environ.get("OPENGEAR360_ONEFILE", "0") == "1"

if sys.platform == "win32":
    APP_ICON = ICON_ICO if Path(ICON_ICO).is_file() else None
elif sys.platform == "darwin":
    APP_ICON = ICON_ICNS if Path(ICON_ICNS).is_file() else ICON_PNG
else:
    APP_ICON = ICON_PNG if Path(ICON_PNG).is_file() else None

EXCLUDES = [
    "tkinter",
    "matplotlib",
    "scipy",
    "PyQt5",
    "PyQt6",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.QtSql",
    "PySide6.QtTest",
]

a = Analysis(
    [ENTRY_SCRIPT],
    pathex=[str(REPO_ROOT / "src")],
    binaries=[],
    datas=[
        (str(REPO_ROOT / "assets" / "icons"), "assets/icons"),
    ],
    hiddenimports=[
        "opengear360",
        "opengear360.cli",
        "opengear360.core",
        "opengear360.ui.main_window",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="OpenGear360",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        icon=APP_ICON,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="OpenGear360",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        icon=APP_ICON,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="OpenGear360",
    )

    if sys.platform == "darwin":
        app = BUNDLE(
            coll,
            name="OpenGear360.app",
            icon=APP_ICON,
            bundle_identifier="io.github.opengear360.OpenGear360",
            info_plist={
                "CFBundleShortVersionString": "1.0.0",
                "CFBundleVersion": "1.0.0",
                "NSHighResolutionCapable": True,
            },
        )
