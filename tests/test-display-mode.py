#!/usr/bin/env python3
"""Win+P display modes: plans, hyprctl payloads, runtime marker, recovery, and no clash with the monitor profile machinery."""
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/config/hypr/lua/bin'))
spec = importlib.util.spec_from_file_location('display_mode', ROOT / 'desktop/lib/windoesnot/display_mode.py')
dm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dm)
import display_profiles  # noqa: E402
from hypr_bridge import lua  # noqa: E402


def live(name, x=0, y=0, w=1920, h=1080, disabled=False, **extra):
    return {'name': name, 'width': 0 if disabled else w, 'height': 0 if disabled else h, 'refreshRate': 60.0, 'x': x, 'y': y,
            'scale': 1.0, 'transform': 0, 'disabled': disabled, 'make': 'Acme', 'model': name, 'serial': 'S-' + name, **extra}


LAPTOP = [live('eDP-1', 0, 0), live('HDMI-A-1', 1920, 0, 2560, 1440)]
STORED = [{'output': 'eDP-1', 'disabled': False, 'mode': '1920x1080@60.00', 'position': '0x0', 'scale': 1.25, 'transform': 0},
          {'output': 'HDMI-A-1', 'disabled': False, 'mode': '2560x1440@59.95', 'position': '1920x0', 'scale': 1.0, 'transform': 0, 'vrr': 1}]


class Result:
    def __init__(self, code=0, out='ok', err=''):
        self.returncode, self.stdout, self.stderr = code, out, err


class Plans(unittest.TestCase):
    def specs(self, mode, monitors=LAPTOP, stored=STORED):
        return {s['output']: s for s in dm.plan(mode, monitors, stored)}

    def test_pc_only(self):
        plan = dm.plan('pc-only', LAPTOP, STORED)
        self.assertEqual(plan, [{'output': 'eDP-1', 'mode': '1920x1080@60.00', 'position': '0x0', 'scale': 1.25, 'transform': 0},
                                {'output': 'HDMI-A-1', 'disabled': True}])

    def test_second_only_rebases_to_origin(self):
        plan = dm.plan('second-only', LAPTOP, STORED)
        self.assertEqual(plan[0], {'output': 'HDMI-A-1', 'mode': '2560x1440@59.95', 'position': '0x0', 'scale': 1.0, 'transform': 0, 'vrr': 1})
        self.assertEqual(plan[1], {'output': 'eDP-1', 'disabled': True})

    def test_duplicate_mirrors_the_externals_of_the_panel(self):
        plan = self.specs('duplicate')
        self.assertEqual(plan['HDMI-A-1'], {'output': 'HDMI-A-1', 'mode': 'preferred', 'position': 'auto', 'scale': 1, 'mirror': 'eDP-1'})
        self.assertNotIn('mirror', plan['eDP-1'])
        self.assertNotIn('disabled', plan['eDP-1'])

    def test_extend_uses_the_saved_layout_and_drops_mirror_or_disabled(self):
        stored = [dict(STORED[0]), dict(STORED[1], mirror='eDP-1')]
        both_off = [live('eDP-1'), live('HDMI-A-1', disabled=True)]
        plan = {s['output']: s for s in dm.plan('extend', both_off, stored)}
        self.assertEqual(plan['HDMI-A-1'], {'output': 'HDMI-A-1', 'mode': '2560x1440@59.95', 'position': '1920x0', 'scale': 1.0,
                                           'transform': 0, 'vrr': 1})
        self.assertNotIn('mirror', plan['HDMI-A-1'])

    def test_falls_back_to_live_then_automatic(self):
        plan = {s['output']: s for s in dm.plan('extend', LAPTOP, [])}
        self.assertEqual(plan['HDMI-A-1']['mode'], '2560x1440@60.00')
        self.assertEqual(plan['HDMI-A-1']['position'], '1920x0')
        off = {s['output']: s for s in dm.plan('extend', [live('eDP-1'), live('DP-2', disabled=True)], [])}
        self.assertEqual(off['DP-2'], {'output': 'DP-2', 'mode': 'preferred', 'position': 'auto', 'scale': 1})

    def test_never_without_an_output_and_enabled_first(self):
        for mode in dm.MODES:
            for monitors in (LAPTOP, [live('DP-1'), live('DP-2', 1920), live('DP-3', 3840)], [live('eDP-1'), live('DP-1'), live('DP-2', 1920)]):
                plan = dm.plan(mode, monitors, [])
                self.assertTrue(plan, (mode, monitors))
                self.assertFalse(plan[0].get('disabled'), (mode, plan))
                enabled = [i for i, s in enumerate(plan) if not s.get('disabled')]
                disabled = [i for i, s in enumerate(plan) if s.get('disabled')]
                self.assertTrue(not disabled or max(enabled) < min(disabled), (mode, plan))
                self.assertEqual({s['output'] for s in plan}, {m['name'] for m in monitors})

    def test_single_monitor_is_a_no_op(self):
        for mode in dm.MODES:
            self.assertEqual(dm.plan(mode, [live('eDP-1')], STORED), [])
            self.assertEqual(dm.plan(mode, [], STORED), [])
        self.assertEqual(dm.plan('extend', [live('eDP-1')], STORED, force=True)[0]['output'], 'eDP-1')

    def test_desktop_without_panel_uses_primary(self):
        monitors = [live('DP-1'), live('DP-2', 1920)]
        plan = dm.plan('pc-only', monitors, [], primary='DP-2')
        self.assertEqual(plan[0]['output'], 'DP-2')
        self.assertEqual(plan[-1], {'output': 'DP-1', 'disabled': True})
        self.assertEqual(dm.plan('pc-only', monitors, [])[0]['output'], 'DP-1')

    def test_validation(self):
        with self.assertRaises(dm.DisplayModeError):
            dm.validate_mode('mirror')
        with self.assertRaises(dm.DisplayModeError):
            dm.plan('', LAPTOP)
        # a hostile monitor name never reaches a Lua chunk
        self.assertEqual(dm.plan('extend', [live('eDP-1'), live('x"); os.exit() --')], []), dm.plan('extend', [live('eDP-1')], []))
        with self.assertRaises(dm.DisplayModeError):
            dm.eval_code({'output': 'a"b'}, lua)

    def test_eval_payloads(self):
        self.assertEqual(dm.eval_code({'output': 'HDMI-A-1', 'disabled': True}, lua),
                         'hl.monitor({["output"]="HDMI-A-1",["disabled"]=true}); return true')
        code = dm.eval_code(dm.plan('duplicate', LAPTOP, STORED)[1], lua)
        self.assertEqual(code, 'hl.monitor({["output"]="HDMI-A-1",["mode"]="preferred",["position"]="auto",["scale"]=1,["mirror"]="eDP-1"}); return true')


