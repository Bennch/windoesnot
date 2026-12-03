#!/usr/bin/env python3
"""Menu 'Hide' for desktop icons: one or many, kept in icons.json, never deleted, trash and hotkey untouched."""
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory(prefix='wdn-hide-icons-') as temp:
    with patch.dict(os.environ, HOME=temp, XDG_DATA_HOME=str(Path(temp) / 'data')):
        spec = importlib.util.spec_from_file_location('hyprdesk_hide_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)

        def make(name, **extra):
            ic = SimpleNamespace(spec={'name': name, 'icon_name': 'x', 'cmd': ['true'], 'file_path': f'/x/{name}', **extra},
                                 x=32, y=32, hidden=False, selected=False, visible=True, _being_transferred=False)
            ic.set_visible = lambda v, ic=ic: setattr(ic, 'visible', v)
            ic.set_selected = lambda v, ic=ic: setattr(ic, 'selected', v)
            return ic

        a, b, c = make('a'), make('b'), make('c')
        trash = make('Papierkorb', is_trash=True)
        saved = []
        area = SimpleNamespace(queue_draw=lambda: None)
        mon = SimpleNamespace(icons=[a, b, c, trash], selection_area=area, icons_hidden=False,
                              app=SimpleNamespace(icons_hidden=False), save_monitor_state=lambda: saved.append(1))
        mon.hide_icons_by_refs = lambda icons: hd.MonitorWindow.hide_icons_by_refs(mon, icons)
        mon.hidden_icon_count = lambda: hd.MonitorWindow.hidden_icon_count(mon)

        # multi-selection incl. the trash by accident: trash is skipped, selection highlight is cleared, state saved once
        a.selected = b.selected = trash.selected = True
        mon.hide_icons_by_refs([a, b, trash])
        assert a.hidden and b.hidden and not c.hidden and not trash.hidden
        assert not a.visible and not b.visible and c.visible and trash.visible
        assert not a.selected and not b.selected
        assert len(saved) == 1 and mon.hidden_icon_count() == 2
        mon.hide_icons_by_refs([a])          # already hidden: nothing to save
        assert len(saved) == 1

        # menu action: on a selected icon it hides the whole selection, on an unselected one only itself
        d, e, f = make('d'), make('e'), make('f')
        mon.icons += [d, e, f]
        d.selected = e.selected = True
        d.manager = e.manager = f.manager = mon
        hd.DesktopIcon.on_hide_selected(d, None, None)
        assert d.hidden and e.hidden and not f.hidden
        f.selected = False
        g = make('g'); g.manager = mon; mon.icons.append(g)
        hd.DesktopIcon.on_hide_selected(g, None, None)    # right click on an unselected icon: only that one
        assert g.hidden and not f.hidden
        mon.show_hidden = lambda: hd.MonitorWindow.show_hidden_icons(mon)
        mon.show_hidden(); mon.icons[:] = [a, b, c, trash]; a.hidden = b.hidden = True; a.visible = b.visible = False
        saved.clear(); saved.extend([1])

        # persisted with its place; to_dict of a hidden icon carries the flag, a shown one does not
        shown = hd.DesktopIcon.to_dict(c)
        gone = hd.DesktopIcon.to_dict(a)
        assert 'hidden' not in shown and gone['hidden'] is True and gone['x'] == 32

        # the hotkey (Super+Shift+D) toggle keeps menu-hidden icons hidden when the others come back
        hd.MonitorWindow.set_icons_hidden(SimpleNamespace(icons=mon.icons, trash_icon=trash, selection_area=area), True)
        hd.MonitorWindow.set_icons_hidden(SimpleNamespace(icons=mon.icons, trash_icon=trash, selection_area=area), False)
        assert not a.visible and not b.visible and c.visible

        # 'Show hidden icons' brings them back, nothing else changes
        hd.MonitorWindow.show_hidden_icons(mon)
        assert a.visible and b.visible and not a.hidden and not b.hidden and mon.hidden_icon_count() == 0
        assert len(saved) == 2

        # a hidden icon is not in the way: dropping onto its (empty-looking) place does not snap the dragged icon away
        mover = make('mover'); mover.x, mover.y = 300, 300
        ghost = make('ghost'); ghost.x, ghost.y = 300, 300
        col = SimpleNamespace(icons=[mover, ghost], icons_hidden=False)
        assert hd.MonitorWindow.check_collision(col, mover, 300, 300), 'a visible icon still collides'
        ghost.hidden = True
        assert not hd.MonitorWindow.check_collision(col, mover, 300, 300), 'hidden icon must not block the spot'
        ghost.hidden = False
        col.icons_hidden = True     # the hotkey hides everything but the trash: the same rule
        assert not hd.MonitorWindow.check_collision(col, mover, 300, 300)
        tr_icon = make('Papierkorb', is_trash=True); tr_icon.x, tr_icon.y = 300, 300
        col.icons.append(tr_icon)
        assert hd.MonitorWindow.check_collision(col, mover, 300, 300), 'the trash stays shown, so it still collides'
        assert hd.icon_is_shown(col, tr_icon) and not hd.icon_is_shown(col, ghost)

        # the menu entries and translations exist in both languages
        src = (ROOT / 'desktop/config/hyprdesk/hyprdesk.py').read_text()
        for key in ('hide_n', 'show_hidden_n'):
            assert src.count(f'"{key}":') == 2, key
        assert hd.tr('hide_n', 'de', n=3) == '3 Symbole ausblenden'
        assert 'Show hidden' in hd.tr('show_hidden_n', 'en', n=2)
print('PASS: hiding desktop icons via menu is persistent, safe for trash/hotkey, reversible')
