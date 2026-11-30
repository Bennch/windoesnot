#!/usr/bin/env python3
"""Create and rename desktop files in an isolated HOME without a compositor."""
import importlib.util
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='wdn-desktop-create-') as temp:
    home = Path(temp) / 'home'
    home.mkdir()
    desktop = home / 'Desktop'
    desktop.mkdir()
    with patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config')):
        spec = importlib.util.spec_from_file_location('hyprdesk_create_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)

        class Icon:
            def __init__(self, manager, spec, pos):
                self.manager, self.spec, self.pos = manager, spec, pos
            def to_dict(self):
                return {**self.spec, **self.pos}

        window = SimpleNamespace(icons=[], saved=0, grid_size=16)
        window._unique_desktop_path = lambda name, suffix='': hd.MonitorWindow._unique_desktop_path(window, name, suffix)
        def save(): window.saved += 1
        window.save_monitor_state = save
        with patch.object(hd, 'DESKTOP_DIR', desktop), patch.object(hd, 'DesktopIcon', Icon):
            hd.MonitorWindow.on_new_folder(window, 'en', 55, 70)
            hd.MonitorWindow.on_new_folder(window, 'en', 55, 70)
            hd.MonitorWindow.on_new_document(window, 'en', 75, 90)
        assert sorted(p.name for p in desktop.iterdir()) == ['New Document.txt', 'New Folder', 'New Folder 2']
        assert window.saved == 3
        assert window.icons[0].pos == {'x': 48, 'y': 64}
        assert window.icons[2].pos == {'x': 80, 'y': 96}
        assert (desktop / 'New Document.txt').read_text() == ''

        icon = SimpleNamespace(spec=window.icons[2].spec, manager=window,
            _rename_done=False, _rename_escape=False,
            _rename_entry_ref=SimpleNamespace(get_text=lambda: 'Notes.txt'),
            _original_name='New Document.txt',
            _original_file_path=str(desktop / 'New Document.txt'),
            _rename_popover=object(),
            icon_label=SimpleNamespace(set_text=lambda text: None))
        hd.DesktopIcon._on_rename_closed(icon, None)
        assert (desktop / 'Notes.txt').exists() and not (desktop / 'New Document.txt').exists()
        assert icon.spec['file_path'] == str(desktop / 'Notes.txt')
        assert window.saved == 4
print('PASS: create folder/document and rename a file')
