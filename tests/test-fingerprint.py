#!/usr/bin/env python3
"""fingerprint.py: fprintd output parsing, enrollment streaming and the PAM edits, all against fake output and fixture files."""
import importlib.util
import io
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fingerprint', ROOT / 'desktop/lib/windoesnot/fingerprint.py')
fp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fp)

SUDO = '#%PAM-1.0\nauth      include   system-auth\naccount   include   system-auth\nsession   include   system-auth\n'
HYPRLOCK = 'auth include login\n'
SDDM = ('#%PAM-1.0\nauth        include     system-login\n-auth       optional    pam_gnome_keyring.so\n'
        'account     include     system-login\npassword    include     system-login\nsession     include     system-login\n')

LIST_ONE = ('found 1 devices\nDevice at /net/reactivated/Fprint/Device/0\nUsing device /net/reactivated/Fprint/Device/0\n'
            'Fingerprints for user al on Goodix (press):\n - #0: right-index-finger\n - #1: left-thumb\n')
LIST_NONE = 'Using device /net/reactivated/Fprint/Device/0\nUser al has no fingerprints enrolled for Goodix:\n'
LIST_NODEV = 'list failed with error net.reactivated.Fprint.Error.NoSuchDevice: No devices available\n'


def runner_for(code, text, seen=None):
    def run(argv, timeout):
        if seen is not None:
            seen.append((list(argv), timeout))
        return code, text
    return run


class Fprintd(unittest.TestCase):
    def test_detect(self):
        seen = []
        self.assertEqual(fp.detect('al', runner_for(0, LIST_ONE, seen)),
                         {'reader': True, 'enrolled': ['right-index-finger', 'left-thumb']})
        self.assertEqual(seen, [(['/usr/bin/fprintd-list', 'al'], fp.LIST_TIMEOUT)])
        self.assertEqual(fp.detect('al', runner_for(0, LIST_NONE)), {'reader': True, 'enrolled': []})
        self.assertEqual(fp.detect('al', runner_for(1, LIST_NODEV)), {'reader': False, 'enrolled': []})
        self.assertEqual(fp.detect('al', runner_for(0, 'No devices available\n'))['reader'], False)
        self.assertEqual(fp.detect('al', runner_for(1, 'garbage'))['reader'], False)

    def test_detect_ignores_unknown_fingers_and_missing_tool(self):
        text = LIST_ONE + ' - #2: left-pinky\n - #3: ; rm -rf\n'
        self.assertEqual(fp.detect('al', runner_for(0, text))['enrolled'], ['right-index-finger', 'left-thumb'])

        def missing(argv, timeout):
            raise FileNotFoundError(argv[0])

        def slow(argv, timeout):
            raise subprocess.TimeoutExpired(argv, timeout)
        self.assertFalse(fp.detect('al', missing)['reader'])
        self.assertFalse(fp.detect('al', slow)['reader'])

    def test_validation(self):
        for bad in ('Al', 'a b', 'a;id', '-x', 'x' * 40):
            with self.assertRaises(ValueError):
                fp.detect(bad, runner_for(0, ''))
        with self.assertRaises(ValueError):
            fp.enroll('left-pinky', 'al')
        with self.assertRaises(ValueError):
            fp.enroll('right-index-finger; id', 'al')

    def test_delete_and_verify(self):
        seen = []
        self.assertTrue(fp.delete_all('al', runner_for(0, 'Fingerprints deleted\n', seen))['ok'])
        self.assertEqual(seen[0][0], ['/usr/bin/fprintd-delete', 'al'])
        self.assertFalse(fp.delete_all('al', runner_for(1, 'x'))['ok'])
        self.assertTrue(fp.verify(runner_for(0, 'Verify result: verify-match (done)\n'))['match'])
        self.assertFalse(fp.verify(runner_for(1, 'Verify result: verify-no-match (done)\n'))['match'])

        def slow(argv, timeout):
            raise subprocess.TimeoutExpired(argv, timeout)
        self.assertFalse(fp.verify(slow)['match'])


class FakeProc:
    def __init__(self, lines, hang=False):
        self.lines, self.hang = lines, hang
        self.terminated = False
        self.stdout = self._iter()

    def _iter(self):
        for line in self.lines:
            yield line
        while self.hang and not self.terminated:
            time.sleep(0.05)

    def poll(self):
        return 0 if self.terminated or not self.hang else None

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.terminated = True


