#!/usr/bin/env python3
"""Focused regressions for file backup error handling; all data stays in /tmp."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'desktop/lib/windoesnot'))
with tempfile.TemporaryDirectory(prefix='fb-bugs-', dir='/tmp') as scratch:
    work = Path(scratch)
    os.environ['XDG_CONFIG_HOME'] = str(work / 'config')
    os.environ['XDG_CACHE_HOME'] = str(work / 'cache')
    import filebackup as fb

    a = work / 'a+b'
    b = work / 'a' / 'b'
    for path in (a, b):
        path.mkdir(parents=True)
        (path / 'file').write_text(str(path))
    assert fb.source_name(a) != fb.source_name(b)
    target = work / 'target'
    target.mkdir()
    config = {**fb.load_config(), 'target': {'kind': 'folder', 'path': str(target)}, 'sources': [str(a), str(b)]}
    fb.run_backup(config)
    point = fb.list_snapshots(target)[0]
    root = Path(point['path'])
    for path in (a, b):
        assert (root / fb.source_name(path) / 'file').read_text() == str(path)
        with patch.object(fb, 'place', side_effect=lambda source, dest, overwrite: str(dest)):
            assert fb.restore(target, point['id'], fb.source_name(path) + '/file') == str(path / 'file')
    # Old points retain their original source names and remain restorable.
    legacy = root / 'abs+tmp+old'
    legacy.mkdir()
    (legacy / 'file').write_text('old')
    with patch.object(fb, 'place', side_effect=lambda source, dest, overwrite: str(dest)):
        assert fb.restore(target, point['id'], 'abs+tmp+old/file') == '/tmp/old/file'
    old_name = 'abs+' + str(a).strip('/').replace('/', '+')
    old_folder = root / old_name
    old_folder.mkdir(exist_ok=True)
    (old_folder / 'file').write_text('legacy')
    fb.save_config({**config, 'sources': [str(a)]})
    with patch.object(fb, 'place', side_effect=lambda source, dest, overwrite: str(dest)):
        assert fb.restore(target, point['id'], old_name + '/file') == str(a / 'file')
    fb.save_config(config)
    try:
        fb.restore(target, point['id'], old_name + '/file')
        raise AssertionError('ambiguous legacy source restored to the wrong path')
    except fb.BackupError as error:
        assert 'Ambiguous' in str(error)
    assert fb.restic_forget_args(config['keep'])[2:4] == ['--host', fb.host_name()]

    previous_success = fb.read_status()['last_success']
    time.sleep(1.1)
    with patch.object(fb, 'run_rsync', return_value=23), patch.object(fb, 'prune', side_effect=AssertionError('pruned complete point')):
        try:
            fb.run_backup(config)
            raise AssertionError('exit 23 was accepted')
        except fb.BackupError as error:
            assert str(error) == 'incomplete'
    assert fb.read_status()['last_success'] == previous_success
    assert len(fb.list_snapshots(target)) == 2
    assert any((Path(p['path']) / '.incomplete').exists() for p in fb.list_snapshots(target))
    assert root.exists()
    assert '.incomplete' not in [e['name'] for e in fb.browse(target, fb.list_snapshots(target)[0]['id'])]
    assert fb.run_rsync(['sh', '-c', 'exit 24']) == 24
    assert fb.run_rsync(['sh', '-c', 'exit 23']) == 23

    with patch.object(fb, 'run', return_value=subprocess.CompletedProcess([], 23, '', 'read error')):
        try:
            fb.place(root / fb.source_name(a) / 'file', work / 'restored')
            raise AssertionError('restore exit 23 was accepted')
        except fb.BackupError as error:
            assert str(error) == 'restore-incomplete'

    mount_target = {'kind': 'folder', 'path': str(target), 'mountpoint': '/mnt/backup'}
    with patch.object(fb, 'run', return_value=subprocess.CompletedProcess([], 0, '/\n', '')):
        try:
            fb.resolve_target(mount_target)
            raise AssertionError('stale mount was accepted')
        except fb.BackupError as error:
            assert str(error) == 'drive-disconnected'
    with patch.object(fb, 'run', return_value=subprocess.CompletedProcess([], 0, '/mnt/backup\n', '')):
        fb.save_config({**config, 'target': mount_target})
        assert fb.load_config()['target']['mountpoint'] == '/mnt/backup'
    fb.save_config(config)
    try:
        fb.browse(target, point['id'], 'does-not-exist')
        raise AssertionError('missing browse path was accepted')
    except fb.BackupError:
        pass
    cli = Path(__file__).resolve().parent.parent / 'desktop/bin/windoesnot-filebackup'
    result = subprocess.run([sys.executable, str(cli), 'browse', point['id'], 'does-not-exist'],
                            capture_output=True, text=True, env=os.environ.copy())
    assert result.returncode == 1 and 'Not found' in result.stdout and 'Traceback' not in result.stderr

print('PASS: filebackup bug regressions')
