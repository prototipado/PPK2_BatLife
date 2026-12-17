# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all

# Collect customtkinter package data/binaries (themes, assets)
ctk_datas, ctk_binaries, ctk_hiddenimports = collect_all('customtkinter')

# Collect matplotlib backends/data needed for TkAgg embedding
mpl_datas, mpl_binaries, mpl_hiddenimports = collect_all('matplotlib')

hiddenimports = []
hiddenimports += ctk_hiddenimports
hiddenimports += mpl_hiddenimports
hiddenimports += [
    'ppk2_api',
    'ppk2_api.ppk2_api',
    'serial',
    'serial.tools',
    'serial.tools.list_ports',
    'tkinter',
    'tkinter.filedialog',
    'tkinter.messagebox',
    'PIL',
    'PIL._tkinter_finder',
]

# Optional icon (place a .ico named BattLab-PPK2.ico next to this spec)
_icon = 'BattLab-PPK2.ico' if os.path.exists('BattLab-PPK2.ico') else None

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=ctk_binaries + mpl_binaries,
    datas=ctk_datas + mpl_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'pytest',
        'tests',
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
    name='BattLab-PPK2',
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
    icon=_icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='BattLab-PPK2',
)
