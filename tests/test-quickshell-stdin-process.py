#!/usr/bin/env python3
"""Quickshell Process with stdin (the pattern the chat uses for long conversations): 300 KB goes through, and a second run works too."""
import os, signal, subprocess, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
(root / 'build').mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix='wdn-stdin-', dir=root / 'build') as t:
    d = Path(t); rt = d / 'run'; rt.mkdir(mode=0o700)
    (d / 'shell.qml').write_text('''import Quickshell
import Quickshell.Io
import QtQuick
import QtQuick.Window
ShellRoot { Window { id: win; visible: true; width: 100; height: 100
  property int runs: 0
  Process { id: p
    command: ["python3", "-c", "import sys; d = sys.stdin.read(); print(len(d))"]
    stdinEnabled: true
    stdout: StdioCollector { onStreamFinished: { console.log("GOT=" + text.trim()) } }
    onStarted: { write("x".repeat(300000 + win.runs)); stdinEnabled = false }
    onExited: { stdinEnabled = true; win.runs++; if (win.runs === 1) restart.start(); else Qt.quit() }
  }
  Timer { id: restart; interval: 200; onTriggered: p.running = true }
  Timer { interval: 300; running: true; onTriggered: p.running = true }
  Timer { interval: 8000; running: true; onTriggered: { console.log("TIMEOUT"); Qt.quit() } }
} }
''')
    env = {'PATH': os.environ['PATH'], 'HOME': t, 'XDG_RUNTIME_DIR': str(rt), 'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software',
           'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(rt / 'n'), 'HYPRLAND_INSTANCE_SIGNATURE': 'x', 'LANG': 'C.UTF-8'}
    p = subprocess.Popen(['quickshell', '--no-color', '--path', str(d / 'shell.qml')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out = p.communicate(timeout=20)[0]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM); out = p.communicate()[0]
    assert 'GOT=300000' in out and 'GOT=300001' in out and 'TIMEOUT' not in out, out[-800:]
print('PASS: quickshell Process stdin carries 300 KB and works on a second run')
