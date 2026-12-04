# -*- mode: python ; coding: utf-8 -*-


from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs
PK = ('ctranslate2', 'av', 'onnxruntime', 'tokenizers')
a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=sum((collect_dynamic_libs(x) for x in PK), []),
    datas=collect_data_files('faster_whisper'),
    hiddenimports=['demo', 'qrcode', 'media_worker', 'faster_whisper', 'ctranslate2', 'av', 'onnxruntime', 'tokenizers', 'pypdf', 'PIL'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
import os
nested = {os.path.basename(b[0]) for b in a.binaries if os.path.dirname(b[0])}
big = ('ctranslate2', 'av', 'onnxruntime')
a.binaries = [b for b in a.binaries if os.path.dirname(b[0]) or os.path.basename(b[0]) not in nested or b[0].lower().startswith(('python', 'vcruntime', 'msvcp', 'qt', 'pyside', 'shiboken'))]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TGAgentManager',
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
    icon=['icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='TGAgentManager',
)
