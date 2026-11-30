#!/usr/bin/env python3
"""`windoesnot-nearby share FILE...` (desktop menu: Send to > share with a nearby device) must put the files into the panel.
The IPC command line mangled the JSON array it used to send (brackets stripped, quotes left), so the panel opened empty."""
import importlib.machinery
import importlib.util
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('nearby_cli', str(ROOT / 'desktop/bin/windoesnot-nearby'))
spec = importlib.util.spec_from_loader('nearby_cli', loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)

with tempfile.TemporaryDirectory(prefix='wdn-nearby-share-') as tmp:
    one, two = Path(tmp) / 'ein bild.png', Path(tmp) / 'zwei.txt'
    one.write_text('1'); two.write_text('2')
    calls = []
    class Done:
        returncode = 0
    with patch.object(module.subprocess, 'run', lambda command, **kw: calls.append(command) or Done()), patch.object(sys, 'argv', ['x', 'share', str(one), str(two)]):
        assert module.main() == 0
    command = calls[0]
    assert command[-3:-1] == ['call', 'windoesnot-nearby'] or command[-2] == 'share', command
    assert command[-1] == f'{one.resolve()}\n{two.resolve()}', command[-1]   # one path per line, no JSON, no quotes
    assert '[' not in command[-1] and '"' not in command[-1]

# The shell handler cleans whatever arrives: lines, a single path, a JSON array, quoted entries.
qml = (ROOT / 'desktop/config/quickshell/default/shell.qml').read_text()
handler = qml[qml.index('target: "windoesnot-nearby"'):qml.index('FloatingWindow {', qml.index('target: "windoesnot-nearby"'))]
assert 'files.split("\\n")' in handler and r'replace(/^"(.*)"$/, "$1")' in handler and '.filter(v => v.length > 0)' in handler
print('PASS: the share command sends one path per line and the shell handler cleans the paths')
