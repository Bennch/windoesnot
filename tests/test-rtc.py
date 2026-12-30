#!/usr/bin/env python3
"""Dual-boot hardware clock (rtc.py, system_tools action, polkit entry, installer script) and the time zone detector.
Nothing touches the real clock or the network."""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import rtc
import timezone_geo

spec = importlib.util.spec_from_file_location('system_tools', ROOT / 'desktop/lib/windoesnot/system_tools.py')
tools = importlib.util.module_from_spec(spec); spec.loader.exec_module(tools)

EFIBOOTMGR_WINDOWS = 'BootCurrent: 0001\nBootOrder: 0001,0000\nBoot0000* Windows Boot Manager\tHD(1,GPT,x)/File(\\EFI\\Microsoft\\Boot\\bootmgfw.efi)WINDOWS\nBoot0001* WinDoesNot\tHD(1,GPT,y)\n'
EFIBOOTMGR_LINUX = 'BootCurrent: 0001\nBootOrder: 0001\nBoot0001* WinDoesNot\tHD(1,GPT,y)\n'


def fake(show='LocalRTC=no\n', efi=EFIBOOTMGR_LINUX, show_code=0, efi_code=0):
    def runner(argv, timeout=8):
        if argv[0] == 'timedatectl':
            assert argv == ['timedatectl', 'show', '-p', 'LocalRTC']
            return show_code, show
        if argv[0] == 'efibootmgr':
            return efi_code, efi
        return 127, ''
    return runner


class Status(unittest.TestCase):
    def test_parse(self):
        self.assertIs(rtc.parse_local_rtc('LocalRTC=yes\n'), True)
        self.assertIs(rtc.parse_local_rtc('LocalRTC=no\n'), False)
        self.assertIsNone(rtc.parse_local_rtc(''))
        self.assertIsNone(rtc.parse_local_rtc('LocalRTC=maybe'))

    def test_card_only_with_windows_or_local_rtc(self):
        self.assertTrue(rtc.status(fake('LocalRTC=no\n', EFIBOOTMGR_WINDOWS))['showCard'])
        self.assertFalse(rtc.status(fake('LocalRTC=no\n', EFIBOOTMGR_LINUX))['showCard'])
        self.assertTrue(rtc.status(fake('LocalRTC=yes\n', EFIBOOTMGR_LINUX))['showCard'])      # the way back
        self.assertFalse(rtc.status(fake('', EFIBOOTMGR_WINDOWS, show_code=1))['showCard'])    # no timedatectl: unknown
        self.assertFalse(rtc.status(fake('LocalRTC=no\n', '', efi_code=127))['showCard'])      # BIOS boot / no efibootmgr

    def test_windows_boot_manager_needs_the_exact_label(self):
        self.assertTrue(rtc.windows_in_boot_menu(EFIBOOTMGR_WINDOWS))
        self.assertFalse(rtc.windows_in_boot_menu('Boot0003* My Windows Boot Managers notes\n'))
        self.assertFalse(rtc.windows_in_boot_menu(''))

    def test_windows_side_text_is_the_exact_registry_command(self):
        self.assertEqual(rtc.WINDOWS_FIX, r'reg add "HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\TimeZoneInformation" /v RealTimeIsUniversal /t REG_DWORD /d 1 /f')
        self.assertEqual(rtc.status(fake())['windowsFix'], rtc.WINDOWS_FIX)


