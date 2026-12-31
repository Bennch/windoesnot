#!/usr/bin/env python3
"""Lid and power button policy: logind drop-in preset, root action payloads, polkit entry (no real commands)."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('system_tools', ROOT / 'desktop/lib/windoesnot/system_tools.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
GOOD = {'lid_battery': 'sleep', 'lid_ac': 'sleep', 'lid_docked': 'nothing', 'power_key': 'sleep'}


class PowerPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); base = Path(self.tmp.name)
        self.patches = [patch.object(m, 'LOGIND_USER_DROPIN', base / 'logind.conf.d/60-windoesnot-user.conf'),
                        patch.object(m, 'LOGIND_PRESET_DROPIN', base / 'logind.conf.d/50-windoesnot-lid.conf'),
                        patch.object(m, 'LOGIND_CONF', base / 'logind.conf')]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in self.patches: p.stop()
        self.tmp.cleanup()

    def test_shipped_preset_is_windows_like_and_not_in_usr_lib(self):
        text = (ROOT / 'desktop/share/windoesnot/logind/50-windoesnot-lid.conf').read_text()
        for line in ('HandleLidSwitch=suspend', 'HandleLidSwitchExternalPower=suspend', 'HandleLidSwitchDocked=ignore',
                     'HandlePowerKey=suspend', 'HandlePowerKeyLongPress=poweroff'):
            self.assertIn('\n' + line + '\n', text)
        self.assertFalse((ROOT / 'desktop/share/systemd/logind.conf.d').exists())  # a package update must not activate it
        self.assertIn('/usr/share/windoesnot/logind/50-windoesnot-lid.conf', (ROOT / 'packaging/PKGBUILD.in').read_text())
        self.assertIn('/etc/systemd/logind.conf.d/50-windoesnot-lid.conf', (ROOT / 'iso/finalize-install.sh').read_text())

    def test_defaults_are_systemd_defaults_until_chosen(self):
        self.assertEqual(m.power_policy_read(), {'lid_battery': 'sleep', 'lid_ac': 'sleep', 'lid_docked': 'nothing', 'power_key': 'shutdown'})
        m.LOGIND_PRESET_DROPIN.parent.mkdir(parents=True)
        m.LOGIND_PRESET_DROPIN.write_text((ROOT / 'desktop/share/windoesnot/logind/50-windoesnot-lid.conf').read_text())
        self.assertEqual(m.power_policy_read()['power_key'], 'sleep')  # fresh install

    def test_validate_fixed_value_sets(self):
        m.validate('power-policy-set', GOOD)
        m.validate('power-policy-set', {**GOOD, 'power_key': 'ask', 'lid_ac': 'hibernate'})
        for bad in ({**GOOD, 'lid_ac': 'ask'}, {**GOOD, 'power_key': 'nothing'}, {**GOOD, 'lid_ac': 'suspend\nHandleX=1'},
                    {**GOOD, 'extra': 'sleep'}, {'lid_ac': 'sleep'}, {**GOOD, 'power_key': 1}):
            with self.assertRaises(ValueError):
                m.validate('power-policy-set', bad)
        with self.assertRaises(ValueError):
            m.validate('power-policy-status', {'x': 1})

    def test_apply_writes_dropin_and_reloads_logind(self):
        calls = []
        with patch.object(m, 'command', lambda *a, **k: calls.append((a, k))), patch.object(m, 'can_hibernate', lambda: True):
            result = m.apply('power-policy-set', {'lid_battery': 'hibernate', 'lid_ac': 'nothing', 'lid_docked': 'shutdown', 'power_key': 'ask'})
        text = m.LOGIND_USER_DROPIN.read_text()
        self.assertIn('[Login]', text)
        for line in ('HandleLidSwitch=hibernate', 'HandleLidSwitchExternalPower=ignore', 'HandleLidSwitchDocked=poweroff', 'HandlePowerKey=ignore'):
            self.assertIn(line + '\n', text)
        self.assertIn('# windoesnot-power-key=ask\n', text)
        self.assertEqual(calls[0][0], ('/usr/bin/systemctl', 'kill', '-s', 'HUP', 'systemd-logind'))
        self.assertIn('timeout', calls[0][1])
        self.assertEqual(result['policy'], {'lid_battery': 'hibernate', 'lid_ac': 'nothing', 'lid_docked': 'shutdown', 'power_key': 'ask'})
        self.assertEqual([p.name for p in m.LOGIND_USER_DROPIN.parent.iterdir()], ['60-windoesnot-user.conf'])

    def test_only_changed_values_are_written(self):
        m.LOGIND_CONF.write_text('[Login]\nHandleLidSwitch=ignore\n')
        current = m.power_policy_read()
        self.assertEqual(current['lid_battery'], 'nothing')
        with patch.object(m, 'command', lambda *a, **k: None):
            m.apply('power-policy-set', {**current, 'power_key': 'sleep'})
        text = m.LOGIND_USER_DROPIN.read_text()
        self.assertIn('HandlePowerKey=suspend\n', text)
        self.assertNotIn('HandleLidSwitch', text)

    def test_hibernate_refused_when_unavailable(self):
        with patch.object(m, 'command', lambda *a, **k: self.fail('must not reload')), patch.object(m, 'can_hibernate', lambda: False):
            with self.assertRaises(ValueError):
                m.apply('power-policy-set', {**GOOD, 'lid_ac': 'hibernate'})
        self.assertFalse(m.LOGIND_USER_DROPIN.exists())

    def test_can_hibernate_uses_read_only_query(self):
        with patch.object(m, 'query', lambda *a, **k: 'yes') as q:
            self.assertTrue(m.can_hibernate())
        with patch.object(m, 'query', lambda *a, **k: 'na'):
            self.assertFalse(m.can_hibernate())
        with patch.object(m, 'query', side_effect=RuntimeError('x')):
            self.assertFalse(m.can_hibernate())

    def test_policy_entry_and_single_owner_of_power_key(self):
        policy = ET.parse(ROOT / 'desktop/share/polkit-1/actions/org.windoesnot.system.policy')
        action = next(a for a in policy.findall('action') if a.attrib['id'] == 'org.windoesnot.system.power-policy-set')
        self.assertEqual(action.find('defaults/allow_active').text, 'auth_admin_keep')
        self.assertEqual(action.find('defaults/allow_any').text, 'no')
        bindings = (ROOT / 'desktop/config/hypr/lua/bindings.lua').read_text()
        self.assertEqual(bindings.count('XF86PowerOff'), 1)
        self.assertIn('windoesnot-power-key', bindings)
        script = (ROOT / 'desktop/bin/windoesnot-power-key').read_text()
        self.assertIn('# windoesnot-power-key=ask', script); self.assertIn('timeout', script)
        self.assertEqual(m.POWER_KEY_ASK_MARKER, '# windoesnot-power-key=ask')


if __name__ == '__main__':
    unittest.main()
