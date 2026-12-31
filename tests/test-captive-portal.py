#!/usr/bin/env python3
"""Captive portal helper (fake event stream, once per connection, NM absent) and the connectivity drop-in wiring."""
import importlib.machinery
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import connectivity

loader = importlib.machinery.SourceFileLoader('captive', str(ROOT / 'desktop/bin/windoesnot-captive-portal'))
spec = importlib.util.spec_from_loader('captive', loader)
cp = importlib.util.module_from_spec(spec); loader.exec_module(cp)

URI = 'http://ping.archlinux.org/nm-check.txt'


class FakeNM:
    """Answers the three questions the helper asks. `script` is a list of (connectivity, connection uuid) steps."""
    def __init__(self, script, uri="(<'%s'>,)\n" % URI):
        self.script, self.step, self.uri, self.calls = script, -1, uri, []

    def __call__(self, argv, timeout=8):
        self.calls.append(argv)
        if argv[:3] == ['nmcli', '-g', 'CONNECTIVITY']:
            self.step += 1
            return 0, self.script[min(self.step, len(self.script) - 1)][0] + '\n'
        if argv[:2] == ['nmcli', '-t']:
            uuid = self.script[min(max(self.step, 0), len(self.script) - 1)][1]
            return 0, ('%s:802-11-wireless\n' % uuid if uuid else '')
        if argv[0] == 'gdbus':
            return (0, self.uri) if self.uri is not None else (1, '')
        return 127, ''


def run_stream(script, **kwargs):
    nm = FakeNM(script, **kwargs)
    opened, notes = [], []
    count = cp.watch(['x'] * len(script), runner=nm, opener=opened.append, notifier=lambda t, b: notes.append((t, b)))
    return count, opened, notes


class Stream(unittest.TestCase):
    def test_portal_opens_the_page_once_with_a_notification(self):
        count, opened, notes = run_stream([('full', 'A'), ('portal', 'A'), ('portal', 'A'), ('portal', 'A')])
        self.assertEqual(count, 1)
        self.assertEqual(opened, [URI])
        self.assertEqual(len(notes), 1)
        self.assertIn(notes[0][0], ('Sign in to the network', 'Im Netzwerk anmelden'))

    def test_new_connection_asks_again(self):
        count, opened, _ = run_stream([('portal', 'A'), ('portal', 'A'), ('portal', 'B'), ('portal', 'B')])
        self.assertEqual(count, 2)

    def test_online_in_between_rearms(self):
        count, _, _ = run_stream([('portal', 'A'), ('full', 'A'), ('portal', 'A')])
        self.assertEqual(count, 2)

    def test_other_states_do_nothing(self):
        for state in ('full', 'limited', 'none', 'unknown', 'connecting'):
            self.assertEqual(run_stream([(state, 'A')] * 3)[0], 0, state)

    def test_no_connection_means_no_page(self):
        self.assertEqual(run_stream([('portal', '')] * 2)[0], 0)

    def test_without_check_address_only_a_notification(self):
        count, opened, notes = run_stream([('portal', 'A')], uri=None)
        self.assertEqual((count, opened, len(notes)), (1, [], 1))

    def test_only_http_addresses_are_ever_opened(self):
        for bad in ("(<'file:///etc/passwd'>,)", "(<'javascript:alert(1)'>,)", "(<''>,)", 'garbage'):
            self.assertEqual(cp.check_uri(FakeNM([('portal', 'A')], uri=bad)), '', bad)
        self.assertEqual(cp.check_uri(FakeNM([('portal', 'A')], uri="(<'https://x.example/c'>,)")), 'https://x.example/c')

    def test_vpn_is_not_the_connection(self):
        nm = lambda argv, timeout=8: (0, 'u1:vpn\nu2:802-3-ethernet\n')
        self.assertEqual(cp.active_connection(nm), 'u2')


