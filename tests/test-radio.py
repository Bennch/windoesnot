#!/usr/bin/env python3
"""Radio of the media window: the station directory helper (fake directory server) and the background player (local Ogg stream,
silent audio output, private session bus): it must appear as an MPRIS player, show the stream title, follow volume and
play/pause, report an unreachable station and end cleanly."""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
widgets = root / 'desktop/config/quickshell/default/widgets'

if os.environ.get('WDN_RADIO_TEST_INNER') != '1':
    os.execvp('dbus-run-session', ['dbus-run-session', '--', sys.executable, __file__, *sys.argv[1:]] if False else
              ['dbus-run-session', '--', 'env', 'WDN_RADIO_TEST_INNER=1', sys.executable, __file__])

(root / 'build').mkdir(exist_ok=True)
temp = Path(tempfile.mkdtemp(prefix='wdn-radio-', dir=root / 'build'))
env = dict(os.environ, XDG_CONFIG_HOME=str(temp / 'config'), XDG_CACHE_HOME=str(temp / 'cache'), WDN_RADIO_SINK='fakesink')
failures = []

def check(condition, text):
    if not condition:
        failures.append(text); print('FAIL:', text)

# ── 1. directory helper against a fake directory ──
stations = [
    {'stationuuid': 'aaaaaaaa-1', 'name': 'Jazz FM', 'url_resolved': 'http://example.invalid/jazz', 'codec': 'mp3', 'bitrate': 128, 'countrycode': 'DE', 'tags': 'jazz,swing', 'votes': 50, 'favicon': ''},
    {'stationuuid': 'aaaaaaaa-2', 'name': 'Jazz  FM', 'url_resolved': 'http://example.invalid/jazz-hd', 'codec': 'aac', 'bitrate': 256, 'countrycode': 'DE', 'tags': 'jazz', 'votes': 90, 'favicon': ''},
    {'stationuuid': 'aaaaaaaa-3', 'name': 'Rock Radio', 'url_resolved': 'http://example.invalid/rock', 'codec': 'mp3', 'bitrate': 128, 'countrycode': 'US', 'tags': 'rock', 'votes': 70, 'favicon': ''},
    {'stationuuid': 'aaaaaaaa-4', 'name': 'Kaputt', 'url_resolved': 'ftp://example.invalid/x', 'codec': 'mp3', 'bitrate': 1, 'countrycode': 'US', 'tags': '', 'votes': 999, 'favicon': ''},
]
queries = []
class Directory(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        queries.append(self.path)
        if self.path == '/stations':
            body = json.dumps({'stations': [{'id': 'lofi', 'name': 'Lofi', 'genre': 'Lofi', 'stream': 'https://radio.example.invalid/lofi/stream'}, {'id': 'x', 'name': 'Ohne Stream', 'genre': 'x'}, {'id': 'omarchy', 'name': 'Omarchy', 'genre': 'Electronic', 'stream': 'https://radio.example.invalid/omarchy/stream'}]}).encode()
            self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body); return
        body = json.dumps(stations).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
directory = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Directory)
threading.Thread(target=directory.serve_forever, daemon=True).start()
denv = dict(env, WDN_RADIO_DIRECTORY=f'http://127.0.0.1:{directory.server_address[1]}', WDN_RADIO_CLIAMP=f'http://127.0.0.1:{directory.server_address[1]}/stations')

def helper(*args, stdin=None, e=denv):
    r = subprocess.run([sys.executable, str(widgets / 'radio_directory.py'), *args], input=stdin, capture_output=True, text=True, timeout=30, env=e)
    return json.loads(r.stdout)

ch = helper('cliamp')['stations']
check([c['name'] for c in ch] == ['Chilltrax', 'Lofi'] and ch[0]['url'].startswith('http://server1.chilltrax.com'), f'music streams: Chilltrax first, then cliamp, no Omarchy advertising channel: {ch}')
found = helper('search', '--tag', 'jazz')
names = [s['name'] for s in found['stations']]
check(names == ['Jazz FM', 'Rock Radio'], f'dedupe / order / broken filtered: {names}')
check(found['stations'][0]['url'].endswith('jazz-hd') and found['stations'][0]['codec'] == 'AAC', 'best voted stream of a station kept')
search_query = [q for q in queries if q.startswith('/json')][0]
check('tag=jazz' in search_query and 'hidebroken=true' in search_query, search_query)
directory.shutdown()
again = helper('search', '--tag', 'jazz')
check(again['ok'] and [s['name'] for s in again['stations']] == names, 'cached answer used (also with the directory gone)')
off = helper('search', '--tag', 'unbekannt')
check(off['ok'] is False and off['error'] == 'network', f'offline without cache reports a network error: {off}')
helper('favorite-add', stdin=json.dumps(found['stations'][0]))
helper('favorite-add', stdin=json.dumps(found['stations'][1]))
helper('favorite-add', stdin=json.dumps(found['stations'][1]))
check([s['name'] for s in helper('favorites')['stations']] == ['Jazz FM', 'Rock Radio'], 'favorites stored once each')
helper('favorite-remove', found['stations'][0]['id'])
check([s['name'] for s in helper('favorites')['stations']] == ['Rock Radio'], 'favorite removed')

