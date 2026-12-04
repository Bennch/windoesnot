#!/usr/bin/env python3
"""API keys of the AI chat must not be on any command line (visible to every user through ps): the panel passes them in the
environment and hands curl its headers in a private config file. Runs the panel's own helper snippet against a local server."""
import base64, http.server, json, os, shutil, signal, stat, subprocess, tempfile, threading
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'desktop/config/quickshell/default'
src = (base / 'widgets/CopilotPanel.qml').read_text()

# 1. no script of the panel gets a key as a command-line argument any more
for bad in ('sys.argv[3]\\n" +\n            "url', 'api_key = sys.argv[4]', 'api_key  = sys.argv[2]', "provider, model, api_key = sys.argv[1:4]",
            "cmd += ['-H', header]", "copilotPanel._chatApiKey,\n            copilotPanel._chatUrl", "copilotPanel._testApiHeader,\n"):
    assert bad not in src, bad

# 2. the helper writes a private file that curl understands, including quotes and backslashes in a value
(root / 'build').mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix='wdn-key-', dir=root / 'build') as temp:
    d = Path(temp); profile = d / 'profile'
    shutil.copytree(base, profile, ignore=shutil.ignore_patterns('img', 'extras', 'terminalmodule', 'tools'))
    (profile / 'img').symlink_to(base / 'img'); runtime = d / 'run'; runtime.mkdir(mode=0o700)
    (profile / 'shell.qml').write_text('''import Quickshell
import QtQuick
import QtQuick.Window
ShellRoot { Window { visible: true; width: 400; height: 300
  Loader { id: l; anchors.fill: parent; source: "widgets/CopilotPanel.qml" }
  Timer { interval: 1500; running: true; onTriggered: { console.log("SNIPPET=" + Qt.btoa(l.item._curlCfgPy)); Qt.quit() } } } }
''')
    env = {'PATH': os.environ['PATH'], 'HOME': temp, 'XDG_CONFIG_HOME': temp + '/.config', 'XDG_RUNTIME_DIR': str(runtime), 'QT_QPA_PLATFORM': 'offscreen',
           'QT_QUICK_BACKEND': 'software', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(runtime / 'none'), 'HYPRLAND_INSTANCE_SIGNATURE': 'x', 'LANG': 'C.UTF-8'}
    p = subprocess.Popen(['quickshell', '--no-color', '--path', str(profile / 'shell.qml')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out = p.communicate(timeout=25)[0]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM); out = p.communicate()[0]
    line = [l for l in out.splitlines() if 'SNIPPET=' in l]
    assert line, out[-800:]
    code = base64.b64decode(line[0].split('SNIPPET=', 1)[1]).decode()

seen = {}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        seen['auth'] = self.headers.get('Authorization'); seen['x'] = self.headers.get('x-api-key')
        self.send_response(200); self.end_headers(); self.wfile.write(b'ok')
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ns = {}
exec(code, ns)
secret = 'sk-test"quote\\back'
cfg = ns['curl_cfg']([f'Authorization: Bearer {secret}', 'x-api-key: abc'])
assert stat.S_IMODE(os.stat(cfg).st_mode) == 0o600, oct(os.stat(cfg).st_mode)
r = subprocess.run(['curl', '-s', '--noproxy', '*', '-K', cfg, f'http://127.0.0.1:{srv.server_address[1]}/'], capture_output=True, text=True, timeout=10)
os.unlink(cfg); srv.shutdown()
assert r.stdout == 'ok', r
assert seen == {'auth': f'Bearer {secret}', 'x': 'abc'}, seen
print('PASS: API keys stay out of command lines (environment + private curl config, odd characters survive)')
