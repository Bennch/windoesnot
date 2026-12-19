#!/usr/bin/env python3
"""Fixture checks for trash persistence and one-monitor placement without a compositor."""
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory(prefix='windoesnot-trash-test-') as temp:
    home = Path(temp) / 'home'
    home.mkdir()
    with patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config')):
        spec = importlib.util.spec_from_file_location('hyprdesk_trash_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)

        settings = Path(temp) / 'settings.txt'
        settings.write_text('primaryMonitor=DP-1\n', encoding='utf-8')
        monitors = SimpleNamespace(get_n_items=lambda: 2,
                                   get_item=lambda index: [SimpleNamespace(get_connector=lambda: 'HDMI-A-1'),
                                                           SimpleNamespace(get_connector=lambda: 'DP-1')][index])
        with patch.object(hd, 'QUICKSHELL_SETTINGS', settings):
            assert hd.configured_primary(monitors, 'HDMI-A-1') == 'DP-1'
            settings.write_text('primaryMonitor=missing\n', encoding='utf-8')
            assert hd.configured_primary(monitors, 'HDMI-A-1') == 'HDMI-A-1'

        trash = {'name': 'Papierkorb', 'x': 224, 'y': 96, 'is_trash': True, 'cmd': ['nautilus', 'trash:///']}
        state = {'monitors': {'DP-1': {'icons': [trash.copy()]}, 'HDMI-A-1': {'icons': []}}}
        monitor = SimpleNamespace(monitor_id='DP-1', icons=[], global_state=state)
        with patch.object(hd, 'STATE_PATH', Path(temp) / 'icons.json'):
            hd.MonitorWindow.save_monitor_state(monitor)
            saved = json.loads((Path(temp) / 'icons.json').read_text())
            assert saved['monitors']['DP-1']['icons'] == [trash]

            english_trash = {**trash, 'name': 'Trash'}
            english_state = {'monitors': {'DP-1': {'icons': [english_trash]}}}
            english_monitor = SimpleNamespace(monitor_id='DP-1', icons=[], global_state=english_state)
            hd.MonitorWindow.save_monitor_state(english_monitor)
            assert english_state['monitors']['DP-1']['icons'] == [english_trash], 'hidden English Trash must retain its position'

        class FakeIcon:
            def __init__(self, manager, item, pos):
                self.spec = item
                self.pos = pos
            def to_dict(self):
                return {**self.spec, **self.pos}

        def window(name, global_state):
            return SimpleNamespace(monitor_id=name,
                monitor=SimpleNamespace(get_geometry=lambda: SimpleNamespace(x=0, y=0)),
                app=SimpleNamespace(primary_monitor_id='DP-1', windows=[]),
                global_state=global_state, icons=[], trash_icon=None, show_trash=True,
                is_trash_full=lambda: False, save_monitor_state=lambda: None,
                _slot_positions=lambda n, x, y, reserved=(): [{'x': 32, 'y': 32}] * n,
                _live_start_positions=lambda: None)

        # A saved trash on the secondary monitor wins over primary placement.
        for saved_monitor, expected in [('HDMI-A-1', 'HDMI-A-1'), (None, 'DP-1')]:
            state = {'monitors': {'DP-1': {'icons': []}, 'HDMI-A-1': {'icons': []}}}
            if saved_monitor:
                state['monitors'][saved_monitor]['icons'] = [trash.copy()]
            windows = [window(name, state) for name in ('DP-1', 'HDMI-A-1')]
            with patch.object(hd, 'DesktopIcon', FakeIcon), patch.object(hd, 'get_desktop_files', return_value=[]):
                for win in windows:
                    hd.MonitorWindow.load_desktop_icons(win)
            drawn = [win.monitor_id for win in windows if any(i.spec.get('is_trash') for i in win.icons)]
            assert drawn == [expected], (saved_monitor, drawn)
print('hyprdesk trash state and placement OK')
