#!/usr/bin/env python3
"""The taskbar menu sits on a translucent blur surface: a fading hover colour repaints it on every frame and made it flicker
(the other menus switch the hover colour at once). Its hover highlights must not be animated."""
import re
from pathlib import Path

source = (Path(__file__).resolve().parents[1] / 'desktop/config/quickshell/default/shell.qml').read_text()
start = source.index('id: taskbarBgMenu')
end = source.index('// Weather Popup', start)
block = source[start:end]
assert 'Behavior on color' not in block, 'hover colour animation in the taskbar menu'
assert block.count('hovered') >= 6, 'taskbar menu hover handling missing'
print('PASS: taskbar menu hover highlights are not animated (no flicker on the blur surface)')