class Enroll(unittest.TestCase):
    def run_enroll(self, lines, **kw):
        events, argvs = [], []

        def spawn(argv):
            argvs.append(argv)
            return FakeProc(lines, kw.pop('hang', False))
        final = fp.enroll('right-index-finger', 'al', events.append, spawn, **kw)
        return final, events, argvs

    def test_success(self):
        lines = ['Using device /net/reactivated/Fprint/Device/0\n', 'Enrolling right-index-finger finger.\n'] + \
                ['Enroll result: enroll-stage-passed\n'] * 4 + ['Enroll result: enroll-completed\n']
        final, events, argvs = self.run_enroll(lines)
        self.assertEqual(argvs, [['/usr/bin/fprintd-enroll', '-f', 'right-index-finger', 'al']])
        self.assertEqual([e['event'] for e in events], ['start', 'stage', 'stage', 'stage', 'stage', 'done'])
        self.assertEqual(events[4]['count'], 4)
        self.assertEqual(final, {'event': 'done', 'ok': True, 'count': 4})

    def test_retry_and_failure(self):
        final, events, _ = self.run_enroll(['Enroll result: enroll-stage-passed\n', 'Enroll result: enroll-retry-scan\n',
                                            'Enroll result: enroll-failed\n'])
        self.assertEqual([e['event'] for e in events], ['start', 'stage', 'retry', 'done'])
        self.assertEqual(final, {'event': 'done', 'ok': False, 'reason': 'enroll-failed'})
        final, _, _ = self.run_enroll(['Enroll result: enroll-data-full\n'])
        self.assertEqual(final['reason'], 'enroll-data-full')
        final, _, _ = self.run_enroll(['Enroll result: something-new\n'])
        self.assertEqual(final['reason'], 'enroll-unknown-error')

    def test_no_device_and_early_exit(self):
        final, _, _ = self.run_enroll(['list failed: NoSuchDevice: No devices available\n'])
        self.assertEqual(final['reason'], 'no-device')
        final, _, _ = self.run_enroll(['Enroll result: enroll-stage-passed\n'])
        self.assertEqual(final['reason'], 'ended')

    def test_overall_timeout_kills(self):
        started = time.monotonic()
        events, procs = [], []

        def spawn(argv):
            procs.append(FakeProc(['Enroll result: enroll-stage-passed\n'], hang=True))
            return procs[0]
        final = fp.enroll('left-thumb', 'al', events.append, spawn, timeout=1)
        self.assertEqual(final['reason'], 'timeout')
        self.assertTrue(procs[0].terminated)
        self.assertLess(time.monotonic() - started, 5)


