#!/usr/bin/env python3
"""Offscreen load of the shared Settings building blocks SettingsSection/SettingsRow/SettingsNote/SettingsSectionHeader
with fake settingsMenu objects (dark and light, classic and grouped layout). Any QML warning fails the test."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'desktop/config/quickshell/default'
if not shutil.which('quickshell'):
    print('SKIP: quickshell is not installed')
    sys.exit(0)

SHELL = '''import QtQuick
import QtQuick.Window
import Quickshell
import "settings" as Tools
ShellRoot {
 Window {
  id: testWindow
  visible: true; width: 700; height: 1000
  QtObject { id: classicDark; property bool darkMode: true; property string accentColor: "#fe6f2d"; property int borderRadius: 10; property string navLayout: "classic" }
  QtObject { id: groupedDark; property bool darkMode: true; property string accentColor: "#fe6f2d"; property int borderRadius: 10; property string navLayout: "grouped" }
  QtObject { id: groupedLight; property bool darkMode: false; property string accentColor: "#2d6ffe"; property int borderRadius: 4; property string navLayout: "grouped" }
  QtObject { id: bareMenu }
  Component { id: sample
   Column {
    id: sampleRoot
    property var menu: null
    width: 650
    Tools.SettingsSection {
     id: section
     settingsMenu: sampleRoot.menu
     title: "Section title"
     Tools.SettingsNote { settingsMenu: sampleRoot.menu; text: "A note" }
     Tools.SettingsRow { id: hiddenRow; visible: false; settingsMenu: sampleRoot.menu; title: "Hidden"; Rectangle { width: 50; height: 26 } }
     Tools.SettingsRow { id: firstRow; settingsMenu: sampleRoot.menu; title: "First row"; description: "A muted description that is long enough to wrap onto a second line in a narrow container"
      Rectangle { width: 50; height: 26; color: "red" } }
     Tools.SettingsRow { id: secondRow; settingsMenu: sampleRoot.menu; title: "Second row"; Rectangle { width: 260; height: 40; color: "green" } }
     Tools.SettingsRow { id: wideRow; settingsMenu: sampleRoot.menu; title: "Wide control wraps below"; Rectangle { width: 560; height: 40; color: "blue" } }
     Tools.SettingsRow { id: buttonRow; settingsMenu: sampleRoot.menu; leftControl: true; Rectangle { width: 120; height: 36; color: "gray" } }
     Tools.SettingsRow { id: disabledRow; enabled: false; settingsMenu: sampleRoot.menu; title: "Disabled"; Rectangle { width: 50; height: 26 } }
    }
    Tools.SettingsSectionHeader { id: header; settingsMenu: sampleRoot.menu; text: "Header only" }
    Tools.SettingsSection { id: bare; settingsMenu: sampleRoot.menu; title: "Cards"; framed: false; plainHeader: false
     Rectangle { width: parent.width; height: 20 } }
   }
  }
  Loader { id: classicLoader; sourceComponent: sample; onLoaded: item.menu = classicDark }
  Loader { id: darkLoader; y: 300; sourceComponent: sample; onLoaded: item.menu = groupedDark }
  Loader { id: lightLoader; y: 650; sourceComponent: sample; onLoaded: item.menu = groupedLight }
  Loader { id: bareLoader; x: 0; y: 960; sourceComponent: sample; onLoaded: item.menu = bareMenu }
  function check(ok,message) { if(!ok) throw new Error(message) }
  function find(o,predicate) { if(predicate(o)) return o; for(let c of (o.children || [])) { let r=find(c,predicate); if(r) return r } return null }
  Timer { running: true; interval: 250; onTriggered: {
   try {
    const classic = classicLoader.item, dark = darkLoader.item, light = lightLoader.item, bare = bareLoader.item
    testWindow.check(!!classic && !!dark && !!light && !!bare, "all samples loaded")
    testWindow.check(classic.height > 100, "samples have content")
    testWindow.check(dark.height > classic.height, "grouped layout adds padding")
    testWindow.check(!!testWindow.find(dark, o => o.text === "Section title" && o.visible), "grouped section title visible")
    testWindow.check(!!testWindow.find(classic, o => o.text === "Section title" && o.visible), "classic heading visible")
    testWindow.check(!testWindow.find(classic, o => o.text === "Header only" && o.visible), "section header hidden in classic layout")
    testWindow.check(!!testWindow.find(dark, o => o.text === "Header only" && o.visible), "section header shown in grouped layout")
    testWindow.check(!testWindow.find(classic, o => o.text === "Cards" && o.visible), "plainHeader false hides the classic heading")
    testWindow.check(!!testWindow.find(dark, o => o.text === "Cards" && o.visible), "plainHeader false still shows the grouped header")
    // the first visible row has no divider, the next one does (the hidden row does not count)
    testWindow.check(!!testWindow.find(dark, o => o.title === "First row" && o.firstVisible === true), "first visible row has no divider")
    testWindow.check(!!testWindow.find(dark, o => o.title === "Second row" && o.firstVisible === false), "second row has a divider")
    testWindow.check(!!testWindow.find(dark, o => o.title === "Wide control wraps below" && o.stacked === true), "wide control wraps below the title")
    testWindow.check(!!testWindow.find(dark, o => o.title === "First row" && o.stacked === false), "narrow control stays on the right")
    testWindow.check(!!testWindow.find(dark, o => o.title === "Disabled" && o.opacity < 1), "disabled row is dimmed")
    testWindow.check(!!testWindow.find(bare, o => o.title === "First row" && o.card === false), "menu without navLayout renders classic")
    testWindow.check(!!testWindow.find(light, o => o.title === "First row" && o.dark === false && o.card === true), "light grouped row")
    console.log("SETTINGS_ROWS_UI_PASS")
   } catch(e) { console.error("SETTINGS_ROWS_UI_FAIL", e) }
   Qt.quit()
  } }
 }
}'''

with tempfile.TemporaryDirectory(prefix='wdn-rows-ui-') as temp:
    base = Path(temp); profile = base / 'profile'; (profile / 'settings').mkdir(parents=True)
    shutil.copytree(SOURCE / 'i18n', profile / 'i18n')
    for name in ('SettingsSection', 'SettingsRow', 'SettingsNote', 'SettingsSectionHeader'):
        shutil.copy2(SOURCE / ('settings/' + name + '.qml'), profile / 'settings')
    (profile / 'shell.qml').write_text(SHELL)
    runtime = base / 'runtime'; runtime.mkdir(mode=0o700)
    env = {**os.environ, 'HOME': str(base), 'XDG_CONFIG_HOME': str(base / 'config'), 'XDG_CACHE_HOME': str(base / 'cache'),
           'XDG_RUNTIME_DIR': str(runtime), 'QT_QPA_PLATFORM': 'offscreen', 'QT_QUICK_BACKEND': 'software',
           'QT_QPA_PLATFORMTHEME': 'basic', 'DISPLAY': '', 'WAYLAND_DISPLAY': '', 'DBUS_SESSION_BUS_ADDRESS': ''}
    result = subprocess.run(['quickshell', '--no-color', '-p', str(profile / 'shell.qml')], env=env, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20)
    print(result.stdout)
    output = '\n'.join(line for line in result.stdout.splitlines() if 'built against Qt' not in line)   # CI image: quickshell/Qt version skew, not our QML
    assert 'SETTINGS_ROWS_UI_PASS' in output
    for error in ['ReferenceError', 'TypeError', 'Failed to load configuration', 'Cannot assign', 'Binding loop', 'SETTINGS_ROWS_UI_FAIL', 'WARN', 'Unable to assign', 'is not a type']:
        assert error not in output, error
print('PASS: settings sections/rows (classic and grouped, dark and light, wrapping, dividers, no QML warnings)')
