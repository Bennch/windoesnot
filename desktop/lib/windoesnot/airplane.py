#!/usr/bin/env python3
"""Airplane mode and radio keys on top of rfkill (util-linux). Stdlib only; every subprocess call has a timeout.

Airplane mode = soft-block every radio that exists (wlan, bluetooth, wwan). Turning it off restores exactly the radios
that were on before: the list is kept in a small state file (XDG_STATE_HOME, so it survives a reboot; systemd-rfkill
restores the blocked state at boot, which would otherwise leave us not knowing what to bring back). Without a state
file (airplane mode switched on by something else) turning it off unblocks all three radio types.

The Wi-Fi switch of the network panel (`nmcli radio wifi`) reads the same rfkill state through NetworkManager, so the two
always agree: airplane mode on shows Wi-Fi as off, and switching Wi-Fi on again leaves airplane mode ("off").
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

RADIOS = ('wlan', 'bluetooth', 'wwan')
TIMEOUT = 8


def state_path(env=None):
    env = os.environ if env is None else env
    if env.get('WINDOESNOT_AIRPLANE_STATE'):
        return Path(env['WINDOESNOT_AIRPLANE_STATE'])
    base = env.get('XDG_STATE_HOME') or str(Path(env.get('HOME') or '~').expanduser() / '.local/state')
    return Path(base) / 'windoesnot' / 'airplane.json'


def run(argv, timeout=TIMEOUT):
    """(returncode, stdout); 127 when the program is missing, 124 on timeout."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return 127, ''
    except subprocess.TimeoutExpired:
        return 124, ''
    return done.returncode, done.stdout


def parse_rfkill(text):
    """rfkill --json -> [{'id', 'type', 'device', 'soft', 'hard'}]. Old util-linux names the list 'rfkilldevices', new ones use ''."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return []
    rows = []
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                rows = value
                break
    devices = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('type'), str):
            continue
        devices.append({'id': row.get('id'), 'type': row['type'], 'device': str(row.get('device', '')),
                        'soft': row.get('soft') == 'blocked', 'hard': row.get('hard') == 'blocked'})
    return devices


def list_devices(runner=run):
    code, out = runner(['rfkill', '--json'])
    return parse_rfkill(out) if code == 0 else []


def radios(devices):
    return [d for d in devices if d['type'] in RADIOS]


def status(devices):
    """'unavailable' (no radio / no rfkill), 'on' (every radio blocked) or 'off'."""
    found = radios(devices)
    if not found:
        return 'unavailable'
    return 'on' if all(d['soft'] or d['hard'] for d in found) else 'off'


def radio_state(devices, kind):
    """For one radio type: 'unavailable', 'blocked' (soft) or 'on'. Hard blocks (a physical switch) are reported as 'hardblocked'."""
    found = [d for d in devices if d['type'] == kind]
    if not found:
        return 'unavailable'
    if all(d['hard'] for d in found):
        return 'hardblocked'
    return 'blocked' if all(d['soft'] or d['hard'] for d in found) else 'on'


def load_state(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=str(path.parent), prefix='.airplane-')
    try:
        with os.fdopen(handle, 'w') as out:
            json.dump(data, out)
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise


def types_on(devices):
    """Radio types that currently have at least one unblocked device."""
    return [kind for kind in RADIOS if any(d['type'] == kind and not d['soft'] and not d['hard'] for d in devices)]


def plan_on(devices, saved):
    """-> (argvs, new_state). Remembers what was on; keeps an older record when everything is already blocked."""
    on = types_on(devices)
    state = dict(saved)
    if on:
        state['restore'] = on
    return [['rfkill', 'block', kind] for kind in RADIOS if any(d['type'] == kind for d in devices)], state


def plan_off(devices, saved):
    """-> (argvs, new_state). Only the remembered radios come back; with no memory all radio types do."""
    restore = saved.get('restore')
    if not isinstance(restore, list):
        restore = list(RADIOS)
    restore = [kind for kind in restore if kind in RADIOS]
    argvs = [['rfkill', 'unblock', kind] for kind in restore if any(d['type'] == kind and d['soft'] for d in devices)]
    return argvs, {}


def plan_toggle_radio(devices, kind):
    state = radio_state(devices, kind)
    if state in ('unavailable', 'hardblocked'):
        return []
    return [['rfkill', 'unblock' if state == 'blocked' else 'block', kind]]


def apply_plan(argvs, runner=run):
    failed = []
    for argv in argvs:
        code, _ = runner(argv)
        if code != 0:
            failed.append(argv[-1])
    return failed


def set_airplane(want_on, path=None, runner=run):
    """Switch airplane mode. Returns {'status': ..., 'failed': [...]}"""
    path = path or state_path()
    devices = list_devices(runner)
    if not radios(devices):
        return {'status': 'unavailable', 'failed': []}
    saved = load_state(path)
    current = status(devices)
    if want_on and current == 'on':
        return {'status': 'on', 'failed': []}
    argvs, new_state = (plan_on if want_on else plan_off)(devices, saved)
    if want_on:
        save_state(path, new_state)
    failed = apply_plan(argvs, runner)
    if not want_on and not failed:
        save_state(path, new_state)
    after = list_devices(runner)
    return {'status': status(after), 'failed': failed}


def toggle(path=None, runner=run):
    devices = list_devices(runner)
    return set_airplane(status(devices) != 'on', path, runner)


def toggle_radio(kind, runner=run):
    if kind not in RADIOS:
        raise ValueError('unknown radio')
    devices = list_devices(runner)
    argvs = plan_toggle_radio(devices, kind)
    failed = apply_plan(argvs, runner)
    after = list_devices(runner)
    return {'radio': kind, 'state': radio_state(after, kind), 'failed': failed}
