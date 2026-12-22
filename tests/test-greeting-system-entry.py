#!/usr/bin/env python3
"""The System entry of the start orb shows the WinDoesNot overview (windoesnot-greeting --force), not the stock fastfetch with the CachyOS
logo; --force ignores the new-terminal opt-out (the user asked for it), without it the opt-out still silences the greeting."""
import os
import pty
import re
import stat
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
shell = (ROOT / 'desktop/config/quickshell/default/shell.qml').read_text()
entry = shell[shell.index('// System (terminal with the WinDoesNot overview)'):shell.index('// Device Manager', shell.index('// System (terminal with the WinDoesNot overview)'))]
assert 'windoesnot-greeting --force' in entry and 'fastfetch;' not in entry and 'fastfetch ;' not in entry

with tempfile.TemporaryDirectory(prefix='wdn-greeting-') as temp:
    base = Path(temp)
    bin_dir = base / 'bin'; bin_dir.mkdir()
    stub = bin_dir / 'fastfetch'
    stub.write_text('#!/bin/sh\necho \'[{"type":"CPU","result":{"cpu":"Test CPU"}}]\'\n')
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    (base / '.config/windoesnot').mkdir(parents=True)
    (base / '.config/windoesnot/no-greeting').write_text('')          # the user turned the greeting off for new terminals
    env = {**os.environ, 'HOME': str(base), 'PATH': str(bin_dir) + os.pathsep + os.environ['PATH'], 'LANG': 'en_US.UTF-8'}

    def run(*args):
        """Run the greeting on a pseudo terminal (it prints nothing when stdout is no tty)."""
        master, slave = pty.openpty()
        process = subprocess.Popen(['python3', str(ROOT / 'desktop/bin/windoesnot-greeting'), *args], env=env, stdout=slave, stderr=slave)
        os.close(slave)
        chunks = []
        while True:
            try:
                data = os.read(master, 65536)
            except OSError:          # the child closed the terminal: EIO is the end of the output on Linux
                break
            if not data:
                break
            chunks.append(data)
        process.wait(timeout=20); os.close(master)
        return re.sub(r'\x1b\[[0-9;]*m', '', b''.join(chunks).decode(errors='replace'))

    assert run() == '', 'opt-out must silence the greeting in new terminals'
    forced = run('--force')
    assert ('Alles wie gewohnt' in forced or "Everything you're used to" in forced) and 'Test CPU' in forced, forced[:400]
print('PASS: the orb System entry shows the WinDoesNot overview; --force overrides the opt-out')
