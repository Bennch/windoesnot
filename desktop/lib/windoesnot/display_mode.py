"""Windows-style display modes (Win+P): PC screen only, duplicate, extend, second screen only.

The modes are RUNTIME state: they are sent to the compositor with hl.monitor() through `hyprctl eval` and never written to
state.lua or to a monitor profile. Why: with "second screen only" a persisted layout would boot a laptop with a disabled
panel when the external monitor is not there. After a reload, a reboot or a replug the saved layout (Settings > Monitors)
is back, which is also what Windows does.

Interplay with the monitor profile machinery (windoesnot-layout, display_profiles.py):
  * a disabled monitor disappears from `hyprctl monitors`; display_profiles treats "some of the known monitors" as a partial
    view and keeps the profile. keeps_profile() additionally covers monitors without a make/model/serial (identity None),
    so our own change can never open the "new monitor setup" prompt.
  * a marker file in $XDG_RUNTIME_DIR remembers the active mode: windoesnot-layout re-applies it after a config reload and
    calls recover() when the external monitor of "second screen only" is unplugged (the panel must never stay off).

Everything that touches the system takes the hyprctl runner as a parameter, so the planning is testable as pure functions.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

MODES = ('pc-only', 'duplicate', 'extend', 'second-only')
INTERNAL_PANEL = re.compile(r'^(eDP|LVDS|DSI)')
MONITOR_NAME = re.compile(r'[a-zA-Z0-9_.:-]{1,128}')
KEPT_KEYS = ('output', 'mode', 'position', 'scale', 'transform', 'vrr')
HYPRCTL = '/usr/bin/hyprctl'
TIMEOUT = 5


class DisplayModeError(ValueError):
    pass


def validate_mode(mode):
    if mode not in MODES:
        raise DisplayModeError(f'unknown display mode: {mode!r}')
    return mode


def pick_internal(monitors, primary=''):
    """The laptop panel; without one (desktop PC) the primary monitor, else the first one."""
    names = [m['name'] for m in monitors]
    for name in names:
        if INTERNAL_PANEL.match(name):
            return name
    return primary if primary in names else names[0]


def _parse_position(text):
    match = re.fullmatch(r'(-?\d+)x(-?\d+)', str(text))
    return (int(match.group(1)), int(match.group(2))) if match else None


def normal_spec(name, stored, live):
    """The monitor as the saved layout wants it (Settings > Monitors / profile), else as the compositor has it, else automatic."""
    saved = stored.get(name)
    if isinstance(saved, dict) and not saved.get('disabled') and saved.get('mode'):
        return {key: saved[key] for key in KEPT_KEYS if key in saved}
    if live and not live.get('disabled') and live.get('width', 0) > 0 and live.get('height', 0) > 0:
        return {'output': name, 'mode': f"{live['width']}x{live['height']}@{float(live.get('refreshRate', 60)):.2f}",
                'position': f"{live.get('x', 0)}x{live.get('y', 0)}", 'scale': live.get('scale', 1),
                'transform': live.get('transform', 0)}
    return {'output': name, 'mode': 'preferred', 'position': 'auto', 'scale': 1}


def rebase(specs):
    """Move the enabled monitors so the top left one sits at 0x0 (a layout that starts at x=1920 after the laptop panel was
    switched off is valid, but windows and the cursor are easier to reason about from the origin). No-op unless every
    enabled monitor has a numeric position."""
    placed = [(spec, _parse_position(spec.get('position'))) for spec in specs if not spec.get('disabled')]
    if not placed or any(position is None for _, position in placed):
        return specs
    left = min(p[0] for _, p in placed)
    top = min(p[1] for _, p in placed)
    if left == 0 and top == 0:
        return specs
    for spec, (x, y) in placed:
        spec['position'] = f'{x - left}x{y - top}'
    return specs


def plan(mode, monitors, stored=(), primary='', force=False):
    """The hl.monitor() tables for a mode, enabled monitors first (there is never a moment without an output).

    monitors: `hyprctl monitors all -j` (disabled ones included); stored: state.lua["monitors"].
    Returns [] when there is nothing to switch (fewer than two monitors) unless force=True."""
    validate_mode(mode)
    monitors = [m for m in monitors if isinstance(m, dict) and MONITOR_NAME.fullmatch(str(m.get('name', '')))]
    if not monitors or (len(monitors) < 2 and not force):
        return []
    names = [m['name'] for m in monitors]
    live = {m['name']: m for m in monitors}
    saved = {m.get('output'): m for m in stored if isinstance(m, dict)}
    internal = pick_internal(monitors, primary)
    others = [n for n in names if n != internal]
    if len(names) < 2:
        shown, hidden = names, []
    elif mode == 'pc-only':
        shown, hidden = [internal], others
    elif mode == 'second-only':
        shown, hidden = others, [internal]
    else:
        shown, hidden = names, []
    specs = []
    for name in shown:
        spec = normal_spec(name, saved, live[name])
        if mode == 'duplicate' and name != internal and len(names) > 1:
            spec = {'output': name, 'mode': 'preferred', 'position': 'auto', 'scale': 1, 'mirror': internal}
        specs.append(spec)
    if mode != 'extend':
        specs = rebase(specs)
    specs.extend({'output': name, 'disabled': True} for name in hidden)
    return specs


def eval_code(spec, encode=None):
    """The Lua chunk `hyprctl eval` runs for one monitor table (the data goes through the project's Lua encoder)."""
    if encode is None:
        encode = _lua_encoder()
    if not MONITOR_NAME.fullmatch(str(spec.get('output', ''))):
        raise DisplayModeError('invalid monitor name')
    return f'hl.monitor({encode(spec)}); return true'


def _lua_encoder():
    config = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
    for directory in (config / 'hypr/lua/bin', Path(__file__).resolve().parents[2] / 'config/hypr/lua/bin'):
        if (directory / 'hypr_bridge.py').is_file():
            if str(directory) not in sys.path:
                sys.path.append(str(directory))
            from hypr_bridge import lua
            return lua
    raise DisplayModeError('hypr_bridge.py not found')


# ---------- the marker of the active mode ----------

def marker_path(environ=None):
    environ = os.environ if environ is None else environ
    return Path(environ.get('XDG_RUNTIME_DIR') or '/tmp') / 'windoesnot-display-mode.json'


def read_marker(path=None):
    try:
        data = json.loads((path or marker_path()).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('mode') not in MODES or data['mode'] == 'extend':
        return None
    known = data.get('known')
    if not isinstance(known, list) or not all(isinstance(n, str) for n in known):
        return None
    return data


def write_marker(mode, internal, known, path=None, now=time.time):
    path = path or marker_path()
    if mode == 'extend':
        path.unlink(missing_ok=True)
        return
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps({'mode': mode, 'internal': internal, 'known': sorted(known), 'time': int(now())}))
    os.replace(temp, path)


def keeps_profile(marker, live_names):
    """True while our own runtime mode explains why fewer monitors are enabled than the profile knows."""
    return bool(marker) and bool(live_names) and set(live_names) <= set(marker['known'])


def recovery_needed(marker, monitors_all):
    """The monitors the mode relied on are gone (external unplugged): the saved layout has to come back, or the laptop
    panel would stay dark."""
    if not marker:
        return False
    present = {m.get('name') for m in monitors_all if isinstance(m, dict)}
    return not any(name != marker.get('internal') for name in present)


# ---------- talking to the compositor ----------

def hyprctl(args):
    result = subprocess.run([HYPRCTL, *args], capture_output=True, text=True, timeout=TIMEOUT)
    return result


def live_monitors(run=hyprctl):
    result = run(['-j', 'monitors', 'all'])
    if result.returncode:
        raise DisplayModeError('hyprctl monitors failed')
    try:
        data = json.loads(result.stdout)
    except ValueError as error:
        raise DisplayModeError('hyprctl monitors: invalid JSON') from error
    return data if isinstance(data, list) else []


def stored_monitors():
    config = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
    lua_bin = config / 'hypr/lua/bin'
    if str(lua_bin) not in sys.path:
        sys.path.append(str(lua_bin))
    try:
        from hypr_state import read_state
        monitors = read_state(config / 'hypr/lua').get('monitors', [])
        primary = read_state(config / 'hypr/lua').get('primary_monitor', '')
    except (ImportError, OSError, ValueError, KeyError):
        return [], ''
    return monitors, primary


def send(specs, run=hyprctl, encode=None):
    for spec in specs:
        result = run(['eval', eval_code(spec, encode)])
        if result.returncode or result.stdout.strip() != 'ok':
            raise DisplayModeError(f"hyprctl eval failed for {spec.get('output')}: {(result.stderr or result.stdout).strip()}")


def apply(mode, run=hyprctl, stored=None, primary=None, marker=None, encode=None):
    """Switch to a mode. Returns a dict for the CLI: {'ok': True, 'mode': ..., 'changed': bool}."""
    validate_mode(mode)
    if stored is None:
        stored, found_primary = stored_monitors()
        primary = found_primary if primary is None else primary
    monitors = live_monitors(run)
    active = read_marker(marker)
    # With a mode active, even a single connected monitor must be brought back to the saved layout.
    specs = plan(mode, monitors, stored, primary or '', force=active is not None and mode == 'extend')
    if not specs:
        return {'ok': True, 'mode': mode, 'changed': False, 'reason': 'single-monitor'}
    send(specs, run, encode)
    names = [m['name'] for m in monitors if 'name' in m]
    write_marker(mode, pick_internal(monitors, primary or ''), names, marker)
    return {'ok': True, 'mode': mode, 'changed': True}


def current(marker=None):
    active = read_marker(marker)
    return active['mode'] if active else 'extend'


def reapply(run=hyprctl, marker=None):
    """After a config reload the saved layout is live again: put the active mode back."""
    active = read_marker(marker)
    if not active:
        return None
    return apply(active['mode'], run=run, marker=marker)


def recover(run=hyprctl, marker=None):
    """Called on monitor removal: drop the mode if its monitors are gone and bring the saved layout back."""
    active = read_marker(marker)
    if not active:
        return False
    monitors = live_monitors(run)
    if not recovery_needed(active, monitors):
        return False
    stored, primary = stored_monitors()
    send(plan('extend', monitors, stored, primary, force=True), run)
    write_marker('extend', '', [], marker)
    return True
