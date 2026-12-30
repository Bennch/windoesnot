#!/usr/bin/env python3
"""NetworkManager connectivity check (captive portal detection): the drop-in and its on/off switch.

The drop-in iso/config/NetworkManager/conf.d/92-windoesnot-connectivity.conf is installed on fresh installs only
(iso/configure-connectivity.sh). Settings can switch the check on or off for everybody: system_tools.py writes the
same file with `enabled=false` or `enabled=true` (root, polkit). Read-only status: `connectivity.py status` (JSON).
"""
import json
import re
import subprocess
import sys
from pathlib import Path

DROPIN = Path('/etc/NetworkManager/conf.d/92-windoesnot-connectivity.conf')
CHECK_URI = 'http://ping.archlinux.org/nm-check.txt'
INTERVAL = 300


def render(enabled):
    if type(enabled) is not bool:
        raise ValueError('enabled must be true or false')
    return ('[connectivity]\n'
            '# Written by Settings (Telemetry & Privacy). Remove this file to return to the distribution default.\n'
            f'enabled={"true" if enabled else "false"}\n'
            f'uri={CHECK_URI}\n'
            f'interval={INTERVAL}\n')


def parse(text):
    """The [connectivity] keys of a drop-in as a dict (last value wins, like NetworkManager)."""
    values, section = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(('#', ';')):
            continue
        match = re.fullmatch(r'\[([^\]]+)\]', line)
        if match:
            section = match.group(1)
        elif section == 'connectivity' and '=' in line:
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip()
    return values


def status(path=DROPIN, runner=None):
    """{'dropin': bool, 'enabled': True|False|None (None = distribution default), 'uri': str}"""
    try:
        values = parse(Path(path).read_text())
        installed = True
    except OSError:
        values, installed = {}, False
    enabled = None
    if 'enabled' in values:
        enabled = values['enabled'].lower() in ('true', '1', 'yes', 'on')
    return {'dropin': installed, 'enabled': enabled, 'uri': values.get('uri', '')}


if __name__ == '__main__':
    if sys.argv[1:] != ['status']:
        print('Usage: connectivity.py status', file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(status()))
