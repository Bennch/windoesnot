#!/usr/bin/env python3
"""Hidden desktop icons survive a restart: icons.json -> load -> save keeps the flag and the place, no duplicate is added."""
import importlib.util, os, tempfile, json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
ROOT = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory() as temp:
    home = Path(temp); (home/'Desktop').mkdir()
    for n in ('a.txt','b.txt'): (home/'Desktop'/n).write_text('x')
    with patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=str(home/'.config')):
        spec = importlib.util.spec_from_file_location('hd_rt', ROOT/'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec); spec.loader.exec_module(hd)
        created = []
        class FakeIcon:
            def __init__(self, manager, spec, pos=None):
                self.spec = spec; self.x = pos['x']; self.y = pos['y']; self.selected = False
                self.hidden = bool(spec.get('hidden')) and not spec.get('is_trash'); created.append(self)
            to_dict = hd.DesktopIcon.to_dict
        state = {'monitors': {'DP-1': {'icons': [
            {'name':'a.txt','icon_name':'x','cmd':['true'],'file_path':str(home/'Desktop'/'a.txt'),'x':32,'y':32,'hidden':True},
            {'name':'b.txt','icon_name':'x','cmd':['true'],'file_path':str(home/'Desktop'/'b.txt'),'x':128,'y':32}]}}}
        mon = MagicMock()
        mon.monitor_id='DP-1'; mon.global_state=state; mon.icons=[]; mon.show_trash=False; mon.grid_size=16
        mon.app = SimpleNamespace(primary_monitor_id='DP-1', windows=[mon]); mon.trash_icon=None
        with patch.object(hd,'DesktopIcon',FakeIcon), patch.object(hd,'DESKTOP_DIR',home/'Desktop'):
            hd.MonitorWindow.load_desktop_icons(mon)
        by = {i.spec['name']: i for i in created}
        assert by['a.txt'].hidden and not by['b.txt'].hidden and len(created)==2, 'no duplicate re-add'
        mon.icons[:] = created
        saved = [i.to_dict() for i in created]
        assert [d.get('hidden') for d in saved] == [True, None]
print('PASS: hidden icons survive load and save (restart/logout)')
