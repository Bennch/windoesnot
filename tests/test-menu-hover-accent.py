#!/usr/bin/env python3
"""Hover highlights of the shell menus use the accent colour (UiI.Glass.hover), like the desktop context menu, not a fixed grey."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
shell = (root / 'desktop/config/quickshell/default/shell.qml').read_text()
glass = (root / 'desktop/config/quickshell/default/i18n/Glass.qml').read_text()
assert 'function hover(accent)' in glass and '0.35' in glass
assert '#4A4A4D' not in shell, 'grey menu hover left in shell.qml'
assert shell.count('UiI.Glass.hover(settingsMenu.accentColor)') >= 30, 'menus lost the accent hover'
desk = (root / 'desktop/config/hyprdesk/hyprdesk.py').read_text()
assert 'rgba({r}, {g}, {b}, 0.35)' in desk, 'desktop menu hover changed: keep both in step'
print('PASS: menu hover highlights use the accent colour at 35 % on the shell and the desktop')
