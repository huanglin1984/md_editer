# build.spec
# -*- mode: python ; coding: utf-8 -*-
import sys, os, glob
CONDA_ROOT = r"D:\software\miniforge3"
LIBFFI_CANDIDATES = glob.glob(os.path.join(CONDA_ROOT, 'Library', 'bin', '*.dll')) \
                 + glob.glob(os.path.join(CONDA_ROOT, 'bin', '*.dll'))
binaries = []
for dll in LIBFFI_CANDIDATES:
    binaries.append((dll, '.'))

a = Analysis(
    ['main.py'],
    binaries=binaries,
    pathex=[os.path.join(CONDA_ROOT, 'Library', 'bin'),
            os.path.join(CONDA_ROOT, 'Lib', 'site-packages')],
    datas=[],
    hiddenimports=[],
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
    name='MD_editer',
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
    name='MD_editer',
)
