#!/usr/bin/env python3
"""Secure Boot backend: status/plan branches, step argv, refusals, key safety, signing list, snapshot guard. No real system."""
import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import secureboot as sb
import sdboot_snapshots as snap

GUID = '8ec4b2c3-dc7f-4362-b2a2-3a0d1f6c9b01'
STATUS_JSON = json.dumps({'installed': True, 'guid': GUID, 'setup_mode': False, 'secure_boot': True, 'vendor_keys': ['microsoft']})
VERIFY_JSON = json.dumps([{'file_name': '/boot/vmlinuz-linux-cachyos', 'is_signed': True}])
VERIFY_TEXT = '✓ /boot/vmlinuz-linux-cachyos is signed\n✗ /boot/EFI/BOOT/BOOTX64.EFI is not signed\n'


def make_root(tmp, uefi=True, secure=0, setup=0, loader='systemd-boot', keys=None, enrolled=False, windows=False, restore=True):
    root = Path(tmp)
    if uefi:
        efivars = root / 'sys/firmware/efi/efivars'
        efivars.mkdir(parents=True)
        (efivars / 'SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c').write_bytes(b'\x06\0\0\0' + bytes([secure]))
        (efivars / 'SetupMode-8be4df61-93ca-11d2-aa0d-00e098032b8c').write_bytes(b'\x06\0\0\0' + bytes([setup]))
        db = b'\x27\0\0\0' + b'x' * 20 + (uuid.UUID(GUID).bytes_le if enrolled else b'o' * 16)
        (efivars / 'db-d719b2cb-3d3a-4596-a3bc-dad00e67656f').write_bytes(db)
    boot = root / 'boot'
    boot.mkdir(parents=True)
    (root / 'var/lib/windoesnot').mkdir(parents=True)
    (root / 'var/lib/windoesnot/installation.json').write_text(json.dumps({'bootloader': loader}))
    for name in ('EFI/systemd/systemd-bootx64.efi', 'EFI/BOOT/BOOTX64.EFI', 'vmlinuz-linux-cachyos', 'vmlinuz-linux-cachyos-lts',
                 'EFI/Linux/cachyos-recovery.efi', 'vmlinuz-linux-cachyos.old'):
        (boot / name).parent.mkdir(parents=True, exist_ok=True)
        (boot / name).write_bytes(b'bin')
    if restore:
        (boot / 'windoesnot-restore/6.12-abc').mkdir(parents=True)
        (boot / 'windoesnot-restore/6.12-abc/vmlinuz').write_bytes(b'bin')
        (boot / 'windoesnot-restore/6.12-abc/initramfs.img').write_bytes(b'ini')
    if windows:
        (boot / 'EFI/Microsoft').mkdir(parents=True)
    if keys:
        base = root / keys
        (base / 'keys/PK').mkdir(parents=True)
        (base / 'keys/PK/PK.key').write_text('k')
        (base / 'GUID').write_text(GUID)
    return root


class Fake:
    """Records argv; answers sbctl status/verify from the given texts."""
    def __init__(self, status=STATUS_JSON, verify=VERIFY_JSON, missing=False, fail=()):
        self.calls, self.status, self.verify, self.missing, self.fail = [], status, verify, missing, fail

    def __call__(self, argv, timeout=20):
        self.calls.append(list(argv))
        assert isinstance(timeout, int) and timeout > 0
        if self.missing:
            return 127, ''
        if argv[1:3] == ['status', '--json']:
            return 0, self.status
        if argv[1] == 'verify':
            return (0, self.verify) if '--json' in argv or not self.verify.startswith('[') else (1, VERIFY_TEXT)
        if any(f in ' '.join(argv) for f in self.fail):
            return 1, ''
        return 0, ''

    def mutating(self):
        return [c for c in self.calls if c[1] not in ('status', 'verify', '--version')]