class Pam(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.pam = self.tmp / 'pam.d'
        self.pam.mkdir()
        self.mod = self.tmp / 'security'
        self.mod.mkdir()
        (self.mod / 'pam_fprintd.so').write_bytes(b'\x7fELF')
        self.backup = self.tmp / 'backup'
        for name, text in (('sudo', SUDO), ('hyprlock', HYPRLOCK), ('sddm', SDDM)):
            (self.pam / name).write_text(text)

    def apply(self, sudo=False, lock=False, login=False, **kw):
        return fp.pam_apply({'sudo': sudo, 'lock': lock, 'login': login}, pam_dir=self.pam, module_dirs=[self.mod],
                            backup_dir=self.backup, trusted_uid=os.getuid(), **kw)

    def text(self, name):
        return (self.pam / name).read_text()

    def test_insert_first_auth_line_and_restore(self):
        self.assertEqual(self.apply(sudo=True, lock=True), {'sudo': True, 'lock': True, 'login': False})
        lines = self.text('sudo').splitlines()
        self.assertEqual(lines[0], '#%PAM-1.0')
        self.assertEqual(lines[1], fp.PAM_BEGIN)
        self.assertEqual(lines[2], fp.PAM_LINE)
        self.assertIn('sufficient', lines[2])
        self.assertNotIn('required', lines[2])
        self.assertEqual(lines[4], 'auth      include   system-auth')
        self.assertTrue(self.text('hyprlock').startswith(fp.PAM_BEGIN))
        self.assertEqual(self.text('sddm'), SDDM)
        self.assertEqual(self.apply(), {'sudo': False, 'lock': False, 'login': False})
        self.assertEqual(self.text('sudo'), SUDO)
        self.assertEqual(self.text('hyprlock'), HYPRLOCK)
        self.assertEqual((self.backup / 'sudo.orig').read_text(), SUDO)

    def test_sddm_login_goes_before_first_auth_only(self):
        self.apply(login=True)
        text = self.text('sddm')
        self.assertLess(text.index('pam_fprintd'), text.index('system-login'))
        self.assertIn('-auth       optional    pam_gnome_keyring.so', text)
        self.apply()
        self.assertEqual(self.text('sddm'), SDDM)

    def test_idempotent(self):
        self.apply(sudo=True)
        once = self.text('sudo')
        self.apply(sudo=True)
        self.assertEqual(self.text('sudo'), once)
        self.assertEqual(once.count('pam_fprintd'), 1)
        self.apply()
        self.apply()
        self.assertEqual(self.text('sudo'), SUDO)

    def test_unrecognised_file_refused_and_nothing_written(self):
        for bad in ('this is not pam\n', 'account include system-auth\n', 'auth sufficient\n', '@include common-auth\n',
                    SUDO.rstrip('\n'), SUDO + 'auth sufficient pam_fprintd.so\n', SUDO.replace('\n', '\0\n', 1)):
            (self.pam / 'sudo').write_text(bad)
            with self.assertRaises(ValueError, msg=bad):
                self.apply(sudo=True, lock=True)
            self.assertEqual(self.text('sudo'), bad)
            self.assertEqual(self.text('hyprlock'), HYPRLOCK)

    def test_hand_edited_block_not_touched(self):
        self.apply(sudo=True)
        edited = self.text('sudo').replace('max-tries=1', 'max-tries=9')
        (self.pam / 'sudo').write_text(edited)
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.text('sudo'), edited)

    def test_off_on_untouched_files_changes_nothing(self):
        self.apply()
        self.assertEqual(self.text('sudo'), SUDO)
        (self.pam / 'sddm').unlink()
        self.apply()

    def test_missing_module_refused_but_off_allowed(self):
        (self.mod / 'pam_fprintd.so').unlink()
        with self.assertRaises(ValueError):
            self.apply(sudo=True)
        self.assertEqual(self.text('sudo'), SUDO)
        self.apply()

    def test_missing_pam_file_refused_for_on(self):
        (self.pam / 'hyprlock').unlink()
        with self.assertRaises(ValueError):
            self.apply(lock=True)
        self.assertEqual(self.text('sudo'), SUDO)

    def test_wrong_owner_or_writable_refused(self):
        (self.pam / 'sudo').chmod(0o666)
        with self.assertRaises(ValueError):
            self.apply(sudo=True)
        (self.pam / 'sudo').chmod(0o644)
        with self.assertRaises(ValueError):
            fp.pam_apply({'sudo': True, 'lock': False, 'login': False}, pam_dir=self.pam, module_dirs=[self.mod],
                         backup_dir=self.backup, trusted_uid=os.getuid() + 1)

    def test_symlink_inside_dir_followed_outside_refused(self):
        (self.pam / 'sudo').unlink()
        (self.pam / 'sudo-real').write_text(SUDO)
        os.symlink('sudo-real', self.pam / 'sudo')
        self.apply(sudo=True)
        self.assertTrue((self.pam / 'sudo').is_symlink())
        self.assertIn('pam_fprintd', (self.pam / 'sudo-real').read_text())
        self.apply()
        self.assertEqual((self.pam / 'sudo-real').read_text(), SUDO)
        outside = self.tmp / 'elsewhere'
        outside.write_text(SUDO)
        (self.pam / 'sudo').unlink()
        os.symlink(outside, self.pam / 'sudo')
        with self.assertRaises(ValueError):
            self.apply(sudo=True)
        self.assertEqual(outside.read_text(), SUDO)

    def test_file_mode_preserved_and_no_temp_left(self):
        (self.pam / 'sudo').chmod(0o640)
        self.apply(sudo=True)
        self.assertEqual((self.pam / 'sudo').stat().st_mode & 0o777, 0o640)
        self.assertEqual(sorted(p.name for p in self.pam.iterdir()), ['hyprlock', 'sddm', 'sudo'])

    def test_state_reading(self):
        self.assertEqual(fp.pam_state(self.pam), {'sudo': False, 'lock': False, 'login': False})
        self.apply(login=True)
        self.assertEqual(fp.pam_state(self.pam), {'sudo': False, 'lock': False, 'login': True})
        self.assertEqual(fp.pam_state(self.tmp / 'nothing'), {'sudo': False, 'lock': False, 'login': False})


