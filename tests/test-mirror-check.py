#!/usr/bin/env python3
"""A mirror with a bad database signature must not stay ahead of the good ones."""
import importlib.util
from pathlib import Path
import tempfile

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('mirror_check', root / 'desktop/lib/windoesnot/mirror_check.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

LIST = '## head\nServer = https://stale/$arch_v3/$repo\nServer = https://good/$arch_v3/$repo\nServer = https://other/$arch_v3/$repo\n'
with tempfile.TemporaryDirectory() as work:
    path = Path(work) / 'list'
    path.write_text(LIST)
    asked = []
    def check(server, repo, arch):
        asked.append(server)
        return 'good' in server
    assert module.clean(path, 'cachyos-v3', 'x86_64_v3', check) == 1
    lines = path.read_text().split('\n')
    assert lines[1].startswith(module.MARK) and lines[2] == 'Server = https://good/$arch_v3/$repo'
    assert len(asked) == 2, 'stops at the first good server'
    # Offline: nothing verifies, nothing changes.
    path.write_text(LIST)
    assert module.clean(path, 'cachyos-v3', 'x86_64_v3', lambda *a: False) == 0 and path.read_text() == LIST
    # Healthy list stays byte for byte.
    assert module.clean(path, 'cachyos-v3', 'x86_64_v3', lambda *a: True) == 0 and path.read_text() == LIST
print('PASS mirror-check')
