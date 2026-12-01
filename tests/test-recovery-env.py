#!/usr/bin/env python3
"""Offline checks for the privileged recovery command contract."""
import importlib.util
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
spec = importlib.util.spec_from_file_location('recovery_env', ROOT / 'desktop/lib/windoesnot/recovery_env.py')
env = importlib.util.module_from_spec(spec)
spec.loader.exec_module(env)

sample = {'uuid': 'aabb-1122', 'number': 7, 'device': '/dev/test',
          'subvolume': '@/.snapshots/7/snapshot', 'kernel': 'linux-cachyos',
          'date': '2026-11-28T10:15:00', 'description': 'Before update'}
with patch.object(env.recovery, 'scan', return_value=[sample]):
    assert env.point_id(sample) == 'aabb-1122:7'
    assert env.selected_point('aabb-1122:7') == sample
    for bad in ('', '../7', 'aabb-1122:8', 'aabb-1122:7;reboot'):
        try:
            env.selected_point(bad)
        except ValueError:
            pass
        else:
            raise AssertionError('Accepted invalid or missing ID: ' + bad)
    with patch.object(env, 'installed_esp', side_effect=RuntimeError('offline')):
        data = env.info()
        assert data['ok'] and data['recommended'] == 'aabb-1122:7'
        assert data['restore_points'][0]['recommended']
        assert data['can']['safe_mode'] is False

with patch.object(env.recovery, 'block_devices', return_value=[{'esps': ['/dev/a', '/dev/b']}]), \
     patch.object(env.recovery, 'mounted', side_effect=AssertionError('must not mount')):
    try:
        env.installed_esp()
    except RuntimeError:
        pass
    else:
        raise AssertionError('Ambiguous ESP accepted')

with patch.object(env.Path, 'exists', return_value=False):
    try:
        env.dispatch(['go-back', 'aabb-1122:7'])
    except RuntimeError:
        pass
    else:
        raise AssertionError('Allowed command outside live recovery')
print('PASS: recovery helper ID checks, JSON info, ESP ambiguity and live-session guard')