class StatusTests(unittest.TestCase):
    def state(self, **kw):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        runner = kw.pop('runner', None) or Fake()
        return sb.status(make_root(tmp.name, **kw), runner), runner

    def test_efivars_skip_attribute_prefix(self):
        state, _ = self.state(secure=1, setup=0)
        self.assertIs(state['secure_boot'], True); self.assertIs(state['setup_mode'], False)
        state, _ = self.state(secure=0, setup=1)
        self.assertIs(state['secure_boot'], False); self.assertIs(state['setup_mode'], True)

    def test_keys_owner_and_enrolment(self):
        state, _ = self.state(keys='var/lib/sbctl', enrolled=True)
        self.assertTrue(state['keys_present']); self.assertEqual(state['keys_owner'], 'other'); self.assertIs(state['enrolled'], True)
        state, _ = self.state(keys='usr/share/secureboot')
        self.assertEqual(state['keys_owner'], 'cachyos-secureboot'); self.assertIs(state['enrolled'], False)
        state, _ = self.state(runner=Fake(status='{}'))
        self.assertEqual(state['keys_owner'], '')

    def test_marker_means_ours(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp, keys='var/lib/sbctl')
            (root / sb.MARKER).write_text('{}')
            self.assertEqual(sb.status(root, Fake())['keys_owner'], 'windoesnot')

    def test_missing_sbctl_and_garbage_output(self):
        state, _ = self.state(runner=Fake(missing=True))
        self.assertFalse(state['sbctl_installed'])
        state, _ = self.state(runner=Fake(status='not json', verify='???'), keys='var/lib/sbctl')
        self.assertEqual(state['verified'], {})
        self.assertEqual(sb.parse_sbctl_status('[]')['installed'], None)

    def test_verify_parsing_json_and_text(self):
        self.assertEqual(sb.parse_files(VERIFY_JSON), {'/boot/vmlinuz-linux-cachyos': True})
        self.assertEqual(sb.parse_files(VERIFY_TEXT), {'/boot/vmlinuz-linux-cachyos': True, '/boot/EFI/BOOT/BOOTX64.EFI': False})
        self.assertEqual(sb.parse_files('[{"x": 1}]'), {})

    def test_bootloader_detection(self):
        for name in ('grub', 'refind', 'limine'):
            state, _ = self.state(loader=name)
            self.assertEqual(state['bootloader'], name)
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            (root / sb.INSTALLATION).unlink()
            (root / 'boot/loader/entries').mkdir(parents=True)
            self.assertEqual(sb.bootloader_name(root), 'systemd-boot')

    def test_windows_flag(self):
        self.assertTrue(self.state(windows=True)[0]['windows']); self.assertFalse(self.state()[0]['windows'])


class SigningListTests(unittest.TestCase):
    def test_list_has_everything_in_order_and_restore_copies_unregistered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            files = sb.signing_files(root)
            rel = [(Path(f['path']).relative_to(root / 'boot').as_posix(), f['kind'], f['save']) for f in files]
            self.assertEqual(rel, [
                ('EFI/systemd/systemd-bootx64.efi', 'bootloader', True), ('EFI/BOOT/BOOTX64.EFI', 'bootloader', True),
                ('vmlinuz-linux-cachyos', 'kernel', True), ('vmlinuz-linux-cachyos-lts', 'kernel', True),
                ('EFI/Linux/cachyos-recovery.efi', 'recovery', True),
                ('windoesnot-restore/6.12-abc/vmlinuz', 'restore-point', False)])   # '.old' is not a kernel of ours

    def test_missing_files_and_symlinks_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp, restore=False)
            (root / 'boot/EFI/Linux/cachyos-recovery.efi').unlink()
            (root / 'boot/vmlinuz-linux-cachyos-lts').unlink()
            (root / 'boot/vmlinuz-linux-cachyos-lts').symlink_to('/etc/passwd')
            kinds = [f['kind'] for f in sb.signing_files(root)]
            self.assertEqual(kinds, ['bootloader', 'bootloader', 'kernel'])