class Integration(unittest.TestCase):
    def test_helper_validates_payload(self):
        spec = importlib.util.spec_from_file_location('system_tools', ROOT / 'desktop/lib/windoesnot/system_tools.py')
        tools = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tools)
        tools.validate('fingerprint-pam-set', {'sudo': True, 'lock': False, 'login': False})
        for bad in ({}, {'sudo': True}, {'sudo': 1, 'lock': 0, 'login': 0}, {'sudo': True, 'lock': True, 'login': True, 'x': 1},
                    {'sudo': 'yes', 'lock': True, 'login': True}):
            with self.assertRaises(ValueError):
                tools.validate('fingerprint-pam-set', bad)

    def test_sddm_fingerprint_hint_option(self):
        spec = importlib.util.spec_from_file_location('system_tools', ROOT / 'desktop/lib/windoesnot/system_tools.py')
        tools = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tools)
        base = '; windoesnot-preset: cinder\n[General]\nFont="X"\n'
        on = tools.sddm_hint_text(base, True)
        self.assertEqual(on, '; windoesnot-preset: cinder\n[General]\nFingerprintHint="true"\nFont="X"\n')
        self.assertEqual(tools.sddm_hint_text(on, True), on)  # idempotent, never duplicated
        self.assertEqual(tools.sddm_hint_text(on, False), base)  # cleared again, preset marker kept
        self.assertIn('FingerprintHint', tools.sddm_hint_text('', True))
        with tempfile.TemporaryDirectory() as tmp:
            tools.SDDM_THEMES_DIR = Path(tmp)
            (Path(tmp) / 'windoesnot').mkdir()
            conf = Path(tmp) / 'windoesnot/theme.conf.user'
            conf.write_text(base)
            self.assertTrue(tools.sddm_apply_fingerprint_hint(True, 'windoesnot'))
            self.assertEqual(conf.read_text(), on)
            self.assertTrue(tools.sddm_apply_fingerprint_hint(False, 'windoesnot'))
            self.assertEqual(conf.read_text(), base)
            self.assertFalse(tools.sddm_apply_fingerprint_hint(True, 'nonsense'))
            self.assertFalse(tools.sddm_apply_fingerprint_hint(True, 'silentsddm'))  # no theme.conf.user yet

    def test_security_row(self):
        spec = importlib.util.spec_from_file_location('security_status', ROOT / 'desktop/lib/windoesnot/security_status.py')
        sec = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sec)
        with tempfile.TemporaryDirectory() as tmp:
            pam = Path(tmp) / 'etc/pam.d'
            pam.mkdir(parents=True)
            (pam / 'sudo').write_text(SUDO)
            none = lambda: {'reader': False, 'enrolled': []}
            idle = lambda: {'reader': True, 'enrolled': []}
            enrolled = lambda: {'reader': True, 'enrolled': ['left-thumb']}
            self.assertIsNone(sec.check_fingerprint(tmp, none))
            self.assertEqual(sec.check_fingerprint(tmp, idle), {'id': 'fingerprint', 'state': 'info', 'detail': 'none'})
            self.assertEqual(sec.check_fingerprint(tmp, enrolled), {'id': 'fingerprint', 'state': 'info', 'detail': 'enrolled'})
            (pam / 'sudo').write_text(fp.pam_enabled_text(SUDO))
            self.assertEqual(sec.check_fingerprint(tmp, enrolled), {'id': 'fingerprint', 'state': 'ok', 'detail': 'sudo'})
            result = sec.run_checks(tmp, tmp, tmp, 0, 'al', lambda u: 'al P x', enrolled)
            self.assertEqual(result['items'][-1]['id'], 'fingerprint')
            self.assertEqual(sec.overall([{'state': 'info'}]), 'unknown')
            self.assertEqual(sec.check_fingerprint(tmp, lambda: 1 / 0), None)


if __name__ == '__main__':
    unittest.main()
