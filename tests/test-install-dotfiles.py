#!/usr/bin/env python3
"""Exercise the installer without a package manager or access to the real home."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'tools/install-dotfiles.sh'
source = SCRIPT.read_text()
subprocess.run(['bash', '-n', str(SCRIPT)], check=True)
assert not re.search(r'\brm\s+-rf\b', source)
assert 'if ask ' in source and source.count('then sudo pacman') == 3
assert "'tools/install-dotfiles.sh'" in (ROOT / 'tools/export-dotfiles.py').read_text()
assert "'packaging/windoesnot-desktop.install'" in (ROOT / 'tools/export-dotfiles.py').read_text()

with tempfile.TemporaryDirectory() as temp:
    tmp = Path(temp)
    (tmp / 'home').mkdir()
    bindir = tmp / 'bin'
    bindir.mkdir()
    release = tmp / 'os-release'
    release.write_text('ID=cachyos\nID_LIKE=arch\n')
    log = tmp / 'calls'
    for name, body in {
        'pacman': 'case "$1" in -Q) exit 1;; -Si|-Sp) exit 0;; *) exit 99;; esac',
        'sudo': 'exit 99', 'makepkg': 'exit 99',
    }.items():
        path = bindir / name
        path.write_text(f'#!/bin/bash\nprintf "%s\\n" "{name} $*" >> "$CALLS"\n{body}\n')
        path.chmod(0o755)
    env = dict(os.environ, HOME=str(tmp / 'home'), XDG_CACHE_HOME=str(tmp / 'cache'),
               PATH=f'{bindir}:/usr/bin:/bin', WDN_OS_RELEASE=str(release), CALLS=str(log))
    def run(*args):
        return subprocess.run(['bash', str(SCRIPT), *args], env=env, text=True, capture_output=True)
    assert run('--help').returncode == 0
    for lang, expected in [('de', 'Fehlende Repository-Pakete'), ('en', 'Missing repository packages')]:
        result = run('--lang', lang, '--check')
        assert result.returncode == 1 and expected in result.stdout, result
        result = run('--lang', lang, '--dry-run', '--yes')
        assert result.returncode == 0 and expected in result.stdout, result
    assert not (tmp / 'cache').exists()
    assert not re.search(r'^(sudo|makepkg) ', log.read_text(), re.M)
    # Arch family: EndeavourOS and Garuda pass the distribution check; Manjaro and Artix pass with an "untested" note
    for text, note in [('ID=endeavouros\nID_LIKE=arch\n', None), ('ID=garuda\nID_LIKE=arch\n', None),
                       ('ID=manjaro\nID_LIKE=arch\n', 'Manjaro'), ('ID=artix\nID_LIKE=arch\n', 'Artix'),
                       ('ID="arch"\nPRETTY_NAME="Arch Linux"\n', None)]:
        release.write_text(text)
        result = run('--lang', 'en', '--check')
        assert 'not supported' not in result.stderr and 'Missing repository packages' in result.stdout, (text, result)
        assert (note is None) or (note in result.stderr and 'untested' in result.stderr), (text, result.stderr)
    # Other systems: exit 1 with the system name, what works today, Fedora as next and where to go instead; nothing is run
    for text, name in [('ID=debian\nPRETTY_NAME="Debian GNU/Linux 13"\n', 'Debian GNU/Linux 13'),
                       ('ID=fedora\nPRETTY_NAME="Fedora Linux 43"\nVERSION_ID=43\n', 'Fedora Linux 43'), ('ID=ubuntu\nID_LIKE=debian\n', 'ubuntu')]:
        release.write_text(text)
        for lang, words in [('en', ('not supported yet', 'Fedora next')), ('de', ('noch nicht unterstützt', 'Fedora'))]:
            result = run('--lang', lang, '--check')
            assert result.returncode == 1 and name in result.stderr and all(w in result.stderr for w in words), (text, lang, result)
            assert 'https://windoesnot.me/download/' in result.stderr
    env_missing = dict(env, WDN_OS_RELEASE=str(tmp / 'does-not-exist'))
    result = subprocess.run(['bash', str(SCRIPT), '--lang', 'en', '--check'], env=env_missing, text=True, capture_output=True)
    assert result.returncode == 1 and 'not supported yet' in result.stderr, result
    assert not re.search(r'^(sudo|makepkg) ', log.read_text(), re.M)
print('PASS installer fake-system and static checks')
