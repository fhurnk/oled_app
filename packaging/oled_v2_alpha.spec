# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_all


project_root = Path(SPEC).resolve().parent.parent
webview_datas, webview_binaries, webview_hiddenimports = collect_all("webview")

datas = webview_datas + [
    (str(project_root / "oled_app" / "data" / "measurement_profile.json"), "oled_app/data"),
    (str(project_root / "oled_v2" / "static"), "oled_v2/static"),
    (
        str(project_root / "oled_app" / "data" / "spectral_sensitivity.csv"),
        "oled_app/data",
    ),
]

a = Analysis(
    [str(project_root / "oled_v2_app.py")],
    pathex=[str(project_root)],
    binaries=webview_binaries,
    datas=datas,
    hiddenimports=webview_hiddenimports + ["pyvisa.ctwrapper", "pyvisa.resources.usb"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OLED Measurement App 2 Beta",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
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
    upx=True,
    upx_exclude=[],
    name="OLED Measurement App 2 Beta",
)
