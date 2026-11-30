#!/usr/bin/env python3
"""Glass popups give the compositor their exact blur shape (ext-background-effect, Quickshell BackgroundEffect.blurRegion).
Without it Hyprland blurs the whole window rectangle and its square corners show behind the rounded corners the window draws
(seen on the host 2026-11-30: taskbar menu, calendar). Windows that are not glass (volume OSD: no_blur) must not get one."""
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'desktop/config/quickshell/default'
region = (root / 'GlassRegion.qml').read_text()
for needed in ('required property var window', 'topLeftRadius: radius', 'bottomLeftRadius: bottomRadius', 'width: window.width'):
    assert needed in region, needed

files = {name: (root / name).read_text() for name in ('shell.qml', 'Settings.qml', 'SearchWindow.qml', 'ShortcutOverlay.qml', 'TaskbarPreview.qml')}
expected = {
    'shell.qml': ['calendarWindow', 'audioWindow', 'bluetoothWindow', 'batteryWindow', 'controllerWindow', 'graphicsWindow', 'networkWindow',
                  'nearbyWindow', 'weatherPopup', 'dockerWindow', 'ollamaWindow', 'quickSettingsContextMenu', 'trayMenuWindow',
                  'trayMenuFlyout', 'appContextMenu', 'taskbarBgMenu', 'powerMenu', 'powerSubMenu', 'startMenu', 'colorPaletteDialog'],
    'Settings.qml': ['settingsMenu'], 'SearchWindow.qml': ['root'], 'ShortcutOverlay.qml': ['root'], 'TaskbarPreview.qml': ['taskbarPreview'],
}
for name, ids in expected.items():
    for window in ids:
        assert re.search(r'BackgroundEffect\.blurRegion: GlassRegion \{ window: %s;' % window, files[name]), (name, window)
    if name != 'shell.qml':
        assert 'import Quickshell.Wayland' in files[name], name + ' needs the Wayland import'
assert 'GlassRegion { window: volumeOverlay' not in files['shell.qml'], 'the volume OSD is not glass (no_blur)'
print('PASS: %d glass popup windows give the compositor their blur shape' % sum(len(v) for v in expected.values()))
