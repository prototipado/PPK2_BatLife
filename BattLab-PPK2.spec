# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_all

# Collect customtkinter package data/binaries (themes, assets)
ctk_datas, ctk_binaries, ctk_hiddenimports = collect_all('customtkinter')

# Collect matplotlib backends/data needed for TkAgg embedding
mpl_datas, mpl_binaries, mpl_hiddenimports = collect_all('matplotlib')

hiddenimports = []
hiddenimports += ctk_hiddenimports
hiddenimports += mpl_hiddenimports
hiddenimports += [
    '_tkinter',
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

# This Windows Python installation has Tcl/Tk scripts but its Tcl library
# probe cannot resolve the library path. Keep tkinter discoverable and bundle
# the scripts directly so the frozen GUI remains self-contained.
_tcl_root = os.path.join(sys.base_prefix, 'tcl')
_tk_datas = []
for _dirname, _target in [('tcl8.6', '_tcl_data'), ('tk8.6', '_tk_data')]:
    _source = os.path.join(_tcl_root, _dirname)
    if os.path.isdir(_source):
        for _root, _dirs, _files in os.walk(_source):
            _relative = os.path.relpath(_root, _source)
            _destination = _target if _relative == '.' else os.path.join(_target, _relative)
            for _name in _files:
                _tk_datas.append((os.path.join(_root, _name), _destination))

_icon = next(
    (name for name in ('battlab_battery_analytics.ico', 'BattLab-PPK2.ico') if os.path.exists(name)),
    None,
)
_extra_datas = [(_icon, '.')] if _icon else []

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=ctk_binaries + mpl_binaries,
    datas=ctk_datas + mpl_datas + _tk_datas + _extra_datas,
    hiddenimports=hiddenimports,
    hookspath=['pyinstaller_hooks'],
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
