#!/usr/bin/env python3
"""Transfer package: export to any folder, find it, verify, restore with modes, owners and without unselected folders."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('finder', root / 'desktop/lib/windoesnot/finder.py')
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

def write(path, data='x', mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    if mode is not None:
        os.chmod(path, mode)

with tempfile.TemporaryDirectory() as tmp:
    old = Path(tmp) / 'old'
    home = old / 'home/anna'
    write(old / 'etc/passwd', 'anna:x:%d:%d::/home/anna:/bin/bash\n' % (os.getuid(), os.getgid()))
    write(home / '.ssh/id_ed25519', 'PRIVATE', 0o600)
    os.chmod(home / '.ssh', 0o700)
    write(home / 'Documents/letter.txt', 'dear')
    os.link(home / 'Documents/letter.txt', home / 'Documents/hardlink.txt')
    os.symlink('letter.txt', home / 'Documents/link')
    os.symlink('absent', home / 'broken-link')
    escape = Path(tmp) / 'escape-target'
    os.symlink(str(escape), home / 'absolute-link')
    write(home / '.bashrc', 'old bashrc')
    write(home / 'Documents/with space ü.txt', 'u')
    write(home / '.cache/blob', 'c' * 500)
    (home / 'Projects/app').mkdir(parents=True)
    subprocess.run(['git', 'init', '-q', str(home / 'Projects/app')], check=True)
    write(home / 'Projects/app/src/main.rs', 'fn main(){}')
    write(home / 'Projects/app/node_modules/dep/index.js', 'N' * 100)
    write(old / 'opt/tool/bin', 'tool')
    manifest = f.scan(old)
    items = {i['id']: i for i in manifest['findings']}
    assert not items['cache']['selected'] and items['ssh']['selected']
    storage = Path(tmp) / 'stick'          # any folder: external disk, mounted SMB share ...
    storage.mkdir()
    result = f.export_package(manifest, storage)
    package = Path(result['package'])
    assert not result['problems'] and (package / f.PACKAGE_MARKER).is_file() and (package / 'SHA256SUMS').is_file()
    assert not any(package.rglob('*.partial')), 'marker is only written when complete'
    index = f.read_package(package)
    assert index['complete'] and 'cache' not in {e['id'] for e in index['findings']}
    found = f.find_packages([storage])
    assert len(found) == 1 and found[0]['complete'] and found[0]['user'] == 'anna' and found[0]['path'] == str(package), found
    # Restore
    new_home, new_root = Path(tmp) / 'new/home/anna', Path(tmp) / 'new'
    new_home.mkdir(parents=True)
    write(new_home / '.bashrc', 'new system bashrc')
    done = f.import_package(package, new_home, new_root, os.getuid(), os.getgid())
    assert not done['problems'] and 'ssh' in done['copied']
    assert (new_home / '.ssh/id_ed25519').read_text() == 'PRIVATE'
    assert (new_home / '.ssh').stat().st_mode & 0o777 == 0o700 and (new_home / '.ssh/id_ed25519').stat().st_mode & 0o777 == 0o600
    assert (new_home / 'Documents/with space ü.txt').read_text() == 'u' and (new_home / 'Documents/link').is_symlink()
    assert (new_home / 'Documents/hardlink.txt').stat().st_ino == (new_home / 'Documents/letter.txt').stat().st_ino
    assert (new_home / 'broken-link').is_symlink() and os.readlink(new_home / 'broken-link') == 'absent'
    assert (new_home / 'absolute-link').is_symlink() and os.readlink(new_home / 'absolute-link') == str(escape)
    assert not escape.exists()
    assert (new_home / '.bashrc').read_text() == 'old bashrc'
    assert (new_home / 'Umzug-anna/original/.bashrc').read_text() == 'new system bashrc'
    assert (new_home / 'Projects/app/src/main.rs').exists() and not (new_home / 'Projects/app/node_modules').exists()
    assert not (new_home / '.cache').exists() and (new_root / 'opt/tool/bin').read_text() == 'tool'
    # A damaged archive is refused before anything is unpacked.
    archive = next((package / 'data').glob('dir_Documents.tar'))
    with open(archive, 'r+b') as stream:
        stream.seek(600); stream.write(b'Z')
    other = Path(tmp) / 'other'
    other.mkdir()
    try:
        f.import_package(package, other, other)
        raise AssertionError('damaged archive accepted')
    except ValueError:
        assert not any(other.iterdir())
    # An unfinished package (no marker) is not offered.
    broken = storage / 'Umzug-x'
    (broken / 'data').mkdir(parents=True)
    (broken / (f.PACKAGE_MARKER + '.partial')).write_text('{}')
    assert [p['path'] for p in f.find_packages([storage])] == [str(package)]
    # Owner remapping for another numeric account
    sample = Path(tmp) / 'owner'
    write(sample / 'a', 'x')
    f.remap_owner(sample, -12345, -12345, os.getuid(), os.getgid())   # nothing matches: must not fail
# Folders tar creates above an extracted path (root-owned in the installer) are handed to the new user.
from unittest import mock
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    (home / '.config/Code').mkdir(parents=True)
    real = os.lstat
    def fake_lstat(path, *a, **k):
        info = real(path, *a, **k)
        if str(path).endswith('/.config'):
            return os.stat_result((info.st_mode, info.st_ino, info.st_dev, info.st_nlink, 0, 0, info.st_size, 0, 0, 0))
        return info
    owned = []
    with mock.patch.object(f.os, 'lstat', fake_lstat), mock.patch.object(f.os, 'lchown', lambda p, u, g: owned.append((str(p), u, g))):
        f.own_parents(home, ['.config/Code/User'], 1234, 1234)
    assert owned == [(str(home / '.config'), 1234, 1234)], owned
# Things root owned in the old home are handed to the new user too.
with tempfile.TemporaryDirectory() as tmp:
    sample = Path(tmp) / 'Daten'
    write(sample / 'mounted.txt', 'x')
    real = os.lstat
    def root_owned(path, *a, **k):
        info = real(path, *a, **k)
        return os.stat_result((info.st_mode, info.st_ino, info.st_dev, info.st_nlink, 0, 0, info.st_size, 0, 0, 0))
    changed = []
    with mock.patch.object(f.os, 'lstat', root_owned), mock.patch.object(f.os, 'lchown', lambda p, u, g: changed.append((Path(p).name, u, g))):
        f.remap_owner(sample, 1000, 1000, 2000, 2000)
    assert ('Daten', 2000, 2000) in changed and ('mounted.txt', 2000, 2000) in changed, changed
# A package two folders below the mount point (a sub folder picked as target) is found as well.
with tempfile.TemporaryDirectory() as tmp:
    deep = Path(tmp) / 'disk/transfers/Umzug-x'
    (deep / 'data').mkdir(parents=True)
    (deep / f.PACKAGE_MARKER).write_text('{"schema": 3, "kind": "package", "complete": true, "created": 1, "source": {"user": {"name": "anna"}}, "findings": [{"bytes": 1}]}')
    assert [p['path'] for p in f.find_packages([Path(tmp) / 'disk'])] == [str(deep)]
print('PASS finder package')
