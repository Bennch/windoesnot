#!/usr/bin/env python3
"""Structural regression checks for persisted, draggable taskbar separators."""

from pathlib import Path


root = Path(__file__).resolve().parents[1] / "desktop/config/quickshell/default"
shell = (root / "shell.qml").read_text()
de = (root / "i18n/de.js").read_text()
en = (root / "i18n/en.js").read_text()


def section(start, end):
    return shell.split(start, 1)[1].split(end, 1)[0]


add = section("function addTaskbarSeparator()", "function removeTaskbarSeparator")
for field in ('name: "__separator__"', 'cmd: ""', 'icon: ""',
              'customIcon: false', 'pinned: true', 'temporary: false', 'isSeparator: true'):
    assert field in add, field
assert "saveTaskbarApps()" in add and "rebuildTaskbarModel()" in add

load = section("function loadTaskbarApps()", "function saveTaskbarApps()")
save = section("function saveTaskbarApps()", "function taskbarAppIndex")
assert 'lines[i].split("|")' in load
assert 'parts.length >= 3' in load
assert 'isSeparator: parts[0] === "__separator__"' in load
assert 'lines.push(app.name + "|" + app.cmd + "|" + app.icon + "|" + customFlag)' in save
# Empty cmd and icon occupy two fields; the legacy four-field format still loads.
line = "__separator__|||false"
parts = line.split("|")
assert len(parts) == 4 and parts == ["__separator__", "", "", "false"]
assert ["Old App", "old-command", "old-icon", "false"] == "Old App|old-command|old-icon|false".split("|")

delegate = section("id: taskbarRepeater", "// Right-click on empty taskbar area")
for fragment in (
    'UiI.UiScale.px(16)',
    'active: !taskbarAppItem.isWeatherItem && !taskbarAppItem.isSeparatorItem',
    'visible: taskbarAppItem.isSeparatorItem',
    'isOpen: (isWeatherItem || isSeparatorItem) ? false',
    'if (taskbarAppItem.isSeparatorItem) return',
    'if (taskbarAppItem.isSeparatorItem) {',
    'appContextMenu.ctxModelIndex = visualIndex',
    'panelWindow.reorderTaskbarApps(visualIndex, targetIndex)',
    'cursorShape: taskbarAppItem.isSeparatorItem ? Qt.ArrowCursor',
):
    assert fragment in delegate, fragment
assert delegate.count('!taskbarAppItem.isSeparatorItem && !taskbarAppItem.isWeatherItem') == 2

remove = section("function removeTaskbarSeparator(modelIndex)", "function rebuildTaskbarModel()")
assert "!panelWindow.taskbarApps[modelIndex].isSeparator" in remove
assert "modelIndex > weatherIndex" in remove
assert "weatherIndex > modelIndex" in remove
assert "saveTaskbarApps()" in remove and "rebuildTaskbarModel()" in remove

for fragment in (
    "if (app.isSeparator) continue",
    "!panelWindow.taskbarApps[i].isSeparator && panelWindow.taskbarApps[i].temporary",
    "!panelWindow.taskbarApps[k].isSeparator && panelWindow.taskbarApps[k].name",
    "if (apps[i].isSeparator) continue",
    "if (!a.isSeparator && !a.isWeather && a.name === appName)",
):
    assert fragment in shell, fragment

app_menu = section("id: appContextMenu", "// Taskbar background right-click menu")
bg_menu = shell.split("id: taskbarBgMenu", 1)[1]
assert 'panelWindow.removeTaskbarSeparator(appContextMenu.ctxModelIndex)' in app_menu
assert 'panelWindow.addTaskbarSeparator()' in bg_menu
assert 'Lang.get("taskbar.removeSeparator", settingsMenu.uiLanguage)' in app_menu
assert 'Lang.get("taskbar.addSeparator", settingsMenu.uiLanguage)' in bg_menu
for key, value in (("taskbar.addSeparator", "Trenner hinzufügen"),
                   ("taskbar.removeSeparator", "Trenner entfernen")):
    assert f'"{key}": "{value}"' in de
for key, value in (("taskbar.addSeparator", "Add separator"),
                   ("taskbar.removeSeparator", "Remove separator")):
    assert f'"{key}": "{value}"' in en

# A ListModel fixes its roles by its FIRST item. The weather tile is appended first and the apps after it, so every
# appended item must carry isSeparator or the delegates read undefined and a separator shows up as a blank app.
_shell = (Path(__file__).resolve().parent.parent / 'desktop/config/quickshell/default/shell.qml').read_text()
assert _shell.count('isWeather: true, isSeparator: false') == 2
assert 'Object.assign({isSeparator: false}, panelWindow.taskbarApps[i])' in _shell

print("PASS: taskbar separators persist, reorder, avoid app actions, and expose translated menus")
