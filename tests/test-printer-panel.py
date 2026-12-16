#!/usr/bin/env python3
"""Offline print-queue (printer_status.py) and printer panel QML checks."""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
from contextlib import redirect_stdout
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / 'desktop/config/quickshell/default'
WIDGETS = PROFILE / 'widgets'

spec = importlib.util.spec_from_file_location('printer_status', WIDGETS / 'printer_status.py')
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


class FakeConnection:
    cancelled = []

    def getPrinters(self):
        return {
            'Office': {'printer-info': 'HP Office', 'printer-state': 3, 'printer-is-accepting-jobs': True,
                       'printer-state-message': 'Warte auf Auftragsabschluss.',
                       'printer-state-reasons': ['none']},
            'Laser': {'printer-info': 'Brother Laser', 'printer-state': 5, 'printer-is-accepting-jobs': True,
                      'printer-state-message': 'offline',
                      'printer-state-reasons': ['offline-report', 'cups-waiting-for-job-completed']},
            'Photo': {'printer-info': 'Epson Photo', 'printer-state': 4, 'printer-is-accepting-jobs': True,
                      'printer-state-reasons': ['marker-supply-low-warning']},
        }

    def getDefault(self):
        return 'Office'

    def getJobs(self, which_jobs, requested_attributes, my_jobs=False):
        assert which_jobs == 'not-completed'
        assert 'job-name' in requested_attributes
        jobs = self.all_jobs()
        if my_jobs:  # CUPS names title and owner only for the asking user's jobs
            return {k: v for k, v in jobs.items() if v['job-originating-user-name'] == 'me'}
        return {k: {a: v for a, v in job.items() if a not in ('job-name', 'job-originating-user-name')}
                for k, job in jobs.items()}

    def all_jobs(self):
        return {
            12: {'job-id': 12, 'job-name': 'Rechnung.pdf', 'job-state': 5, 'job-k-octets': 220,
                 'job-printer-uri': 'ipp://localhost/printers/Photo', 'job-originating-user-name': 'me',
                 'time-at-creation': 200},
            9: {'job-id': 9, 'job-name': 'Brief.odt', 'job-state': 3, 'job-k-octets': 30,
                'job-printer-uri': 'ipp://localhost/printers/Laser', 'job-originating-user-name': 'other',
                'time-at-creation': 100},
            13: {'job-id': 13, 'job-name': '', 'job-state': 4,
                 'job-printer-uri': 'ipp://localhost/printers/Photo', 'job-originating-user-name': 'me',
                 'time-at-creation': 300},
        }

    def cancelJob(self, job_id):
        FakeConnection.cancelled.append(job_id)


with mock.patch.object(status.getpass, 'getuser', return_value='me'):
    snap = status.snapshot(FakeConnection())
assert snap['available'] and snap['jobs'] == 3, snap
names = [p['name'] for p in snap['printers']]
assert names == ['Laser', 'Photo', 'Office'], names  # oldest waiting job first, then the default
laser, photo, office = snap['printers']
assert laser['state'] == 'stopped' and laser['reasons'] == ['offline-report'], laser
assert [j['id'] for j in photo['jobs']] == [12, 13]
assert photo['jobs'][0] == {'id': 12, 'title': 'Rechnung.pdf', 'state': 'processing', 'user': 'me',
                            'mine': True, 'kb': 220, 'created': 200, 'sheets': 0}, photo['jobs'][0]
assert photo['jobs'][1]['state'] == 'held' and photo['jobs'][1]['title'] == ''
assert laser['jobs'][0]['mine'] is False and laser['jobs'][0]['title'] == '' and laser['jobs'][0]['user'] == ''
assert office['default'] and office['jobs'] == [] and office['reasons'] == []
assert photo['reasons'] == ['marker-supply-low-warning']

# Without pycups, or while cupsd is down, the watcher reports an empty queue and does not ask CUPS.
fake_cups = types.SimpleNamespace(Connection=FakeConnection, IPPError=Exception, HTTPError=Exception)
for cups_module, running in ((None, True), (fake_cups, False)):
    out = io.StringIO()
    with mock.patch.object(status, 'load_cups', return_value=cups_module), \
         mock.patch.object(status, 'cupsd_running', return_value=running), \
         mock.patch.object(status.time, 'sleep', side_effect=KeyboardInterrupt), redirect_stdout(out):
        try:
            status.watch()
        except KeyboardInterrupt:
            pass
    line = json.loads(out.getvalue())
    assert line == {'available': cups_module is not None, 'jobs': 0, 'printers': []}, line

