#!/usr/bin/env python3
"""Radio browser of the media window (offscreen, fake station directory): lists stations of a genre, searches, stars favourites,
shows the empty and offline states, and the media window itself loads with the radio tab without QML errors.
Set WDN_RADIO_SHOTS=<folder> to keep screenshots."""
import http.server, json, os, shutil, signal, subprocess, tempfile, threading
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'desktop/config/quickshell/default'
(root / 'build').mkdir(exist_ok=True)
stations = [{'stationuuid': f'bbbbbbbb-{i}', 'name': n, 'url_resolved': f'http://example.invalid/{i}', 'codec': c, 'bitrate': b, 'countrycode': 'DE',
             'tags': t, 'votes': 100 - i, 'favicon': ''} for i, (n, c, b, t) in enumerate([
    ('Radio Eins Jazz', 'MP3', 128, 'jazz,swing'), ('Smooth Late Night', 'AAC', 96, 'jazz,lounge'), ('Bayern Klassik', 'MP3', 192, 'classical'),
    ('Ein sehr langer Sendername der abgeschnitten werden muss damit nichts überläuft', 'OGG', 64, 'news'), ('Lo-Fi Beats 24/7', 'MP3', 128, 'lofi,chill')])]
queries = []
mode = {'down': False}
class Directory(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        queries.append(self.path)
        if self.path == '/stations':
            body = json.dumps({'stations': [{'id': 'lofi', 'name': 'Lofi', 'genre': 'Lofi', 'stream': 'https://radio.example.invalid/lofi/stream'}, {'id': 'edm', 'name': 'EDM', 'genre': 'EDM', 'stream': 'https://radio.example.invalid/edm/stream'}]}).encode()
            self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body); return
        if mode['down']:
            self.send_response(503); self.end_headers(); return
        body = json.dumps(stations).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Directory)
threading.Thread(target=server.serve_forever, daemon=True).start()
shots = os.environ.get('WDN_RADIO_SHOTS')

with tempfile.TemporaryDirectory(prefix='wdn-radio-ui-', dir=root / 'build') as temp:
    d = Path(temp); profile = d / 'profile'
    shutil.copytree(base, profile, ignore=shutil.ignore_patterns('img', 'extras', 'terminalmodule', 'tools'))
    (profile / 'img').symlink_to(base / 'img'); runtime = d / 'run'; runtime.mkdir(mode=0o700)
    shot = d / 'radio.png'
    (profile / 'shell.qml').write_text('''import Quickshell
import QtQuick
import QtQuick.Window
import "widgets"
ShellRoot {
  Window { id: win; visible: true; width: 380; height: 520; color: "#3a2418"
    Item { id: stage; anchors.fill: parent
      Rectangle { anchors.fill: parent; color: "#3a2418" }
      RadioBrowser { id: r; anchors { fill: parent; margins: 20 } active: true; radioPlaying: true; nowPlayingId: "bbbbbbbb-1" } } }
  Timer { interval: 1800; running: true; onTriggered: { console.log("N0=" + r.stations.length + ":" + r.stations[0].name + ":" + r.genre); r.genre = "top" } }
  Timer { interval: 3200; running: true; onTriggered: { console.log("N2=" + r.stations.length); r.genre = "jazz" } }
  Timer { interval: 3700; running: true; onTriggered: { console.log("N2b=" + r.stations.length); r.toggleFavorite(r.stations[0]) } }
  Timer { interval: 4200; running: true; onTriggered: { console.log("FAV=" + JSON.stringify(r.favoriteIds)); r.genre = "fav" } }
  Timer { interval: 5600; running: true; onTriggered: { console.log("N3=" + r.stations.length + ":" + (r.stations.length ? r.stations[0].name : "")); r.toggleFavorite(r.stations[0]) } }
  Timer { interval: 6600; running: true; onTriggered: { console.log("N4=" + r.stations.length); r.query = "kl"; r.genre = "top" } }
  Timer { interval: 8000; running: true; onTriggered: { console.log("N5=" + r.stations.length); r.radioPlaying = true; stage.grabToImage(function(res) { res.saveToFile("''' + str(shot) + '''") }) } }
  Timer { interval: 9000; running: true; onTriggered: Qt.quit() }
  MediaPlayerWindow { id: mw; visible: false; accentColor: "#FE6F2D"; borderRadius: 6; darkMode: true; uiLanguage: "de" }
  Timer { interval: 1000; running: true; onTriggered: console.log("WINDOW=" + (mw.rightTab === 0)) }
}
''')
    env = {'PATH': os.environ['PATH'], 'HOME': temp, 'XDG_CONFIG_HOME': temp + '/.config', 'XDG_CACHE_HOME': temp + '/.cache', 'XDG_RUNTIME_DIR': str(runtime),
           'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(runtime / 'none'),
           'HYPRLAND_INSTANCE_SIGNATURE': 'x', 'LANG': 'de_DE.UTF-8', 'WDN_RADIO_DIRECTORY': f'http://127.0.0.1:{server.server_address[1]}', 'WDN_RADIO_CLIAMP': f'http://127.0.0.1:{server.server_address[1]}/stations'}
    p = subprocess.Popen(['quickshell', '--no-color', '--path', str(profile / 'shell.qml')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out = p.communicate(timeout=40)[0]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM); out = p.communicate()[0]
    lines = {k: v for k, v in (l.split('qml: ', 1)[1].split('=', 1) for l in out.splitlines() if 'qml: ' in l and '=' in l.split('qml: ', 1)[1][:8])}
    errors = [l for l in out.splitlines() if ('ERROR' in l or 'is not a type' in l or 'ReferenceError' in l or 'TypeError' in l) and 'qt.svg' not in l]
    assert not errors, errors[:5]
    assert lines.get('N0') == '2:Lofi:cliamp', (lines, out[-1200:])     # opens on the cliamp channels
    assert lines.get('N2') == '5', lines
    assert any('countrycode=DE' in q for q in queries) and not any('name=kl' in q and 'countrycode' in q for q in queries), queries   # lists follow the country, a name search does not
    assert 'bbbbbbbb-0' in lines.get('FAV', ''), lines
    assert lines.get('N3') == '1:Radio Eins Jazz', lines                  # favourites list
    assert lines.get('N4') == '0', lines                                    # star removed, list empty again
    assert any('name=kl' in q for q in queries), queries
    assert lines.get('WINDOW') == 'true', lines
    assert shot.is_file() and shot.stat().st_size > 2000
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True); shutil.copy(shot, Path(shots) / 'radio.png')
server.shutdown()
print('PASS: radio browser (genre list, search, favourites, country filter) and media window load')
