#!/usr/bin/env python3
"""Things dragged out of a browser: an image is downloaded and saved, a link becomes a launcher, image data is saved as PNG.
Nothing from the address may reach a shell."""
import http.server
import importlib.util
import os
import tempfile
import threading
import zlib
import struct
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
temp = tempfile.TemporaryDirectory(prefix='wdn-browser-drop-')
with patch.dict(os.environ, HOME=temp.name):
    spec = importlib.util.spec_from_file_location('hyprdesk_browser_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
    hd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hd)
hd.DROP_CACHE = Path(temp.name) / 'drops'

# ---- which texts are web addresses ----
assert hd.web_url('https://example.org/a?b=1#c') == 'https://example.org/a?b=1#c'
assert hd.web_url('  http://example.org/x\n') == 'http://example.org/x'
for bad in ('', 'file:///etc/passwd', 'javascript:alert(1)', 'data:text/html,x', 'hello world', 'http://', 'http://a b/', 'ftp:/x', 'x' * 3000,
            'https://example.org/\nrm -rf', 'text'):
    assert hd.web_url(bad) is None, bad

# ---- the launcher made for a link ----
url = 'https://www.example.org/path/a%20b?q="x"&r=$(id)`id`;\\n#f'
text = hd.link_entry_text(url, hd.link_title(url))
assert hd.link_title(url) == 'example.org'
lines = dict(l.split('=', 1) for l in text.strip().splitlines() if '=' in l)
assert lines['Type'] == 'Application' and lines['Name'] == 'example.org'
exec_line = lines['Exec']
assert exec_line.startswith('xdg-open "') and exec_line.endswith('"')
inner = exec_line[len('xdg-open "'):-1]
assert not any(c in inner for c in '"`$\\ \'()'), inner          # nothing a shell or the Exec field could act on
assert '%20' not in inner.replace('%%20', '')                    # the original % is doubled for the Exec field
launcher = Path(temp.name) / 'link.desktop'
launcher.write_text(text)
parsed = hd.parse_desktop_file(launcher, 'de')
assert parsed and parsed['cmd'][0] == 'xdg-open' and len(parsed['cmd']) == 2
assert parsed['cmd'][1].startswith('https://www.example.org/path/a%20b?q=') and '%%' not in parsed['cmd'][1]

# ---- file names ----
assert hd.download_name('http://h/a/b/photo.jpg') == 'photo.jpg'
assert hd.download_name('http://h/a/b/photo%20one.jpg') == 'photo one.jpg'
assert hd.download_name('http://h/img', 'image/png') == 'img.png'
assert hd.download_name('http://h/', 'image/jpeg').endswith('.jpg') or hd.download_name('http://h/', 'image/jpeg').endswith('.jpeg')
assert hd.download_name('http://h/x', '', 'attachment; filename="rep ort.pdf"') == 'rep ort.pdf'
assert hd.download_name('http://h/x', '', "attachment; filename*=UTF-8''gr%C3%BC%C3%9Fe.txt") == 'grüße.txt'
assert '/' not in hd.download_name('http://h/x', '', 'attachment; filename="../../etc/passwd"') and not hd.download_name('http://h/x', '', 'filename=".."').startswith('.')
assert hd.safe_file_name('..') == 'download' and hd.safe_file_name('a/b') == 'a-b'

# ---- downloading from a (local) server ----
png = b'\x89PNG\r\n\x1a\n' + b'x' * 50
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/pic.png':
            body, kind = png, 'image/png'
        elif self.path == '/noext':
            body, kind = png, 'image/png'
        elif self.path == '/huge':
            self.send_response(200); self.send_header('Content-Length', str(hd.DROP_DOWNLOAD_LIMIT + 1)); self.end_headers(); return
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f'http://127.0.0.1:{server.server_address[1]}'
work = Path(temp.name) / 'work'; work.mkdir()
got = hd.download_to(base + '/pic.png', work)
assert got == work / 'pic.png' and got.read_bytes() == png
assert hd.download_to(base + '/noext', work).name == 'noext.png'
for bad in ('/missing', '/huge'):
    try:
        hd.download_to(base + bad, work)
    except OSError:
        pass
    else:
        raise AssertionError(bad)
server.shutdown()

# ---- old working folders are swept ----
old = hd.DROP_CACHE / 'old'; old.mkdir(parents=True); (old / 'f').write_text('x')
os.utime(old, (1, 1))
fresh = hd.new_drop_dir()
assert fresh.is_dir() and not old.exists()

