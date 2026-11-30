#!/usr/bin/env python3
"""The desktop context menu has the hide/show icons entry wired to the hotkey toggle, and the New flyout keeps its default grab
(set_autohide(False) broke clicks on the flyout items: a click on a popup outside the grab dismisses the whole menu)."""
from pathlib import Path
import re

source = (Path(__file__).resolve().parents[1] / 'desktop/config/hyprdesk/hyprdesk.py').read_text()
assert 'sub.set_autohide(False)' not in source, 'flyout without grab broke the menu'
assert 'sub = Gtk.Popover()' in source, 'New stays a popup menu (flyout)'
assert '"desktopbg.toggle_icons"' in source and 'ti_action.connect("activate", lambda a, p: self.app._toggle_icons())' in source
for key in ('hide_icons', 'show_icons'):
    assert len(re.findall(rf'"{key}":', source)) == 2, f'{key} needs a German and an English text'
assert 'GLib.timeout_add(120, later)' in source, 'flyout closes 120 ms after the pointer reaches another row'
body = source[source.index('def hide_soon():'):source.index('def item_button(')]
assert body.index('remove_css_class("active")') < body.index('GLib.timeout_add'), 'parent highlight must go at once, not with the timer'
assert 'keylog_name' in source and 'Gdk.keyval_name(keyval)' not in source[source.index('def keylog('):source.index('def debug(')] + source[source.index('seen = Gtk.EventControllerKey()'):source.index('# Keyboard-Events')], 'diagnosis must not log typed keys'
print('PASS: desktop menu flyout keeps its grab, hide/show icons entry in both languages')