class Runtime(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.marker = Path(self.tmp.name) / 'marker.json'
        self.sent = []
        self.monitors = LAPTOP

    def tearDown(self):
        self.tmp.cleanup()

    def run_hyprctl(self, args):
        if args[:3] == ['-j', 'monitors', 'all']:
            return Result(0, json.dumps(self.monitors))
        if args[0] == 'eval':
            self.sent.append(args[1])
            return Result()
        return Result(1, '', 'unexpected')

    def apply(self, mode):
        return dm.apply(mode, run=self.run_hyprctl, stored=STORED, primary='eDP-1', marker=self.marker, encode=lua)

    def test_apply_sends_enabled_first_and_writes_marker(self):
        self.assertEqual(self.apply('pc-only'), {'ok': True, 'mode': 'pc-only', 'changed': True})
        self.assertEqual(len(self.sent), 2)
        self.assertIn('["output"]="eDP-1"', self.sent[0])
        self.assertIn('["disabled"]=true', self.sent[1])
        self.assertEqual(json.loads(self.marker.read_text())['mode'], 'pc-only')
        self.assertEqual(dm.current(self.marker), 'pc-only')

    def test_extend_removes_marker(self):
        self.apply('second-only')
        self.apply('extend')
        self.assertFalse(self.marker.exists())
        self.assertEqual(dm.current(self.marker), 'extend')

    def test_single_monitor_changes_nothing(self):
        self.monitors = [live('eDP-1')]
        self.assertEqual(self.apply('pc-only')['changed'], False)
        self.assertEqual(self.sent, [])
        self.assertFalse(self.marker.exists())

    def test_hyprctl_errors_are_reported_and_leave_no_marker(self):
        def failing(args):
            return Result(0, json.dumps(self.monitors)) if args[0] == '-j' else Result(1, '', 'boom')
        with self.assertRaises(dm.DisplayModeError):
            dm.apply('pc-only', run=failing, stored=STORED, primary='eDP-1', marker=self.marker, encode=lua)
        self.assertFalse(self.marker.exists())

    def test_reapply_after_config_reload(self):
        self.apply('duplicate')
        self.sent.clear()
        self.monitors = [live('eDP-1'), live('HDMI-A-1', 1920, 0, 2560, 1440)]  # reload brought the saved layout back
        self.assertEqual(dm.reapply(run=self.run_hyprctl, marker=self.marker)['mode'], 'duplicate')
        self.assertTrue(any('mirror' in code for code in self.sent))
        self.marker.unlink()
        self.assertIsNone(dm.reapply(run=self.run_hyprctl, marker=self.marker))

    def test_recover_when_the_external_monitor_is_unplugged(self):
        self.apply('second-only')
        self.sent.clear()
        self.monitors = [live('eDP-1', disabled=True)]  # only the dark panel is left
        # recover() reads the saved layout from the user's config: give it the same saved layout
        original = dm.stored_monitors
        dm.stored_monitors = lambda: (STORED, 'eDP-1')
        try:
            self.assertTrue(dm.recover(run=self.run_hyprctl, marker=self.marker))
        finally:
            dm.stored_monitors = original
        self.assertEqual(len(self.sent), 1)
        self.assertIn('["output"]="eDP-1"', self.sent[0])
        self.assertNotIn('disabled', self.sent[0])
        self.assertFalse(self.marker.exists())

    def test_no_recovery_while_the_external_is_merely_disabled_by_us(self):
        self.apply('pc-only')
        self.monitors = [live('eDP-1'), live('HDMI-A-1', disabled=True)]  # `monitors all` still lists it
        self.assertFalse(dm.recover(run=self.run_hyprctl, marker=self.marker))
        self.assertTrue(self.marker.exists())

    def test_bad_marker_is_ignored(self):
        for content in ('', '[]', '{"mode": "bogus", "known": []}', '{"mode": "pc-only"}', '{"mode": "extend", "known": []}'):
            self.marker.write_text(content)
            self.assertIsNone(dm.read_marker(self.marker), content)


class ProfileInteraction(unittest.TestCase):
    """Our own switching must never be mistaken for a new monitor setup (display_profiles.reconcile)."""

    def profile(self, identity=True):
        entries = [{'connector': m['name'], 'identity': display_profiles.identity(m) if identity else None} for m in LAPTOP]
        return {'monitors': entries}

    def test_partial_view_keeps_the_profile(self):
        profile = self.profile()
        for survivor in (LAPTOP[:1], LAPTOP[1:]):
            entries = display_profiles.live_entries(survivor)
            self.assertFalse(display_profiles.profile_matches(profile, entries))
            self.assertTrue(display_profiles.is_partial_view(profile, entries))

    def test_monitors_without_identity_are_covered_by_the_marker(self):
        profile = self.profile(identity=False)
        entries = display_profiles.live_entries(LAPTOP[:1])
        self.assertFalse(display_profiles.is_partial_view(profile, entries))  # the gap display_mode closes
        marker = {'mode': 'pc-only', 'internal': 'eDP-1', 'known': ['eDP-1', 'HDMI-A-1']}
        self.assertTrue(dm.keeps_profile(marker, ['eDP-1']))
        self.assertTrue(dm.keeps_profile(marker, ['HDMI-A-1']))
        # a really new monitor is still judged by the profiles
        self.assertFalse(dm.keeps_profile(marker, ['eDP-1', 'DP-3']))
        self.assertFalse(dm.keeps_profile(None, ['eDP-1']))
        self.assertFalse(dm.keeps_profile(marker, []))

    def test_layout_watcher_wiring(self):
        text = (ROOT / 'desktop/bin/windoesnot-layout').read_text()
        self.assertIn("if not startup and display_mode_holds():", text)
        self.assertIn("display_mode_call('reapply')", text)
        self.assertIn("display_mode_call('recover')", text)
        # the marker check comes before the profile decision
        self.assertLess(text.index('display_mode_holds():'), text.index('outcome = display_profiles.reconcile'))

    def test_nothing_is_persisted(self):
        source = (ROOT / 'desktop/lib/windoesnot/display_mode.py').read_text()
        for forbidden in ('write_state', 'atomic_write', 'write_layout', 'monitor-profiles', "'reload'"):
            self.assertNotIn(forbidden, source, forbidden)


class Wrapper(unittest.TestCase):
    def test_cli_and_packaging(self):
        cli = ROOT / 'desktop/bin/windoesnot-display-mode'
        self.assertTrue(cli.stat().st_mode & stat.S_IXUSR)
        text = cli.read_text()
        for command in ("'set'", "'get'", "'pick'", "'recover'"):
            self.assertIn(command, text)
        self.assertIn('windoesnot-displaymode', text)
        self.assertIn('timeout=5', text)
        picker = (ROOT / 'desktop/config/quickshell/default/DisplayModePicker.qml').read_text()
        self.assertIn('target: "windoesnot-displaymode"', picker)
        for mode in dm.MODES:
            self.assertIn(f'id: "{mode}"', picker)
        pkg = (ROOT / 'packaging/PKGBUILD.in').read_text()
        self.assertIn('desktop/lib/windoesnot/display_mode.py', pkg)

    def test_picker_labels_exist_in_both_languages(self):
        for lang in ('de', 'en'):
            text = (ROOT / f'desktop/config/quickshell/default/i18n/{lang}.js').read_text()
            for key in ('title', 'pcOnly', 'duplicate', 'extend', 'secondOnly', 'single'):
                self.assertIn(f'"displaymode.{key}":', text)
            self.assertIn('"shortcuts.displayMode":', text)


if __name__ == '__main__':
    unittest.main()
