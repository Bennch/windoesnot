#!/usr/bin/env python3
"""The desktop context menu has the hide/show icons entry wired to the hotkey toggle, and submenus ("New", "Send to") are shown inline:
a flyout was a second xdg_popup with its own pointer grab and stalled the menu on every hover over the row."""
from pathlib import Path
import re

source = (Path(__file__).resolve().parents[1] / 'desktop/config/hyprdesk/hyprdesk.py').read_text()
body = source[source.index('def plain_menu_popover('):source.index('class DesktopIcon(')]
assert 'sub = Gtk.Popover()' not in body and 'set_parent' not in body, 'no second popover surface for submenus'
assert 'menu-heading' in body and 'GLib.timeout_add' not in body, 'submenus inline under a heading, no hover timers'
assert '"desktopbg.toggle_icons"' in source and 'ti_action.connect("activate", lambda a, p: self.app._toggle_icons())' in source
for key in ('hide_icons', 'show_icons'):
    assert len(re.findall(rf'"{key}":', source)) == 2, f'{key} needs a German and an English text'
print('PASS: desktop menu shows submenus inline (no flyout surface), hide/show icons entry in both languages')
