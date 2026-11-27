"""Browsers follow the desktop's light/dark choice, set explicitly: Firefox, Chrome, Chromium, Brave, Edge, Vivaldi
(installed from the repositories, from Flathub, or as a Snap).

A browser on "System" should follow the desktop by itself, but a pinned preference or a chosen dark theme in the profile stops
that, and a running browser reads the system setting only when it feels like it. So the desktop writes the choice into the profiles:

    dark    dark browser theme, websites asked for dark (fixed until changed: Firefox needs a restart to take it)
    light   light browser theme, websites asked for light (same)
    system  the browser follows the system by itself and LIVE, no restart (Firefox: "System" theme, websites automatic, no pinned
            dark flag; Chromium family: mode "Device"). This is what the desktop uses: tried with clean Firefox and Chrome profiles,
            both switch within seconds when the desktop changes its colour scheme. Pinned values in a profile are what stops it.
    off     the managed Firefox block is removed and the Chromium family is left alone

Firefox: a managed block at the end of each profile's user.js (a start applies user.js over prefs.js). Only the block is ours;
older lines for the same preferences elsewhere in user.js are taken out (the first change keeps user.js.windoesnot-backup).
Chromium family: `browser.theme.color_scheme2` in the profile's Preferences (0 system, 1 light, 2 dark). The browser rewrites that
file when it quits, so a running browser is left alone and the change is made at the next call (login or the next switch).
A running Firefox picks its change up at its next start.
"""
import configparser
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

BEGIN = '// >>> WinDoesNot appearance (managed, do not edit) >>>'
END = '// <<< WinDoesNot appearance <<<'
BACKUP = 'user.js.windoesnot-backup'
MODES = ('dark', 'light', 'system', 'off')
VALUES = {
    'dark': {'ui.systemUsesDarkTheme': '1', 'layout.css.prefers-color-scheme.content-override': '0',
             'browser.theme.toolbar-theme': '0', 'browser.theme.content-theme': '0',
             'extensions.activeThemeID': '"firefox-compact-dark@mozilla.org"'},
    'light': {'ui.systemUsesDarkTheme': '0', 'layout.css.prefers-color-scheme.content-override': '1',
              'browser.theme.toolbar-theme': '1', 'browser.theme.content-theme': '1',
              'extensions.activeThemeID': '"firefox-compact-light@mozilla.org"'},
}
# system: browser theme "System", websites "automatic", and no ui.systemUsesDarkTheme at all, so Firefox follows the desktop
# (the portal setting) by itself, live, without a restart. The pin is removed from user.js here and from prefs.js in prune_prefs().
VALUES['system'] = {'layout.css.prefers-color-scheme.content-override': '2', 'browser.theme.toolbar-theme': '2',
                    'browser.theme.content-theme': '2', 'extensions.activeThemeID': '"default-theme@mozilla.org"'}
MANAGED_KEYS = tuple(VALUES['dark'])
PIN = 'ui.systemUsesDarkTheme'


def firefox_roots(home=None):
    home = Path(home or Path.home())
    return [home / '.mozilla/firefox', home / '.config/mozilla/firefox', home / '.var/app/org.mozilla.firefox/.mozilla/firefox',
            home / '.var/app/org.mozilla.firefox/config/mozilla/firefox', home / 'snap/firefox/common/.mozilla/firefox']


def profiles(home=None):
    """Profile directories listed in profiles.ini that exist (retired profiles are not listed)."""
    found = []
    for root in firefox_roots(home):
        ini = root / 'profiles.ini'
        if not ini.is_file():
            continue
        parser = configparser.RawConfigParser()
        try:
            parser.read(ini, encoding='utf-8')
        except configparser.Error:
            continue
        for section in parser.sections():
            if not section.startswith('Profile') or not parser.has_option(section, 'Path'):
                continue
            path = parser.get(section, 'Path')
            relative = parser.get(section, 'IsRelative', fallback='1') != '0'
            directory = root / path if relative else Path(path)
            if directory.is_dir() and directory not in found:
                found.append(directory)
    return found


def render_block(mode):
    lines = [BEGIN] + ['user_pref("%s", %s);' % (key, value) for key, value in VALUES[mode].items()] + [END]
    return '\n'.join(lines) + '\n'


def strip(text):
    """user.js without our block and without older lines that set the same preferences."""
    text = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(END) + r'\n?', '', text, flags=re.S)
    keys = '|'.join(re.escape(key) for key in MANAGED_KEYS)
    kept = [line for line in text.splitlines() if not re.match(r'\s*user_pref\(\s*"(?:%s)"\s*,' % keys, line)]
    return '\n'.join(kept).rstrip('\n') + ('\n' if kept else '')


