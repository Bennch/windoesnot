#!/usr/bin/env python3
"""File rescue and password validators: destination confinement, symlinks, folder names, users, dispatch."""
import io
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rescue_fixtures as fx
from rescue_fixtures import rescue
import importlib.util
spec = importlib.util.spec_from_file_location('recovery_env', fx.ROOT / 'desktop/lib/windoesnot/recovery_env.py')
env_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(env_module)


def raises(function, *args, kinds=(ValueError, rescue.RescueError)):
    try:
        function(*args)
    except kinds:
        return True
    return False


# ---- password and user validators
assert rescue.validate_password('a') and rescue.validate_password('ä:ö ü!' * 10)
for bad in ('', 'x' * 128, 'a\nb', 'a\x00b', 'a\x7fb', None, 5):
    assert raises(rescue.validate_password, bad), repr(bad)
users = rescue.parse_users('root:x:0:0::/root:/bin/bash\nanna:x:1000:1000::/home/anna:/bin/bash\nbot:x:1001:1::/home/bot:/usr/bin/nologin\n'
                           'evil:x:1002:1::/etc:/bin/bash\nBad:x:1003:1::/home/Bad:/bin/bash\nsvc:x:999:1::/home/svc:/bin/bash\n')
assert [u['name'] for u in users] == ['anna'], users
assert env_module.read_password(io.StringIO('pw with spaces\nrest')) == 'pw with spaces'
assert env_module.read_password(io.StringIO('')) == ''

# ---- folder names
for good in ('Documents', 'Bilder 2024', 'a.b'):
    assert rescue.validate_folder(good) == good
for bad in ('', '.', '..', '../etc', 'a/b', '.ssh', '/etc', 'x\x00y', 'a' * 256, None):
    assert raises(rescue.validate_folder, bad), repr(bad)

