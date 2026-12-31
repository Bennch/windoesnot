#!/usr/bin/env python3
"""Airplane mode: rfkill JSON parsing, restore logic, argv, key bindings, files. No radio is touched."""
import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import airplane

loader = importlib.machinery.SourceFileLoader('airplane_cli', str(ROOT / 'desktop/bin/windoesnot-airplane'))
spec = importlib.util.spec_from_loader('airplane_cli', loader)
cli = importlib.util.module_from_spec(spec); loader.exec_module(cli)


def rfkill_json(**states):
    """states: wlan='unblocked'|'blocked', bluetooth=..., wwan=...; value may be (soft, hard)."""
    rows = []
    for index, (kind, value) in enumerate(states.items()):
        soft, hard = value if isinstance(value, tuple) else (value, 'unblocked')
        rows.append({'id': index, 'type': kind, 'device': 'dev%d' % index, 'soft': soft, 'hard': hard})
    return json.dumps({'': rows})


class FakeRfkill:
    """Tiny rfkill: keeps soft state per type and answers `rfkill --json`, `block TYPE`, `unblock TYPE`."""
    def __init__(self, **states):
        self.soft = {k: (v == 'blocked') for k, v in states.items()}
        self.calls = []

    def __call__(self, argv, timeout=8):
        self.calls.append(argv)
        if argv == ['rfkill', '--json']:
            return 0, rfkill_json(**{k: 'blocked' if v else 'unblocked' for k, v in self.soft.items()})
        if argv[:2] in (['rfkill', 'block'], ['rfkill', 'unblock']):
            self.soft[argv[2]] = argv[1] == 'block'
            return 0, ''
        return 127, ''

    def changes(self):
        return [c for c in self.calls if c[1] != '--json']


class Parse(unittest.TestCase):
    def test_new_and_old_util_linux_layouts(self):
        new = airplane.parse_rfkill(rfkill_json(wlan='unblocked', bluetooth='blocked'))
        self.assertEqual([(d['type'], d['soft']) for d in new], [('wlan', False), ('bluetooth', True)])
        old = airplane.parse_rfkill(json.dumps({'rfkilldevices': [{'id': 1, 'type': 'wlan', 'device': 'phy0', 'soft': 'blocked', 'hard': 'unblocked'}]}))
        self.assertTrue(old[0]['soft'])

    def test_garbage_is_no_devices(self):
        for text in ('', 'not json', '[]', '{"": "x"}', '{"": [1, {"id": 1}]}'):
            self.assertEqual(airplane.parse_rfkill(text), [], text)

    def test_status(self):
        parse = lambda **kw: airplane.parse_rfkill(rfkill_json(**kw))
        self.assertEqual(airplane.status(parse(wlan='unblocked', bluetooth='unblocked')), 'off')
        self.assertEqual(airplane.status(parse(wlan='blocked', bluetooth='unblocked')), 'off')
        self.assertEqual(airplane.status(parse(wlan='blocked', bluetooth='blocked')), 'on')
        self.assertEqual(airplane.status(parse(wlan=('unblocked', 'blocked'), bluetooth='blocked')), 'on')
        self.assertEqual(airplane.status([]), 'unavailable')
        self.assertEqual(airplane.status(airplane.parse_rfkill(json.dumps({'': [{'type': 'nfc', 'soft': 'unblocked', 'hard': 'unblocked'}]}))), 'unavailable')


