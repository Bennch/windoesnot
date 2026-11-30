#!/usr/bin/env python3
"""Cross-monitor icon moves update both monitor states and retain the files."""
import importlib.util
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='wdn-cross-monitor-') as temp:
    with patch.dict(os.environ, HOME=temp):
        spec = importlib.util.spec_from_file_location('hyprdesk_cross_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)

        class Icon:
            def __init__(self, manager, spec, pos):
                self.spec, self.x, self.y = spec, pos['x'], pos['y']
                self.selected = False
                self._dragging = self._was_dragging = self._over_trash = False
                self._delete_overlay = None
            def set_opacity(self, value): pass
            def unparent(self): pass
            def set_selected(self, value): self.selected = value

        state = {'monitors': {
            'DP-1': {'icons': [{'name': 'one', 'x': 40, 'y': 50}, {'name': 'two', 'x': 140, 'y': 70}]},
            'HDMI-A-1': {'icons': []}}}
        one = Icon(None, {'name': 'one', 'icon_name': 'text', 'cmd': ['xdg-open', '/tmp/one'], 'file_path': '/tmp/one'}, {'x': 40, 'y': 50})
        two = Icon(None, {'name': 'two', 'icon_name': 'text', 'cmd': ['xdg-open', '/tmp/two'], 'file_path': '/tmp/two'}, {'x': 140, 'y': 70})
        two.selected = True
        draw = SimpleNamespace(queue_draw=lambda: None)
        source = SimpleNamespace(monitor_id='DP-1', global_state=state, icons=[one, two], selection_area=draw, _dragged_icon=one)
        target = SimpleNamespace(monitor_id='HDMI-A-1', global_state=state, icons=[], monitor=SimpleNamespace(get_geometry=lambda: SimpleNamespace(width=800, height=600)))
        resets = []
        drag = SimpleNamespace(active=True, current_win=target, source_win=source, source_icon=one,
            source_icons=[one, two], proxy_widgets=[], proxy_x=200, proxy_y=100, reset=lambda: resets.append(True))
        app = SimpleNamespace(drag_session=drag)
        source.app = app
        with patch.object(hd, 'DesktopIcon', Icon), patch.object(hd, 'save_state') as save:
            hd.MonitorWindow._commit_cross_monitor_drop(source)
        assert source.icons == [] and len(target.icons) == 2
        assert [(i.x, i.y) for i in target.icons] == [(200, 100), (300, 120)]
        assert target.icons[1].selected
        assert state['monitors']['DP-1']['icons'] == []
        assert [(i['name'], i['x'], i['y']) for i in state['monitors']['HDMI-A-1']['icons']] == [('one', 200, 100), ('two', 300, 120)]
        assert save.call_count == 1 and resets
print('PASS: cross-monitor icon move persists both sides')