with tempfile.TemporaryDirectory() as tmp:
    tmp = os.path.realpath(tmp)
    media = Path(tmp) / 'run/media/anna/STICK'
    media.mkdir(parents=True)
    live_home = Path(tmp) / 'home/liveuser'
    live_home.mkdir(parents=True)
    roots = (str(Path(tmp) / 'run/media'), str(Path(tmp) / 'media'))
    assert rescue.validate_destination(str(media), live_home, roots) == media
    assert raises(rescue.validate_destination, str(live_home), live_home, roots), 'the home folder itself is not a target'
    sub = live_home / 'Rescue'
    sub.mkdir()
    assert rescue.validate_destination(str(sub), live_home, roots) == sub
    outside = Path(tmp) / 'etc'
    outside.mkdir()
    link = media / 'link'
    link.symlink_to(outside)
    for bad in (str(outside), str(media) + '/../../../etc', str(link), 'relative', str(Path(tmp) / 'run/media'), '/', '/etc', '/root', str(media / 'missing'), '/run/media\x00'):
        assert raises(rescue.validate_destination, bad, live_home, roots), bad
    assert raises(rescue.validate_destination, str(sub), None, roots), 'live home only counts when given'

    # ---- copy walker never follows symlinks, skips specials
    src = Path(tmp) / 'src'
    (src / 'sub').mkdir(parents=True)
    (src / 'a.txt').write_text('A')
    (src / 'sub/b.txt').write_text('B')
    (src / 'secret-link').symlink_to('/etc/passwd')
    (src / 'dir-link').symlink_to(outside)
    os.mkfifo(src / 'fifo')
    dst = Path(tmp) / 'dst'
    assert rescue.copy_tree(str(src), str(dst)) == (2, 3)
    assert (dst / 'sub/b.txt').read_text() == 'B' and not (dst / 'secret-link').exists() and not (dst / 'dir-link').exists() and not (dst / 'fifo').exists()
    assert rescue.tree_size(str(src)) == (2, 2)
    assert raises(rescue.copy_tree, str(src), str(dst), kinds=(FileExistsError,)), 'never overwrite'

    # ---- rescue_files end to end on a fixture system
    tree = Path(tmp) / 'sys'
    fx.make_system(tree)
    (tree / 'home/anna/Documents').mkdir(parents=True)
    (tree / 'home/anna/Documents/x.txt').write_text('doc')
    (tree / 'home/anna/Pictures').mkdir()
    (tree / 'home/anna/.ssh').mkdir()
    (tree / 'home/anna/.ssh/id').write_text('key')
    (tree / 'home/anna/Link').symlink_to('/etc')
    (tree / 'home/anna/Pictures/p.jpg').write_text('jpg')

    class Dirs:
        def __call__(self):
            class T:
                def __enter__(s): return str(tree)
                def __exit__(s, *a): return False
            return T()
    runner = fx.Runner()
    env = rescue.Env(lsblk=fx.lsblk, runner=runner, tempdir=Dirs(), efi_present=lambda: True)
    homes = rescue.list_homes(env, fx.SYSTEM_ID)
    assert homes['users'] == [{'name': 'anna', 'folders': ['Documents', 'Pictures']}], homes
    assert not any('rw' in c[2].split(',') for c in runner.calls if c[0] == 'mount'), 'source stays read-only'
    # the fixture has source and destination on the same device, which is refused
    assert raises(rescue.rescue_files, env, fx.SYSTEM_ID, 'anna', str(media), ['Documents'], live_home)
    real_stat = os.stat
    def fake_stat(path, *a, **k):
        result = real_stat(path, *a, **k)
        if str(path).startswith(str(tree)):
            class S:  # same attributes, different device
                def __getattr__(self, name): return getattr(result, name) if name != 'st_dev' else result.st_dev + 1
            return S()
        return result
    rescue.os.stat = fake_stat
    try:
        result = rescue.rescue_files(env, fx.SYSTEM_ID, 'anna', str(media), ['Documents', 'Pictures'], live_home, now=0, roots=roots)
        assert result['ok'] and result['copied'] == 2 and result['folder'].startswith(str(media / 'WinDoesNot-Rettung-anna-')), result
        assert (Path(result['folder']) / 'Documents/x.txt').read_text() == 'doc'
        for bad_folders in (['.ssh'], ['Link'], ['../etc'], ['nothing'], [], ['Documents', 'Documents']):
            assert raises(rescue.rescue_files, env, fx.SYSTEM_ID, 'anna', str(media), bad_folders, live_home, None, roots), bad_folders
        assert raises(rescue.rescue_files, env, fx.SYSTEM_ID, 'bot', str(media), ['Documents'], live_home, None, roots)
        assert raises(rescue.rescue_files, env, fx.SYSTEM_ID, 'anna', '/etc', ['Documents'], live_home, None, roots)
        assert not (media / 'etc').exists()
    finally:
        rescue.os.stat = real_stat

    # ---- destinations from findmnt
    data = {'filesystems': [{'target': '/', 'fstype': 'overlay', 'avail': 1, 'children': [
        {'target': '/run/media/anna/STICK', 'fstype': 'exfat', 'avail': '5000'}, {'target': '/run/media', 'fstype': 'tmpfs', 'avail': 1},
        {'target': '/run/mediax', 'fstype': 'ext4', 'avail': 1}, {'target': '/media/disk', 'fstype': 'ext4', 'avail': 7}]}]}
    assert [d['path'] for d in rescue.filter_destinations(data)] == ['/run/media/anna/STICK', '/media/disk']

# ---- dispatch routing and guard
calls = []
class FakeEnv:
    def findmnt(self): return {'filesystems': []}
for argv in (['diagnose'], ['repair-boot', 'a'], ['reset-password', 'a'], ['rescue-files', 'a', 'b', 'c'], ['rescue-list'], ['bogus']):
    assert env_module.rescue_dispatch(argv, FakeEnv()) is None, argv
assert env_module.rescue_dispatch(['rescue-destinations'], FakeEnv())['destinations'] == []
print('PASS: rescue validators, destination confinement, symlink-safe copy, file rescue flow, dispatch routing')
