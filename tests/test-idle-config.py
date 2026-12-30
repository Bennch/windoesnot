#!/usr/bin/env python3
"""Idle and lock configuration: render/parse/validate, atomic write, seeding, AC/battery guard (fixture sysfs)."""
import importlib.util
import json
import os
from pathlib import Path
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('idle_config', ROOT / 'desktop/lib/windoesnot/idle_config.py')
ic = importlib.util.module_from_spec(spec); spec.loader.exec_module(ic)


def supply(base, name, **files):
    d = Path(base) / name
    d.mkdir(parents=True)
    for key, value in files.items():
        (d / key).write_text(str(value) + '\n')


class Result:
    def __init__(self, code=0, out=''):
        self.returncode, self.stdout = code, out


class IdleConfig(unittest.TestCase):
    def test_default_render_roundtrip_and_shipped_file(self):
        text = ic.render(ic.DEFAULTS)
        self.assertEqual(ic.parse(text), ic.DEFAULTS)
        self.assertEqual((ROOT / 'desktop/share/windoesnot/idle/hypridle.conf').read_text(), text)
        self.assertIn('before_sleep_cmd = loginctl lock-session', text)
        self.assertIn('lock_cmd = pidof hyprlock || ~/.config/quickshell/default/hyprlock/lock.sh', text)
        timeouts = {(s, st): ic.DEFAULTS[s][st] for s in ic.SOURCES for st in ic.STEPS}
        self.assertEqual(timeouts[('battery', 'dim')], 180); self.assertEqual(timeouts[('ac', 'lock')], 600)
        self.assertNotIn('guard ac sleep', text)  # no suspend on AC by default
        self.assertIn('on-timeout = windoesnot-idle guard battery sleep', text)
        self.assertEqual([int(x) for x in re.findall(r'timeout = (\d+)', text)], sorted(int(x) for x in re.findall(r'timeout = (\d+)', text)))

    def test_never_removes_listener_and_lock_cmd(self):
        s = ic.copy_settings(ic.DEFAULTS)
        for source in ic.SOURCES:
            s[source]['lock'] = 0
        s['require_password'] = False
        text = ic.render(s)
        self.assertNotIn('lock_cmd', text); self.assertNotIn('before_sleep_cmd', text)
        self.assertNotIn(' lock\n', text)
        s['require_password'] = True
        self.assertIn('lock_cmd', ic.render(s))

    def test_validate_rejects_bad_values(self):
        good = ic.copy_settings(ic.DEFAULTS)
        ic.validate(good)
        for mutate in (lambda s: s['ac'].update(dim=7), lambda s: s['ac'].update(dim='60'), lambda s: s['ac'].update(dim=True),
                       lambda s: s.update(require_password=1), lambda s: s.update(extra=1), lambda s: s['battery'].pop('dim'),
                       lambda s: s['battery'].update(sleep=60)):
            bad = ic.copy_settings(ic.DEFAULTS); mutate(bad)
            with self.assertRaises(ValueError):
                ic.validate(bad)
        with self.assertRaises(ValueError):
            ic.validate([])

    def test_write_is_atomic_and_read_detects_hand_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'hypr/hypridle.conf'
            self.assertEqual(ic.read(path), {'settings': ic.DEFAULTS, 'custom': False, 'exists': False})
            s = ic.copy_settings(ic.DEFAULTS); s['ac']['sleep'] = 1800
            ic.write(s, path)
            self.assertEqual(os.listdir(path.parent), ['hypridle.conf'])
            self.assertEqual(ic.read(path), {'settings': s, 'custom': False, 'exists': True})
            path.write_text(path.read_text() + '\n# my tweak\n')
            self.assertTrue(ic.read(path)['custom'])
            path.write_text('general {\n}\n')
            self.assertEqual(ic.read(path)['settings'], ic.DEFAULTS); self.assertTrue(ic.read(path)['custom'])

    def test_ensure_user_config_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'hypridle.conf'
            path.write_text('mine\n')
            self.assertFalse(ic.ensure_user_config(path))
            self.assertEqual(path.read_text(), 'mine\n')
            path.unlink()
            self.assertTrue(ic.ensure_user_config(path, ROOT / 'desktop/share/windoesnot/idle/hypridle.conf'))
            self.assertEqual(ic.read(path)['settings'], ic.DEFAULTS)

    def test_power_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(ic.power_source(Path(tmp) / 'missing'), 'ac')
            self.assertEqual(ic.power_source(tmp), 'ac')  # desktop without battery
            supply(tmp, 'BAT0', type='Battery', status='Discharging')
            supply(tmp, 'AC', type='Mains', online=0)
            supply(tmp, 'hid-mouse', type='Battery', scope='Device', status='Discharging')
            self.assertEqual(ic.power_source(tmp), 'battery')
            (Path(tmp) / 'AC/online').write_text('1\n')
            self.assertEqual(ic.power_source(tmp), 'ac')
        with tempfile.TemporaryDirectory() as tmp:
            supply(tmp, 'hid-mouse', type='Battery', scope='Device', status='Discharging')
            self.assertEqual(ic.power_source(tmp), 'ac')  # a peripheral battery is not a laptop battery
        with tempfile.TemporaryDirectory() as tmp:
            supply(tmp, 'BAT0', type='Battery', status='Discharging')  # no mains supply exported
            self.assertEqual(ic.power_source(tmp), 'battery')
            (Path(tmp) / 'BAT0/status').write_text('Charging\n')
            self.assertEqual(ic.power_source(tmp), 'ac')

    def test_guard_runs_only_for_matching_source(self):
        calls = []
        def runner(argv, **kwargs):
            calls.append((argv[0].rsplit('/', 1)[-1], *argv[1:])); self.assertEqual(kwargs['timeout'], ic.TIMEOUT)
            return Result(0, 'intel_backlight,backlight,900,90%,1000\n')
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as run:
            supply(tmp, 'BAT0', type='Battery', status='Discharging'); supply(tmp, 'AC', type='Mains', online=0)
            os.environ['XDG_RUNTIME_DIR'] = run
            real = ic.shutil.which
            ic.shutil.which = lambda name: '/usr/bin/' + name
            try:
                self.assertFalse(ic.guard('ac', 'lock', tmp, runner)); self.assertEqual(calls, [])
                self.assertTrue(ic.guard('battery', 'lock', tmp, runner)); self.assertEqual(calls[-1], ('loginctl', 'lock-session'))
                self.assertTrue(ic.guard('battery', 'sleep', tmp, runner)); self.assertEqual(calls[-1], ('systemctl', 'suspend'))
                self.assertTrue(ic.guard('any', 'screen_off', tmp, runner)); self.assertEqual(calls[-1][1:], ('dispatch', 'dpms', 'off'))
                self.assertTrue(ic.guard('battery', 'dim', tmp, runner)); self.assertEqual(calls[-1][-1], '10%')
                self.assertTrue((Path(run) / ic.RUNTIME_MARKER).exists())
                self.assertTrue(ic.guard('any', 'undim', tmp, runner)); self.assertEqual(calls[-1][1], '-r')
                self.assertFalse(ic.guard('any', 'undim', tmp, runner))  # nothing dimmed, nothing restored
                with self.assertRaises(ValueError):
                    ic.guard('usb', 'lock', tmp, runner)
                with self.assertRaises(ValueError):
                    ic.guard('any', 'format-disk', tmp, runner)
            finally:
                ic.shutil.which = real

    def test_qml_choices_match_python(self):
        qml = (ROOT / 'desktop/config/quickshell/default/settings/PowerCategory.qml').read_text()
        for step, values in ic.CHOICES.items():
            match = re.search(rf'\b{step}: \[([0-9, ]+)\]', qml)
            self.assertEqual([int(x) for x in match.group(1).split(',')], list(values), step)

    def test_hyprland_autostart_and_no_default_seeding(self):
        self.assertIn('"windoesnot-idle run"', (ROOT / 'desktop/config/hypr/lua/reference.lua').read_text())
        # Existing installations are never given an idle config by an update: it is not in the seeded defaults tree.
        self.assertFalse((ROOT / 'desktop/defaults/config/hypr/hypridle.conf').exists())
        init = (ROOT / 'desktop/bin/windoesnot-initialize').read_text()
        self.assertRegex(init, r'if args\.adopt_system and idle_default\.is_file\(\) and not idle_target\.exists\(\)')


if __name__ == '__main__':
    unittest.main()
