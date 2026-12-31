"""Idle management: dim, lock, screen off and sleep, on battery and on AC power.

hypridle has no AC/battery condition. The generated ~/.config/hypr/hypridle.conf therefore holds one listener per
(power source, step) and every listener calls ``windoesnot-idle guard <source> <step>``, which does nothing unless the
machine currently runs on that source. No reload is needed when the charger is plugged in or out, and desktops
without a battery always count as "ac".

Settings > Power only calls this module (through ``windoesnot-idle``). Paths are injectable for the tests.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

SOURCES = ('battery', 'ac')
STEPS = ('dim', 'lock', 'screen_off', 'sleep')
NEVER = 0
CHOICES = {
    'dim': (0, 60, 120, 180, 300, 600, 900, 1800),
    'lock': (0, 60, 120, 180, 300, 600, 900, 1800, 3600),
    'screen_off': (0, 60, 120, 180, 300, 360, 600, 660, 900, 1800, 3600),
    'sleep': (0, 300, 600, 900, 1800, 3600, 7200),
}
DEFAULTS = {
    'battery': {'dim': 180, 'lock': 300, 'screen_off': 360, 'sleep': 900},
    'ac': {'dim': 300, 'lock': 600, 'screen_off': 660, 'sleep': 0},
    'require_password': True,
}
HEADER = '# windoesnot-idle: '
LOCK_SCRIPT = '~/.config/quickshell/default/hyprlock/lock.sh'
DIM_PERCENT = 10
TIMEOUT = 10
RUNTIME_MARKER = 'windoesnot-idle-dimmed'


def default_path():
    return Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'hypr/hypridle.conf'


def copy_settings(settings):
    return {'battery': dict(settings['battery']), 'ac': dict(settings['ac']),
            'require_password': settings['require_password']}


def validate(data):
    """Return a clean settings dict or raise ValueError. Only values from CHOICES are accepted."""
    if type(data) is not dict or set(data) != {'battery', 'ac', 'require_password'}:
        raise ValueError('Invalid idle settings')
    if type(data['require_password']) is not bool:
        raise ValueError('Invalid password setting')
    clean = {'require_password': data['require_password']}
    for source in SOURCES:
        values = data[source]
        if type(values) is not dict or set(values) != set(STEPS):
            raise ValueError('Invalid idle settings for ' + source)
        clean[source] = {}
        for step in STEPS:
            value = values[step]
            if type(value) is not int or value not in CHOICES[step]:
                raise ValueError('Unsupported time for ' + source + ' ' + step)
            clean[source][step] = value
    return clean


def command_for(source, step):
    return f'windoesnot-idle guard {source} {step}'


def render(settings):
    settings = validate(settings)
    lines = [HEADER + json.dumps(settings, sort_keys=True, separators=(',', ':')),
             '# Written by Settings > Power > Idle and lock. Edit there; a hand-edited file is replaced when you apply.',
             '', 'general {']
    # Without any automatic lock the file must not claim one (Security Center reads lock_cmd).
    if settings['require_password'] or any(settings[s]['lock'] != NEVER for s in SOURCES):
        lines.append(f'    lock_cmd = pidof hyprlock || {LOCK_SCRIPT}')
    if settings['require_password']:
        lines.append('    before_sleep_cmd = loginctl lock-session')
    lines += ['    after_sleep_cmd = windoesnot-idle guard any screen_on',
              '    ignore_dbus_inhibit = false', '    ignore_systemd_inhibit = false', '}']
    listeners = []
    for source in SOURCES:
        for step in STEPS:
            seconds = settings[source][step]
            if seconds != NEVER:
                listeners.append((seconds, source, step))
    for seconds, source, step in sorted(listeners, key=lambda item: (item[0], SOURCES.index(item[1]), STEPS.index(item[2]))):
        lines += ['', 'listener {', f'    timeout = {seconds}', f'    on-timeout = {command_for(source, step)}']
        if step == 'dim':
            lines.append('    on-resume = windoesnot-idle guard any undim')
        elif step == 'screen_off':
            lines.append('    on-resume = windoesnot-idle guard any screen_on')
        lines.append('}')
    return '\n'.join(lines) + '\n'


def parse(text):
    """Settings stored in the header of a file we wrote, or None for a foreign file."""
    for line in text.splitlines()[:3]:
        if line.startswith(HEADER):
            try:
                return validate(json.loads(line[len(HEADER):]))
            except (ValueError, TypeError):
                return None
    return None


def read(path=None):
    """{'settings': ..., 'custom': bool, 'exists': bool}. A hand-edited or foreign file reports custom=True
    and the defaults; the UI warns before applying over it."""
    path = Path(path) if path else default_path()
    try:
        text = path.read_text()
    except OSError:
        return {'settings': copy_settings(DEFAULTS), 'custom': False, 'exists': False}
    settings = parse(text)
    if settings is None or render(settings) != text:
        return {'settings': settings or copy_settings(DEFAULTS), 'custom': True, 'exists': True}
    return {'settings': settings, 'custom': False, 'exists': True}


def write(settings, path=None):
    """Atomic replace of the user's hypridle.conf."""
    path = Path(path) if path else default_path()
    text = render(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.windoesnot-' + uuid.uuid4().hex)
    try:
        with temporary.open('x') as out:
            out.write(text); out.flush(); os.fsync(out.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def ensure_user_config(path=None, default=None):
    """Seed the user's file from the shipped default once; an existing file (changed or not) is never touched."""
    path = Path(path) if path else default_path()
    if path.exists() or path.is_symlink():
        return False
    default = Path(default) if default else None
    if default and default.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(default, path)
    else:
        write(DEFAULTS, path)
    return True


# ---------- power source ----------

def _text(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ''


def power_source(sysfs='/sys/class/power_supply'):
    """'battery' when a laptop battery is discharging on its own, else 'ac' (also on desktops and when unsure)."""
    root = Path(sysfs)
    batteries, mains = [], []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return 'ac'
    for entry in entries:
        kind = _text(entry / 'type')
        if kind == 'Battery' and _text(entry / 'scope') != 'Device':  # scope=Device: mouse, keyboard, headset
            batteries.append(entry)
        elif kind == 'Mains':
            mains.append(entry)
    if not batteries:
        return 'ac'
    if any(_text(m / 'online') == '1' for m in mains):
        return 'ac'
    if mains:
        return 'battery'
    # No mains supply is exported: trust the battery's own state.
    return 'battery' if any(_text(b / 'status') == 'Discharging' for b in batteries) else 'ac'


# ---------- guarded actions ----------

def _run(argv, runner=subprocess.run):
    binary = shutil.which(argv[0])
    if not binary:
        return None
    return runner([binary, *argv[1:]], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT)


def _marker():
    return Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()) / RUNTIME_MARKER


def _current_brightness_percent(runner):
    result = _run(['brightnessctl', '-m', '-c', 'backlight'], runner)
    if result is None or result.returncode:
        return None
    match = re.search(r',(\d+)%', result.stdout)
    return int(match.group(1)) if match else None


def act(step, runner=subprocess.run):
    """Run one idle step. Every external call is bounded by TIMEOUT."""
    if step == 'dim':
        percent = _current_brightness_percent(runner)
        if percent is None or percent <= DIM_PERCENT:
            return False
        result = _run(['brightnessctl', '-s', '-c', 'backlight', 'set', f'{DIM_PERCENT}%'], runner)
        if result is not None and result.returncode == 0:
            _marker().write_text('1')
            return True
        return False
    if step == 'undim':
        marker = _marker()
        if not marker.exists():
            return False
        marker.unlink(missing_ok=True)
        result = _run(['brightnessctl', '-r', '-c', 'backlight'], runner)
        return result is not None and result.returncode == 0
    commands = {'lock': ['loginctl', 'lock-session'], 'sleep': ['systemctl', 'suspend'],
                'screen_off': ['windoesnot-hyprctl', 'dispatch', 'dpms', 'off'],
                'screen_on': ['windoesnot-hyprctl', 'dispatch', 'dpms', 'on']}
    if step not in commands:
        raise ValueError('Unknown idle step')
    result = _run(commands[step], runner)
    return result is not None and result.returncode == 0


def guard(source, step, sysfs='/sys/class/power_supply', runner=subprocess.run):
    """Run ``step`` only while the machine runs on ``source`` ('any' always runs)."""
    if source not in SOURCES + ('any',):
        raise ValueError('Unknown power source')
    if source != 'any' and power_source(sysfs) != source:
        return False
    return act(step, runner)


# ---------- hypridle process ----------

def reload_hypridle(runner=subprocess.run, popen=subprocess.Popen):
    """hypridle has no reload signal: stop it and start the wrapper again (the session lock keeps one instance)."""
    runner(['/usr/bin/pkill', '-x', 'hypridle'], stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    binary = shutil.which('windoesnot-idle')
    if binary:
        popen([binary, 'run'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
        return True
    return False