# ---- what on_drop does with each kind of drop ----
calls = []
win = SimpleNamespace(app=SimpleNamespace(drag_session=SimpleNamespace(handoff=False), current_language='de'),
                      _drop_web=lambda urls, download, x, y: calls.append(('web', urls, download, x, y)),
                      start_transfer=lambda *a: calls.append(('transfer', a)))
def make_target(has_texture, mimes=()):
    formats = SimpleNamespace(contain_gtype=lambda t: has_texture and t is hd.Gdk.Texture, get_mime_types=lambda: list(mimes))
    return SimpleNamespace(get_current_drop=lambda: SimpleNamespace(get_formats=lambda: formats, get_actions=lambda: hd.Gdk.DragAction.COPY))
from gi.repository import Gio
def files(*uris): return hd.Gdk.FileList.new_from_list([Gio.File.new_for_uri(u) for u in uris])
on_drop = lambda target, value: hd.MonitorWindow.on_drop(win, target, value, 100, 200)
assert on_drop(make_target(False), 'https://example.org/page') is True and calls[-1] == ('web', ['https://example.org/page'], False, 100, 200)
assert on_drop(make_target(False), 'just some text') is False
# Chromium: an image arrives as text plus the file mark -> downloaded; a link has no mark -> launcher
assert on_drop(make_target(False, ['text/plain', 'application/octet-stream;name="pic.png"']), 'http://example.org/pic.png') is True and calls[-1][2] is True
assert on_drop(make_target(False, ['text/plain', 'text/html']), 'http://example.org/pic.png') is True and calls[-1][2] is False
assert hd.drop_offers_download(SimpleNamespace(get_mime_types=lambda: None)) is False and hd.drop_offers_download(object()) is False
assert on_drop(make_target(True), files('http://example.org/p.png')) is True and calls[-1] == ('web', ['http://example.org/p.png'], True, 100, 200)
assert on_drop(make_target(False), files('https://example.org/doc')) is True and calls[-1][2] is False
assert on_drop(make_target(False), files('smb://server/share/x')) is False
real = Path(temp.name) / 'real.txt'; real.write_text('x')
assert on_drop(make_target(False), files(real.as_uri())) is True and calls[-1][0] == 'transfer'    # local files go the old way
# ---- the real methods ----
moved = []
real_win = SimpleNamespace(app=SimpleNamespace(current_language='en'), start_transfer=lambda *a: moved.append(a))
real_win._drop_downloaded = lambda files, spot: None
hd.MonitorWindow._drop_web(real_win, ['https://www.example.org/a', 'https://example.org/b'], False, 300, 400)
paths, move, px, py = moved[-1]
assert move is True and (px, py) == (260, 360)
assert sorted(p.name for p in paths) == ['example.org (2).desktop', 'example.org.desktop'], paths
assert all('xdg-open' in p.read_text() for p in paths)
assert all(os.access(p, os.X_OK) for p in paths)                    # shown as launchers by the file manager
assert 'Icon=text-html' in hd.link_entry_text('https://a.org/', 'a.org') and 'Icon=firefox' in hd.link_entry_text('https://a.org/', 'a.org', 'firefox')
assert hd.browser_icon_name() and ' ' not in hd.browser_icon_name()
# download branch: runs in a thread, hands the files over on the main loop; a failing address only notifies
sent = []
with patch.object(hd.GLib, 'idle_add', lambda fn, *a: sent.append((fn, a))), patch.object(hd.threading, 'Thread', lambda target, daemon: SimpleNamespace(start=target)), \
     patch.object(hd, 'download_to', lambda url, d: (d / 'p.png') if 'ok' in url else (_ for _ in ()).throw(OSError('boom'))):
    hd.MonitorWindow._drop_web(real_win, ['http://ok/p.png', 'http://bad/x'], True, 50, 60)
notes = [a for f, a in sent if f is hd.notify_user]
assert len(notes) == 1 and 'http://bad/x' in notes[0][1] and 'boom' in notes[0][1]
handover = [a for f, a in sent if f == real_win._drop_downloaded]
assert len(handover) == 1 and handover[0][0][0].name == 'p.png' and handover[0][1] == (10, 20)
# image data without an address
texture = hd.Gdk.MemoryTexture.new(2, 2, hd.Gdk.MemoryFormat.R8G8B8, hd.GLib.Bytes.new(bytes([255, 0, 0] * 4)), 6)
moved.clear()
assert hd.MonitorWindow._drop_image_data(real_win, texture, 100, 100) is True
png_path = moved[-1][0][0]
assert png_path.name == 'Image.png' and png_path.read_bytes().startswith(b'\x89PNG')

print('PASS: browser drops: images are downloaded, links become launchers, nothing reaches a shell')
temp.cleanup()
