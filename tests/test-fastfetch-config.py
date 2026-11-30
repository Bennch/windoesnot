#!/usr/bin/env python3
"""Plain `fastfetch` shows the WinDoesNot overview: the default config runs windoesnot-greeting --force (no logo, no key prefix) and the
config is created for new users by windoesnot-initialize (missing files only)."""
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
config = ROOT / 'desktop/defaults/config/fastfetch/config.jsonc'
data = json.loads(re.sub(r'(?m)^\s*//.*$', '', config.read_text()))
assert data['logo'] == {'type': 'none'} and data['display']['key'] == {'type': 'none'} and data['display']['separator'] == ''
assert data['modules'] == [{'type': 'command', 'text': 'windoesnot-greeting --force'}]
initialize = (ROOT / 'desktop/bin/windoesnot-initialize').read_text()
assert "missing_tree(source / 'desktop/defaults/config', config)" in initialize
assert 'cp -a desktop/config desktop/defaults' in (ROOT / 'packaging/PKGBUILD.in').read_text()

if shutil.which('fastfetch'):
    with tempfile.TemporaryDirectory(prefix='wdn-fastfetch-') as temp:
        bin_dir = Path(temp) / 'bin'; bin_dir.mkdir()
        stub = bin_dir / 'windoesnot-greeting'
        stub.write_text('#!/bin/sh\n[ "$1" = --force ] && printf "WDN-GREETING-LINE1\\nWDN-GREETING-LINE2\\n"\n')
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        env = {**os.environ, 'PATH': f'{bin_dir}{os.pathsep}{os.environ["PATH"]}'}
        out = subprocess.run(['fastfetch', '-c', str(config)], env=env, text=True, capture_output=True, timeout=20).stdout
        out = re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]', '', out)
        assert out.splitlines()[:2] == ['WDN-GREETING-LINE1', 'WDN-GREETING-LINE2'], out
        assert 'Command' not in out and 'CachyOS' not in out
print('PASS: plain fastfetch runs the WinDoesNot overview (no logo, no key prefix)')