# ── 2. the player ──
ogg = temp / 'test.ogg'
subprocess.run(['gst-launch-1.0', '-q', 'audiotestsrc', 'num-buffers=900', '!', 'audioconvert', '!', 'taginject', 'tags=title=Testlied', '!', 'vorbisenc', '!', 'oggmux', '!', 'filesink', f'location={ogg}'],
               check=True, timeout=60, capture_output=True)
import functools
class Stream(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
stream = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Stream, directory=str(temp)))
threading.Thread(target=stream.serve_forever, daemon=True).start()

import gi
from gi.repository import Gio, GLib
BUS, PATH, PLAYER = 'org.mpris.MediaPlayer2.windoesnot_radio', '/org/mpris/MediaPlayer2', 'org.mpris.MediaPlayer2.Player'
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
def prop(name, interface=PLAYER):
    return bus.call_sync(BUS, PATH, 'org.freedesktop.DBus.Properties', 'Get', GLib.Variant('(ss)', (interface, name)), None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
def setprop(name, variant):
    bus.call_sync(BUS, PATH, 'org.freedesktop.DBus.Properties', 'Set', GLib.Variant('(ssv)', (PLAYER, name, variant)), None, Gio.DBusCallFlags.NONE, 3000, None)
def call(method):
    bus.call_sync(BUS, PATH, PLAYER, method, None, None, Gio.DBusCallFlags.NONE, 3000, None)
def until(test, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if test(): return True
        except Exception: pass
        time.sleep(0.2)
    return False
def radio(*args, stdin=None):
    r = subprocess.run([sys.executable, str(widgets / 'radio_player.py'), *args], input=stdin, capture_output=True, text=True, timeout=30, env=env)
    return json.loads(r.stdout)

check(radio('status')['running'] is False, 'not running at the start')
station = {'name': 'Teststation', 'url': f'http://127.0.0.1:{stream.server_address[1]}/test.ogg', 'favicon': 'http://example.invalid/logo.png', 'tags': 'test', 'errorText': 'Sender nicht erreichbar'}
check(radio('play', stdin=json.dumps(station))['ok'], 'play starts the background player')
check(until(lambda: prop('PlaybackStatus') == 'Playing'), 'appears as an MPRIS player and plays')
check(until(lambda: prop('Metadata')['xesam:title'] == 'Testlied'), f"stream title shown: {prop('Metadata')}")
meta = prop('Metadata')
check(meta['xesam:artist'] == ['Teststation'] and meta['mpris:artUrl'].endswith('logo.png'), f'artist is the station, art is its logo: {meta}')
check(prop('Identity', 'org.mpris.MediaPlayer2') == 'WinDoesNot Radio', 'identity')
setprop('Volume', GLib.Variant('d', 0.3))
check(abs(prop('Volume') - 0.3) < 0.01, 'volume follows')
check(abs(json.loads((temp / 'config/windoesnot/radio-state.json').read_text())['volume'] - 0.3) < 0.01, 'volume remembered')
radio('pause'); check(prop('PlaybackStatus') == 'Paused', 'pause (also through the client command)')
call('Play'); check(until(lambda: prop('PlaybackStatus') == 'Playing'), 'play again reconnects')
status = radio('status'); check(status['playing'] and status['station'] == 'Teststation', f'status: {status}')
radio('stop'); check(prop('PlaybackStatus') == 'Stopped', 'stop')
bad = dict(station, url='http://127.0.0.1:1/none', name='Weg')
radio('play', stdin=json.dumps(bad))
check(until(lambda: prop('PlaybackStatus') == 'Stopped' and prop('Metadata')['xesam:artist'] == ['Sender nicht erreichbar'], 20), f"unreachable station reported: {prop('PlaybackStatus')} {prop('Metadata')}")
call('Stop')
bus.call_sync(BUS, PATH, 'org.mpris.MediaPlayer2', 'Quit', None, None, Gio.DBusCallFlags.NONE, 3000, None)
check(until(lambda: radio('status')['running'] is False, 8), 'Quit ends the background player')
stream.shutdown(); shutil.rmtree(temp, ignore_errors=True)
if failures:
    sys.exit(1)
print('PASS: radio directory (dedupe, cache, offline, favorites) and player (MPRIS, stream title, volume, pause/play, error, quit)')
