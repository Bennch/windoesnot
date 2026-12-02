#!/usr/bin/env python3
"""Disposable guest probe and full repository update for update-canary.py."""
import json
import os
from pathlib import Path
import subprocess
import sys

STATE = Path('/var/lib/windoesnot-canary')


def command(*args):
    return subprocess.run(args, text=True, capture_output=True, errors='replace')


def observe():
    user = 'maxt'
    uid = command('id', '-u', user).stdout.strip()
    hypr = Path('/run/user') / uid / 'hypr'
    sigs = list(hypr.iterdir()) if hypr.is_dir() else []
    def desktop(*args):
        if len(sigs) != 1:
            return {'exit': 1, 'output': 'Hyprland session missing or ambiguous'}
        env = ['XDG_RUNTIME_DIR=/run/user/' + uid,
               'WAYLAND_DISPLAY=wayland-1',
               'HYPRLAND_INSTANCE_SIGNATURE=' + sigs[0].name,
               'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/' + uid + '/bus']
        p = command('runuser', '-u', user, '--', 'env', *env, *args)
        return {'exit': p.returncode, 'output': p.stdout + p.stderr}
    p = command('pacman', '-Q')
    units = command('systemctl', '--failed', '--no-legend', '--plain')
    plugins = desktop('hyprctl', 'plugin', 'list')
    errors = desktop('hyprctl', 'configerrors')
    layers = desktop('hyprctl', 'layers')
    qs = desktop('qs', 'log', '-c', 'default')
    processes = command('pgrep', '-a', '-f', 'quickshell|Hyprland')
    return {'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
            'packages': p.stdout, 'packages_exit': p.returncode,
            'failed_units': units.stdout + units.stderr, 'failed_units_exit': units.returncode,
            'plugins': plugins, 'configerrors': errors, 'layers': layers, 'quickshell_log': qs,
            'processes': processes.stdout, 'checks_script': None}


def update():
    STATE.mkdir(parents=True, exist_ok=True)
    result = STATE / 'update-result.json'
    result.unlink(missing_ok=True)
    before = command('pacman', '-Q').stdout
    (STATE / 'packages-before.txt').write_text(before)
    with (STATE / 'pacman-syu.log').open('w') as log:
        # The real update path: windoesnot-update resolves repository-priority cases (for example firefox>=N pulled in by
        # firefox-i18n while the first repository still has an older firefox) that a plain pacman -Syu cannot.
        tool = next((x for x in ('/usr/bin/windoesnot-update', '/usr/local/bin/windoesnot-update') if os.path.exists(x)), None)
        command_line = [tool, '--noconfirm'] if tool else ['pacman', '-Syu', '--noconfirm']
        log.write('=== ' + ' '.join(command_line) + ' ===\n'); log.flush()
        p = subprocess.run(command_line, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    after = command('pacman', '-Q').stdout
    (STATE / 'packages-after.txt').write_text(after)
    tmp = result.with_suffix('.tmp')
    tmp.write_text(json.dumps({'exit_code': p.returncode, 'before': before, 'after': after}) + '\n')
    os.replace(tmp, result)
    return p.returncode


if __name__ == '__main__':
    if sys.argv[1:] == ['observe']:
        print(json.dumps(observe()))
    elif sys.argv[1:] == ['update']:
        sys.exit(update())
    else:
        sys.exit('usage: canary-guest.py observe|update')
