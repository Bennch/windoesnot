"""One desktop layout per set of connected monitors.

A profile holds the monitor layout (position, rotation, scale, primary monitor), the popup positions that follow
from it, and the desktop icons. Monitors are told apart by connector AND make/model/serial, so a TV on HDMI-A-1 is
not mistaken for the rotated desk monitor that normally sits on HDMI-A-1.

  known set of monitors    -> its profile is restored (icons and monitors as they were)
  unknown set of monitors  -> a new profile is made: every connected monitor as Hyprland laid it out, the biggest
                              (or the laptop panel) is the primary, the icons start with a fresh grid

The profile that is currently shown lives in the normal files (state.lua, icons.json, settings.txt); a snapshot of
those is kept in the profile folder while it is active, so nothing is lost when the setup changes.
"""
import contextlib
import copy
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid

CONFIG = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
LUA_ROOT = CONFIG / 'hypr/lua'
ICONS = CONFIG / 'hyprdesk/icons.json'
SETTINGS = CONFIG / 'quickshell/default/settings.txt'
PROFILES = CONFIG / 'windoesnot/monitor-profiles'
START_HYPRDESK = CONFIG / 'hypr/scripts/start-hyprdesk.sh'
STATE_HOME = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state'))
NEW_SETUP_FLAG = STATE_HOME / 'windoesnot/new-monitor-setup.json'
# Rule keys hypr_state.update() derives from the primary monitor.
RULE_KEYS = ('move', 'monitor')
RULE_NAMES = ('topbar-config', 'mediaplayer-config', 'startmenu-config', 'settings-config', 'calendar-config',
              'audio-config', 'bluetooth-config', 'network-config', 'graphics-config', 'appcontextmenu-config',
              'colorpalette-config', 'volume-osd-config')
INTERNAL_PANEL = re.compile(r'^(eDP|LVDS|DSI)')

lock = threading.RLock()
frozen_until = 0.0


def freeze(seconds=8.0):
    """Stop snapshots for a moment: the desktop is about to react to a monitor change."""
    global frozen_until
    frozen_until = time.monotonic() + seconds


@contextlib.contextmanager
def file_lock():
    """Cross-process lock: the watcher (snapshots, switching) and the Settings commands must not
    write the live files and the profile snapshots at the same time."""
    PROFILES.mkdir(parents=True, exist_ok=True)
    with (PROFILES / '.lock').open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


# ---------- live monitors ----------

def hyprctl_monitors():
    result = subprocess.run(['/usr/bin/hyprctl', 'monitors', '-j'], capture_output=True, text=True, timeout=10)
    if result.returncode:
        return []
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return []


def identity(monitor):
    text = ' '.join(str(monitor.get(k) or '').strip() for k in ('make', 'model', 'serial')).strip()
    return text or None


def live_entries(monitors):
    return sorted(({'connector': m['name'], 'identity': identity(m)} for m in monitors), key=lambda e: e['connector'])


# ---------- matching ----------

def entry_matches(stored, live):
    """A stored identity of None means 'not known yet' and matches (it is learned); no identity from the
    monitor itself (virtual display) matches as well."""
    return stored is None or live is None or stored == live


def profile_matches(profile, live):
    stored = {e['connector']: e['identity'] for e in profile['monitors']}
    return (set(stored) == {e['connector'] for e in live}
            and all(entry_matches(stored[e['connector']], e['identity']) for e in live))


def best_match(profiles, live, exclude=None):
    """Of several profiles for the same monitors the one used/edited last wins."""
    matches = [(d, p) for d, p in profiles if profile_matches(p, live) and (exclude is None or d != exclude)]
    return max(matches, key=lambda dp: dp[1].get('updated', 0)) if matches else None


def is_partial_view(profile, live):
    """Some of the monitors of the profile, all known and unchanged: a monitor was switched off or is waking up.
    The setup stays as it is."""
    stored = {e['connector']: e['identity'] for e in profile['monitors']}
    return (bool(live) and len(live) < len(stored)
            and all(e['connector'] in stored and stored[e['connector']] is not None and stored[e['connector']] == e['identity']
                    for e in live))