class PlanTests(unittest.TestCase):
    def plan(self, runner=None, anchor='enroll-firmware', **kw):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        state = sb.status(make_root(tmp.name, **kw), runner or Fake())
        state['anchor'] = anchor
        return sb.plan(state)

    def step(self, plan, name):
        return next(s for s in plan['steps'] if s['id'] == name)

    def test_not_uefi(self):
        plan = self.plan(uefi=False)
        self.assertEqual(plan['blocked'], 'no-uefi'); self.assertFalse(plan['supported'])
        self.assertTrue(all(s['blocked'] == 'no-uefi' for s in plan['steps']))

    def test_other_loaders_not_supported_yet(self):
        for name in ('grub', 'refind', 'limine'):
            self.assertEqual(self.plan(loader=name)['blocked'], 'unsupported-loader:' + name)

    def test_no_sbctl(self):
        self.assertEqual(self.plan(runner=Fake(missing=True))['blocked'], 'no-sbctl')

    def test_fresh_system_creates_keys_first_and_enrol_waits_for_keys(self):
        plan = self.plan(Fake(status='{}'), secure=0, setup=1)
        self.assertEqual(plan['next'], 'create-keys'); self.assertEqual(plan['blocked'], '')
        self.assertEqual(self.step(plan, 'enroll-keys')['blocked'], 'no-keys')
        self.assertEqual(self.step(plan, 'sign-all')['blocked'], 'no-keys')
        self.assertEqual(self.step(plan, 'create-keys')['argv'], ['/usr/bin/sbctl', 'create-keys'])

    def test_not_in_setup_mode_blocks_only_enrolment(self):
        plan = self.plan(Fake(status=json.dumps({'installed': True})), secure=0, setup=0, keys='var/lib/sbctl')
        self.assertEqual(plan['next'], 'enroll-keys')
        self.assertEqual(self.step(plan, 'enroll-keys')['blocked'], 'not-setup-mode')
        self.assertEqual(self.step(plan, 'sign-all')['blocked'], '')

    def test_enrol_argv_keeps_microsoft(self):
        plan = self.plan(secure=0, setup=1, keys='var/lib/sbctl')
        self.assertEqual(self.step(plan, 'enroll-keys')['argv'], ['/usr/bin/sbctl', 'enroll-keys', '--microsoft'])
        self.assertEqual(self.step(plan, 'enroll-keys')['blocked'], '')
        state = {'uefi': True, 'bootloader': 'systemd-boot', 'sbctl_installed': True, 'keys_present': True, 'setup_mode': True}
        self.assertEqual(sb.plan(state, keep_microsoft=False)['steps'][1]['argv'], ['/usr/bin/sbctl', 'enroll-keys'])

    def test_existing_foreign_keys_reused_not_recreated(self):
        plan = self.plan(secure=1, setup=0, keys='usr/share/secureboot', enrolled=True)
        self.assertTrue(self.step(plan, 'create-keys')['done']); self.assertTrue(self.step(plan, 'enroll-keys')['done'])
        self.assertIn('foreign-keys-reused', plan['notes'])
        self.assertEqual(plan['next'], 'sign-all')

    def test_ready_and_already_done(self):
        verify = json.dumps([{'file_name': f, 'is_signed': True} for f in (
            '/boot/EFI/systemd/systemd-bootx64.efi', '/boot/EFI/BOOT/BOOTX64.EFI', '/boot/vmlinuz-linux-cachyos',
            '/boot/vmlinuz-linux-cachyos-lts', '/boot/EFI/Linux/cachyos-recovery.efi')])
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp, secure=1, setup=0, keys='var/lib/sbctl', enrolled=True)
            # file names in the fixture live under tmp, so rewrite the recorded verify output to them
            verify = json.dumps([{'file_name': str(root / 'boot' / n), 'is_signed': True} for n in (
                'EFI/systemd/systemd-bootx64.efi', 'EFI/BOOT/BOOTX64.EFI', 'vmlinuz-linux-cachyos', 'vmlinuz-linux-cachyos-lts',
                'EFI/Linux/cachyos-recovery.efi')])
            plan = sb.plan(sb.status(root, Fake(verify=verify)))
            self.assertTrue(plan['complete']); self.assertEqual(plan['next'], '')
            self.assertFalse(self.step(plan, 'verify')['done'])

    def test_unsigned_file_keeps_sign_step_open(self):
        plan = self.plan(Fake(verify=VERIFY_TEXT), secure=1, setup=0, keys='var/lib/sbctl', enrolled=True)
        self.assertEqual(plan['next'], 'sign-all'); self.assertFalse(plan['complete'])

    def test_mok_anchor_is_reserved(self):
        plan = self.plan(anchor='enroll-mok', secure=0, setup=1, keys='var/lib/sbctl')
        self.assertEqual(plan['anchor'], 'enroll-mok')
        self.assertEqual(self.step(plan, 'enroll-keys')['blocked'], 'anchor-not-implemented')
        self.assertEqual(self.step(plan, 'sign-all')['blocked'], '')   # signing does not depend on the anchor
        self.assertEqual(self.plan(anchor='bogus')['anchor'], 'enroll-firmware')


