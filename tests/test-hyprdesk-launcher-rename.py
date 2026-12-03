#!/usr/bin/env python3
"""Renaming a desktop launcher (.desktop) changes only its display name; files keep working as before."""
import importlib.util
import os
import stat
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory(prefix='wdn-launcher-rename-') as temp:
    with patch.dict(os.environ, HOME=temp, XDG_CONFIG_HOME=str(Path(temp) / '.config')):
        spec = importlib.util.spec_from_file_location('hyprdesk_launcher_rename', ROOT / 'desktop/config/hyprdesk/hyprdesk.py')
        hd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hd)

        launcher = Path(temp) / 'App.desktop'
        launcher.write_text('[Desktop Entry]\nType=Application\nName=App\nName[de]=Anwendung\nName[fr]=Appli\n'
                            'Icon=firefox\nExec=firefox %u\n\n[Desktop Action new]\nName=New window\nExec=firefox -n\n')
        launcher.chmod(0o755)
        hd.rename_launcher(launcher, 'Mein Browser', 'de')
        text = launcher.read_text()
        assert 'Name=Mein Browser\n' in text and 'Name[de]=Mein Browser\n' in text
        assert 'Name[fr]=Appli' in text and 'Exec=firefox %u' in text and 'Icon=firefox' in text
        assert 'Name=New window' in text, 'the action group must not be renamed'
        assert stat.S_IMODE(launcher.stat().st_mode) == 0o755
        assert not list(Path(temp).glob('.*rename-tmp')), 'temp file left behind'
        # the desktop reads the new name back (uses the same parser as the scan)
        parsed = hd.parse_desktop_file(launcher, 'de')
        assert parsed['name'] == 'Mein Browser' and parsed['cmd'] == ['firefox']
        assert hd.parse_desktop_file(launcher, 'en')['name'] == 'Mein Browser'

        # no Name= line: one is added in the main group
        bare = Path(temp) / 'Bare.desktop'
        bare.write_text('[Desktop Entry]\nType=Application\nIcon=x\nExec=true\n')
        hd.rename_launcher(bare, 'Neu', 'en')
        assert hd.parse_desktop_file(bare, 'en')['name'] == 'Neu'

        # refused input leaves the file untouched
        before = launcher.read_text()
        for bad in ('', '   ', 'a\nExec=rm -rf ~'):
            try:
                hd.rename_launcher(launcher, bad, 'de')
                raise AssertionError('accepted ' + repr(bad))
            except ValueError:
                pass
        notlauncher = Path(temp) / 'x.desktop'
        notlauncher.write_text('Name=x\n')
        try:
            hd.rename_launcher(notlauncher, 'y', 'de'); raise AssertionError('no group accepted')
        except ValueError:
            pass
        assert launcher.read_text() == before

        # DesktopIcon: who can be renamed
        can = hd.DesktopIcon.can_rename
        assert can(SimpleNamespace(spec={'file_path': '/x'})) and can(SimpleNamespace(spec={'desktop_file': '/x.desktop'}))
        assert not can(SimpleNamespace(spec={'is_trash': True, 'file_path': '/x'})) and not can(SimpleNamespace(spec={'name': 'n'}))

        # finishing the rename: label, spec, state; a name another icon already has is refused (state is keyed by name)
        saved, label = [], []
        other = SimpleNamespace(spec={'name': 'Taken'})
        me = SimpleNamespace(spec={'name': 'App', 'desktop_file': str(launcher)}, icon_label=SimpleNamespace(set_text=label.append))
        manager = SimpleNamespace(icons=[me, other], save_monitor_state=lambda: saved.append(1))
        manager.app = SimpleNamespace(windows=[manager])
        me.manager = manager
        hd.DesktopIcon._finish_launcher_rename(me, 'Taken')
        assert me.spec['name'] == 'App' and not saved and 'Taken' not in launcher.read_text()
        hd.DesktopIcon._finish_launcher_rename(me, 'Fox')
        assert me.spec['name'] == 'Fox' and label == ['Fox'] and saved == [1] and 'Name=Fox' in launcher.read_text()

        # source checks: the menu offers it for launchers and Open comes first
        src = (ROOT / 'desktop/config/hyprdesk/hyprdesk.py').read_text()
        assert 'menu.prepend(tr("open", _lang), "icon.open")' in src and 'menu.prepend(tr("open_n"' in src
        assert 'if self.can_rename():' in src and 'chosen[0].can_rename()' in src
print('PASS: launchers can be renamed (display name only); Open is the first menu entry')
