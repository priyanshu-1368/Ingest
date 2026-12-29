# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Ingest — portable --onedir Linux build (GTK3 / WebKit2GTK)."""

from PyInstaller.utils.hooks import collect_all

webview_datas, webview_binaries, webview_hidden = collect_all("webview")

datas = [("ui", "ui")] + webview_datas
binaries = list(webview_binaries)
hiddenimports = list(
    dict.fromkeys(
        webview_hidden
        + [
            "bottle",
            "proxy_tools",
            "pyperclip",
            "sqlite3",
            "gi",
            "gi.repository.Gtk",
            "gi.repository.WebKit2",
        ]
    )
)

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tests",
        "unittest",
        "pytest",
        "tkinter",
        "_tkinter",
        "test",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Ingest",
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
    name="Ingest",
)