class Absent(unittest.TestCase):
    def test_networkmanager_absent_exits_quietly(self):
        for answer in ((127, ''), (8, ''), (124, '')):
            original = cp.run
            cp.run = lambda argv, timeout=8, answer=answer: answer
            try:
                self.assertEqual(cp.main([]), 0)
                self.assertEqual(cp.main(['--once']), 0)
            finally:
                cp.run = original

    def test_real_program_without_nmcli_exits_zero(self):
        env = {'PATH': '/nonexistent', 'HOME': '/nonexistent'}
        done = subprocess.run([sys.executable, str(ROOT / 'desktop/bin/windoesnot-captive-portal')], env=env,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '', ''))


class DropIn(unittest.TestCase):
    conf = ROOT / 'iso/config/NetworkManager/conf.d/92-windoesnot-connectivity.conf'

    def test_content(self):
        values = connectivity.parse(self.conf.read_text())
        self.assertEqual(values, {'enabled': 'true', 'uri': URI, 'interval': '300'})
        self.assertTrue(values['uri'].startswith('http://'))          # plain http: a portal cannot redirect https
        self.assertIn('Arch', self.conf.read_text())
        self.assertEqual(connectivity.parse(connectivity.render(True)), values)
        self.assertEqual(connectivity.parse(connectivity.render(False))['enabled'], 'false')
        with self.assertRaises(ValueError):
            connectivity.render('yes')

    def test_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'c.conf'
            self.assertEqual(connectivity.status(path), {'dropin': False, 'enabled': None, 'uri': ''})
            path.write_text(connectivity.render(False))
            self.assertEqual(connectivity.status(path)['enabled'], False)
            path.write_text(self.conf.read_text())
            self.assertEqual(connectivity.status(path)['enabled'], True)

    def test_installed_once_by_the_script_never_over_a_local_edit(self):
        script = ROOT / 'iso/configure-connectivity.sh'
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(['bash', str(script), tmp], check=True, timeout=30)
            target = Path(tmp) / 'etc/NetworkManager/conf.d/92-windoesnot-connectivity.conf'
            self.assertEqual(target.read_text(), self.conf.read_text())
            target.write_text('[connectivity]\nenabled=false\n')
            subprocess.run(['bash', str(script), tmp], check=True, timeout=30)
            self.assertEqual(target.read_text(), '[connectivity]\nenabled=false\n')

    def test_fresh_installs_only(self):
        finalize = (ROOT / 'iso/finalize-install.sh').read_text()
        self.assertIn('configure-connectivity.sh', finalize)
        self.assertLess(finalize.index('configure-dns.sh'), finalize.index('configure-connectivity.sh'))
        for live in ('iso/customize-image.sh', 'iso/configure-mdns.sh', 'iso/configure-dns.sh'):
            text = (ROOT / live).read_text()
            self.assertNotIn('configure-connectivity', text, live)
            self.assertNotIn('92-windoesnot-connectivity', text, live)
        # nothing else copies the drop-in into the system
        offenders = [str(p.relative_to(ROOT)) for p in list((ROOT / 'tools').rglob('*')) + list((ROOT / 'packaging').rglob('*'))
                     if p.is_file() and '92-windoesnot-connectivity' in p.read_text(errors='ignore')]
        self.assertEqual(offenders, [])

    def test_autostart_and_packaging(self):
        reference = (ROOT / 'desktop/config/hypr/lua/reference.lua').read_text()
        self.assertIn('"windoesnot-captive-portal"', reference)
        self.assertTrue(os.access(ROOT / 'desktop/bin/windoesnot-captive-portal', os.X_OK))
        pkgbuild = (ROOT / 'packaging/PKGBUILD.in').read_text()
        self.assertIn('connectivity.py', pkgbuild)

    def test_polkit_entry_and_validation(self):
        policy = (ROOT / 'desktop/share/polkit-1/actions/org.windoesnot.system.policy').read_text()
        self.assertRegex(policy, r'action id="org\.windoesnot\.system\.connectivity-set"')
        tools = (ROOT / 'desktop/lib/windoesnot/system_tools.py').read_text()
        self.assertIn("action == 'connectivity-set'", tools)


if __name__ == '__main__':
    unittest.main()
