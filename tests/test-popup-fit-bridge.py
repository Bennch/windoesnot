#!/usr/bin/env python3
"""Dynamic popup fitting must use the Lua-aware Hyprland bridge."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
qml = (ROOT / 'desktop/config/quickshell/default/shell.qml').read_text()
start = qml.index('function popupFitCommand(')
end = qml.index('\n    }', start)
function = qml[start:end]

assert 'popupFitCommand("quickshell-weather"' in qml
assert 'popupFitCommand("quickshell-battery"' in qml
assert 'popupFitCommand("quickshell-nearby"' in qml
assert not re.search(r'(?<![\w-])hyprctl dispatch', function), 'plain hyprctl dispatch cannot call Lua dispatchers'
assert 'windoesnot-hyprctl dispatch resizewindowpixel' in function
assert 'windoesnot-hyprctl dispatch movewindowpixel' in function
assert 'exact ' in function and 'title:' in function
print('PASS: popup fitting uses the Lua-aware bridge')