class Restore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / 'state/airplane.json'

    def tearDown(self):
        self.tmp.cleanup()

    def test_on_blocks_every_radio_and_off_restores_only_what_was_on(self):
        rfkill = FakeRfkill(wlan='unblocked', bluetooth='blocked', wwan='unblocked')
        result = airplane.set_airplane(True, self.state, rfkill)
        self.assertEqual(result, {'status': 'on', 'failed': []})
        self.assertEqual(json.loads(self.state.read_text())['restore'], ['wlan', 'wwan'])
        result = airplane.set_airplane(False, self.state, rfkill)
        self.assertEqual(result['status'], 'off')
        self.assertEqual(rfkill.soft, {'wlan': False, 'bluetooth': True, 'wwan': False})   # Bluetooth was off before, stays off

    def test_on_twice_keeps_the_first_memory(self):
        rfkill = FakeRfkill(wlan='unblocked', bluetooth='unblocked')
        airplane.set_airplane(True, self.state, rfkill)
        before = len(rfkill.changes())
        airplane.set_airplane(True, self.state, rfkill)
        self.assertEqual(len(rfkill.changes()), before)           # nothing to do the second time
        airplane.set_airplane(False, self.state, rfkill)
        self.assertEqual(rfkill.soft, {'wlan': False, 'bluetooth': False})

    def test_off_without_memory_unblocks_all_radios(self):
        rfkill = FakeRfkill(wlan='blocked', bluetooth='blocked')
        result = airplane.set_airplane(False, self.state, rfkill)
        self.assertEqual(result['status'], 'off')
        self.assertEqual(rfkill.soft, {'wlan': False, 'bluetooth': False})

    def test_toggle(self):
        rfkill = FakeRfkill(wlan='unblocked', bluetooth='unblocked')
        self.assertEqual(airplane.toggle(self.state, rfkill)['status'], 'on')
        self.assertEqual(airplane.toggle(self.state, rfkill)['status'], 'off')

    def test_wifi_switched_on_again_leaves_airplane_mode(self):
        rfkill = FakeRfkill(wlan='unblocked', bluetooth='unblocked')
        airplane.set_airplane(True, self.state, rfkill)
        rfkill.soft['wlan'] = False                                 # the Wi-Fi tile (nmcli radio wifi on)
        self.assertEqual(airplane.status(airplane.list_devices(rfkill)), 'off')

    def test_no_radios_changes_nothing(self):
        rfkill = FakeRfkill()
        self.assertEqual(airplane.set_airplane(True, self.state, rfkill), {'status': 'unavailable', 'failed': []})
        self.assertFalse(self.state.exists())
        self.assertEqual(rfkill.changes(), [])

    def test_failed_unblock_keeps_the_memory(self):
        rfkill = FakeRfkill(wlan='unblocked')
        airplane.set_airplane(True, self.state, rfkill)
        broken = lambda argv, timeout=8: (1, '') if argv[1] == 'unblock' else rfkill(argv, timeout)
        result = airplane.set_airplane(False, self.state, broken)
        self.assertEqual(result['failed'], ['wlan'])
        self.assertTrue(self.state.exists())

    def test_hard_blocked_radio_is_not_touched(self):
        devices = airplane.parse_rfkill(rfkill_json(wlan=('unblocked', 'blocked'), bluetooth='unblocked'))
        self.assertEqual(airplane.plan_toggle_radio(devices, 'wlan'), [])
        self.assertEqual(airplane.plan_toggle_radio(devices, 'bluetooth'), [['rfkill', 'block', 'bluetooth']])
        self.assertEqual(airplane.plan_toggle_radio(devices, 'wwan'), [])

    def test_state_file_location_is_injectable(self):
        self.assertEqual(airplane.state_path({'WINDOESNOT_AIRPLANE_STATE': '/x/y.json'}), Path('/x/y.json'))
        self.assertEqual(airplane.state_path({'XDG_STATE_HOME': '/s'}), Path('/s/windoesnot/airplane.json'))
        self.assertEqual(airplane.state_path({'HOME': '/h'}), Path('/h/.local/state/windoesnot/airplane.json'))

    def test_every_argv_is_a_fixed_rfkill_call(self):
        devices = airplane.parse_rfkill(rfkill_json(wlan='unblocked', bluetooth='unblocked', wwan='unblocked'))
        argvs, _ = airplane.plan_on(devices, {})
        for argv in argvs:
            self.assertEqual(argv[:2], ['rfkill', 'block'])
            self.assertIn(argv[2], airplane.RADIOS)
        with self.assertRaises(ValueError):
            airplane.toggle_radio('all')


class Cli(unittest.TestCase):
    def test_messages_are_german_and_english(self):
        for lang in ('de', 'en'):
            for status in ('on', 'off', 'unavailable'):
                title, body, icon = cli.message_for_airplane({'status': status, 'failed': []}, lang)
                self.assertTrue(title and body and icon)
            self.assertTrue(cli.message_for_airplane({'status': 'off', 'failed': ['wlan']}, lang)[0])
        self.assertEqual(cli.language({'LANG': 'de_DE.UTF-8'}), 'de')
        self.assertEqual(cli.language({'LANG': 'en_US.UTF-8'}), 'en')

    def test_usage_error(self):
        self.assertEqual(cli.main([]), 2)
        self.assertEqual(cli.main(['radio', 'nfc']), 2)


class Bindings(unittest.TestCase):
    text = (ROOT / 'desktop/config/hypr/lua/bindings.lua').read_text()
    binds = re.findall(r'^hl\.bind\("([^"]+)",\s*hl\.dsp\.exec_cmd\("([^"]*)"\)', text, re.M)

    def test_keys_are_bound_to_the_helper(self):
        by_key = dict(self.binds)
        self.assertEqual(by_key['XF86RFKill'], 'windoesnot-airplane toggle --notify')
        self.assertEqual(by_key['XF86WLAN'], 'windoesnot-airplane radio wlan --notify')
        self.assertEqual(by_key['XF86Bluetooth'], 'windoesnot-airplane radio bluetooth --notify')
        self.assertEqual(by_key['XF86WWAN'], 'windoesnot-airplane radio wwan --notify')

    def test_no_duplicate_chords(self):
        chords = [re.sub(r'\s+', '', m).lower() for m in re.findall(r'^hl\.bind\("([^"]+)"', self.text, re.M)]
        duplicates = sorted({c for c in chords if chords.count(c) > 1})
        self.assertEqual(duplicates, [])

    def test_executables_exist_and_are_executable(self):
        script = ROOT / 'desktop/bin/windoesnot-airplane'
        self.assertTrue(os.access(script, os.X_OK))
        self.assertTrue((ROOT / 'desktop/lib/windoesnot/airplane.py').is_file())
        self.assertIn('desktop/lib/windoesnot/airplane.py', (ROOT / 'packaging/PKGBUILD.in').read_text())

    def test_network_panel_has_the_toggle(self):
        panel = (ROOT / 'desktop/config/quickshell/default/widgets/NetworkPanel.qml').read_text()
        self.assertIn('windoesnot-airplane", "status"', panel)
        self.assertIn('windoesnot-airplane", "toggle"', panel)
        self.assertIn('property string airplaneState: "unavailable"', panel)
        self.assertIn('nmcli radio wifi', panel)                 # the Wi-Fi tile is untouched and reads the same rfkill state


if __name__ == '__main__':
    unittest.main()
