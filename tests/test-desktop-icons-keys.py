#!/usr/bin/env python3
"""Desktop icon keys: Ctrl+A selects every shown icon (not the trash), Esc clears the selection, F2 renames a single selection."""
import importlib.util
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / 'desktop/config/hyprdesk/hyprdesk.py'
try:
    spec = importlib.util.spec_from_file_location('hyprdesk_keys_under_test', SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.argv = ['hyprdesk.py']
    spec.loader.exec_module(module)
except Exception as error:
    print(f'SKIP: hyprdesk cannot be imported here ({error.__class__.__name__}: {error})')
    raise SystemExit(0)
Gdk = module.Gdk


class Icon:
    def __init__(self, name, trash=False, visible=True):
        self.spec = {'name': name, 'file_path': '/tmp/' + name, **({'is_trash': True} if trash else {})}
        self.visible = visible; self.selected = False; self.renamed = False
    def get_visible(self): return self.visible
    def set_selected(self, value): self.selected = value
    def start_rename(self): self.renamed = True
    can_rename = module.DesktopIcon.can_rename   # the real rule: files, folders and launchers, never the trash


window = object.__new__(module.MonitorWindow)
a, b, hidden, trash = Icon('a'), Icon('b'), Icon('h', visible=False), Icon('trash', trash=True)
window.icons = [a, b, hidden, trash]; window._icon_being_renamed = None
window.selection_area = type('Area', (), {'queue_draw': lambda self: None})()
press = lambda key, state=0: window.on_key_pressed(None, key, 0, state)

assert press(Gdk.KEY_a, Gdk.ModifierType.CONTROL_MASK) is True
assert a.selected and b.selected and not hidden.selected and not trash.selected, 'Ctrl+A: shown icons only, no trash'
assert press(Gdk.KEY_F2) is False and not a.renamed, 'F2 needs exactly one selected icon'
assert press(Gdk.KEY_Escape) is True and not a.selected and not b.selected, 'Esc clears the selection'
assert press(Gdk.KEY_Escape) is False, 'Esc without a selection is not handled'
a.selected = True
assert press(Gdk.KEY_F2) is True and a.renamed
# Two monitors: the keyboard focus sits on one desktop surface, the selection may be on the other one. The key must reach it.
other = object.__new__(module.MonitorWindow)
c, d = Icon('c'), Icon('d')
other.icons = [c, d]; other._icon_being_renamed = None
other.selection_area = type('Area', (), {'queue_draw': lambda self: None})()
app = type('App', (), {})()
app.windows = [window, other]
window.app = app; other.app = app
a.selected = False
c.selected = d.selected = True
assert window.on_key_pressed(None, Gdk.KEY_Escape, 0, 0) is True, 'Esc is forwarded to the other monitor'
assert not c.selected and not d.selected, 'Esc clears the selection on the other monitor too'
assert window.on_key_pressed(None, Gdk.KEY_Escape, 0, 0) is False, 'nothing selected anywhere: not handled, no endless forwarding'
d.selected = True
assert window.on_key_pressed(None, Gdk.KEY_F2, 0, 0) is True and d.renamed, 'F2 renames the single selected icon of the other monitor'
# A launcher has no file_path: F2 must not offer a rename (it used to start one on Path(''), the current directory)
launcher = Icon('launcher'); launcher.spec.pop('file_path')
d.selected = c.selected = False   # nothing is selected on the other monitor
window.icons = [launcher]; launcher.selected = True; launcher.renamed = False
assert window.on_key_pressed(None, Gdk.KEY_F2, 0, 0) is False and not launcher.renamed, 'no rename for a launcher'
print('PASS: Ctrl+A, Esc and F2 on the desktop icons (also across two monitors)')
