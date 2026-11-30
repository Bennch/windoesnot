#!/usr/bin/env python3
"""Every top-level QML file of the shell compiles as a component: a renamed property that kept an old change handler, a missing
import or a typo in a type name made `Settings` unavailable and the whole shell failed to start (27.11.2026). Compiling is enough,
nothing is instantiated, so no compositor is needed."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'desktop/config/quickshell/default'
SKIP = {'shell.qml'}                      # needs a PanelWindow backend; its children are compiled one by one below
files = [p.relative_to(BASE).as_posix() for p in sorted(BASE.glob('*.qml')) if p.name not in SKIP]
files += [p.relative_to(BASE).as_posix() for p in sorted((BASE / 'settings').glob('*.qml')) if not p.name.startswith('.')]
files += [p.relative_to(BASE).as_posix() for p in sorted((BASE / 'widgets').glob('*.qml')) if not p.name.startswith('.')]
with tempfile.TemporaryDirectory(prefix='wdn-qmlcompile-', dir=ROOT / 'build') as t:
    d = Path(t)
    profile = d / 'profile'
    shutil.copytree(BASE, profile, ignore=shutil.ignore_patterns('img', 'extras', 'terminalmodule', 'tools'))
    (profile / 'img').symlink_to(BASE / 'img')
    run = d / 'run'; run.mkdir(mode=0o700)
    names = ',\n'.join('"%s"' % f for f in files)
    (profile / 'shell.qml').write_text('''import Quickshell
import QtQuick
ShellRoot {
    Item {
        Component.onCompleted: {
            var files = [%s]
            var bad = 0
            for (var i = 0; i < files.length; i++) {
                var c = Qt.createComponent(files[i])
                if (c.status === Component.Error) { bad++; console.log("COMPILE_ERROR " + files[i] + ": " + c.errorString()) }
            }
            console.log("COMPILE_DONE " + files.length + " bad=" + bad)
            Qt.exit(bad ? 3 : 0)
        }
    }
}
''' % names)
    env = {**os.environ, 'HOME': str(d), 'XDG_CONFIG_HOME': str(d / '.config'), 'XDG_CACHE_HOME': str(d / '.cache'),
           'XDG_RUNTIME_DIR': str(run), 'QT_QPA_PLATFORM': 'offscreen', 'QT_QPA_PLATFORMTHEME': ''}
    env.pop('WAYLAND_DISPLAY', None); env.pop('DISPLAY', None)
    p = subprocess.Popen(['quickshell', '--no-color', '--path', str(profile / 'shell.qml')], env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, start_new_session=True)
    # Qt.exit() has no receiver without a window, so read the output until the shell reports and then end it.
    import time
    lines, deadline = [], time.time() + 60
    while time.time() < deadline:
        line = p.stdout.readline()
        if not line:
            break
        lines.append(line)
        if 'COMPILE_DONE' in line:
            break
    os.killpg(p.pid, signal.SIGTERM)
    p.wait(timeout=10)
    out = ''.join(lines)
    # Windows (PanelWindow) cannot be created without a layer-shell compositor; that is the only message tolerated here.
    errors = [line for line in out.splitlines() if 'COMPILE_ERROR' in line and 'No PanelWindow backend loaded' not in line
              and 'module "LocalTerminal" is not installed' not in line]   # native terminal module: only the built image has it
    assert 'COMPILE_DONE' in out, out
    assert not errors, '\n'.join(errors)
print('PASS: %d QML files of the shell compile' % len(files))
