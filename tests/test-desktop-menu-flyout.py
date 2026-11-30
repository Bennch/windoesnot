#!/usr/bin/env python3
"""Desktop context menus (background and icon) run WITHOUT a compositor grab: after a menu with the New flyout (two nested grabbing popups)
Del/Esc/F2 stopped reaching the desktop although it reported keyboard focus (host log: Hyprland saw the key, the desktop did not).
Without a grab the menu must be dismissed by hand (desktop click, Esc, real loss of keyboard focus); New stays a flyout popup;
the hide/show icons entry stays wired to the hotkey toggle."""
from pathlib import Path
import re

source = (Path(__file__).resolve().parents[1] / 'desktop/config/hyprdesk/hyprdesk.py').read_text()
body = source[source.index('def plain_menu_popover('):source.index('class DesktopIcon(')]
assert 'popover.set_autohide(False)' in body and 'sub.set_autohide(False)' in body, 'menu and flyout both without grab'
assert 'sub = Gtk.Popover()' in body, 'New stays a popup menu (flyout)'
assert 'def track_menu(app, popover)' in source and 'def close_menu(app)' in source
assert source.count('track_menu(self.app, popover)') + source.count('track_menu(self.manager.app, popover)') == 2, 'both menus register'
assert 'dismiss.connect("pressed", lambda *_args: close_menu(self.app))' in source and 'dismiss.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)' in source, 'a desktop click dismisses the menu'
assert 'BUTTON_PRESS' not in source[source.index('def on_raw_event'):source.index('def on_selection_pressed')], 'dismissal lives on the window, not in the overlay handler'
assert 'keyval == Gdk.KEY_Escape and close_menu(' in source, 'Esc dismisses the menu'
assert 'GLib.timeout_add(350' in source and 'notify::is-active", on_active_changed' in source, 'a real focus loss dismisses the menu'
assert 'GLib.timeout_add(120, later)' in body, 'flyout closes 120 ms after the pointer reaches another row'
hide = body[body.index('def hide_soon():'):body.index('def item_button(')]
assert hide.index('remove_css_class("active")') < hide.index('GLib.timeout_add'), 'parent highlight goes at once'
assert '"desktopbg.toggle_icons"' in source and 'ti_action.connect("activate", lambda a, p: self.app._toggle_icons())' in source
for key in ('hide_icons', 'show_icons'):
    assert len(re.findall(rf'"{key}":', source)) == 2, f'{key} needs a German and an English text'
assert 'refresh_keyboard_focus' not in source, 'focus hack removed'
print('PASS: desktop menus have no grab and are dismissed by hand, New stays a flyout, hide/show icons entry in both languages')
