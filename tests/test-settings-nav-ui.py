#!/usr/bin/env python3
"""Load the experimental grouped-layout QML offscreen: NavModel.qml, the NavPages wrapper pages and the layout card.

No QML warning from these files may appear. Skipped when quickshell is not installed (same as the other offscreen UI tests
that need it: this runs in CI). New QML files are used straight from the real settings folder (copy of the whole tree).
"""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'desktop/config/quickshell/default'
if not shutil.which('quickshell'):
    print('SKIP: quickshell is not installed')
    sys.exit(0)

KINDS = ['start', 'notifications', 'printers', 'network', 'gaming']
KNOWN = ['desktop', 'monitors', 'background', 'appearance', 'alignment', 'input', 'accessibility', 'power', 'apps', 'winmode',
         'maintenance', 'backups', 'security', 'updates', 'info']
stubs = '\n'.join('''QtObject { id: stub_%s; property string uiLanguage: "en"; property bool darkMode: true; property color accentColor: "#fe6f2d"
            property int borderRadius: 10; property string currentCategory: "nav_%s"; function openNavEntry(id) {} }
        Loader { id: page_%s; width: 600; Component.onCompleted: setSource("settings/NavPages.qml", {"settingsMenu": stub_%s})
            onStatusChanged: if (status === Loader.Error) Qt.exit(2) }''' % (k, k, k, k) for k in KINDS)
checks = '\n'.join('if (!page_%s.item || page_%s.item.height <= 0) { console.log("NAVPAGE_EMPTY %s"); Qt.exit(3); return }' % (k, k, k) for k in KINDS)
fixture = '''import Quickshell
import QtQuick
import QtQuick.Window
ShellRoot {
    Window {
        id: win
        visible: true; width: 900; height: 720
        ''' + stubs + '''
        QtObject { id: cardStub; property string uiLanguage: "en"; property bool darkMode: false; property color accentColor: "#fe6f2d"
            property string settingsLayout: "classic"; property string layoutOverride: "classic"; property string layoutRequest: "" }
        Loader { id: card; width: 600; Component.onCompleted: setSource("settings/SettingsLayoutCard.qml", {"settingsMenu": cardStub})
            onStatusChanged: if (status === Loader.Error) Qt.exit(4) }
        Timer { interval: 900; running: true; onTriggered: {
            ''' + checks + '''
            if (!card.item || card.item.height <= 0) { console.log("CARD_EMPTY"); Qt.exit(5); return }
            card.item.settingsMenu.layoutRequest = "grouped"
            var component = Qt.createComponent("settings/NavModel.qml")
            if (component.status !== Component.Ready) { console.log("NAVMODEL_FAIL " + component.errorString()); Qt.exit(6); return }
            var model = component.createObject(win)
            var problems = model.problems(''' + repr(KNOWN).replace("'", '"') + ''')
            if (problems.length > 0) { console.log("NAVMODEL_PROBLEMS " + problems.join("; ")); Qt.exit(7); return }
            if (model.entryForPage("maintenance", 2).id !== "kernel" || model.entryForPage("maintenance", -1).id !== "account"
                || model.entryById("nope") !== null || model.classicPageFor("nav_network") !== "info") { console.log("NAVMODEL_LOOKUP"); Qt.exit(8); return }
            console.log("NAV_UI_READY"); Qt.quit()
        } }
    }
}
'''
with tempfile.TemporaryDirectory(prefix='wdn-nav-ui-') as temporary:
    directory = Path(temporary)
    config = directory / 'profile'
    shutil.copytree(BASE, config, ignore=shutil.ignore_patterns('extras', 'terminalmodule', 'tools'))
    shutil.rmtree(config / 'img', ignore_errors=True)
    (config / 'img').symlink_to(BASE / 'img')
    runtime = directory / 'run'; runtime.mkdir(mode=0o700)
    (config / 'shell.qml').write_text(fixture)
    env = {**os.environ, 'HOME': str(directory), 'XDG_CONFIG_HOME': str(directory / '.config'), 'XDG_CACHE_HOME': str(directory / '.cache'), 'XDG_RUNTIME_DIR': str(runtime), 'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=' + str(runtime / 'no-bus'), 'HYPRLAND_INSTANCE_SIGNATURE': 'nav-isolated'}
    env.pop('WAYLAND_DISPLAY', None); env.pop('DISPLAY', None)
    process = subprocess.Popen(['quickshell', '--no-color', '--path', str(config / 'shell.qml')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        output = process.communicate(timeout=20)[0]
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        raise AssertionError(process.communicate()[0])
    assert process.returncode == 0 and 'NAV_UI_READY' in output, output
    for marker in ['ReferenceError', 'TypeError', 'is not a type', 'Cannot assign', 'NavPages.qml:', 'NavModel.qml:', 'SettingsLayoutCard.qml:']:
        assert marker not in output, output
    print('PASS: NavModel, NavPages (%s) and the layout card load without errors' % ', '.join(KINDS))
