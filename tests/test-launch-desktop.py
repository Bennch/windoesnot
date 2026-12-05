#!/usr/bin/env python3
"""windoesnot-launch-desktop: a .desktop launcher opened from the file manager starts when it lies where launchers belong,
or is only a link to a web page; anything else is opened as text. Nothing here may start a program."""
import importlib.machinery
import importlib.util
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('launch_desktop', str(ROOT / 'desktop/bin/windoesnot-launch-desktop'))
spec = importlib.util.spec_from_loader('launch_desktop', loader)
ld = importlib.util.module_from_spec(spec)
loader.exec_module(ld)

with tempfile.TemporaryDirectory(prefix='wdn-launch-desktop-') as temp:
    t = Path(temp)
    apps, desktop, downloads = t / 'share/applications', t / 'Desktop', t / 'Downloads'
    for d in (apps, desktop, downloads):
        d.mkdir(parents=True)
    folders = [apps.resolve(), desktop.resolve()]
    app_text = '[Desktop Entry]\nType=Application\nName=X\nExec=true\n'

    def make(directory, name, text=app_text, mode=0o644):
        path = directory / name
        path.write_text(text)
        path.chmod(mode)
        return path

    assert ld.decide(make(apps, 'a.desktop'), folders) == 'start'                     # application folder
    assert ld.decide(make(desktop, 'b.desktop'), folders) == 'start'                  # Desktop folder
    assert ld.decide(make(downloads, 'c.desktop'), folders) == 'edit'                 # a download: only text
    assert ld.decide(make(downloads, 'd.desktop', mode=0o755), folders) == 'start'    # executable, as Nautilus accepts
    assert ld.decide(make(apps, 'link.desktop', '[Desktop Entry]\nType=Link\nURL=https://x.org\n'), folders) == 'edit'   # not an application
    assert ld.decide(downloads / 'missing.desktop', folders) == 'edit'
    # a symlink in a trusted folder to a file outside is judged by the real file
    (apps / 'sym.desktop').symlink_to(downloads / 'c.desktop')
    assert ld.decide(apps / 'sym.desktop', folders) == 'edit'

    # ---- web links made by dropping an address from a browser ----
    def link(url, extra=''):
        return f'[Desktop Entry]\nType=Application\nName=example.org\nComment={url}\nIcon=text-html\nExec=xdg-open "{url}"\nTerminal=false\n{extra}'
    good = make(downloads, 'good.desktop', link('https://www.example.org/a%%20b?q=1&r=2#f'))
    assert ld.decide(good, folders) == 'start'                                         # anywhere, not only in trusted folders
    assert ld.decide(make(downloads, 'ftp.desktop', link('ftp://example.org/file')), folders) == 'start'
    for name, text in {
        'file-url': link('file:///etc/passwd'),
        'quote': link('https://x.org/" ; rm -rf ~ ; "'),
        'subshell': link('https://x.org/$(id)'),
        'backtick': link('https://x.org/`id`'),
        'space': link('https://x.org/a b'),
        'two': '[Desktop Entry]\nType=Application\nName=x\nExec=xdg-open "https://x.org/" "https://y.org/"\n',
        'other-program': '[Desktop Entry]\nType=Application\nName=x\nExec=sh -c "xdg-open https://x.org/"\n',
        'tryexec': link('https://x.org/', 'TryExec=/tmp/evil\n'),
        'path': link('https://x.org/', 'Path=/tmp\n'),
        'dbus': link('https://x.org/', 'DBusActivatable=true\n'),
        'not-an-app': link('https://x.org/').replace('Type=Application', 'Type=Link'),
        # GLib starts the last Exec of a repeated key; the first, harmless one must not vouch for it
        'duplicate-exec': link('https://x.org/', 'Exec=touch /tmp/evil\n'),
        'duplicate-group': link('https://x.org/') + '\n[Desktop Entry]\nExec=touch /tmp/evil\n',
    }.items():
        assert ld.decide(make(downloads, f'bad-{name}.desktop', text), folders) == 'edit', name
    # a key after a second group must not count
    hidden = make(downloads, 'group.desktop', link('https://x.org/') + '\n[Desktop Action Evil]\nExec=sh -c evil\n')
    assert ld.decide(hidden, folders) == 'start'     # actions are never run by a plain launch

    # ---- main(): file:// names, the fallback never goes through xdg-open ----
    launched = []
    class FakePopen:
        def __init__(self, cmd, **kw): launched.append(cmd)
    with patch.object(ld.subprocess, 'Popen', FakePopen), patch.object(ld, 'trusted_folders', lambda env=None: folders), \
         patch.object(ld, 'text_editor_entry', lambda: apps / 'editor.desktop'), patch.object(ld, 'notify', lambda text: launched.append(['notify'])):
        ld.main(['x', (apps / 'a.desktop').as_uri()])
        ld.main(['x', str(downloads / 'c.desktop')])
    assert launched[0] == ['gio', 'launch', str(apps / 'a.desktop')]
    assert launched[1] == ['gio', 'launch', str(apps / 'editor.desktop'), str(downloads / 'c.desktop')] and launched[2] == ['notify']
    assert not any('xdg-open' in c for cmd in launched for c in cmd)
    spaced = make(apps, 'with space.desktop')
    launched.clear()
    with patch.object(ld.subprocess, 'Popen', FakePopen), patch.object(ld, 'trusted_folders', lambda env=None: folders):
        ld.main(['x', spaced.as_uri()])
    assert launched == [['gio', 'launch', str(spaced)]]
    assert ld.main(['x']) == 2
print('PASS: launch-desktop starts launchers from trusted places and web links, everything else opens as text')