def prune_prefs(profile):
    """Drop the ui.systemUsesDarkTheme pin from prefs.js (it is persisted there from an earlier explicit start); only while
    Firefox is closed, a running Firefox writes prefs.js again when it quits. True when the file changed."""
    path = Path(profile) / 'prefs.js'
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False
    kept = [line for line in text.splitlines() if not re.match(r'\s*user_pref\(\s*"%s"\s*,' % re.escape(PIN), line)]
    new = '\n'.join(kept) + ('\n' if text.endswith('\n') else '')
    if new == text:
        return False
    shutil.copy2(path, Path(profile) / 'prefs.js.windoesnot-backup') if not (Path(profile) / 'prefs.js.windoesnot-backup').exists() else None
    temporary = path.with_name('prefs.js.windoesnot-tmp')
    temporary.write_text(new, encoding='utf-8')
    os.replace(temporary, path)
    return True


def apply_profile(profile, mode):
    """Write the block for `mode` into one profile; True when user.js changed."""
    user_js = Path(profile) / 'user.js'
    old = user_js.read_text(encoding='utf-8', errors='replace') if user_js.is_file() else ''
    base = strip(old)
    new = base + (render_block(mode) if mode in VALUES else '')
    if new == old or (not old and not new):
        return False
    backup = Path(profile) / BACKUP
    if user_js.is_file() and not backup.exists():
        shutil.copy2(user_js, backup)
    temporary = user_js.with_name('user.js.windoesnot-tmp')
    temporary.write_text(new, encoding='utf-8')
    os.replace(temporary, user_js)
    return True


