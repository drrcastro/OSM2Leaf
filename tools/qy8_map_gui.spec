# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# PyInstaller spec to build dist/OSM2LeafMapBuilder.exe (single-file GUI).

from pathlib import Path

repo_root = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(repo_root / "tools" / "qy8_map_gui.py")],
    pathex=[str(repo_root / "tools")],
    binaries=[],
    datas=[
        (str(repo_root / "docs" / "maps" / "portugal-qy8.toml"), "docs/maps"),
        (str(repo_root / "docs" / "maps" / "azores-qy8.toml"), "docs/maps"),
        (str(repo_root / "docs" / "maps" / "madeira-qy8.toml"), "docs/maps"),
        (str(repo_root / "docs" / "maps" / "canary-islands-qy8.toml"), "docs/maps"),
        (str(repo_root / "assets" / "osm2leaf.ico"), "assets"),
        (str(repo_root / "assets" / "osm2leaf.png"), "assets"),
        (str(repo_root / "installer" / "EULA.txt"), "installer"),
    ],
    hiddenimports=["qy8_sd", "qy8_map_pack", "drstr", "mesh_grid", "cerom"],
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
    a.binaries,
    a.datas,
    [],
    name="OSM2LeafMapBuilder",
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
    icon=str(repo_root / "assets" / "osm2leaf.ico"),
)
