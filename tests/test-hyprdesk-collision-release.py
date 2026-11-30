#!/usr/bin/env python3
"""check_collision returns True/False, not an icon. The release handler used collision_icon.spec['name'] in a debug f-string (always
evaluated): dropping an icon onto an occupied spot raised AttributeError before the free spot was searched and the position saved."""
import importlib.util
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'desktop/config/hyprdesk/hyprdesk.py').read_text()
assert "collision_icon.spec" not in source, 'collision_icon is a bool'
with tempfile.TemporaryDirectory(prefix='wdn-collision-') as temp:
    home = Path(temp)
    with patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config')):
        spec = importlib.util.spec_from_file_location('hyprdesk_collision_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)
        a, b = SimpleNamespace(x=100, y=100), SimpleNamespace(x=140, y=130)
        manager = SimpleNamespace(icons=[a, b])
        assert hd.MonitorWindow.check_collision(manager, a, 100, 100) is True, 'dropped almost on top of another icon'
        assert hd.MonitorWindow.check_collision(manager, a, 600, 600) is False
        # Next to another icon (one grid cell away) is a legal drop: it must stay where the user put it
        neighbour = SimpleNamespace(x=200, y=100)
        manager = SimpleNamespace(icons=[a, neighbour])
        assert hd.MonitorWindow.check_collision(manager, a, 100, 100) is False, 'a neighbouring icon one cell away is no collision'
        assert hd.MonitorWindow.check_collision(manager, a, 140, 100) is False, '60 px from the neighbour is still a drop next to it'
        assert hd.MonitorWindow.check_collision(manager, a, 160, 100) is True, 'only the overlap of more than half an icon relocates'
print('PASS: dropping an icon onto an occupied spot no longer crashes the release handler')
