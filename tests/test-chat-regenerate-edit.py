#!/usr/bin/env python3
"""AI chat end to end against a fake Ollama server (offscreen): send, regenerate, edit-and-resend, and a 300 KB conversation and the system prompt
that is saved and sent (it travels through stdin, a single argument would have been too big)."""
import http.server, json, os, shutil, signal, subprocess, tempfile, threading
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'desktop/config/quickshell/default'
(root / 'build').mkdir(exist_ok=True)
requests = []
raw_requests = []

class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({'models': [{'name': 'fake', 'size': 1, 'details': {'family': 'x'}}]}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
        raw_requests.append(data)
        requests.append([m.get('content', '')[:40] for m in data.get('messages', [])] + [len(json.dumps(data))])
        self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
        n = len(requests)
        for part in (f'Antwort {n}', ' fertig'):
            self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': part}, 'done': False}) + '\n').encode()); self.wfile.flush()
        self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True}) + '\n').encode()); self.wfile.flush()

server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fake)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

with tempfile.TemporaryDirectory(prefix='wdn-chat-e2e-', dir=root / 'build') as temp:
    d = Path(temp); profile = d / 'profile'
    shutil.copytree(base, profile, ignore=shutil.ignore_patterns('img', 'extras', 'terminalmodule', 'tools'))
    (profile / 'img').symlink_to(base / 'img')
    runtime = d / 'run'; runtime.mkdir(mode=0o700)
    big = 'x' * 300000
    (d / 'notiz.txt').write_text('Geheimzahl 4711\n')
    import base64
    (d / 'bild.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='))
    (d / 'programm.bin').write_bytes(b'\x00\x01\x02binary')
    cfg = d / '.config/quickshell/copilot'; cfg.mkdir(parents=True)
    (cfg / 'config.json').write_text(json.dumps({'ollamaUrls': [f'http://127.0.0.1:{port}'], 'openclawUrls': [], 'systemPrompt': 'Antworte kurz.'}))
    (profile / 'shell.qml').write_text('''import Quickshell
import QtQuick
import QtQuick.Window
ShellRoot { Window { id: win; visible: true; width: 900; height: 640; color: "#202124"
  Loader { id: l; anchors.fill: parent; source: "widgets/CopilotPanel.qml"
    onLoaded: { item.activeProvider = "ollama"; item.activeModel = "fake" } }
  function texts() { var o = []; for (var i = 0; i < l.item.currentMessages.length; i++) o.push(l.item.currentMessages[i].role[0] + ":" + l.item.currentMessages[i].content); return o.join("|") }
  Timer { interval: 1500; running: true; onTriggered: l.item.sendMessage("Hallo") }
  Timer { interval: 4500; running: true; onTriggered: { console.log("A=" + win.texts()); l.item.regenerate() } }
  Timer { interval: 7500; running: true; onTriggered: { console.log("B=" + win.texts()); l.item.sendMessage("Zweite Frage") } }
  Timer { interval: 10500; running: true; onTriggered: { console.log("C=" + win.texts()); l.item.beginEdit(0); console.log("EDIT=" + l.item._editIndex); l.item.sendMessage("Hallo geändert") } }
  Timer { interval: 13500; running: true; onTriggered: { console.log("D=" + win.texts()); var h = []; var w = "lorem ipsum dolor sit amet consectetur "; for (var i = 0; i < 120; i++) { h.push({ role: i % 2 ? "assistant" : "user", content: w.repeat(70), ts: 1 }) } l.item.currentMessages = h; console.log("HISTORY=" + JSON.stringify(h).length); l.item.sendMessage("Letzte Frage") } }
  Timer { interval: 19000; running: true; onTriggered: {
      var it = l.item
      var id = it.activeSessionId
      it.renameSession(id, "  Mein   Test-Chat ")
      console.log("RENAMED=" + it.sessions.filter(function(x) { return x.id === id })[0].title)
      it.sessionQuery = "test"; console.log("SEARCH1=" + it.filteredSessions.length)
      it.sessionQuery = "gibtsnicht"; console.log("SEARCH2=" + it.filteredSessions.length)
      it.sessionQuery = ""
  } }
  Timer { interval: 20500; running: true; onTriggered: l.item.exportSession(l.item.activeSessionId) }
  Timer { interval: 22500; running: true; onTriggered: { console.log("TOAST=" + l.item.toastMessage) } }
  Timer { interval: 24000; running: true; onTriggered: l.item.addAttachmentPaths(["file://''' + str(d) + '''/notiz.txt", "file://''' + str(d) + '''/bild.png", "file://''' + str(d) + '''/programm.bin"]) }
  Timer { interval: 26500; running: true; onTriggered: { console.log("ATT=" + l.item.attachments.map(function(a) { return a.name + ":" + a.kind }).join(",") + "|" + l.item.toastMessage.replace(/\\n/g, " / ")); l.item.sendMessage("Was steht drin?") } }
  Timer { interval: 29500; running: true; onTriggered: { var m = l.item.currentMessages; console.log("AFTER=" + m[m.length - 2].files.length + ":" + l.item.attachments.length); l.item.regenerate() } }
  Timer { interval: 32500; running: true; onTriggered: { console.log("E=" + l.item.currentMessages.length + ":" + (l.item.currentMessages[l.item.currentMessages.length - 1].content.indexOf("Antwort") === 0)); Qt.quit() } }
} }
''')
    env = {'PATH': os.environ['PATH'], 'HOME': temp, 'XDG_CONFIG_HOME': temp + '/.config', 'XDG_CACHE_HOME': temp + '/cache', 'XDG_RUNTIME_DIR': str(runtime),
           'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(runtime / 'none'),
           'HYPRLAND_INSTANCE_SIGNATURE': 'regression-isolated', 'LANG': 'C.UTF-8', 'no_proxy': '127.0.0.1'}
    p = subprocess.Popen(['quickshell', '--no-color', '--path', str(profile / 'shell.qml')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out = p.communicate(timeout=70)[0]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM); out = p.communicate()[0]
    got = {l.split('=', 1)[0].strip().split()[-1]: l.split('=', 1)[1] for l in out.splitlines() if l.strip().split(' ')[-1][:2] in ('A=', 'B=', 'C=', 'D=', 'E=') or '=' in l.split(' ')[-1][:6]}
    lines = {k: v for k, v in ((l.split('qml: ', 1)[1].split('=', 1)) for l in out.splitlines() if 'qml: ' in l and '=' in l.split('qml: ', 1)[1][:8])}
    assert lines.get('A') == 'u:Hallo|a:Antwort 1 fertig', (lines, out[-1500:])
    assert lines.get('B') == 'u:Hallo|a:Antwort 2 fertig', lines            # same question asked again, old answer replaced
    assert lines.get('C') == 'u:Hallo|a:Antwort 2 fertig|u:Zweite Frage|a:Antwort 3 fertig', lines
    assert lines.get('EDIT') == '0', lines
    assert lines.get('D') == 'u:Hallo geändert|a:Antwort 4 fertig', lines   # edited message replaced itself and everything after it
    assert lines.get('RENAMED') == 'Mein Test-Chat' and lines.get('SEARCH1') == '1' and lines.get('SEARCH2') == '0', lines
    exported = list(Path(temp).rglob('Mein Test-Chat - *.md'))
    text = exported[0].read_text() if exported else ''
    assert text.startswith('# Mein Test-Chat') and 'Letzte Frage' in text and 'lorem ipsum' in text and '## ' in text, (lines, text[:200])
    assert lines.get('TOAST', '').startswith('Saved:') or lines.get('TOAST', '').startswith('Gespeichert:'), lines
    renamed = [f for f in Path(temp).rglob('chats/*.json') if json.loads(f.read_text()).get('title') == 'Mein Test-Chat']
    assert renamed, 'rename not written to the chat file'
    assert lines.get('ATT', '').startswith('notiz.txt:text,bild.png:image|') and 'programm.bin' in lines.get('ATT', ''), lines
    assert lines.get('AFTER') == '2:0', lines                                  # files stored with the message, pending list emptied
    with_files = [r for r in raw_requests if r['messages'] and 'Was steht drin?' in r['messages'][-1]['content']]
    assert len(with_files) == 2, 'sent once, regenerate sent again with the files'
    last = with_files[0]['messages'][-1]
    assert 'Geheimzahl 4711' in last['content'] and len(last.get('images', [])) == 1, last      # text inlined, image alongside (Ollama format)
    assert with_files[1]['messages'][-1].get('images'), 'regenerate dropped the image'
    assert lines.get('E', '').startswith('124:true'), (lines, out[-1200:])                   # the 300 KB message was sent and answered
    assert requests[0][:2] == ['Antworte kurz.', 'Hallo'] and len(requests[0]) == 3, requests     # the system prompt goes first
    assert requests[1][:2] == ['Antworte kurz.', 'Hallo'] and len(requests[1]) == 3, requests     # regenerate sent only the question
    assert requests[-1][-1] > 300000, requests[-1]
    saved = list((d / '.config/quickshell/copilot/chats').glob('*.json')) if (d / '.config/quickshell/copilot/chats').is_dir() else list(Path(temp).rglob('chats/*.json'))
    assert saved and any(len(f.read_text()) > 300000 for f in saved), [f.stat().st_size for f in saved]   # the long chat was saved
server.shutdown()
print('PASS: chat send, regenerate, edit and resend, system prompt first, 300 KB conversation sent and saved')
