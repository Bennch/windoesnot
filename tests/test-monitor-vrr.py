#!/usr/bin/env python3
"""Adaptive sync (VRR) per monitor: Settings stores Hyprland's monitor-rule value (0 off, 1 on, 2 fullscreen only,
3 fullscreen games/videos) with the monitor, init.lua hands it to hl.monitor() unchanged, and callers that don't know
about it (display profiles, the live layout) keep the stored value instead of dropping it. The shipped default is
fullscreen only: misc.vrr = 1 made a 144 Hz monitor flicker on the desktop after a game had ended."""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'desktop/config/hypr/lua/bin'))
from hypr_state import update  # noqa: E402


def monitor(name, **extra):
    return dict({'name': name, 'width': 2560, 'height': 1440, 'refreshRate': 144, 'scale': 1, 'x': 0, 'y': 0}, **extra)


base = {'options': {}, 'rules': {}, 'buttons': [], 'monitors': [], 'primary_monitor': ''}

state = update(base, {'monitors': {'primary': 'DP-2', 'monitors': [monitor('DP-2', vrr=0), monitor('DP-1', x=2560)]}})
specs = {m['output']: m for m in state['monitors']}
assert specs['DP-2']['vrr'] == 0, 'a chosen value is stored with its monitor'
assert 'vrr' not in specs['DP-1'], 'a monitor without a choice follows the global misc.vrr'

# Display profiles and the live layout send monitors without vrr: the stored choice stays.
again = update(state, {'monitors': {'primary': 'DP-2', 'monitors': [monitor('DP-2'), monitor('DP-1', x=2560)]}})
assert {m['output']: m.get('vrr') for m in again['monitors']} == {'DP-2': 0, 'DP-1': None}

changed = update(again, {'monitors': {'primary': 'DP-2', 'monitors': [monitor('DP-2', vrr=2), monitor('DP-1', x=2560, vrr=1)]}})
assert {m['output']: m.get('vrr') for m in changed['monitors']} == {'DP-2': 2, 'DP-1': 1}

for bad in (4, -1, 'on'):
    try:
        update(base, {'monitors': {'primary': 'DP-2', 'monitors': [monitor('DP-2', vrr=bad)]}})
    except (ValueError, TypeError):
        pass
    else:
        raise AssertionError(f'vrr={bad!r} must be rejected (Hyprland accepts 0..3)')

init = (root / 'desktop/config/hypr/lua/init.lua').read_text()
assert 'for _, monitor in ipairs(state.monitors) do hl.monitor(monitor) end' in init, 'monitor specs reach hl.monitor unchanged'
reference = (root / 'desktop/config/hypr/lua/reference.lua').read_text()
assert re.search(r'\["misc\.vrr"\]=2\b', reference), 'shipped default: VRR in fullscreen only'
qml = (root / 'desktop/config/quickshell/default/settings/MonitorsCategory.qml').read_text()
assert '"--print-vrr"' in qml and 'model: [0, 2, 1]' in qml, 'Settings offers off, fullscreen only and on per monitor'
for lang in ('de', 'en'):
    text = (root / f'desktop/config/quickshell/default/i18n/{lang}.js').read_text()
    for key in ('monitors.vrr', 'monitors.vrrOff', 'monitors.vrrFullscreen', 'monitors.vrrOn', 'monitors.vrrGames', 'monitors.vrrHint'):
        assert f'"{key}"' in text, (lang, key)
print('PASS: VRR per monitor is stored, kept by profiles, validated, and the default is fullscreen only')
