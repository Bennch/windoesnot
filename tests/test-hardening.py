#!/usr/bin/env python3
"""hardening.py + the shipped level files + the hardening-set action: no real system touched."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'desktop/lib/windoesnot'
SHARE = ROOT / 'desktop/share/windoesnot/hardening'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, str(LIB))
    spec.loader.exec_module(module)
    return module


h = load('hardening', LIB / 'hardening.py')
st = load('system_tools', LIB / 'system_tools.py')
LEVEL_FILES = {level: h.parse_conf((SHARE / (level + '.conf')).read_text()) for level in h.LEVELS}
# Performance/gaming keys we must never set (cachyos-settings owns them).
DENY_PREFIX = ('vm.', 'net.core.rmem', 'net.core.wmem', 'kernel.sched')
DENY_EXACT = {'kernel.sysrq', 'kernel.unprivileged_userns_clone', 'user.max_user_namespaces'}
# Keys where a LOWER number is the stricter value (everything else: higher is stricter).
LOWER_IS_STRICTER = {k for v in LEVEL_FILES.values() for k in v
                     if k.endswith(('accept_redirects', 'send_redirects', 'accept_source_route'))}


class Files(unittest.TestCase):
    def test_lines_are_key_value(self):
        for level in h.LEVELS:
            for line in (SHARE / (level + '.conf')).read_text().splitlines():
                if line.strip() and not line.startswith('#'):
                    self.assertRegex(line, r'^[a-z0-9_.]+ = \d+$', level)

    def test_no_performance_keys(self):
        for level, keys in LEVEL_FILES.items():
            for key in keys:
                with self.subTest(level=level, key=key):
                    self.assertFalse(key.startswith(DENY_PREFIX) or key in DENY_EXACT)
                    self.assertTrue(KEY_OK(key))

    def test_cumulative(self):
        pairs = (('standard', 'strict'), ('strict', 'maximum'))
        for low, high in pairs:
            for key, value in LEVEL_FILES[low].items():
                with self.subTest(key=key, low=low):
                    self.assertIn(key, LEVEL_FILES[high])
                    a, b = int(value), int(LEVEL_FILES[high][key])
                    self.assertTrue(b <= a if key in LOWER_IS_STRICTER else b >= a)
        self.assertGreater(len(LEVEL_FILES['strict']), len(LEVEL_FILES['standard']))
        self.assertGreater(len(LEVEL_FILES['maximum']), len(LEVEL_FILES['strict']))

    def test_safety_rules(self):
        self.assertLessEqual(int(LEVEL_FILES['standard'].get('kernel.yama.ptrace_scope', 0)), 1)
        self.assertEqual(LEVEL_FILES['strict']['kernel.yama.ptrace_scope'], '1')
        self.assertEqual(LEVEL_FILES['maximum']['kernel.yama.ptrace_scope'], '2')
        self.assertNotIn('kernel.kexec_load_disabled', LEVEL_FILES['strict'])
        self.assertEqual(LEVEL_FILES['maximum']['kernel.kexec_load_disabled'], '1')

    def test_denylist_catches_a_bad_key(self):
        self.assertTrue('vm.swappiness'.startswith(DENY_PREFIX))


def KEY_OK(key):
    return bool(h.KEY.match(key))


class Backend(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.target = self.dir / 'etc/sysctl.d/99-windoesnot-hardening.conf'
        self.proc = self.dir / 'proc'

    def calls(self):
        log = []

        def runner(args):
            log.append(args)
            return 0, ''
        return log, runner

    def test_validator(self):
        for level in h.CHOICES:
            self.assertEqual(h.validate_level(level), level)
        for bad in ('', 'Strict', 'custom', None, 1, ['strict'], 'strict\n'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                h.validate_level(bad)
        for level in h.CHOICES:
            st.validate('hardening-set', {'level': level})
        for bad in ({}, {'level': 'x'}, {'level': 'strict', 'a': 1}, {'level': 3}, {'lvl': 'strict'}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                st.validate('hardening-set', bad)
        st.validate('hardening-status', {})
        with self.assertRaises(ValueError):
            st.validate('hardening-status', {'x': 1})

    def test_levels_listed_in_both_languages(self):
        levels = h.list_levels()
        self.assertEqual([entry['id'] for entry in levels], ['default', 'standard', 'strict', 'maximum'])
        for entry in levels:
            self.assertTrue(entry['description']['de'] and entry['description']['en'])

    def test_detect(self):
        self.assertEqual(h.detect(SHARE, self.target), 'default')
        for level in h.LEVELS:
            self.target.parent.mkdir(parents=True, exist_ok=True)
            self.target.write_text((SHARE / (level + '.conf')).read_text())
            self.assertEqual(h.detect(SHARE, self.target), level)
        # comments and spacing do not matter, a changed value does
        self.target.write_text('kernel.kptr_restrict=1\n' + (SHARE / 'standard.conf').read_text().replace('kernel.kptr_restrict = 1\n', ''))
        self.assertEqual(h.detect(SHARE, self.target), 'standard')
        self.target.write_text((SHARE / 'standard.conf').read_text().replace('kernel.kptr_restrict = 1', 'kernel.kptr_restrict = 0'))
        self.assertEqual(h.detect(SHARE, self.target), 'custom')
        self.target.write_text('this is not sysctl\n')
        self.assertEqual(h.detect(SHARE, self.target), 'custom')

    def test_status_reads_runtime(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_text((SHARE / 'standard.conf').read_text())
        for key, value in LEVEL_FILES['standard'].items():
            path = self.proc / key.replace('.', '/')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value + '\n')
        status = h.status(SHARE, self.target, self.proc)
        self.assertEqual((status['level'], status['active'], status['matching']), ('standard', True, len(LEVEL_FILES['standard'])))
        (self.proc / 'kernel/kptr_restrict').write_text('2\n')
        (self.proc / 'kernel/dmesg_restrict').unlink()
        status = h.status(SHARE, self.target, self.proc)
        self.assertFalse(status['active'])
        self.assertEqual(status['mismatched'], ['kernel.kptr_restrict'])
        self.assertEqual(status['missing'], ['kernel.dmesg_restrict'])
        self.assertIsNone(h.runtime_value('../etc/passwd', self.proc))

    def test_apply_writes_atomically_and_idempotently(self):
        log, runner = self.calls()
        writes = []

        def writer(path, text):
            writes.append(path)
            h.atomic_write(path, text)
        result = h.apply_level('strict', SHARE, self.target, runner, writer)
        self.assertEqual(self.target.read_text(), (SHARE / 'strict.conf').read_text())
        self.assertEqual(oct(self.target.stat().st_mode & 0o777), '0o644')
        self.assertEqual(log, [['/usr/bin/sysctl', '--system']])
        self.assertFalse(result['reboot'])
        self.assertEqual([p.name for p in self.target.parent.iterdir()], [self.target.name])  # no temp leftovers
        h.apply_level('strict', SHARE, self.target, runner, writer)
        self.assertEqual(len(writes), 1)  # same content: no second write
        self.assertEqual(len(log), 2)  # but reloaded
        self.assertTrue(h.apply_level('standard', SHARE, self.target, runner, writer)['reboot'])  # relaxing
        self.assertFalse(h.apply_level('maximum', SHARE, self.target, runner, writer)['reboot'])
        self.assertEqual(h.detect(SHARE, self.target), 'maximum')

    def test_apply_default_removes_and_reloads(self):
        log, runner = self.calls()
        h.apply_level('default', SHARE, self.target, runner)  # absent: fine
        h.apply_level('standard', SHARE, self.target, runner)
        result = h.apply_level('default', SHARE, self.target, runner)
        self.assertFalse(self.target.exists())
        self.assertTrue(result['reboot'])
        self.assertEqual(log[-1], ['/usr/bin/sysctl', '--system'])

    def test_apply_failures(self):
        with self.assertRaises(ValueError):
            h.apply_level('../x', SHARE, self.target, lambda a: (0, ''))
        self.assertFalse(self.target.exists())
        with self.assertRaises(RuntimeError):
            h.apply_level('standard', SHARE, self.target, lambda a: (2, 'boom'))
        # one missing key (sysctl exit 1) is tolerated and reported
        result = h.apply_level('standard', SHARE, self.target, lambda a: (1, 'unknown key'))
        self.assertEqual(result['warnings'], 'unknown key')

    def test_policy_and_packaging(self):
        policy = (ROOT / 'desktop/share/polkit-1/actions/org.windoesnot.system.policy').read_text()
        self.assertIn('org.windoesnot.system.hardening-set', policy)
        build = (ROOT / 'packaging/PKGBUILD.in').read_text()
        for name in ('hardening.py', 'standard.conf', 'strict.conf', 'maximum.conf'):
            self.assertIn(name, build)


if __name__ == '__main__':
    unittest.main()
