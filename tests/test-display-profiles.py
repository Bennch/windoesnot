#!/usr/bin/env python3
"""A desktop layout per set of connected monitors: known set restores, unknown set makes a fresh setup."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/config/hypr/lua/bin'))
import display_profiles as dp
from hypr_state import encode, read_state, atomic_write

OFFICE = [
    {'name': 'HDMI-A-1', 'make': 'Desk', 'model': 'Portrait', 'serial': '1', 'width': 1920, 'height': 1080, 'refreshRate': 60.0, 'x': 724, 'y': 374, 'scale': 1, 'transform': 1},
    {'name': 'DP-2', 'make': 'Desk', 'model': 'Main', 'serial': '2', 'width': 2560, 'height': 1440, 'refreshRate': 144.0, 'x': 1804, 'y': 614, 'scale': 1, 'transform': 0},
    {'name': 'DP-1', 'make': 'Desk', 'model': 'Right', 'serial': '3', 'width': 2560, 'height': 1440, 'refreshRate': 59.95, 'x': 4364, 'y': 54, 'scale': 1, 'transform': 3},
]
TV = [{'name': 'HDMI-A-1', 'make': 'Hisense', 'model': 'TV', 'serial': '0x1', 'width': 1920, 'height': 1080, 'refreshRate': 60.0, 'x': 0, 'y': 0, 'scale': 1, 'transform': 0}]
OFFICE_STATE_MONITORS = [
    {'output': 'HDMI-A-1', 'disabled': False, 'mode': '1920x1080@60.00', 'position': '724x374', 'scale': 1.0, 'transform': 1},
    {'output': 'DP-2', 'disabled': False, 'mode': '2560x1440@144.00', 'position': '1804x614', 'scale': 1.0, 'transform': 0},
    {'output': 'DP-1', 'disabled': False, 'mode': '2560x1440@59.95', 'position': '4364x54', 'scale': 1.0, 'transform': 3}]
OFFICE_ICONS = {'monitors': {'HDMI-A-1': {'icons': [{'name': 'portrait', 'x': 384, 'y': 576}]},
                             'DP-2': {'icons': [{'name': 'main', 'x': 240, 'y': 48}]},
                             'DP-1': {'icons': [{'name': 'right', 'x': 480, 'y': 936}]}}}


class DisplayProfiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.lua = base / 'hypr/lua'; self.lua.mkdir(parents=True)
        (base / 'hyprdesk').mkdir(); (base / 'quickshell/default').mkdir(parents=True)
        state = {'options': {}, 'rules': {}, 'buttons': [], 'monitors': OFFICE_STATE_MONITORS, 'primary_monitor': 'DP-2'}
        atomic_write(self.lua / 'state.lua', encode(state))
        (base / 'hyprdesk/icons.json').write_text(json.dumps(OFFICE_ICONS))
        (base / 'quickshell/default/settings.txt').write_text('accentColor=#fe6f2d\nprimaryMonitor=DP-2\n')
        self.calls = []
        patches = [patch.object(dp, 'LUA_ROOT', self.lua), patch.object(dp, 'ICONS', base / 'hyprdesk/icons.json'),
                   patch.object(dp, 'SETTINGS', base / 'quickshell/default/settings.txt'),
                   patch.object(dp, 'PROFILES', base / 'profiles'), patch.object(dp, 'NEW_SETUP_FLAG', base / 'state/new-monitor-setup.json'),
                   patch.object(dp, 'stop_layers', lambda: self.calls.append('stop') or {'desk': True, 'shell': True}),
                   patch.object(dp, 'start_layers', lambda running: self.calls.append('start')),
                   patch.object(dp, 'reload_compositor', lambda: self.calls.append('reload'))]
        for p in patches: p.start(); self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        dp.frozen_until = 0.0

    def live_files(self):
        state = read_state(self.lua)
        return state, json.loads(dp.ICONS.read_text()), dp.read_setting('primaryMonitor')

    def test_full_cycle_office_tv_office(self):
        # Existing installation at the office: its files are adopted as the office profile.
        self.assertEqual(dp.reconcile(OFFICE, startup=True), 'adopt')
        self.assertEqual(len(dp.load_profiles()), 1)
        self.assertEqual(self.calls, [])
        # The desk monitor on HDMI-A-1 is replaced by a TV on the same connector: new setup, not the portrait one.
        dp.snapshot_active()
        self.assertEqual(dp.reconcile(TV), 'new')
        state, icons, primary = self.live_files()
        self.assertEqual([m['output'] for m in state['monitors']], ['HDMI-A-1'])
        self.assertEqual(state['monitors'][0]['transform'], 0)
        self.assertEqual((state['primary_monitor'], primary), ('HDMI-A-1', 'HDMI-A-1'))
        self.assertEqual(icons, {'monitors': {}})
        self.assertEqual(self.calls, ['stop', 'reload', 'start'])
        note = json.loads(dp.NEW_SETUP_FLAG.read_text())   # Settings shows this until the user confirms
        self.assertEqual((note['monitors'], note['primary']), (['HDMI-A-1'], 'HDMI-A-1'))
        # The office profile kept everything.
        office = next(p for d, p in dp.load_profiles() if len(p['monitors']) == 3)
        self.assertEqual(office['state']['primary'], 'DP-2')
        self.assertEqual(office['state']['monitors'][0]['transform'], 1)
        dp.NEW_SETUP_FLAG.unlink()
        # Back at the office: layout and icons are as before, the TV does not leak into it.
        self.assertEqual(dp.reconcile(OFFICE), 'switch')
        state, icons, primary = self.live_files()
        self.assertEqual(icons, OFFICE_ICONS)
        self.assertEqual(primary, 'DP-2')
        self.assertEqual({m['output']: m['transform'] for m in state['monitors']}, {'HDMI-A-1': 1, 'DP-2': 0, 'DP-1': 3})
        # And the TV once more: its profile comes back, no third profile is made.
        self.assertEqual(dp.reconcile(TV), 'switch')
        self.assertEqual(len(dp.load_profiles()), 2)
        self.assertFalse(dp.NEW_SETUP_FLAG.exists())   # only a new setup is announced

    def test_switched_off_monitor_does_not_change_the_setup(self):
        dp.reconcile(OFFICE, startup=True)
        self.assertEqual(dp.reconcile([OFFICE[1]]), 'keep')
        self.assertEqual(len(dp.load_profiles()), 1)
        self.assertEqual(dp.reconcile([]), 'keep')

    def test_unknown_identity_is_learned_and_matches_by_connector(self):
        dp.reconcile(OFFICE, startup=True)
        directory, profile = dp.load_profiles()[0]
        for entry in profile['monitors']: entry['identity'] = None
        dp.write_json(directory / 'profile.json', profile)
        dp.reconcile(TV)  # leave
        self.assertEqual(dp.reconcile(OFFICE), 'switch')
        learned = next(p for d, p in dp.load_profiles() if len(p['monitors']) == 3)
        self.assertTrue(all(e['identity'] for e in learned['monitors']))

    def test_same_connector_other_monitor_is_a_new_setup(self):
        dp.reconcile(TV, startup=True)
        other = [dict(TV[0], make='Dell', model='U2723', serial='ABC')]
        self.assertEqual(dp.reconcile(other), 'new')
        self.assertEqual(len(dp.load_profiles()), 2)

    def test_primary_is_the_laptop_panel_else_the_biggest(self):
        panel = dict(TV[0], name='eDP-1', width=1366, height=768)
        big = dict(TV[0], name='HDMI-A-1', width=3840, height=2160)
        self.assertEqual(dp.choose_primary([big, panel]), 'eDP-1')
        self.assertEqual(dp.choose_primary([TV[0], big, dict(big, name='DP-1')]), 'HDMI-A-1')

    def test_snapshots_are_not_taken_while_frozen(self):
        dp.reconcile(OFFICE, startup=True)
        dp.freeze(60)
        dp.ICONS.write_text(json.dumps({'monitors': {'HDMI-A-1': {'icons': []}}}))
        self.assertFalse(dp.snapshot_active())
        office = dp.profile_dirs()[0]
        self.assertEqual(json.loads((office / 'icons.json').read_text()), OFFICE_ICONS)

    def test_process_search_ignores_text_mentions(self):
        import os, subprocess
        marker = 'demo/hyprdesk/hyprdesk.py'
        talker = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)', marker])           # mentions the path, is not the script
        script = Path(self.tmp.name) / 'demo-hyprdesk.py'
        script.write_text('import time\ntime.sleep(30)\n')
        runner = subprocess.Popen([sys.executable, str(script)])
        try:
            import time; time.sleep(0.3)
            self.assertNotIn(talker.pid, dp.process_ids('hyprdesk/hyprdesk.py'))
            self.assertIn(runner.pid, dp.process_ids('demo-hyprdesk.py'))
        finally:
            talker.kill(); runner.kill(); talker.wait(); runner.wait()


    # ---------- by hand (Settings > Monitors > Profiles) ----------

    def office_and_tv(self):
        """Office adopted, then a TV set up on the same connector: two profiles, TV active."""
        dp.reconcile(OFFICE, startup=True)
        dp.snapshot_active()
        dp.reconcile(TV)
        self.calls.clear()
        return {p['monitors'][0] if len(p['monitors']) == 1 else 'office': p['id'] for p in dp.describe_profiles(TV)}

    def test_list_shows_active_and_connected(self):
        ids = self.office_and_tv()
        listed = {p['id']: p for p in dp.describe_profiles(TV)}
        self.assertTrue(listed[ids['HDMI-A-1']]['active'] and listed[ids['HDMI-A-1']]['connected'])
        self.assertFalse(listed[ids['office']]['active'] or listed[ids['office']]['connected'])
        self.assertEqual(dp.describe_profiles(TV)[0]['id'], ids['HDMI-A-1'])          # active first
        self.assertTrue({p['id']: p for p in dp.describe_profiles(OFFICE)}[ids['office']]['connected'])

    def test_rename_and_bad_names(self):
        ids = self.office_and_tv()
        dp.rename_profile(ids['office'], '  Schreibtisch \n  drei  ')
        self.assertEqual({p['id']: p for p in dp.describe_profiles(OFFICE)}[ids['office']]['name'], 'Schreibtisch drei')
        with self.assertRaises(dp.ProfileError):
            dp.rename_profile(ids['office'], '   ')
        with self.assertRaises(dp.ProfileError):
            dp.rename_profile('../../etc', 'x')                                         # never a made-up path

    def test_delete_refuses_active_profile(self):
        ids = self.office_and_tv()
        with self.assertRaises(dp.ProfileError):
            dp.delete_profile(ids['HDMI-A-1'])
        dp.delete_profile(ids['office'])
        self.assertEqual([p['id'] for p in dp.describe_profiles(TV)], [ids['HDMI-A-1']])

    def test_apply_only_for_connected_monitors(self):
        ids = self.office_and_tv()
        with self.assertRaises(dp.ProfileError):
            dp.apply_profile(ids['office'], TV)                                         # office monitors are not connected
        self.assertEqual(self.calls, [])

    def test_apply_switches_layout_and_keeps_the_old_data(self):
        ids = self.office_and_tv()
        self.assertTrue(dp.apply_profile(ids['office'], OFFICE))
        state, icons, primary = self.live_files()
        self.assertEqual((state['primary_monitor'], primary), ('DP-2', 'DP-2'))
        self.assertEqual(len(state['monitors']), 3)
        self.assertEqual(icons, OFFICE_ICONS)
        self.assertEqual(dp.active_id(), ids['office'])
        self.assertEqual(self.calls, ['stop', 'reload', 'start'])
        self.assertFalse(dp.apply_profile(ids['office'], OFFICE))                       # already active: nothing to do

    def test_create_from_current_becomes_active_and_old_profile_is_kept(self):
        dp.reconcile(OFFICE, startup=True)
        old = dp.active_id()
        dp.ICONS.write_text(json.dumps({'monitors': {'DP-2': {'icons': [{'name': 'moved', 'x': 1, 'y': 2}]}}}))
        new = dp.create_profile_from_current(' Gaming ', OFFICE)
        self.assertEqual(dp.active_id(), new)
        listed = {p['id']: p for p in dp.describe_profiles(OFFICE)}
        self.assertEqual(listed[new]['name'], 'Gaming')
        self.assertEqual(len(listed), 2)
        self.assertEqual(listed[new]['monitors'], ['DP-1', 'DP-2', 'HDMI-A-1'])
        # the old profile got the state from before (snapshot) and is still switchable
        self.assertEqual(json.loads((dp.PROFILES / old / 'icons.json').read_text())['monitors']['DP-2']['icons'][0]['name'], 'moved')
        with self.assertRaises(dp.ProfileError):
            dp.create_profile_from_current('  ', OFFICE)

    def test_newest_of_two_profiles_for_the_same_monitors_wins(self):
        dp.reconcile(OFFICE, startup=True)
        old = dp.active_id()
        new = dp.create_profile_from_current('Gaming', OFFICE)
        file = dp.PROFILES / old / 'profile.json'
        data = json.loads(file.read_text()); data['updated'] = 1; file.write_text(json.dumps(data))   # used long ago
        dp.reconcile(TV)                                                                # leave the office
        self.assertEqual(dp.reconcile(OFFICE), 'switch')
        self.assertEqual(dp.active_id(), new)                                           # last used, not the first folder
        self.assertNotEqual(old, new)

    def test_command_line_prints_one_json_line(self):
        import io, contextlib
        self.office_and_tv()
        out = io.StringIO()
        with patch.object(dp, 'hyprctl_monitors', lambda: TV), contextlib.redirect_stdout(out):
            self.assertEqual(dp.main(['x', 'list']), 0)
        self.assertTrue(json.loads(out.getvalue())['ok'])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dp.main(['x', 'delete', 'nope']), 1)
        self.assertEqual(json.loads(out.getvalue()), {'ok': False, 'error': 'unknown-profile'})


if __name__ == '__main__':
    unittest.main()