def learn_identities(profile, live):
    """Fill in identities that were unknown (a profile made from older settings)."""
    changed = False
    seen = {e['connector']: e['identity'] for e in live}
    for entry in profile['monitors']:
        if entry['identity'] is None and seen.get(entry['connector']):
            entry['identity'] = seen[entry['connector']]
            changed = True
    return changed


# ---------- storage ----------

def profile_dirs():
    if not PROFILES.is_dir():
        return []
    return sorted(p for p in PROFILES.iterdir() if (p / 'profile.json').is_file())


def load_profiles():
    result = []
    for directory in profile_dirs():
        try:
            data = json.loads((directory / 'profile.json').read_text())
            if isinstance(data.get('monitors'), list) and isinstance(data.get('state'), dict):
                result.append((directory, data))
        except (OSError, ValueError):
            continue
    return result


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, prefix='.tmp-', delete=False) as stream:
        temp = Path(stream.name)
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def write_json(path, data):
    atomic_text(path, json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def active_id():
    try:
        return (PROFILES / 'active').read_text().strip()
    except OSError:
        return ''


def set_active(profile_id):
    atomic_text(PROFILES / 'active', profile_id + '\n')


def read_setting(key):
    try:
        for line in SETTINGS.read_text().splitlines():
            name, separator, value = line.partition('=')
            if separator and name == key:
                return value.strip()
    except OSError:
        pass
    return ''


def write_setting(key, value):
    try:
        lines = SETTINGS.read_text().splitlines()
    except OSError:
        lines = []
    for index, line in enumerate(lines):
        if line.partition('=')[0] == key:
            lines[index] = f'{key}={value}'
            break
    else:
        lines.append(f'{key}={value}')
    atomic_text(SETTINGS, '\n'.join(lines) + '\n')


def read_icons():
    try:
        data = json.loads(ICONS.read_text())
        if isinstance(data, dict) and isinstance(data.get('monitors'), dict):
            return data
    except (OSError, ValueError):
        pass
    return {'monitors': {}}


def icons_for(connectors, icons=None):
    icons = read_icons() if icons is None else icons
    return {'monitors': {k: v for k, v in icons['monitors'].items() if k in connectors}}


def read_layout():
    """The monitor part of the live state.lua."""
    from hypr_state import read_state
    state = read_state(LUA_ROOT)
    rules = {}
    for name in RULE_NAMES:
        rule = state.get('rules', {}).get(name)
        if rule:
            rules[name] = {k: rule[k] for k in RULE_KEYS if k in rule}
    return {'monitors': state.get('monitors', []), 'primary': read_setting('primaryMonitor') or state.get('primary_monitor', ''),
            'rules': rules}


def write_layout(layout):
    import fcntl
    from hypr_state import read_state, encode, atomic_write
    with (LUA_ROOT / 'state.lock').open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        state = read_state(LUA_ROOT)
        state['monitors'] = copy.deepcopy(layout['monitors'])
        state['primary_monitor'] = layout['primary']
        for name, values in layout['rules'].items():
            state.setdefault('rules', {}).setdefault(name, {}).update(values)
        atomic_write(LUA_ROOT / 'state.lua', encode(state))


# ---------- snapshot and restore ----------

def snapshot(directory, profile):
    """Store the live files as this profile's data. Only the connectors of the profile are kept."""
    connectors = {e['connector'] for e in profile['monitors']}
    layout = read_layout()
    layout['monitors'] = [m for m in layout['monitors'] if m.get('output') in connectors]
    if layout['primary'] not in connectors:
        layout['primary'] = profile['state'].get('primary', '')
    if not layout['monitors']:
        return False
    icons = icons_for(connectors)
    changed = profile['state'] != layout
    previous = None
    try:
        previous = json.loads((directory / 'icons.json').read_text())
    except (OSError, ValueError):
        pass
    if previous != icons:
        changed = True
        if previous is not None:
            write_json(directory / 'icons.previous.json', previous)
        write_json(directory / 'icons.json', icons)
    if profile['state'] != layout:
        profile['state'] = layout
    if changed:
        profile['updated'] = int(time.time())
        write_json(directory / 'profile.json', profile)
    return changed


def restore(directory, profile):
    """Make the profile's data the live files."""
    layout = copy.deepcopy(profile['state'])
    write_layout(layout)
    try:
        icons = json.loads((directory / 'icons.json').read_text())
    except (OSError, ValueError):
        icons = {'monitors': {}}
    write_json(ICONS, icons)
    if layout['primary']:
        write_setting('primaryMonitor', layout['primary'])
    (LUA_ROOT / 'geometry.lua').unlink(missing_ok=True)
    set_active(directory.name)


def choose_primary(monitors):
    panels = [m for m in monitors if INTERNAL_PANEL.match(m['name'])]
    pool = panels or monitors
    return max(pool, key=lambda m: m['width'] * m['height'])['name']


def layout_from_live(monitors):
    """The layout Hyprland gave the connected monitors, plus the popup positions for the new primary."""
    from hypr_state import read_state, update
    primary = choose_primary(monitors)
    payload = {'monitors': {'primary': primary, 'monitors': [{
        'name': m['name'], 'width': m['width'], 'height': m['height'], 'refreshRate': m['refreshRate'],
        'scale': m.get('scale', 1), 'x': m['x'], 'y': m['y'], 'transform': m.get('transform', 0)} for m in monitors]}}
    state = update(read_state(LUA_ROOT), payload)
    rules = {name: {k: state['rules'][name][k] for k in RULE_KEYS if k in state['rules'][name]}
             for name in RULE_NAMES if name in state['rules']}
    return {'monitors': state['monitors'], 'primary': primary, 'rules': rules}


def new_profile(monitors):
    entries = live_entries(monitors)
    name = ' + '.join(e['identity'] or e['connector'] for e in entries)
    return {'id': 'p-' + uuid.uuid4().hex[:10], 'name': name, 'monitors': entries,
            'state': layout_from_live(monitors), 'created': int(time.time()), 'updated': int(time.time())}


def store_new(profile, icons):
    directory = PROFILES / profile['id']
    write_json(directory / 'profile.json', profile)
    write_json(directory / 'icons.json', icons)
    return directory


# ---------- tell the user ----------

def announce_new_setup(profile):
    """Leave a note for Settings > Monitors (shown there until the user confirms) ."""
    write_json(NEW_SETUP_FLAG, {'name': profile['name'], 'primary': profile['state']['primary'],
                                'monitors': [e['connector'] for e in profile['monitors']], 'time': int(time.time())})


def open_settings_when_ready(timeout=90):
    """Show Settings > Monitors as soon as the shell answers (it may just have been restarted)."""
    def run():
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = subprocess.run(['/usr/bin/qs', '-c', 'default', 'ipc', 'call', 'windoesnot-settings', 'openMonitors'],
                                    capture_output=True, text=True)
            if result.returncode == 0 and 'monitors' in result.stdout:
                return
            time.sleep(2)
    threading.Thread(target=run, daemon=True).start()


# ---------- the desktop layers ----------

def process_ids(*scripts):
    """Processes that run one of these scripts: an interpreter whose first argument ends with the script path.
    (A plain text search would also hit an editor or a shell that merely mentions the file.)"""
    found = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            args = (entry / 'cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        if len(args) < 2 or not re.fullmatch(rb'(python[0-9.]*|bash|sh)', os.path.basename(args[0])):
            continue
        script = next((a for a in args[1:] if not a.startswith(b'-')), b'').decode(errors='replace')
        if any(script.endswith(name) for name in scripts):
            found.append(int(entry.name))
    return found


def stop_layers():
    """Stop the icon layer and the shell so they cannot write their old state over the new files.
    Returns which of them were running."""
    desk = process_ids('hyprdesk/hyprdesk.py', 'scripts/start-hyprdesk.sh')
    shell_running = subprocess.run(['/usr/bin/pgrep', '-x', 'quickshell'], capture_output=True).returncode == 0
    for pid in desk:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if shell_running:
        subprocess.run(['/usr/bin/killall', 'quickshell'], capture_output=True)
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline and process_ids('hyprdesk/hyprdesk.py'):
        time.sleep(0.2)
    return {'desk': bool(desk), 'shell': shell_running}


def start_layers(running):
    if running.get('desk') and START_HYPRDESK.is_file():
        subprocess.Popen([str(START_HYPRDESK)], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if running.get('shell'):
        subprocess.Popen(['windoesnot-restart-shell'], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reload_compositor():
    subprocess.run(['/usr/bin/hyprctl', 'reload'], capture_output=True, timeout=15)


# ---------- the decision ----------

def snapshot_active():
    """Keep the active profile's snapshot current (called now and then and before a switch)."""
    with lock, file_lock():
        if time.monotonic() < frozen_until:
            return False
        identifier = active_id()
        for directory, profile in load_profiles():
            if directory.name == identifier:
                return snapshot(directory, profile)
    return False


def reconcile(monitors=None, restart=True, startup=False):
    """Compare the connected monitors with the active profile and switch if the setup changed.
    startup=True at login. Returns 'keep', 'adopt', 'switch' or 'new'."""
    with lock, file_lock():
        monitors = hyprctl_monitors() if monitors is None else monitors
        if not monitors:
            return 'keep'
        live = live_entries(monitors)
        profiles = load_profiles()
        identifier = active_id()
        active = next(((d, p) for d, p in profiles if d.name == identifier), None)
        if active and profile_matches(active[1], live):
            if learn_identities(active[1], live):
                write_json(active[0] / 'profile.json', active[1])
            return 'keep'
        if active and is_partial_view(active[1], live):
            return 'keep'
        connectors = {e['connector'] for e in live}
        if active is None:
            # First start of this feature: the files describe this setup if their monitors are these monitors.
            layout = read_layout()
            if {m.get('output') for m in layout['monitors']} == connectors:
                known = next(((d, p) for d, p in profiles if profile_matches(p, live)), None)
                if known is None:
                    profile = {'id': 'p-' + uuid.uuid4().hex[:10], 'name': ' + '.join(e['identity'] or e['connector'] for e in live),
                               'monitors': live, 'state': layout, 'created': int(time.time()), 'updated': int(time.time())}
                    store_new(profile, icons_for(connectors))
                    set_active(profile['id'])
                    return 'adopt'
        # At login the files still describe the setup we are leaving, so save them now. After a hotplug they may already
        # carry the desktop's reaction to the new monitor: then only the snapshot taken before the change counts.
        if active and startup:
            snapshot(*active)
        known = best_match(profiles, live, active[0] if active else None)
        running = stop_layers() if restart else {}
        try:
            if known:
                learn_identities(known[1], live)
                write_json(known[0] / 'profile.json', known[1])
                restore(*known)
                outcome = 'switch'
            else:
                profile = new_profile(monitors)
                directory = store_new(profile, {'monitors': {}})
                restore(directory, profile)
                if profiles:
                    announce_new_setup(profile)
                    outcome = 'new'
                else:
                    # The very first setup of a fresh installation is not a "new monitor": no note, no Settings window
                    # (it would push the welcome window out of the way).
                    outcome = 'adopt'
        finally:
            if restart:
                reload_compositor()
                start_layers(running)
        return outcome


def poll_snapshots(stop):
    """Background loop: copy the live files into the active profile when they changed."""
    watched = (LUA_ROOT / 'state.lua', ICONS, SETTINGS)
    last = None
    while not stop.wait(4):
        try:
            stamp = tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in watched)
        except OSError:
            continue
        if stamp != last:
            last = stamp
            try:
                snapshot_active()
            except Exception:
                continue


# ---------- by hand: Settings > Monitors > Profiles ----------

class ProfileError(Exception):
    pass


def describe_profiles(monitors=None):
    """What Settings lists: every profile, which one is active and which monitors are connected right now."""
    live = live_entries(hyprctl_monitors() if monitors is None else monitors)
    identifier = active_id()
    result = [{'id': d.name, 'name': p.get('name') or d.name, 'monitors': [e['connector'] for e in p['monitors']],
               'primary': p['state'].get('primary', ''), 'active': d.name == identifier,
               'connected': profile_matches(p, live), 'updated': p.get('updated', 0)} for d, p in load_profiles()]
    result.sort(key=lambda e: (not e['active'], not e['connected'], -e['updated']))
    return result


def find_profile(profile_id):
    """Only ids that are real profile folders; never a path the caller made up."""
    for directory, profile in load_profiles():
        if directory.name == profile_id:
            return directory, profile
    raise ProfileError('unknown-profile')


def clean_name(name):
    name = ' '.join(str(name).split())[:80]
    if not name:
        raise ProfileError('empty-name')
    return name


def rename_profile(profile_id, name):
    with file_lock():
        directory, profile = find_profile(profile_id)
        profile['name'] = clean_name(name)
        write_json(directory / 'profile.json', profile)


def delete_profile(profile_id):
    with file_lock():
        directory, _ = find_profile(profile_id)
        if directory.name == active_id():
            raise ProfileError('active-profile')  # its data is the live desktop; switch to another one first
        shutil.rmtree(directory)


def create_profile_from_current(name, monitors=None):
    """Save what is on screen now as a new profile for the connected monitors; it becomes the active one.
    The profile that was active keeps its own data."""
    name = clean_name(name)
    monitors = hyprctl_monitors() if monitors is None else monitors
    if not monitors:
        raise ProfileError('no-monitors')
    with file_lock():
        profiles = load_profiles()
        active = next(((d, p) for d, p in profiles if d.name == active_id()), None)
        if active:
            snapshot(*active)
        live = live_entries(monitors)
        connectors = {e['connector'] for e in live}
        layout = read_layout()
        layout['monitors'] = [m for m in layout['monitors'] if m.get('output') in connectors]
        if not layout['monitors']:
            raise ProfileError('no-layout')
        if layout['primary'] not in connectors:
            layout['primary'] = choose_primary(monitors)
        now = int(time.time())
        profile = {'id': 'p-' + uuid.uuid4().hex[:10], 'name': name, 'monitors': live, 'state': layout,
                   'created': now, 'updated': now}
        store_new(profile, icons_for(connectors))
        set_active(profile['id'])
    return profile['id']


def apply_profile(profile_id, monitors=None, restart=True):
    """Switch to a profile by hand. Only possible for the monitors that are connected right now."""
    monitors = hyprctl_monitors() if monitors is None else monitors
    with lock, file_lock():
        directory, profile = find_profile(profile_id)
        if directory.name == active_id():
            return False
        if not profile_matches(profile, live_entries(monitors)):
            raise ProfileError('not-connected')
        active = next(((d, p) for d, p in load_profiles() if d.name == active_id()), None)
        if active:
            snapshot(*active)
        freeze(12)
        running = stop_layers() if restart else {}
        try:
            learn_identities(profile, live_entries(monitors))
            write_json(directory / 'profile.json', profile)
            restore(directory, profile)
        finally:
            if restart:
                reload_compositor()
                start_layers(running)
    return True


def main(argv):
    """Used by Settings: list | rename ID NAME | delete ID | create NAME | apply ID. Prints one JSON line."""
    try:
        command = argv[1]
        if command == 'list':
            print(json.dumps({'ok': True, 'profiles': describe_profiles()}))
            return 0
        if command == 'rename':
            rename_profile(argv[2], argv[3])
        elif command == 'delete':
            delete_profile(argv[2])
        elif command == 'create':
            create_profile_from_current(argv[2])
        elif command == 'apply':
            apply_profile(argv[2])
        else:
            raise ProfileError('unknown-command')
    except ProfileError as error:
        print(json.dumps({'ok': False, 'error': str(error)}))
        return 1
    except (IndexError, OSError) as error:
        print(json.dumps({'ok': False, 'error': repr(error)}))
        return 1
    print(json.dumps({'ok': True}))
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv))
