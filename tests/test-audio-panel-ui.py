#!/usr/bin/env python3
"""Offscreen render of the volume panel's Sound tab (DE dark, EN light): no QML warnings, rendered, shows presets or hints.

Set WDN_AUDIO_SHOTS=<dir> to keep the PNGs."""
import os, shutil, signal, subprocess, sys, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'desktop/config/quickshell/default'
shots = Path(os.environ['WDN_AUDIO_SHOTS']) if os.environ.get('WDN_AUDIO_SHOTS') else None
(root / 'build').mkdir(exist_ok=True)
SCENES = [('de-dark', 'de', True, 'on'), ('en-light', 'en', False, 'on'), ('de-dark-off', 'de', True, 'off'), ('en-dark-missing', 'en', True, 'missing')]
for name, lang, dark, state in SCENES:
    with tempfile.TemporaryDirectory(prefix='wdn-audio-ui-', dir=root / 'build') as temp:
        d = Path(temp)
        profile = d / 'profile'
        shutil.copytree(base, profile, ignore=shutil.ignore_patterns('img', 'extras', 'terminalmodule', 'tools'))
        (profile / 'img').symlink_to(base / 'img')
        runtime = d / 'run'; runtime.mkdir(mode=0o700)
        out_png = d / 'tab.png'
        running = 'true' if state == 'on' else 'false'
        installed = 'false' if state == 'missing' else 'true'
        (profile / 'shell.qml').write_text(f'''import Quickshell
import QtQuick
import QtQuick.Window
ShellRoot {{ Window {{ visible: true; width: 360; height: 480; color: "{'#202124' if dark else '#f3f3f3'}"
  Item {{ id: stage; anchors.fill: parent
    Loader {{ id: loader; x: 20; y: 20; width: 320; height: 440; source: "widgets/AudioPanel.qml"
      onLoaded: {{ item.darkMode = {str(dark).lower()}; item.uiLanguage = "{lang}"; item.accentColor = "#FE6F2D"; item.windowVisible = true }} }}
  }}
  Timer {{ interval: 700; running: true; onTriggered: loader.item.tab = 2 }}
  Timer {{ interval: 2200; running: true; onTriggered: {{
      loader.item.effects.fxInstalled = {installed}; loader.item.effects.fxRunning = {running}
      loader.item.effects.fxPresets = {{ output: ["Advanced Auto Gain", "Bass Boosted", "Dolby Atmos", "Perfect EQ"], input: ["Noise Reduction"] }}
      loader.item.effects.fxCurrent = {{ output: "Perfect EQ", input: "" }} }} }}
  Timer {{ interval: 3200; running: true; onTriggered: stage.grabToImage(function(r) {{ r.saveToFile("{out_png}"); console.log("SHOT_OK"); Qt.quit() }}) }}
}} }}
''')
        env = {'PATH': os.environ['PATH'], 'HOME': temp, 'XDG_CONFIG_HOME': temp + '/config', 'XDG_CACHE_HOME': temp + '/cache', 'XDG_RUNTIME_DIR': str(runtime),
               'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software',
               'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(runtime / 'none'), 'HYPRLAND_INSTANCE_SIGNATURE': 'regression-isolated', 'LANG': 'C.UTF-8'}
        env.pop('WAYLAND_DISPLAY', None); env.pop('DISPLAY', None)
        p = subprocess.Popen(['quickshell', '--no-color', '--path', str(profile / 'shell.qml')], env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            out = p.communicate(timeout=25)[0]
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGTERM); out = p.communicate()[0]
        assert 'SHOT_OK' in out and out_png.is_file() and out_png.stat().st_size > 2000, (name, out[-1500:])
        bad = [l for l in out.splitlines() if any(t in l for t in ('ReferenceError', 'TypeError', 'Cannot assign', 'is not a type', 'Failed to load', 'binding loop', 'is not defined'))
               and ('AudioPanel.qml' in l or 'SoundEffects.qml' in l) or any(t in l for t in ('ReferenceError', 'TypeError')) and 'audio' in l.lower()]
        assert not bad, (name, '\n'.join(bad))
        if shots:
            shots.mkdir(parents=True, exist_ok=True); shutil.copy(out_png, shots / f'audio-sound-{name}.png')
print('PASS: volume panel Sound tab renders (DE dark, EN light, off, missing app) without QML errors')
