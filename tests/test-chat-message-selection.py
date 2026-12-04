#!/usr/bin/env python3
"""Chat message view (offscreen): markdown renders, a selection runs across paragraphs/lists, only one block holds a selection,
the view reports exactly the marked text (the context menu copies that, not the whole message).

Set WDN_CHAT_SHOTS=<dir> to keep the PNG."""
import os, shutil, signal, subprocess, sys, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'desktop/config/quickshell/default'
shots = Path(os.environ['WDN_CHAT_SHOTS']) if os.environ.get('WDN_CHAT_SHOTS') else None
(root / 'build').mkdir(exist_ok=True)
MESSAGE = ("# Titel\\n\\nErster Absatz mit **fett** und `code`.\\n\\nZweiter Absatz.\\n\\n- Punkt eins\\n- Punkt zwei\\n\\n"
           "```python\\nprint('hallo')\\n```\\n\\nSchluss nach dem Code.")
with tempfile.TemporaryDirectory(prefix='wdn-chat-', dir=root / 'build') as temp:
    d = Path(temp); profile = d / 'profile'
    shutil.copytree(base, profile, ignore=shutil.ignore_patterns('img', 'extras', 'terminalmodule', 'tools'))
    (profile / 'img').symlink_to(base / 'img')
    runtime = d / 'run'; runtime.mkdir(mode=0o700)
    png = d / 'chat.png'
    (profile / 'shell.qml').write_text('''import Quickshell
import QtQuick
import QtQuick.Window
ShellRoot { Window { id: win; visible: true; width: 460; height: 420; color: "#202124"
  Item { id: stage; anchors.fill: parent
    Rectangle { anchors.fill: parent; color: "#202124" }
    Loader { id: loader; x: 20; y: 20; width: 420; source: "widgets/ChatMessageView.qml"
      onLoaded: { item.messageText = "''' + MESSAGE + '''"; item.darkMode = true } }
  }
  function edits(item, out) { for (var i = 0; i < item.children.length; i++) { var c = item.children[i]; if (c.selectedText !== undefined && c.selectAll !== undefined && c.readOnly === true) out.push(c); win.edits(c, out) } return out }
  Timer { interval: 1200; running: true; onTriggered: {
      var v = loader.item, e = win.edits(v, [])
      console.log("EDITS=" + e.length)
      e[0].selectAll()
      var all = v.selectedText
      console.log("CROSS=" + (all.indexOf("Erster Absatz") >= 0 && all.indexOf("Zweiter Absatz") >= 0 && all.indexOf("Punkt zwei") >= 0 ? "ok" : "bad:" + all))
      console.log("CLEANTEXT=" + (all.indexOf("\u00a0") < 0 && all.indexOf("\u2029") < 0 ? "ok" : "bad"))
      e[e.length - 1].select(0, 6)
      console.log("ONE=" + (e[0].selectedText === "" && v.selectedText === e[e.length - 1].selectedText && v.selectedText.length === 6 ? "ok" : "bad:" + e[0].selectedText.length + "/" + v.selectedText))
      e[e.length - 1].deselect()
      console.log("CLEAR=" + (v.selectedText === "" ? "ok" : "bad"))
      e[0].select(0, 5)
  } }
  Timer { interval: 2000; running: true; onTriggered: stage.grabToImage(function(r) { r.saveToFile("''' + str(png) + '''"); console.log("SHOT_OK"); Qt.quit() }) }
} }
''')
    env = {'PATH': os.environ['PATH'], 'HOME': temp, 'XDG_CONFIG_HOME': temp + '/config', 'XDG_CACHE_HOME': temp + '/cache', 'XDG_RUNTIME_DIR': str(runtime),
           'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(runtime / 'none'),
           'HYPRLAND_INSTANCE_SIGNATURE': 'regression-isolated', 'LANG': 'C.UTF-8'}
    p = subprocess.Popen(['quickshell', '--no-color', '--path', str(profile / 'shell.qml')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out = p.communicate(timeout=25)[0]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM); out = p.communicate()[0]
    assert 'SHOT_OK' in out and png.is_file() and png.stat().st_size > 2000, out[-1500:]
    for key in ('CROSS=ok', 'CLEANTEXT=ok', 'ONE=ok', 'CLEAR=ok'):
        assert key in out, (key, [l for l in out.splitlines() if any(t in l for t in ('CROSS', 'ONE', 'CLEAR', 'EDITS', 'Error', 'CLEANTEXT'))])
    bad = [l for l in out.splitlines() if 'ChatMessageView.qml' in l and any(t in l for t in ('ReferenceError', 'TypeError', 'is not a type', 'Cannot assign'))]
    assert not bad, bad
    if shots:
        shots.mkdir(parents=True, exist_ok=True); shutil.copy(png, shots / 'chat-message.png')
print('PASS: chat message view (markdown, selection across paragraphs, one mark at a time, reported text)')