class RootAction(unittest.TestCase):
    def test_validator(self):
        self.assertIs(rtc.validate_payload({'local': True}), True)
        self.assertIs(rtc.validate_payload({'local': False}), False)
        for bad in ({}, {'local': 1}, {'local': 'yes'}, {'local': True, 'x': 1}, {'x': True}, None, [], 'x'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                rtc.validate_payload(bad)
            with self.assertRaises(ValueError, msg=repr(bad)):
                tools.validate('rtc-local-set', bad)
        tools.validate('rtc-local-set', {'local': True})

    def test_argv_is_fixed(self):
        self.assertEqual(rtc.set_local_argv(True), ['/usr/bin/timedatectl', 'set-local-rtc', '1'])
        self.assertEqual(rtc.set_local_argv(False), ['/usr/bin/timedatectl', 'set-local-rtc', '0'])

    def test_apply_runs_exactly_that_command(self):
        calls = []
        original = tools.command
        tools.command = lambda *args, **kw: calls.append(args)
        try:
            result = tools.apply('rtc-local-set', {'local': True})
        finally:
            tools.command = original
        self.assertEqual(calls, [('/usr/bin/timedatectl', 'set-local-rtc', '1')])
        self.assertEqual(result['localRtc'], True)

    def test_polkit_entries(self):
        policy = ET.parse(ROOT / 'desktop/share/polkit-1/actions/org.windoesnot.system.policy')
        found = {a.attrib['id']: a for a in policy.findall('action')}
        for name in ('rtc-local-set', 'connectivity-set', 'prime-install'):
            action = found['org.windoesnot.system.' + name]
            self.assertEqual(action.findtext('defaults/allow_active'), 'auth_admin_keep')
            self.assertEqual(action.findtext('defaults/allow_any'), 'no')
            notes = {a.attrib['key']: a.text for a in action.findall('annotate')}
            self.assertEqual(notes['org.freedesktop.policykit.exec.argv1'], name)

    def test_other_new_actions_are_validated(self):
        tools.validate('connectivity-set', {'enabled': False})
        for bad in ({}, {'enabled': 'false'}, {'enabled': 0}, {'enabled': True, 'x': 1}):
            with self.assertRaises(ValueError):
                tools.validate('connectivity-set', bad)
        tools.validate('prime-install', {})
        with self.assertRaises(ValueError):
            tools.validate('prime-install', {'package': 'x'})


class Installer(unittest.TestCase):
    script = ROOT / 'iso/configure-rtc.sh'

    def run_script(self, root):
        return subprocess.run(['bash', str(self.script), str(root)], capture_output=True, text=True, timeout=30)

    def esp(self, root, base='boot'):
        path = Path(root) / base / 'EFI/Microsoft/Boot'
        path.mkdir(parents=True)
        (path / 'bootmgfw.efi').write_text('x')

    def test_nothing_without_windows(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / 'etc').mkdir()
            (Path(root) / 'etc/adjtime').write_text('0.0 0 0.0\n0\nUTC\n')
            (Path(root) / 'boot/EFI/BOOT').mkdir(parents=True)
            done = self.run_script(root)
            self.assertEqual(done.returncode, 0)
            self.assertEqual((Path(root) / 'etc/adjtime').read_text(), '0.0 0 0.0\n0\nUTC\n')

    def test_windows_on_the_esp_sets_local(self):
        for base in ('boot', 'efi', 'boot/efi'):
            with tempfile.TemporaryDirectory() as root:
                self.esp(root, base)
                self.assertEqual(self.run_script(root).returncode, 0)
                self.assertEqual((Path(root) / 'etc/adjtime').read_text(), '0.0 0 0.0\n0\nLOCAL\n', base)

    def test_existing_adjtime_keeps_drift_data(self):
        with tempfile.TemporaryDirectory() as root:
            self.esp(root)
            (Path(root) / 'etc').mkdir()
            (Path(root) / 'etc/adjtime').write_text('0.5 1700000000 0.0\n1700000000\nUTC\n')
            self.run_script(root)
            self.assertEqual((Path(root) / 'etc/adjtime').read_text(), '0.5 1700000000 0.0\n1700000000\nLOCAL\n')

    def test_wiring(self):
        finalize = (ROOT / 'iso/finalize-install.sh').read_text()
        self.assertIn('configure-rtc.sh', finalize)
        self.assertNotIn('configure-rtc', (ROOT / 'iso/customize-image.sh').read_text())   # never in the live image
        self.assertIn('set-local-rtc', (ROOT / 'iso/configure-rtc.sh').read_text() + (ROOT / 'desktop/lib/windoesnot/rtc.py').read_text())


class Timezone(unittest.TestCase):
    zones = {'Europe/Berlin', 'America/Argentina/Buenos_Aires', 'UTC'}

    def test_accepts_only_exact_zone_names(self):
        self.assertEqual(timezone_geo.detect(lambda: 'Europe/Berlin\n', self.zones), {'timezone': 'Europe/Berlin'})
        self.assertEqual(timezone_geo.detect(lambda: 'America/Argentina/Buenos_Aires', self.zones)['timezone'], 'America/Argentina/Buenos_Aires')
        for bad in ('', '<html>Error 429</html>', 'Europe/Berlin; rm -rf /', 'Nowhere/Land', '../../etc/passwd', 'Europe/Berlin\nUTC', 'Rate limited'):
            self.assertEqual(timezone_geo.detect(lambda bad=bad: bad, self.zones), {'error': 'bad-answer'}, repr(bad))

    def test_offline_and_no_zone_list(self):
        def offline():
            raise OSError('no network')
        self.assertEqual(timezone_geo.detect(offline, self.zones), {'error': 'offline'})
        self.assertEqual(timezone_geo.detect(lambda: 'UTC', set()), {'error': 'no-zone-list'})

    def test_nothing_is_fetched_without_the_button(self):
        card = (ROOT / 'desktop/config/quickshell/default/settings/TimezoneDetectCard.qml').read_text()
        self.assertNotIn('Component.onCompleted', card)
        self.assertNotIn('running: true', card)
        self.assertIn('timezone_geo.py', card)
        self.assertTrue(timezone_geo.GEO_URL.startswith('https://'))
        self.assertEqual(timezone_geo.USER_AGENT, 'windoesnot-timezone-detect')


class Wiring(unittest.TestCase):
    def test_cards_are_instantiated_and_listed(self):
        settings = ROOT / 'desktop/config/quickshell/default/settings'
        self.assertIn('Tools.RtcCard', (settings / 'InputCategory.qml').read_text())
        self.assertIn('Tools.TimezoneDetectCard', (settings / 'InputCategory.qml').read_text())
        self.assertIn('Tools.ConnectivityCard', (settings / 'AboutCategory.qml').read_text())
        qmldir = (settings / 'qmldir').read_text()
        for name in ('RtcCard', 'TimezoneDetectCard', 'HybridGpuCard', 'ConnectivityCard'):
            self.assertIn(name + ' 1.0 ' + name + '.qml', qmldir)

    def test_modules_installed_everywhere(self):
        for module in ('rtc', 'connectivity', 'hybrid_gpu', 'airplane', 'timezone_geo'):
            for path in ('packaging/PKGBUILD.in', 'tools/install-system.sh', 'tools/install-gaming-session-host.sh', 'tools/install-language-support.py'):
                self.assertIn(module + '.py', (ROOT / path).read_text(), (module, path))


if __name__ == '__main__':
    unittest.main()
