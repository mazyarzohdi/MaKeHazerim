# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = Path(SPECPATH).resolve().parent

hidden_imports = (
    [
        "PySide6.QtSvg",
        "PySide6.QtMultimedia",
        "PySide6.QtNetwork",
        "websocket",
        "bs4",
        "lxml",
        "lxml.etree",
        "lxml._elementpath",
        "arabic_reshaper",
        "bidi",
        "bidi.algorithm",
        "colorama",
        "winreg",
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        "PIL.ImageFont",
        "numpy",
        "pypdfium2",
        "pypdfium2_raw",
        "av",
        "ac_share_media",
        "ac_audio_player",
        "share_viewer_ui",
        "chat_history_store",
    ]
    + collect_submodules("websockets")
    + collect_submodules("av")
    + collect_submodules("pypdfium2")
    + collect_submodules("pypdfium2_raw")
)

extra_binaries = []
extra_datas = [(str(ROOT / "assets"), "assets")]

# Ensure pypdfium2 + pdfium.dll + version.json are always bundled cleanly
extra_binaries += collect_dynamic_libs("pypdfium2_raw")
extra_datas += collect_data_files("pypdfium2", includes=["*.json"])
extra_datas += collect_data_files("pypdfium2_raw", includes=["*.json", "*.dll"])

# Ensure PyAV FFmpeg DLLs (av.libs) are always bundled cleanly
extra_binaries += collect_dynamic_libs("av")
try:
    import av as _av_pkg
    _av_libs = Path(_av_pkg.__file__).resolve().parent.parent / "av.libs"
    if _av_libs.is_dir():
        for _dll in _av_libs.glob("*.dll"):
            extra_binaries.append((str(_dll), "av.libs"))
except Exception:
    pass

excludes = [
    "matplotlib",
    "scipy",
    "pandas",
    "tkinter",
    "pytest",
    "IPython",
    "cv2",
    "torch",
    "google",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DAnimation",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
]

a = Analysis(
    [str(ROOT / "chat_watcher_gui.py")],
    pathex=[str(ROOT)],
    binaries=extra_binaries,
    datas=extra_datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MaKeHazerim",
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
    icon=str(ROOT / "assets" / "app_icon.ico"),
    version=str(ROOT / "build_release" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MaKeHazerim",
)