class RunStepTests(unittest.TestCase):
    def root(self, **kw):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        return make_root(tmp.name, **kw)

    def test_unknown_step_refused(self):
        with self.assertRaises(ValueError):
            sb.run_step('wipe-keys', self.root(), Fake())

    def test_refusals_run_nothing(self):
        for kw, step in ((dict(uefi=False), 'create-keys'), (dict(loader='grub'), 'create-keys'),
                         (dict(secure=0, setup=1), 'enroll-keys'), (dict(secure=0, setup=1), 'sign-all'),
                         (dict(secure=0, setup=0, keys='var/lib/sbctl'), 'enroll-keys')):
            runner = Fake(status='{}')
            with self.assertRaises(ValueError, msg=(kw, step)):
                sb.run_step(step, self.root(**kw), runner)
            self.assertEqual(runner.mutating(), [])

    def test_create_keys_runs_and_marks_ownership(self):
        root, runner = self.root(secure=0, setup=1), Fake(status='{}')
        result = sb.run_step('create-keys', root, runner, now=5)
        self.assertEqual(runner.mutating(), [['/usr/bin/sbctl', 'create-keys']])
        self.assertEqual(json.loads((root / sb.MARKER).read_text())['created_by'], 'windoesnot'); self.assertFalse(result['reboot'])

    def test_existing_keys_never_overwritten(self):
        for where in ('var/lib/sbctl', 'usr/share/secureboot'):
            root, runner = self.root(keys=where), Fake()
            with self.assertRaises(ValueError):
                sb.run_step('create-keys', root, runner)
            self.assertEqual(runner.mutating(), []); self.assertFalse((root / sb.MARKER).exists())

    def test_enrol_argv_and_reboot(self):
        root, runner = self.root(secure=0, setup=1, keys='var/lib/sbctl'), Fake()
        result = sb.run_step('enroll-keys', root, runner)
        self.assertEqual(runner.mutating(), [['/usr/bin/sbctl', 'enroll-keys', '--microsoft']]); self.assertTrue(result['reboot'])

    def test_already_enrolled_refused(self):
        root, runner = self.root(secure=1, setup=0, keys='var/lib/sbctl', enrolled=True), Fake()
        with self.assertRaises(ValueError):
            sb.run_step('enroll-keys', root, runner)

    def test_sign_all_argv_includes_restore_copies_without_save(self):
        root, runner = self.root(secure=0, setup=0, keys='var/lib/sbctl', enrolled=True), Fake()
        sb.run_step('sign-all', root, runner)
        b = str(root / 'boot')
        self.assertEqual(runner.mutating(), [
            ['/usr/bin/sbctl', 'sign', '-s', b + '/EFI/systemd/systemd-bootx64.efi'], ['/usr/bin/sbctl', 'sign', '-s', b + '/EFI/BOOT/BOOTX64.EFI'],
            ['/usr/bin/sbctl', 'sign', '-s', b + '/vmlinuz-linux-cachyos'], ['/usr/bin/sbctl', 'sign', '-s', b + '/vmlinuz-linux-cachyos-lts'],
            ['/usr/bin/sbctl', 'sign', '-s', b + '/EFI/Linux/cachyos-recovery.efi'],
            ['/usr/bin/sbctl', 'sign', b + '/windoesnot-restore/6.12-abc/vmlinuz']])

    def test_sign_failure_reported_after_trying_all(self):
        root, runner = self.root(secure=0, setup=0, keys='var/lib/sbctl', enrolled=True), Fake(fail=('BOOTX64',))
        with self.assertRaises(RuntimeError) as caught:
            sb.run_step('sign-all', root, runner)
        self.assertIn('BOOTX64', str(caught.exception)); self.assertEqual(len(runner.mutating()), 6)

    def test_verify_is_read_only(self):
        root, runner = self.root(keys='var/lib/sbctl'), Fake(verify=VERIFY_TEXT)
        result = sb.run_step('verify', root, runner)
        self.assertEqual(runner.mutating(), []); self.assertFalse(result['ok'])

    def test_every_call_has_a_timeout_and_no_shell(self):
        import inspect
        source = inspect.getsource(sb)
        self.assertNotIn('shell=True', source); self.assertIn('timeout=timeout', source)


