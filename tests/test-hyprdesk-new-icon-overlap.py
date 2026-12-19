# Regression: a new desktop file must not land on the saved trash at (32,32).
import importlib.util, sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('hd', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
hd = importlib.util.module_from_spec(spec); spec.loader.exec_module(hd)
class FakeIcon:
    def __init__(self, mgr, spec, pos=None): self.spec, self.x, self.y = spec, pos['x'], pos['y']
trash = {'name': 'Papierkorb', 'x': 32, 'y': 32, 'is_trash': True, 'icon_name': 'x', 'cmd': []}
state = {'monitors': {'DP-1': {'icons': [trash]}}}
win = SimpleNamespace(monitor_id='DP-1', monitor=SimpleNamespace(get_geometry=lambda: SimpleNamespace(x=0, y=0, width=1920, height=1080)),
    app=SimpleNamespace(primary_monitor_id='DP-1', windows=[]), global_state=state, icons=[], trash_icon=None, show_trash=True,
    grid_size=16, is_trash_full=lambda: False, save_monitor_state=lambda: None)
win._slot_positions = lambda n, x, y, reserved=(): hd.MonitorWindow._slot_positions(win, n, x, y, reserved)
win._live_start_positions = lambda: None
item = {'name': 'Setup.exe', 'icon_name': 'x', 'cmd': [], 'file_path': '/x/Setup.exe'}
with patch.object(hd, 'DesktopIcon', FakeIcon), patch.object(hd, 'get_desktop_files', return_value=[item]):
    hd.MonitorWindow.load_desktop_icons(win)
pos = [(i.spec['name'], i.x, i.y) for i in win.icons]; print(pos)
assert len({(x, y) for _, x, y in pos}) == len(pos), 'overlap'
print('no overlap OK')
