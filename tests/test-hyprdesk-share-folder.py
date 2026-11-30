#!/usr/bin/env python3
"""Desktop 'Send to > share with a nearby device' also works for folders: a folder is packed into one ZIP (the transfer sends single
files), too large or empty folders are refused with a message, files stay as they are."""
import importlib.util
import os
import tempfile
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='wdn-share-folder-') as temp:
    home = Path(temp) / 'home'
    (home / 'Desktop' / 'Fotos' / 'Urlaub').mkdir(parents=True)
    (home / 'Desktop' / 'Fotos' / 'a.txt').write_text('A')
    (home / 'Desktop' / 'Fotos' / 'Urlaub' / 'b.txt').write_text('BB')
    (home / 'Desktop' / 'leer').mkdir()
    (home / 'Desktop' / 'datei.txt').write_text('x')
    with patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config')):
        spec = importlib.util.spec_from_file_location('hyprdesk_share_test', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)

        folder, empty, file = (str(home / 'Desktop' / n) for n in ('Fotos', 'leer', 'datei.txt'))
        cache = home / 'zips'
        # files unchanged, folder packed with its relative layout
        out = hd.prepare_nearby_paths([file, folder], zip_dir=cache)
        assert out[0] == file and out[1] == str(cache / 'Fotos.zip'), out
        with zipfile.ZipFile(out[1]) as archive:
            assert sorted(archive.namelist()) == ['Fotos/Urlaub/b.txt', 'Fotos/a.txt'], archive.namelist()
        # refusals
        for bad, limit in ((empty, 100), (folder, 2), (str(home / 'nope'), 100)):
            try:
                hd.prepare_nearby_paths([bad], zip_dir=cache, limit=limit)
                raise AssertionError('accepted ' + bad)
            except ValueError:
                pass
        # old archives are cleaned, new ones kept
        old = cache / 'alt.zip'; old.write_bytes(b'x'); os.utime(old, (time.time() - 3 * 86400,) * 2)
        hd.prepare_nearby_paths([folder], zip_dir=cache)
        assert not old.exists() and (cache / 'Fotos.zip').exists()
        # menu filter: folders are shareable now, the trash and missing paths are not
        icon = lambda path, **extra: SimpleNamespace(spec={'file_path': path, **extra})
        with patch.object(hd.shutil, 'which', return_value='/usr/bin/windoesnot-nearby'):
            assert hd.DesktopIcon.nearby_share_paths([icon(folder)]) == [folder]
            assert hd.DesktopIcon.nearby_share_paths([icon(file), icon(folder)]) == [file, folder]
            assert hd.DesktopIcon.nearby_share_paths([icon(folder, is_trash=True)]) == []
            assert hd.DesktopIcon.nearby_share_paths([icon(str(home / 'nope'))]) == []
print('PASS: folders can be shared with nearby devices as a ZIP; files unchanged; empty or oversized folders refused')
