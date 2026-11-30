#!/usr/bin/env python3
"""The QML snippets behind "show desktop" (button at the far right, power menu on the start orb) really start the script.
The orb entry built its Process from a snippet that imported only Quickshell.Io but called Quickshell.env("HOME"): a ReferenceError, the
script never ran and the entry did nothing (found 2026-11-30 in the shell log). The snippets run here exactly as written in shell.qml."""
import json
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'desktop/config/quickshell/default/shell.qml').read_text()
snippets = re.findall(r"createQmlObject\(\s*'((?:[^'\\]|\\.)*hide_windows\.sh(?:[^'\\]|\\.)*)'", source)
assert len(snippets) == 2, f'expected the strip button and the power menu entry, found {len(snippets)}'
for snippet in snippets:
    assert 'Quickshell.env' not in snippet or 'import Quickshell;' in snippet, snippet

with tempfile.TemporaryDirectory(prefix='wdn-show-desktop-trigger-') as temp:
    base = Path(temp)
    (base / '.config/hypr').mkdir(parents=True)
    marker = base / 'marker'
    script = base / '.config/hypr/hide_windows.sh'
    script.write_text(f'#!/bin/bash\necho run >> {marker}\n')
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    items = ''.join(f'    Component.onCompleted: {{ Qt.createQmlObject({json.dumps(s)}, root) }}\n' for s in snippets[:1])
    qml = 'import QtQuick\nimport Quickshell\nShellRoot {\n  Item { id: root\n' + items.replace('Component.onCompleted: {', 'Component.onCompleted: {', 1)
    # one object per snippet, in separate handlers
    qml = ('import QtQuick\nimport Quickshell\nShellRoot {\n  Item { id: root\n    Component.onCompleted: {\n'
           + ''.join(f'      try {{ Qt.createQmlObject({json.dumps(s)}, root) }} catch (e) {{ console.log("SNIPPET_ERROR " + e) }}\n' for s in snippets)
           + '    }\n  }\n  Timer { running: true; interval: 1500; onTriggered: Qt.quit() }\n}\n')
    (base / 'shell.qml').write_text(qml)
    runtime = base / 'runtime'; runtime.mkdir(mode=0o700)
    env = {**os.environ, 'HOME': str(base), 'XDG_RUNTIME_DIR': str(runtime), 'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software',
           'QT_QPA_PLATFORMTHEME': 'basic', 'WAYLAND_DISPLAY': '', 'DISPLAY': '', 'DBUS_SESSION_BUS_ADDRESS': ''}
    out = subprocess.run(['quickshell', '--no-color', '-p', str(base / 'shell.qml')], env=env, text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, timeout=30).stdout
    for bad in ('ReferenceError', 'SNIPPET_ERROR', 'TypeError'):
        assert bad not in out, bad + '\n' + out[-1500:]
    deadline = time.time() + 3
    while time.time() < deadline and not (marker.exists() and marker.read_text().count('run') >= 2):
        time.sleep(0.1)
    assert marker.exists() and marker.read_text().count('run') == 2, ('both snippets must start the script', out[-800:])
print('PASS: the show desktop button and the power menu entry both start hide_windows.sh')