# The same state is written once only.
out = io.StringIO()
with redirect_stdout(out):
    last = status.emit({'jobs': 0}, None)
    status.emit({'jobs': 0}, last)
assert out.getvalue().count('\n') == 1

with mock.patch.object(status, 'load_cups', return_value=fake_cups):
    assert status.cancel('12') == 0
assert FakeConnection.cancelled == [12]

# Quickshell loads the panel offscreen; a missing optional runtime is an explicit skip.
if shutil.which('quickshell'):
    with tempfile.TemporaryDirectory(prefix='wdn-printer-qml-') as temp:
        base = Path(temp)
        profile = base / 'profile'
        (profile / 'widgets').mkdir(parents=True)
        shutil.copytree(PROFILE / 'i18n', profile / 'i18n')
        shutil.copytree(PROFILE / 'img', profile / 'img')
        for name in ('PrinterPanel.qml', 'ProjectIcon.qml', 'qmldir'):
            shutil.copy2(WIDGETS / name, profile / 'widgets' / name)
        printers = json.dumps(snap['printers'])
        (profile / 'shell.qml').write_text('''import QtQuick
import QtQuick.Window
import Quickshell
ShellRoot {
 Window {
  id: win
  visible: true; width: 340; height: 420
  Loader { id: panel; anchors.fill: parent; source: "widgets/PrinterPanel.qml"
    onLoaded: { item.printers = %s; item.jobCount = 3 }
  }
  Timer { interval: 600; running: true; repeat: false; onTriggered: {
    if (!panel.item || panel.item.printers.length !== 3) console.error("PRINTER_UI_FAIL")
    else console.log("PRINTER_UI_PASS")
    var shot = Quickshell.env("PRINTER_PANEL_SHOT")
    if (shot) win.contentItem.grabToImage(function(r) { r.saveToFile(shot); Qt.quit() })
    else Qt.quit()
  } }
 }
}''' % printers)
        runtime = base / 'run'; runtime.mkdir(mode=0o700)
        env = dict(os.environ, HOME=str(base), XDG_CONFIG_HOME=str(base / 'config'),
                   XDG_CACHE_HOME=str(base / 'cache'), XDG_RUNTIME_DIR=str(runtime),
                   QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software',
                   QT_QPA_PLATFORMTHEME='basic', DISPLAY='', WAYLAND_DISPLAY='', DBUS_SESSION_BUS_ADDRESS='')
        result = subprocess.run(['quickshell', '--no-color', '-p', str(profile / 'shell.qml')],
                                env=env, capture_output=True, text=True, timeout=20)
        output = result.stdout + result.stderr
        assert 'PRINTER_UI_PASS' in output, output[-3000:]
        for error in ('ReferenceError', 'TypeError', 'Binding loop', 'Cannot assign', 'PRINTER_UI_FAIL'):
            assert error not in output, output[-3000:]
else:
    print('SKIP: quickshell unavailable; QML smoke load')

# Shell wiring: tray entry only while a job waits (or the panel is open), switchable in Settings > Apps.
shell = (PROFILE / 'shell.qml').read_text()
for fragment in ('readonly property bool printerTrayWanted: settingsMenu.showPrinterTray && (printerJobCount > 0 || printerWindow.visible)',
                 'if (panelWindow.printerTrayWanted) appendTrayItem("printer")',
                 'title: "quickshell-printer"', 'source: "widgets/PrinterPanel.qml"',
                 '"setpriv", "--pdeathsig", "SIGTERM", "python3", "-I"'):
    assert fragment in shell, fragment
settings = (PROFILE / 'Settings.qml').read_text()
assert '"showPrinterTray=" + (showPrinterTray' in settings and 'key === "showPrinterTray"' in settings
assert '"propertyName": "showPrinterTray"' in (PROFILE / 'settings/AppsCategory.qml').read_text()
assert 'quickshell-printer' in (ROOT / 'desktop/config/hypr/lua/reference.lua').read_text()
for language in ('de', 'en'):
    catalog = (PROFILE / 'i18n' / (language + '.js')).read_text()
    for key in ('printer.title', 'printer.openApp', 'printer.cancel', 'printer.job.processing', 'apps.printerTrayDesc'):
        assert f'"{key}":' in catalog, (language, key)
print('PASS: print queue snapshot, watcher, cancel, panel QML smoke and shell wiring')
