#!/usr/bin/env python3
"""Hyprland (hyprbars) draws the window buttons, so GTK4's own window controls stay invisible: the Nautilus properties window showed a second
set of round buttons below the title bar on the host (reproduced 2026-11-30)."""
import re
from pathlib import Path

css = (Path(__file__).resolve().parents[1] / 'desktop/defaults/config/gtk-4.0/gtk.css').read_text()
block = re.search(r'windowcontrols,\s*windowcontrols > button\s*\{([^}]*)\}', css)
assert block, 'windowcontrols rule missing in the default gtk.css'
for needed in ('opacity: 0', 'min-width: 0', 'min-height: 0'):
    assert needed in block.group(1), needed
print('PASS: GTK4 window controls are hidden by the default gtk.css')
