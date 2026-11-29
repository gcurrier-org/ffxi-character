# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
# PyInstaller spec: Windows x64, ONEDIR, console, no UPX. Build from the repo root:
#   python packaging/make_version_info.py
#   pyinstaller --noconfirm --clean packaging/ffxi-character-site.spec
# Output: dist/ffxi-character-site/{ffxi-character-site.exe,_internal/}
# web/, tools/, server/config.default.json and the user's data are NOT frozen into the exe.
# make_release.py copies web/ and tools/ next to the exe. See APP_DIR in site/server/server.py.
import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SERVER = os.path.join(ROOT, "site", "server", "server.py")
VERSION_FILE = os.path.join(ROOT, "build", "version_info.txt")

# uvicorn picks its loop/protocol implementations by import string at run time, so collect them explicitly.
hidden = collect_submodules("uvicorn") + ["httptools", "websockets", "watchfiles", "dotenv", "yaml"]

a = Analysis(
    [SERVER],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ffxi-character-site",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=VERSION_FILE if os.path.isfile(VERSION_FILE) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, upx_exclude=[], name="ffxi-character-site")
