#!/usr/bin/env python3
"""Keyboard, menu, and drag-to-trash paths all trash the selected file."""
import importlib.util
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='wdn-delete-paths-') as temp:
    with patch.dict(os.environ, HOME=temp, XDG_DATA_HOME=str(Path(temp) / 'data')):
        spec = importlib.util.spec_from_file_location('hyprdesk_delete_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)
        path = Path(temp) / 'document.txt'
        path.write_text('keep in fixture')
        calls, removed = [], []
        fake_file = SimpleNamespace(trash=lambda arg: calls.append(arg))
        icon = SimpleNamespace(spec={'name': 'document.txt', 'file_path': str(path)}, selected=True,
            x=110, y=110, _dragging=True, _was_dragging=False, _being_transferred=False,
            _over_trash=False, _delete_overlay=None, set_opacity=lambda value: None)
        trash = SimpleNamespace(spec={'is_trash': True}, x=100, y=100, selected=False)
        manager = SimpleNamespace(icons=[icon, trash], trash_icon=trash, _dragged_icon=icon,
            _icon_being_renamed=None, remove_icons_by_refs=lambda icons: removed.extend(icons),
            reload_icons=lambda: None)
        icon.manager = manager
        with patch.object(hd.Gio.File, 'new_for_path', return_value=fake_file), patch.object(hd.GLib, 'timeout_add', return_value=1):
            assert hd.MonitorWindow._on_key_pressed_local(manager, None, hd.Gdk.KEY_Delete, 0, 0)
            assert removed == [icon] and len(calls) == 1
            removed.clear()
            hd.DesktopIcon.on_delete(icon, None, None)
            assert removed == [icon] and len(calls) == 2
            removed.clear()
            hd.DesktopIcon.on_released(icon, None, 1, 0, 0)
            assert removed == [icon] and len(calls) == 3
print('PASS: Del, menu, and drag-to-trash use Gio trash')
