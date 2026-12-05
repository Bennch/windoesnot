#!/usr/bin/env python3
"""Dragging a desktop icon onto another program's window becomes a real drag and drop (files go to Nautilus & co.);
bringing it back to the desktop is an ordinary move."""
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='wdn-handoff-') as temp:
    with patch.dict(os.environ, HOME=temp):
        spec = importlib.util.spec_from_file_location('hyprdesk_handoff_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)

    # ---- which windows can take the files ----
    clients = [
        {'address': '0xfm', 'class': 'org.gnome.Nautilus', 'title': 'Files', 'mapped': True, 'hidden': False, 'at': [100, 100], 'size': [800, 600],
         'workspace': {'id': 3}, 'floating': False, 'focusHistoryID': 1},
        {'address': '0xff', 'class': 'firefox', 'title': 'Page', 'mapped': True, 'hidden': False, 'at': [50, 50], 'size': [900, 700],
         'workspace': {'id': 3}, 'floating': True, 'focusHistoryID': 0},
        {'address': '0xshell', 'class': 'org.quickshell', 'title': 'quickshell-settings', 'mapped': True, 'hidden': False, 'at': [0, 0], 'size': [900, 700],
         'workspace': {'id': 3}, 'floating': True, 'focusHistoryID': 2},
        {'address': '0xaway', 'class': 'firefox', 'title': 'Other desk', 'mapped': True, 'hidden': False, 'at': [0, 0], 'size': [900, 700],
         'workspace': {'id': 7}, 'floating': False, 'focusHistoryID': 3},
        {'address': '0xhid', 'class': 'foot', 'title': 'hidden', 'mapped': True, 'hidden': True, 'at': [0, 0], 'size': [900, 700],
         'workspace': {'id': 3}, 'floating': False, 'focusHistoryID': 4},
        {'address': '0xmin', 'class': 'foot', 'title': 'minimized', 'mapped': True, 'hidden': False, 'at': [0, 0], 'size': [900, 700],
         'workspace': {'id': -98, 'name': 'special:minimized'}, 'floating': False, 'focusHistoryID': 5},
    ]
    monitors = [{'name': 'DP-2', 'activeWorkspace': {'id': 3}, 'specialWorkspace': {'id': 0, 'name': ''}},
                {'name': 'DP-1', 'activeWorkspace': {'id': 2}, 'specialWorkspace': {'id': 0, 'name': ''}}]

    def fake_run(cmd, **kwargs):
        return SimpleNamespace(stdout=json.dumps(clients if cmd[1] == 'clients' else monitors), returncode=0)

    with patch.object(hd.subprocess, 'run', fake_run):
        windows = hd.drop_windows()
    assert {w['address'] for w in windows} == {'0xfm', '0xff'}, windows   # shell, other desk, hidden, minimized: no
    assert next(w for w in windows if w['address'] == '0xfm')['file_manager']
    assert not next(w for w in windows if w['address'] == '0xff')['file_manager']
    with patch.object(hd.subprocess, 'run', lambda *a, **k: (_ for _ in ()).throw(OSError('no hyprctl'))):
        assert hd.drop_windows() == []
    assert hd.window_at(windows, 200, 200)['address'] == '0xff'        # floating lies above tiled
    assert hd.window_at(windows, 960, 400) is None                      # right of both
    assert hd.window_at(windows, 60, 60)['address'] == '0xff'
    assert hd.window_at(windows, 5000, 5000) is None

    # ---- when does the drag leave the desktop ----
    class Icon:
        def __init__(self, name, x, y, path=None):
            self.spec = {'name': name, 'file_path': path} if path else {'name': name, 'is_trash': True}
            self.x, self.y = x, y
            self._dragging = self._was_dragging = True
            self._over_trash = True
            self._delete_overlay = None
            self._press_start = (10, 20)
            self.opacity = 0.5
            self.released = []
        def set_opacity(self, v): self.opacity = v
        def on_released(self, g, n, x, y): self.released.append((x, y)); self._dragging = False

    def window(**extra):
        moves = []
        geo = SimpleNamespace(x=1000, y=500, width=2560, height=1440)
        w = SimpleNamespace(monitor=SimpleNamespace(get_geometry=lambda: geo), overlay=SimpleNamespace(move=lambda i, x, y: moves.append((i.spec['name'], x, y))),
                            selection_area=SimpleNamespace(queue_draw=lambda: None), _dragged_icon=None, moves=moves, _last_ptr=(0, 0), **extra)
        return w

    def session(win, icons, **extra):
        ds = hd.DragSession()
        ds.active, ds.source_win, ds.current_win = True, win, win
        ds.source_icons, ds.source_icon = icons, icons[0]
        ds.start_positions = {i: (i.x, i.y) for i in icons}
        ds.press_offset_x, ds.press_offset_y = 10, 20
        for k, v in extra.items(): setattr(ds, k, v)
        win.app = SimpleNamespace(drag_session=ds)
        return ds

    file_icon = Icon('doc', 300, 200, '/tmp/doc.txt')
    win = window()
    ds = session(win, [file_icon], windows=windows)
    started = []
    win._start_handoff = lambda primary: started.append(primary) or True
    win._dwell_fire = lambda *args: False
    # the monitor starts at (1000, 500): local (x, y) is global (1000 + x, 500 + y)
    windows[0]['rect'] = (100, 100, 800, 900)
    assert hd.MonitorWindow._handoff_check(win, -400, 450, file_icon) is True and started == [file_icon]   # global (600, 950): Nautilus only
    started.clear()
    assert hd.MonitorWindow._handoff_check(win, 3000, 3000, file_icon) is False and not started           # empty desktop
    # another program: not at once, a dwell timer is set
    timers = []
    with patch.object(hd.GLib, 'timeout_add', lambda ms, fn, *a: timers.append((ms, fn, a)) or 1):
        assert hd.MonitorWindow._handoff_check(win, -900, -400, file_icon) is False                        # global (100, 100): Firefox
    assert not started and timers and timers[0][0] == hd.HANDOFF_DWELL_MS and ds.dwell_target == '0xff'
    # the pointer is still there and the button down -> the timer hands over
    win._last_ptr = (-900, -400)
    file_icon._dragging = True
    hd.MonitorWindow._dwell_fire(win, ds, file_icon, '0xff')
    assert started == [file_icon]
    # ... but not when it moved on or the button was released
    started.clear(); win._last_ptr = (3000, 3000)
    hd.MonitorWindow._dwell_fire(win, ds, file_icon, '0xff'); assert not started
    win._last_ptr = (-900, -400); file_icon._dragging = False
    hd.MonitorWindow._dwell_fire(win, ds, file_icon, '0xff'); assert not started
    # a proxy on another monitor is active: stays a plain move
    ds.current_win = object(); file_icon._dragging = True
    assert hd.MonitorWindow._handoff_check(win, -400, 450, file_icon) is False and not started

    # ---- the handoff itself ----
    other = Icon('pic', 500, 200, '/tmp/pic.png'); trash = Icon('trash', 900, 900)
    src = Path(temp) / 'real.txt'; src.write_text('x'); file_icon.spec['file_path'] = str(src)
    win = window(_icon_path=lambda icon: Path(icon.spec['file_path']) if icon.spec.get('file_path') else None,
                 win=SimpleNamespace(get_surface=lambda: object()))
    file_icon.x, file_icon.y = 777, 666                                    # moved away while dragging
    ds = session(win, [file_icon, trash]); ds.start_positions[file_icon] = (300, 200)
    ds.start_positions[trash] = (900, 900)
    connected = {}
    fake_drag = SimpleNamespace(connect=lambda name, fn: connected.update({name: fn}))
    seat = SimpleNamespace(get_pointer=lambda: object())
    begun = []
    with patch.object(hd.Gdk.Display, 'get_default', lambda: SimpleNamespace(get_default_seat=lambda: seat)), \
         patch.object(hd.Gdk.Drag, 'begin', lambda *a: begun.append(a) or fake_drag), \
         patch.object(hd.Gtk.DragIcon, 'set_from_paintable', lambda *a: None), \
         patch.object(hd.Gtk.WidgetPaintable, 'new', lambda w: object()):
        assert hd.MonitorWindow._start_handoff(win, file_icon) is True
    assert ds.handoff and ds.handoff_paths == [src]                      # the trash icon is not a file
    assert begun[0][3] == hd.Gdk.DragAction.COPY | hd.Gdk.DragAction.MOVE
    assert (file_icon.x, file_icon.y) == (300, 200) and ('doc', 300, 200) in win.moves   # icon back on its place
    assert set(connected) == {'dnd-finished', 'cancel'}
    # compositor refuses: the normal move goes on
    ds2 = session(win, [file_icon]); ds2.start_positions[file_icon] = (300, 200)
    with patch.object(hd.Gdk.Display, 'get_default', lambda: SimpleNamespace(get_default_seat=lambda: seat)), \
         patch.object(hd.Gdk.Drag, 'begin', lambda *a: None):
        assert hd.MonitorWindow._start_handoff(win, file_icon) is False and not ds2.handoff
    # only the trash: nothing to hand over
    ds3 = session(win, [trash])
    assert hd.MonitorWindow._start_handoff(win, trash) is False

    # ---- the end of the drag ----
    ds = session(win, [file_icon, trash]); ds.handoff = True
    win._dragged_icon = file_icon
    hd.MonitorWindow._end_handoff(win)
    fresh = win.app.drag_session
    assert not file_icon._dragging and not file_icon._was_dragging and file_icon.opacity == 1.0 and win._dragged_icon is None
    assert fresh.handoff is False and not fresh.active                  # session reset
    hd.MonitorWindow._end_handoff(win)                                    # idempotent

    # ---- back on the desktop: an ordinary move ----
    a, b = Icon('a', 300, 200, '/tmp/a'), Icon('b', 396, 200, '/tmp/b')
    win = window(grid_size=16)
    ds = session(win, [a, b]); ds.handoff = True; ds.handoff_paths = [Path('/tmp/a'), Path('/tmp/b')]
    hd.MonitorWindow._place_handoff_icons(win, 810, 520)                 # dropped 510 right / 300 down of where it was grabbed (300+10, 200+20)
    assert (a.x, a.y) == (800, 496) and (b.x, b.y) == (896, 496)      # snapped to the 16 px grid
    assert a.released and not b.released                                # primary finishes like a normal drag (trash, free spot, save)
    # dropped on another monitor's desktop: nothing is moved
    c = Icon('c', 100, 100, '/tmp/c'); other_win = window(grid_size=16)
    ds = session(other_win, [c]); ds.source_win = object()
    hd.MonitorWindow._place_handoff_icons(other_win, 50, 50)
    assert (c.x, c.y) == (100, 100) and not c.released

    # ---- what a dragged icon offers ----
    content = hd.drag_content([Path('/tmp/a b.txt')])
    assert content.ref_formats().contain_mime_type('text/uri-list')
    assert content.ref_formats().contain_gtype(hd.Gdk.FileList)
print('PASS: dragging an icon onto another program becomes a real drag and drop; back on the desktop it is a move')
