# -*- mode: python ; coding: utf-8 -*-
import sys
import os
import glob

# Detecta o caminho do torch
import torch
torch_dir = os.path.dirname(torch.__file__)

block_cipher = None

# Coleta TODAS as DLLs do torch manualmente
torch_binaries = []
torch_lib_path = os.path.join(torch_dir, 'lib')
if os.path.exists(torch_lib_path):
    for dll in glob.glob(os.path.join(torch_lib_path, '*.dll')):
        torch_binaries.append((dll, 'torch/lib'))

# Tenta incluir DLLs do sistema
system_dlls = []
system32 = 'C:\\Windows\\System32'
required_dlls = [
    'msvcp140.dll',
    'vcruntime140.dll', 
    'vcruntime140_1.dll',
    'msvcp140_1.dll',
    'msvcp140_2.dll',
    'concrt140.dll',
]

for dll in required_dlls:
    dll_path = os.path.join(system32, dll)
    if os.path.exists(dll_path):
        system_dlls.append((dll_path, '.'))

a = Analysis(
    ['IPXCopilot.py'],
    pathex=[],
    binaries=torch_binaries + system_dlls,
    datas=[
        ('templates', 'templates'),
        ('static', 'static'),
    ],
    hiddenimports=[
        'torch',
        'torch._C',
        'torch.nn',
        'torch.nn.functional',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tensorboard', 'torch.distributed'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='IPXCopilot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # DESABILITEI UPX - pode causar problemas com DLLs
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['D:\\IPXCopilot4\\templates\\icon.ico'],
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,  # DESABILITEI UPX aqui também
    upx_exclude=[],
    name='IPXCopilot',
)