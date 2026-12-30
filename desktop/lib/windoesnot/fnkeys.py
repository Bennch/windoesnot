"""Function keys of laptops: keyboard backlight and touchpad on/off, each with an on-screen display.

Used by `windoesnot-fnkey` (bound in hypr/lua/bindings.lua). The logic is pure and takes a command runner, so it is tested
without hardware. Nothing here is persisted except two tiny runtime files in $XDG_RUNTIME_DIR (last backlight level, touchpad
state): they reset at logout, like the compositor's own runtime device state.

Assumed, not verifiable without a laptop: `brightnessctl --device='*::kbd_backlight'` matches the keyboard LED
(that is the name the kernel uses for kbd backlights), and `hl.device({name=..., enabled=false})` switches a device off at runtime.
"""
import json
import os
from pathlib import Path
import re
import subprocess

KBD_DEVICE = '*::kbd_backlight'
TOUCHPAD_NAME = re.compile(r'touchpad|trackpad', re.I)
DEVICE_NAME = re.compile(r'[^\x00-\x1f"\\]{1,128}')
ACTIONS_KBD = ('up', 'down', 'toggle')
ACTIONS_TOUCHPAD = ('toggle', 'on', 'off')
TIMEOUT = 5


class FnKeyError(RuntimeError):
    pass


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT)


def runtime_file(name, environ=None):
    environ = os.environ if environ is None else environ
    return Path(environ.get('XDG_RUNTIME_DIR') or '/tmp') / name


# ---------- keyboard backlight ----------

def brightnessctl_argv(*args):
    return ['brightnessctl', f'--device={KBD_DEVICE}', *args]


def parse_info(text):
    """`brightnessctl -m info` -> (current, maximum); "name,class,current,percent%,max"."""
    fields = text.strip().splitlines()[0].split(',') if text.strip() else []
    try:
        current, maximum = int(fields[2]), int(fields[4])
    except (IndexError, ValueError):
        raise FnKeyError('keyboard backlight: unreadable brightnessctl output')
    if maximum <= 0 or current < 0:
        raise FnKeyError('keyboard backlight: invalid levels')
    return current, maximum


def percent(current, maximum):
    return max(0, min(100, round(100 * current / maximum)))


def kbd_target(action, current, maximum, saved=None):
    """New level for up/down (clamped, no wrap-around) and toggle (off, or back to the last level)."""
    if action == 'up':
        return min(maximum, current + 1)
    if action == 'down':
        return max(0, current - 1)
    if action == 'toggle':
        if current > 0:
            return 0
        return saved if isinstance(saved, int) and 0 < saved <= maximum else maximum
    raise FnKeyError(f'unknown keyboard backlight action: {action}')


def keyboard_backlight(action, runner=run, state_file=None):
    """Change the level and return (kind, percent) for the OSD."""
    if action not in ACTIONS_KBD:
        raise FnKeyError(f'unknown keyboard backlight action: {action}')
    state_file = state_file or runtime_file('windoesnot-kbd-backlight')
    info = runner(brightnessctl_argv('--machine-readable', 'info'))
    if info.returncode:
        raise FnKeyError('keyboard backlight: no device')
    current, maximum = parse_info(info.stdout)
    saved = None
    try:
        saved = int(state_file.read_text().strip())
    except (OSError, ValueError):
        pass
    target = kbd_target(action, current, maximum, saved)
    if target != current:
        result = runner(brightnessctl_argv('set', str(target)))
        if result.returncode:
            raise FnKeyError('keyboard backlight: brightnessctl failed')
        if current > 0 and target == 0:
            try:
                state_file.write_text(str(current))
            except OSError:
                pass
    return 'kbd', percent(target, maximum)


# ---------- touchpad ----------

def touchpad_names(devices):
    """Touchpad device names out of `hyprctl -j devices` (kernel names, as Hyprland knows them)."""
    names = []
    for entry in (devices or {}).get('mice', []) if isinstance(devices, dict) else []:
        name = entry.get('name') if isinstance(entry, dict) else None
        if isinstance(name, str) and TOUCHPAD_NAME.search(name) and DEVICE_NAME.fullmatch(name) and name not in names:
            names.append(name)
    return names


def touchpad_eval(name, enabled, encode):
    if not DEVICE_NAME.fullmatch(name):
        raise FnKeyError('invalid device name')
    return f'hl.device({encode({"name": name, "enabled": bool(enabled)})}); return true'


def touchpad_target(action, enabled_now):
    if action == 'toggle':
        return not enabled_now
    if action in ('on', 'off'):
        return action == 'on'
    raise FnKeyError(f'unknown touchpad action: {action}')


def touchpad(action, encode, runner=run, state_file=None):
    """Switch every touchpad on/off at runtime; returns (kind, percent) for the OSD."""
    if action not in ACTIONS_TOUCHPAD:
        raise FnKeyError(f'unknown touchpad action: {action}')
    state_file = state_file or runtime_file('windoesnot-touchpad')
    try:
        enabled_now = state_file.read_text().strip() != 'off'
    except OSError:
        enabled_now = True
    target = touchpad_target(action, enabled_now)
    listing = runner(['/usr/bin/hyprctl', '-j', 'devices'])
    if listing.returncode:
        raise FnKeyError('touchpad: hyprctl devices failed')
    try:
        names = touchpad_names(json.loads(listing.stdout))
    except ValueError:
        raise FnKeyError('touchpad: invalid device list')
    if not names:
        raise FnKeyError('touchpad: none found')
    for name in names:
        result = runner(['/usr/bin/hyprctl', 'eval', touchpad_eval(name, target, encode)])
        if result.returncode or result.stdout.strip() != 'ok':
            raise FnKeyError('touchpad: hyprctl eval failed')
    try:
        state_file.write_text('on' if target else 'off')
    except OSError:
        pass
    return ('touchpad-on', 100) if target else ('touchpad-off', 0)


# ---------- on-screen display ----------

def osd_argv(kind, value):
    if kind not in ('kbd', 'touchpad-on', 'touchpad-off') or not isinstance(value, int) or not 0 <= value <= 100:
        raise FnKeyError('invalid OSD request')
    return ['/usr/bin/qs', '-c', 'default', 'ipc', 'call', 'windoesnot-osd', 'show', kind, str(value)]


def show_osd(kind, value, runner=run):
    """Best effort: a missing shell never makes the key fail."""
    try:
        runner(osd_argv(kind, value))
    except (OSError, subprocess.SubprocessError):
        pass
