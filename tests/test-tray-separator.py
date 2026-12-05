#!/usr/bin/env python3
"""Tray separator roles, menu guards and persisted order token behavior."""

import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "desktop/config/quickshell/default"
shell = (root / "shell.qml").read_text()
settings = (root / "Settings.qml").read_text()


def function(name, args):
    match = re.search(r"    function " + name + r"\(" + args + r"\) \{.*?\n    \}", shell, re.S)
    assert match, name
    return match.group()


functions = "\n".join(function(name, args) for name, args in (
    ("addTraySeparator", ""), ("removeTraySeparator", "token"),
    ("appendTrayItem", "iconType"), ("rebuildTrayModel", ""),
    ("reorderTrayIcons", "fromIndex, toIndex")))
assert shell.count("trayIconModel.append(") == 1
assert 'trayIconModel.append({iconType: iconType, isSeparator:' in functions
assert '"traySeparatorNextId=" + traySeparatorNextId' in settings
assert 'key === "traySeparatorNextId"' in settings
assert '"trayOrder=" + trayOrder' in settings and 'key === "trayOrder"' in settings

delegate = shell.split("id: trayIconRepeater", 1)[1].split("Behavior on width", 1)[0]
for fragment in (
    'width: model.isSeparator ? UiI.UiScale.px(10) : 32',
    'color: !model.isSeparator && trayDragArea.containsMouse',
    'visible: model.isSeparator',
    'height: UiI.UiScale.px(trayDragArea.containsMouse ? 18 : 16)',
    'property real lineAlpha: trayDragArea.containsMouse ? 0.5 : 0.26',
    'property color tint: settingsMenu.darkMode ? "#ffffff" : "#000000"',
    'cursorShape: model.isSeparator ? Qt.ArrowCursor',
    'if (model.isSeparator) return',
    'panelWindow.reorderTrayIcons(visualIndex, targetIndex)',
    'trayIconRepeater.itemAt(i)',
    'if (!pressed) {\n                                    dragActive = false',
):
    assert fragment in delegate, fragment
assert delegate.count('if (model.isSeparator) return') == 4  # tooltip, double click, click, wheel
assert delegate.index('if (model.isSeparator) return', delegate.index('if (mouse.button === Qt.RightButton)')) > delegate.index('quickSettingsContextMenu.openFor(model.iconType, trayIconDelegate)')

menu = shell.split("id: quickSettingsContextMenu", 1)[1].split("id: trayMenuWindow", 1)[0]
for fragment in ('panelWindow.addTraySeparator()', 'panelWindow.removeTraySeparator(contextType)',
                 'Lang.get("taskbar.addSeparator", settingsMenu.uiLanguage)',
                 'Lang.get("taskbar.removeSeparator", settingsMenu.uiLanguage)'):
    assert fragment in menu, fragment
assert 'quickSettingsContextMenu.openFor("tray", systemTrayArea)' in shell
for language, add, remove in (("de", "Trenner hinzufügen", "Trenner entfernen"),
                              ("en", "Add separator", "Remove separator")):
    catalog = (root / "i18n" / (language + ".js")).read_text()
    assert f'"taskbar.addSeparator": "{add}"' in catalog
    assert f'"taskbar.removeSeparator": "{remove}"' in catalog

# Execute the actual shell functions with small JS stand-ins for QML's settings and ListModel.
script = """
const assert = require('node:assert/strict');
const settingsMenu = {trayOrder:'audio,network,bluetooth',traySeparatorNextId:1,
 weatherEnabled:false,weatherLocation:'tray',showDockerTray:false,showOllamaTray:false,
 showNearbyTray:false,showBatteryTray:false,showGraphicsTray:false,winmodeEnabled:false,
 showWinmodeTray:false,saves:0,saveSettings(){this.saves++}};
const trayIconModel = {items:[],clear(){this.items=[]},append(x){this.items.push(x)},
 get count(){return this.items.length},get(i){return this.items[i]}};
const panelWindow = {controllerDevices:[],rebuildTrayModel};
""" + functions + """
rebuildTrayModel();
assert(trayIconModel.items.every(x => x.isSeparator === false));
addTraySeparator(); addTraySeparator();
assert(settingsMenu.trayOrder.endsWith('separator:1,separator:2'));
assert.equal(settingsMenu.traySeparatorNextId,3);
rebuildTrayModel();
assert.deepEqual(trayIconModel.items.slice(-2).map(x => [x.iconType,x.isSeparator]),
 [['separator:1',true],['separator:2',true]]);
reorderTrayIcons(4,1);
assert.equal(settingsMenu.trayOrder.split(',')[1],'separator:2');
removeTraySeparator('separator:1');
assert(!settingsMenu.trayOrder.includes('separator:1'));
addTraySeparator(); // saved counter must not reuse a removed token
assert(settingsMenu.trayOrder.includes('separator:3'));
const saved = JSON.stringify({trayOrder:settingsMenu.trayOrder,
 traySeparatorNextId:settingsMenu.traySeparatorNextId});
settingsMenu.trayOrder = ''; settingsMenu.traySeparatorNextId = 1;
Object.assign(settingsMenu,JSON.parse(saved)); // settings-file round trip
rebuildTrayModel();
assert.deepEqual(trayIconModel.items.filter(x => x.isSeparator).map(x => x.iconType),
 ['separator:2','separator:3']);
addTraySeparator();
assert(settingsMenu.trayOrder.endsWith('separator:4'));
assert(trayIconModel.items.every(x => typeof x.isSeparator === 'boolean'));
assert(settingsMenu.saves === 6);
console.log('PASS: tray separator order, roles, reorder, removal and monotonic ids');
"""
result = subprocess.run(["node", "-e", script], text=True, capture_output=True, check=True)
print(result.stdout.strip())
print("PASS: tray separator menus, guards, persistence fields and translations")