def firefox_running():
    try:
        return subprocess.run(['pgrep', '-x', 'firefox'], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def notify(body_de, body_en, icon='preferences-desktop-theme'):
    german = (os.environ.get('LC_ALL') or os.environ.get('LANG') or '').startswith('de')
    try:
        subprocess.run(['notify-send', '-a', 'WinDoesNot', '-i', icon, 'WinDoesNot', body_de if german else body_en], timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


# ── Chromium family ───────────────────────────────────────────────────────────
# (name, user data directory below ~/.config, Flathub id, process names)
CHROMIUM = [
    ('Chrome', 'google-chrome', 'com.google.Chrome', ('chrome', 'google-chrome')),
    ('Chromium', 'chromium', 'org.chromium.Chromium', ('chromium',)),
    ('Brave', 'BraveSoftware/Brave-Browser', 'com.brave.Browser', ('brave',)),
    ('Edge', 'microsoft-edge', 'com.microsoft.Edge', ('msedge',)),
    ('Vivaldi', 'vivaldi', 'com.vivaldi.Vivaldi', ('vivaldi-bin',)),
]
SCHEME = {'system': 0, 'light': 1, 'dark': 2}


def chromium_data_dirs(home=None):
    """(name, flathub id, data directory) for every installed Chromium-family profile root, native and Flatpak."""
    home = Path(home or Path.home())
    found = []
    for name, directory, flatpak, _ in CHROMIUM:
        for root in (home / '.config' / directory, home / '.var/app' / flatpak / 'config' / directory):
            if root.is_dir():
                found.append((name, flatpak, root))
    return found


def chromium_profiles(root):
    return sorted(p for p in Path(root).iterdir() if p.is_dir() and (p.name == 'Default' or p.name.startswith('Profile '))
                  and (p / 'Preferences').is_file())


def chromium_running(name, flatpak):
    """A running browser rewrites Preferences when it quits, so it must not be edited meanwhile."""
    processes = next((names for n, _, _, names in CHROMIUM if n == name), ())
    try:
        for process in processes:
            if subprocess.run(['pgrep', '-x', process], capture_output=True, timeout=5).returncode == 0:
                return True
        listing = subprocess.run(['flatpak', 'ps', '--columns=application'], capture_output=True, text=True, timeout=10)
        return flatpak in listing.stdout.split()
    except (OSError, subprocess.SubprocessError):
        return False


def apply_chromium_profile(profile, mode):
    """Set browser.theme.color_scheme2 in one profile; True when the file changed."""
    path = Path(profile) / 'Preferences'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    theme = data.setdefault('browser', {}).setdefault('theme', {})
    if theme.get('color_scheme2') == SCHEME[mode]:
        return False
    backup = Path(profile) / 'Preferences.windoesnot-backup'
    if not backup.exists():
        shutil.copy2(path, backup)
    theme['color_scheme2'] = SCHEME[mode]
    temporary = path.with_name('Preferences.windoesnot-tmp')
    temporary.write_text(json.dumps(data, separators=(',', ':'), ensure_ascii=False), encoding='utf-8')
    os.replace(temporary, path)
    return True


def apply_chromium(mode, home=None, running=chromium_running):
    """Returns (changed profiles, browsers skipped because they are running)."""
    changed, skipped = [], []
    if mode not in SCHEME:
        return changed, skipped
    for name, flatpak, root in chromium_data_dirs(home):
        profile_list = chromium_profiles(root)
        if not profile_list:
            continue
        if running(name, flatpak):
            skipped.append(name)
            continue
        changed += [str(p) for p in profile_list if apply_chromium_profile(p, mode)]
    return changed, skipped


# ── entry points ──────────────────────────────────────────────────────────────
def desktop_mode(home=None):
    """system (live) while the switch in Settings > Appearance is on, off when it is off."""
    home = Path(home or Path.home())
    config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config') if home == Path.home() else home / '.config'
    values = {}
    try:
        for line in (config / 'quickshell/default/settings.txt').read_text(encoding='utf-8', errors='replace').splitlines():
            key, _, value = line.partition('=')
            values[key.strip()] = value.strip()
    except OSError:
        pass
    return 'system' if values.get('browsersFollowDesktop', 'true') == 'true' else 'off'


def pinned_profiles(home=None):
    """Firefox profiles whose prefs.js still carries the ui.systemUsesDarkTheme pin."""
    found = []
    for profile in profiles(home):
        try:
            text = (Path(profile) / 'prefs.js').read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        if re.search(r'user_pref\(\s*"%s"\s*,' % re.escape(PIN), text):
            found.append(profile)
    return found


def prune_when_closed(home=None, poll=0.2, settle=0.3, limit=7 * 24 * 3600, running=None, sleep=time.sleep):
    """Wait until Firefox is closed, then drop the pin from prefs.js; one watcher at a time. A running Firefox cannot be edited (it
    writes prefs.js when it quits), so this is what makes the live following work after the first normal quit. Returns the profiles
    changed."""
    running = running or firefox_running
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR') or '/tmp')
    lock = open(runtime / 'windoesnot-browser-theme.lock', 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return []                                  # another watcher is already waiting
    waited = 0.0
    while waited < limit:
        if not running():
            sleep(settle)                          # let Firefox finish writing
            if not running():
                changed = [str(p) for p in pinned_profiles(home) if prune_prefs(p)]
                if changed:
                    notify('Firefox ist bereit: Du kannst ihn jetzt starten, er folgt dann live dem Erscheinungsmodus.',
                           'Firefox is ready: start it now, it then follows the appearance mode live.', 'firefox')
                return changed
        sleep(poll)
        waited += poll
    return []


def start_watcher():
    """Detached `windoesnot-browser-theme prune-when-closed`; failures are not an error."""
    try:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve().parent.parent.parent / 'bin/windoesnot-browser-theme'), 'prune-when-closed']
                         if (Path(__file__).resolve().parent.parent.parent / 'bin/windoesnot-browser-theme').is_file()
                         else ['windoesnot-browser-theme', 'prune-when-closed'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def apply(mode, home=None, notify_user=True):
    """Apply to all browsers; returns {'firefox': [...], 'chromium': [...], 'skipped': [...]}."""
    if mode == 'auto':
        mode = desktop_mode(home)
    if mode not in MODES:
        raise ValueError('mode must be one of: ' + ', '.join(MODES) + ' or auto')
    firefox = [str(profile) for profile in profiles(home) if apply_profile(profile, mode)]
    if mode == 'system':
        if not firefox_running():
            for profile in profiles(home):
                if prune_prefs(profile) and str(profile) not in firefox:
                    firefox.append(str(profile))
        elif pinned_profiles(home) and notify_user:
            start_watcher()                        # prefs.js is cleaned the moment Firefox is closed
    chromium, skipped = apply_chromium(mode, home)
    if notify_user and firefox and firefox_running():
        notify('Firefox übernimmt das neue Erscheinungsbild nach einem Neustart.', 'Firefox applies the new appearance after it restarts.', 'firefox')
    if notify_user and skipped:
        notify('%s läuft noch: Das Erscheinungsbild wird beim nächsten Anmelden oder Umschalten gesetzt.' % ', '.join(skipped),
               '%s is still running: the appearance is set at the next login or switch.' % ', '.join(skipped))
    return {'firefox': firefox, 'chromium': chromium, 'skipped': skipped}
