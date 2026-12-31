#!/usr/bin/env python3
"""JSON interface for the live recovery screen. Run as root; one JSON line per call.

No arguments become shell commands. Snapshot IDs are rechecked against a fresh scan
before a destructive rollback. The installed ESP is never guessed from the live USB.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager

import recovery
try:
    import rescue
    RescueError = rescue.RescueError
except ImportError:  # a copy of this file next to an older package without rescue.py
    rescue = None

    class RescueError(Exception):
        pass


def point_id(item):
    return f"{item['uuid']}:{item['number']}"


def points():
    return [item for item in recovery.scan() if re.fullmatch(r'[0-9A-Fa-f-]+:[1-9][0-9]*', point_id(item))]


def selected_point(identifier):
    if not re.fullmatch(r'[0-9A-Fa-f-]+:[1-9][0-9]{0,9}', identifier or ''):
        raise ValueError('Invalid restore point ID')
    matches = [item for item in points() if point_id(item) == identifier]
    if len(matches) != 1:
        raise ValueError('Restore point not found or ambiguous')
    return matches[0]


def installed_esp():
    """Find exactly one ESP on a disk with the chosen Btrfs installation."""
    devices = recovery.block_devices()
    candidates = sorted({esp for item in devices for esp in item['esps']})
    if len(candidates) != 1:
        raise RuntimeError('Installed EFI partition is ambiguous')
    return candidates[0]


@contextmanager
def installed_entries():
    esp = installed_esp()
    with recovery.mounted(esp, 'rw,nodev,noexec,nosuid') as mount:
        if mount is None:
            raise RuntimeError('Cannot mount installed EFI partition')
        directory = mount / 'loader/entries'
        if not directory.is_dir() or not (mount / 'EFI/Linux/cachyos-recovery.efi').is_file():
            raise RuntimeError('Installed recovery entry is unavailable')
        yield mount, directory


def try_again():
    # Explicit retry only: rearm an exhausted main entry, or select the normal
    # main entry when recovery was entered manually. Never rewrite foreign files.
    with installed_entries() as (mount, directory):
        candidates = [p for p in directory.iterdir() if p.is_file() and not p.is_symlink() and
                      re.fullmatch(r'linux-cachyos(?:\+[0-9]+(?:-[0-9]+)?)?\.conf', p.name)]
        if len(candidates) != 1:
            raise RuntimeError('No unambiguous main kernel')
        original = candidates[0]
        failed = re.fullmatch(r'linux-cachyos\+0-[1-9][0-9]*\.conf', original.name)
        normal = directory / 'linux-cachyos+3.conf' if failed else original
        if failed:
            if normal.exists():
                raise RuntimeError('Retry entry already exists')
            original.rename(normal)
        # Loader default is a glob. A retry is only safe if the installed entry is valid.
        result = subprocess.run(['bootctl', f'--esp-path={mount}', 'set-oneshot', normal.name],
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            if failed:
                normal.rename(original)
            raise RuntimeError('Cannot select retry entry: ' + result.stderr.strip())
    return {'ok': True}


def info():
    items = points()
    usable = [item for item in items if item.get('kernel')]
    recommended = usable[0] if usable else None
    output = []
    for item in items:
        description = item.get('description') or 'Wiederherstellungspunkt'
        output.append({'id': point_id(item), 'label': description, 'date': item['date'],
                       'kind': 'update' if 'update' in description.lower() else 'manual',
                       'recommended': item is recommended})
    try:
        release = Path('/usr/share/windoesnot/VERSION').read_text().strip()
    except OSError:
        release = ''
    try:
        keyboard = subprocess.check_output(['localectl', 'status'], text=True, timeout=5)
        keyboard = (re.search(r'X11 Layout:\s*(\w+)', keyboard) or [None, 'de'])[1]
    except (OSError, subprocess.SubprocessError):
        keyboard = 'de'
    failed, failures, kernel = False, 0, 'linux-cachyos'
    try:
        esp = installed_esp()
        with recovery.mounted(esp, 'ro,nodev,noexec,nosuid') as mount:
            if mount is not None:
                for entry in (mount / 'loader/entries').glob('linux-cachyos+0-*.conf'):
                    match = re.fullmatch(r'linux-cachyos\+0-([1-9][0-9]*)\.conf', entry.name)
                    if match and entry.is_file() and not entry.is_symlink():
                        failed, failures = True, int(match[1])
                        break
    except (OSError, RuntimeError):
        pass
    return {'ok': True, 'reason': 'failed_boots' if failed else 'manual',
            'tries': failures, 'kernel': kernel, 'version': release, 'keyboard': keyboard,
            'restore_points': output, 'recommended': point_id(recommended) if recommended else None,
            'can': {'safe_mode': False, 'check_disk': True, 'report': True, 'reset': False, 'rescue': rescue is not None}}


def check_disk():
    # Btrfs scrub -r reads without repairs. Do not mount an installed root writable.
    results = []
    for item in recovery.block_devices():
        with recovery.mounted(item['path'], 'ro,subvolid=5') as mount:
            if mount is None:
                results.append({'device': item['path'], 'error': 'Cannot mount read-only'})
                continue
            run = subprocess.run(['btrfs', 'scrub', 'start', '-B', '-r', str(mount)],
                                 capture_output=True, text=True, timeout=3600)
            results.append({'device': item['path'], 'ok': run.returncode == 0,
                            'result': (run.stdout + run.stderr)[-4000:]})
    return {'ok': bool(results) and all(item.get('ok') for item in results), 'results': results}


def report():
    # Only fixed boot facts; no journal, username, paths, serials or block UUIDs.
    target = Path('/run/windoesnot/recovery-report.json')
    target.parent.mkdir(parents=True, exist_ok=True)
    facts = {'schema': 1, 'release': info()['version'], 'kernel': os.uname().release,
             'restore_point_count': len(points())}
    target.write_text(json.dumps(facts, ensure_ascii=False) + '\n')
    target.chmod(0o644)
    return {'ok': True, 'path': str(target)}


def read_password(stream=None):
    """One line from stdin, never from argv. The newline is not part of the password."""
    line = (stream or sys.stdin).readline(256)
    return line[:-1] if line.endswith('\n') else line


def rescue_dispatch(argv, env=None, stream=None):
    """Rescue commands for installed systems (see rescue.py). Returns None when `argv` is not a rescue command."""
    if rescue is None:
        return None
    env = env or rescue.Env()
    if argv == ['rescue-systems']:
        return rescue.list_systems(env)
    if argv == ['rescue-destinations']:
        return {'ok': True, 'destinations': rescue.filter_destinations(env.findmnt(), rescue.live_user_home())}
    if len(argv) == 2 and argv[0] == 'rescue-list':
        return rescue.list_homes(env, argv[1])
    if len(argv) == 2 and argv[0] == 'diagnose':
        return rescue.diagnose(env, argv[1])
    if len(argv) == 3 and argv[0] == 'repair-boot':
        return rescue.repair_boot(env, argv[1], argv[2])
    if len(argv) == 3 and argv[0] == 'reset-password':
        return rescue.reset_password(env, argv[1], argv[2], read_password(stream))
    if len(argv) >= 5 and argv[0] == 'rescue-files':
        return rescue.rescue_files(env, argv[1], argv[2], argv[3], argv[4:], rescue.live_user_home())
    return None


def dispatch(argv):
    if not Path('/etc/windoesnot-image-build').exists() or 'windoesnot.recovery=1' not in Path('/proc/cmdline').read_text():
        raise RuntimeError('Recovery commands require the live recovery session')
    if argv == ['info']:
        return info()
    if len(argv) == 2 and argv[0] == 'go-back':
        item = selected_point(argv[1])
        if not item.get('kernel'):
            raise RuntimeError('Restore point has no bootable kernel')
        recovery.rollback(item['device'], item['subvolume'])
        subprocess.run(['systemctl', 'reboot'], check=True, timeout=30)
        return {'ok': True}
    if argv == ['try-again']:
        result = try_again()
        subprocess.run(['systemctl', 'reboot'], check=True, timeout=30)
        return result
    if argv == ['check-disk']:
        return check_disk()
    if argv == ['report']:
        return report()
    if argv in (['reboot'], ['poweroff']):
        subprocess.run(['systemctl', argv[0]], check=True, timeout=30)
        return {'ok': True}
    result = rescue_dispatch(argv)
    if result is not None:
        return result
    if argv == ['safe-mode']:
        raise RuntimeError('Safe mode is not available on this installation')
    raise ValueError('Unknown command')


def main(argv):
    try:
        if os.geteuid() != 0:
            raise PermissionError('Run as root')
        result = dispatch(argv)
    except (OSError, ValueError, RuntimeError, RescueError, subprocess.SubprocessError) as error:
        result = {'ok': False, 'error': str(error)}
    print(json.dumps(result, ensure_ascii=False, separators=(',', ':')), flush=True)
    return 0 if result.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