class SnapshotGuardTests(unittest.TestCase):
    def test_guard_inactive_without_secure_boot_or_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(sb.restore_signing_active(make_root(tmp, secure=0, keys='var/lib/sbctl'), Fake()))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(sb.restore_signing_active(make_root(tmp, secure=1), Fake()))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(sb.restore_signing_active(make_root(tmp, uefi=False), Fake()))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(sb.restore_signing_active(make_root(tmp, secure=1, keys='var/lib/sbctl'), Fake(missing=True)))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(sb.restore_signing_active(make_root(tmp, secure=1, keys='var/lib/sbctl'), Fake()))

    def test_copy_store_signs_only_with_a_signer(self):
        for signer_given in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                esp = Path(tmp) / 'esp'; esp.mkdir()
                (esp / 'k').write_bytes(b'kernel'); (esp / 'i').write_bytes(b'initrd')
                signed = []
                name = snap.copy_store(esp, esp / 'k', esp / 'i', '6.12', (lambda p: signed.append(p.name) or True) if signer_given else None)
                self.assertTrue((esp / snap.STORE / name / 'vmlinuz').is_file())
                self.assertEqual(signed, ['vmlinuz'] if signer_given else [])

    def test_failed_signing_keeps_the_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            esp = Path(tmp); (esp / 'k').write_bytes(b'k'); (esp / 'i').write_bytes(b'i')
            name = snap.copy_store(esp, esp / 'k', esp / 'i', '6.12', lambda p: False)
            self.assertTrue((esp / snap.STORE / name / 'vmlinuz').is_file())

    def test_default_signer_is_none_on_this_machine_state(self):
        # Not UEFI / Secure Boot off here: the real guard must not return a signer.
        if not Path('/sys/firmware/efi').exists():
            self.assertIsNone(snap.secure_boot_signer())


class IntegrationTests(unittest.TestCase):
    def test_security_status_rows(self):
        import security_status as sec
        for kw, detail, state in ((dict(secure=0), 'off', 'info'), (dict(secure=1), 'on-foreign', 'warn'),
                                  (dict(secure=1, keys='var/lib/sbctl', enrolled=True), 'on-managed', 'ok'),
                                  (dict(secure=1, keys='var/lib/sbctl', enrolled=False), 'on-foreign', 'warn'),
                                  (dict(secure=0, setup=1), 'setup', 'warn')):
            with tempfile.TemporaryDirectory() as tmp:
                root = make_root(tmp, **kw)
                row = sec.refine_secure_boot(sec.check_secure_boot(root), root)
                self.assertEqual((row['detail'], row['state']), (detail, state), kw)
        with tempfile.TemporaryDirectory() as tmp:
            row = sec.check_secure_boot(tmp)
            self.assertEqual(sec.refine_secure_boot(row, tmp), row)   # no UEFI: unchanged

    def test_system_tools_payloads_are_fixed(self):
        import system_tools as st
        for step in ('create-keys', 'enroll-keys', 'sign-all', 'verify'):
            st.validate('secureboot-step', {'step': step})
        for bad in ({}, {'step': 'wipe'}, {'step': 'sign-all', 'x': 1}, {'step': ['verify']}):
            with self.assertRaises(ValueError):
                st.validate('secureboot-step', bad)
        st.validate('secureboot-status', {})
        with self.assertRaises(ValueError):
            st.validate('secureboot-status', {'a': 1})

    def test_nothing_runs_on_import_or_status_is_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = Fake()
            sb.plan(sb.status(make_root(tmp, secure=1, keys='var/lib/sbctl'), runner))
            self.assertEqual(runner.mutating(), [])


if __name__ == '__main__':
    unittest.main()
