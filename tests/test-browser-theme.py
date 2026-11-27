#!/usr/bin/env python3
"""Browsers follow the desktop: Firefox user.js block, Chromium Preferences (native and Flatpak), running browsers left alone."""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import browser_theme as bt

with tempfile.TemporaryDirectory() as t:
    home = Path(t)
    # ---- Firefox: repositories (~/.mozilla), Flatpak and the XDG location
    root = home / '.mozilla/firefox'
    active, retired, other = root / 'abc.default-release', root / 'old.disabled_2026', root / 'xyz.second'
    flat = home / '.var/app/org.mozilla.firefox/.mozilla/firefox'
    flat_profile = flat / 'fl.default'
    xdg = home / '.config/mozilla/firefox'
    xdg_profile = xdg / 'xd.default'
    for directory in (active, retired, other, flat_profile, xdg_profile):
        directory.mkdir(parents=True)
    (root / 'profiles.ini').write_text('[Profile1]\nName=main\nIsRelative=1\nPath=abc.default-release\nDefault=1\n\n'
                                       '[Profile0]\nName=second\nIsRelative=1\nPath=xyz.second\n\n[General]\nStartWithLastProfile=1\n')
    (flat / 'profiles.ini').write_text('[Profile0]\nName=f\nIsRelative=1\nPath=fl.default\n')
    (xdg / 'profiles.ini').write_text('[Profile0]\nName=x\nIsRelative=1\nPath=xd.default\n')
    assert bt.profiles(home) == [active, other, xdg_profile, flat_profile], bt.profiles(home)   # retired one is not listed
    original = ('user_pref("ui.systemUsesDarkTheme", 1);\nuser_pref("browser.startup.homepage", "about:blank");\n'
                'user_pref("layout.css.prefers-color-scheme.content-override", 2);\n')
    (active / 'user.js').write_text(original)

    assert len(bt.apply('dark', home, notify_user=False)['firefox']) == 4
    text = (active / 'user.js').read_text()
    assert text.count('ui.systemUsesDarkTheme') == 1 and 'user_pref("ui.systemUsesDarkTheme", 1);' in text
    assert 'user_pref("layout.css.prefers-color-scheme.content-override", 0);' in text
    assert 'firefox-compact-dark@mozilla.org' in text and 'browser.startup.homepage' in text   # other prefs stay
    assert 'content-override", 2' not in text                                                  # the old line is gone
    assert (active / bt.BACKUP).read_text() == original and not (other / bt.BACKUP).exists()
    assert bt.apply('dark', home, notify_user=False)['firefox'] == []                          # idempotent
    bt.apply('light', home, notify_user=False)
    text = (active / 'user.js').read_text()
    assert text.count(bt.BEGIN) == 1 and 'firefox-compact-light@mozilla.org' in text and 'compact-dark' not in text
    assert 'user_pref("ui.systemUsesDarkTheme", 0);' in text and (active / bt.BACKUP).read_text() == original
    (active / 'prefs.js').write_text('user_pref("ui.systemUsesDarkTheme", 1);\nuser_pref("browser.sidebar.width", 300);\n')
    bt.firefox_running = lambda: False
    bt.apply('system', home, notify_user=False)
    text = (active / 'user.js').read_text()
    assert text.count(bt.BEGIN) == 1 and 'ui.systemUsesDarkTheme' not in text and 'browser.startup.homepage' in text
    assert 'user_pref("layout.css.prefers-color-scheme.content-override", 2);' in text and 'default-theme@mozilla.org' in text
    assert 'user_pref("browser.theme.toolbar-theme", 2);' in text and 'compact' not in text
    prefs = (active / 'prefs.js').read_text()
    assert 'systemUsesDarkTheme' not in prefs and 'browser.sidebar.width' in prefs          # the pin is gone from prefs.js, the rest stays
    assert (active / 'prefs.js.windoesnot-backup').is_file()
    (active / 'prefs.js').write_text('user_pref("ui.systemUsesDarkTheme", 0);\n')
    bt.firefox_running = lambda: True                                                      # a running Firefox rewrites prefs.js: leave it
    bt.apply('system', home, notify_user=False)
    assert 'systemUsesDarkTheme' in (active / 'prefs.js').read_text()

    # ---- Chromium family: native Chrome, Flatpak Chrome, Brave; a running one is skipped
    def make(directory, scheme=0):
        for name in ('Default', 'Profile 2'):
            (directory / name).mkdir(parents=True)
            (directory / name / 'Preferences').write_text(json.dumps({'browser': {'theme': {'color_scheme2': scheme, 'follows_system_colors': False}}, 'x': [1, 2]}))
        (directory / 'Local State').write_text('{}')
    native = home / '.config/google-chrome'
    flatpak_chrome = home / '.var/app/com.google.Chrome/config/google-chrome'
    brave = home / '.config/BraveSoftware/Brave-Browser'
    for directory in (native, flatpak_chrome, brave):
        make(directory)
    found = {(name, str(root)) for name, _, root in bt.chromium_data_dirs(home)}
    assert found == {('Chrome', str(native)), ('Chrome', str(flatpak_chrome)), ('Brave', str(brave))}, found
    never = lambda name, flatpak: False
    changed, skipped = bt.apply_chromium('dark', home, running=never)
    assert len(changed) == 6 and skipped == []
    for directory in (native, flatpak_chrome, brave):
        data = json.loads((directory / 'Default/Preferences').read_text())
        assert data['browser']['theme']['color_scheme2'] == 2 and data['x'] == [1, 2], data    # nothing else touched
        assert data['browser']['theme']['follows_system_colors'] is False
    assert (native / 'Default/Preferences.windoesnot-backup').is_file()
    assert bt.apply_chromium('dark', home, running=never) == ([], [])                          # idempotent
    brave_running = lambda name, flatpak: name == 'Brave'
    changed, skipped = bt.apply_chromium('light', home, running=brave_running)
    assert skipped == ['Brave'] and len(changed) == 4
    assert json.loads((brave / 'Default/Preferences').read_text())['browser']['theme']['color_scheme2'] == 2   # untouched while running
    assert json.loads((native / 'Default/Preferences').read_text())['browser']['theme']['color_scheme2'] == 1
    bt.apply_chromium('system', home, running=never)
    assert json.loads((native / 'Default/Preferences').read_text())['browser']['theme']['color_scheme2'] == 0
    (native / 'Default/Preferences').write_text('not json')
    assert bt.apply_chromium_profile(native / 'Default', 'dark') is False                      # a broken file is left alone

    # ---- the watcher: a running Firefox keeps its pin in prefs.js until it is closed, then the pin is dropped
    (active / 'prefs.js').write_text('user_pref("ui.systemUsesDarkTheme", 1);\nuser_pref("browser.sidebar.width", 300);\n')
    assert bt.pinned_profiles(home) == [active]
    import os
    os.environ['XDG_RUNTIME_DIR'] = str(home)
    states = iter([True, True, False, False])            # running, running, closed, still closed after the settle time
    notified = []
    bt.notify = lambda *args, **kwargs: notified.append(args)
    changed = bt.prune_when_closed(home, poll=0, settle=0, running=lambda: next(states), sleep=lambda seconds: None)
    assert changed == [str(active)] and 'systemUsesDarkTheme' not in (active / 'prefs.js').read_text() and notified
    assert 'browser.sidebar.width' in (active / 'prefs.js').read_text()
    (active / 'prefs.js').write_text('user_pref("ui.systemUsesDarkTheme", 1);\n')
    states = iter([False, True, True, False, False])     # Firefox starts again during the settle time: wait on
    assert bt.prune_when_closed(home, poll=0, settle=0, running=lambda: next(states), sleep=lambda seconds: None) == [str(active)]
    import fcntl
    held = open(home / 'windoesnot-browser-theme.lock', 'w'); fcntl.flock(held, fcntl.LOCK_EX)    # another watcher waits already
    (active / 'prefs.js').write_text('user_pref("ui.systemUsesDarkTheme", 1);\n')
    assert bt.prune_when_closed(home, poll=0, settle=0, running=lambda: False, sleep=lambda seconds: None) == []
    assert 'systemUsesDarkTheme' in (active / 'prefs.js').read_text()
    held.close()

    # ---- off: the Firefox block goes, the Chromium family is left alone
    bt.firefox_running = lambda: False
    bt.apply('dark', home, notify_user=False)
    assert bt.BEGIN in (active / 'user.js').read_text()
    (native / 'Default/Preferences').write_text(json.dumps({'browser': {'theme': {'color_scheme2': 2}}}))
    result = bt.apply('off', home, notify_user=False)
    assert bt.BEGIN not in (active / 'user.js').read_text() and 'browser.startup.homepage' in (active / 'user.js').read_text()
    assert result['chromium'] == [], result
    assert json.loads((native / 'Default/Preferences').read_text())['browser']['theme']['color_scheme2'] == 2

    # ---- auto: the desktop's own settings decide
    config = home / '.config/quickshell/default'
    config.mkdir(parents=True)
    (config / 'settings.txt').write_text('darkMode=true\n')
    assert bt.desktop_mode(home) == 'system'                    # on by default: the browsers follow live, whatever the mode is
    (config / 'settings.txt').write_text('darkMode=false\nbrowsersFollowDesktop=true\n')
    assert bt.desktop_mode(home) == 'system'
    (config / 'settings.txt').write_text('darkMode=true\nbrowsersFollowDesktop=false\n')
    assert bt.desktop_mode(home) == 'off'
    try:
        bt.apply('purple', home, notify_user=False)
    except ValueError:
        pass
    else:
        raise AssertionError('unknown mode must be rejected')

settings = (ROOT / 'desktop/config/quickshell/default/Settings.qml').read_text()
for needle in ('property bool browsersFollowDesktop: true', 'function updateBrowserTheme()', '"windoesnot-browser-theme"',
               'key === "browsersFollowDesktop"', '"browsersFollowDesktop=" +', "settingsMenu.updateBrowserTheme(); "):
    assert needle in settings, needle
# the shell failed to start once because a renamed property kept an old change handler: handlers must match their properties
import re
assert 'onBrowsersFollowDesktopChanged' in settings and 'irefoxFollows' not in settings
for handler in set(re.findall(r'^    on([A-Z]\w*)Changed:', settings, re.M)):
    prop = handler[0].lower() + handler[1:]
    assert re.search(r'^    (readonly )?property \w+ %s\b|^    property alias %s\b' % (prop, prop), settings, re.M) or prop in ('visible', 'color', 'width', 'height', 'title'), 'handler without property: on%sChanged' % handler
assert '"windoesnot-browser-theme auto"' in (ROOT / 'desktop/config/hypr/lua/reference.lua').read_text()
print('PASS: browsers follow the desktop (Firefox block, Chromium prefs, Flatpak paths, running browsers skipped, auto mode)')
