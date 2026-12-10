#!/usr/bin/env python3
"""Exercise the patched Calamares fallback branch on a synthetic ESP."""
import ast
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('patch_bootloader', root / 'tools/patch-calamares-bootloader.py')
patcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patcher)
with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / 'main.py'
    source.write_bytes((root / 'upstream/cachyos-calamares/src/modules/bootloader/main.py').read_bytes())
    assert patcher.patch(source)
    assert not patcher.patch(source)
    tree = ast.parse(source.read_text())
    branch = next(node for node in ast.walk(tree) if isinstance(node, ast.If)
                  and isinstance(node.test, ast.Call) and isinstance(node.test.func, ast.Attribute)
                  and node.test.func.attr == 'lexists' and node.test.args[0].id == 'efi_file_target')
    code = compile(ast.fix_missing_locations(ast.Module(body=[branch], type_ignores=[])), str(source), 'exec')
    esp = Path(tmp) / 'EFI/BOOT'
    esp.mkdir(parents=True)
    fallback = esp / 'BOOTX64.EFI'
    candidate = Path(tmp) / 'grubx64.efi'
    candidate.write_bytes(b'WinDoesNot GRUB')
    logs = []
    context = {'os': os, 'shutil': shutil, 'efi_file_source': str(candidate), 'efi_file_target': str(fallback),
               'libcalamares': SimpleNamespace(utils=SimpleNamespace(debug=logs.append))}
    fallback.write_bytes(b'foreign shim')
    exec(code, context)
    assert fallback.read_bytes() == b'foreign shim'
    assert any('preserving' in line for line in logs)
    fallback.unlink()
    exec(code, context)
    assert fallback.read_bytes() == b'WinDoesNot GRUB'
    fallback.unlink()
    fallback.symlink_to('absent.efi')
    exec(code, context)
    assert fallback.is_symlink() and not (esp / 'absent.efi').exists()
print('PASS EFI fallback preservation')
