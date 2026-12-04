#!/usr/bin/env python3
"""API keys of the AI chat must not be on any command line (visible to every user through ps): the panel passes them in the
environment and hands curl its headers in a private config file. Runs the panel's own helper snippet against a local server."""
import http.server, os, stat, subprocess, threading
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'desktop/config/quickshell/default'
src = (base / 'widgets/CopilotPanel.qml').read_text() + ''.join(p.read_text() for p in sorted((base / 'widgets/chat_scripts').glob('*.py')))

# 1. no script of the panel gets a key as a command-line argument any more
for bad in ('sys.argv[3]\\n" +\n            "url', 'api_key = sys.argv[4]', 'api_key  = sys.argv[2]', "provider, model, api_key = sys.argv[1:4]",
            "cmd += ['-H', header]", "copilotPanel._chatApiKey,\n            copilotPanel._chatUrl", "copilotPanel._testApiHeader,\n"):
    assert bad not in src, bad

# 2. the helper (chat_scripts/curl_cfg.py, shared by the scripts) writes a private file that curl understands, including quotes and backslashes in a value
code = (base / 'widgets/chat_scripts/curl_cfg.py').read_text()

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
