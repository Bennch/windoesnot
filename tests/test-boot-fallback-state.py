#!/usr/bin/env python3
"""Boot fallback state machine: enable/disable, opt-out, N counting, armed/disarmed transitions, escalation, refresh, installer."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot_fallback_fixtures as fx  # noqa: E402
bf = fx.bf


class Case(unittest.TestCase):
    loader = 'limine'

    def setUp(self):
        self.handle, self.root = fx.make_root(self.loader, health_enabled=True)
        self.addCleanup(self.handle.cleanup)
        self.systemctl = fx.Systemctl()
        self._original = bf.systemctl
        bf.systemctl = self.systemctl
        self.addCleanup(setattr, bf, 'systemctl', self._original)
        self.config = bf.config_path(self.root, self.loader)
        self.pristine = self.config.read_text()
        self.counter = 0

    def start(self, **keywords):
        self.counter += 1
        return bf.boot_start(self.root, boot_id='boot-%d' % self.counter, secure_boot=False, cmdline='quiet', **keywords)

    def enable(self):
        return bf.enable(self.root, secure_boot=False, require_health_enabled=True)

    def state(self):
        return bf.load_state(self.root)

    def armed_text(self, kind):
        return {('limine', 'lts'): fx.LIMINE_ARMED_LTS, ('limine', 'recovery'): fx.LIMINE_ARMED_RECOVERY,
                ('refind', 'lts'): fx.REFIND_ARMED_LTS, ('refind', 'recovery'): fx.REFIND_ARMED_RECOVERY}[(self.loader, kind)]


class Common:
    def test_enable_disable_idempotent(self):
        self.assertEqual(self.enable(), {'loader': self.loader, 'target': 'lts'})
        self.assertEqual(self.systemctl.calls[-1], ('enable',) + bf.UNITS)
        first = (self.root / bf.STATE).read_text()
        self.enable()
        self.assertEqual((self.root / bf.STATE).read_text(), first)
        self.assertEqual(self.config.read_text(), self.pristine)         # enabling never touches the loader configuration
        bf.disable(self.root)
        self.assertFalse((self.root / bf.STATE).exists())
        self.assertEqual(self.systemctl.calls[-1], ('disable',) + bf.UNITS)

    def test_enable_failure_leaves_nothing_behind(self):
        bf.systemctl = fx.Systemctl(1)
        with self.assertRaises(bf.Refusal) as caught:
            self.enable()
        self.assertEqual(caught.exception.code, 'units')
        self.assertFalse((self.root / bf.STATE).exists())

    def test_disable_keeps_armed_state_and_units_when_restore_write_fails(self):
        self.enable()
        for _ in range(3):
            self.start()
        before = self.state()
        original = bf.atomic_write

        def broken(path, text, backup_dir=None):
            if Path(path) == self.config:
                raise OSError('read-only boot volume')
            return original(path, text, backup_dir)

        bf.atomic_write = broken
        self.addCleanup(setattr, bf, 'atomic_write', original)
        with self.assertRaises(bf.Refusal) as caught:
            bf.disable(self.root)
        self.assertEqual(caught.exception.code, 'write-failed')
        self.assertEqual(self.config.read_text(), self.armed_text('lts'))
        self.assertEqual(self.state(), before)
        self.assertEqual(self.systemctl.calls, [('enable',) + bf.UNITS])

    def test_missing_boot_files_are_not_selected(self):
        lts_initrd = self.root / 'boot/initramfs-linux-cachyos-lts.img'
        lts_initrd.unlink()
        self.assertEqual(bf.plan(self.root, secure_boot=False)['target'], 'recovery')
        lts_initrd.write_bytes(b'boot image')
        (self.root / 'boot' / bf.LTS_KERNEL).unlink()
        self.assertEqual(bf.plan(self.root, secure_boot=False)['target'], 'recovery')
        (self.root / 'boot/EFI/Linux' / bf.RECOVERY_UKI).unlink()
        with self.assertRaises(bf.Refusal) as caught:
            bf.plan(self.root, secure_boot=False)
        self.assertEqual(caught.exception.code, 'no-fallback-entry')
        self.assertEqual(self.config.read_text(), self.pristine)

    def test_unverifiable_boot_volume_keeps_current_default(self):
        if self.loader == 'limine':
            self.config.write_text(self.pristine.replace('boot():/vmlinuz-linux-cachyos-lts',
                                                         'other():/vmlinuz-linux-cachyos-lts'))
        else:
            menu = self.config.with_name('windoesnot-linux.conf')
            menu.write_text(menu.read_text().replace('    loader /vmlinuz-linux-cachyos-lts',
                                                    '    volume OtherDisk\n    loader /vmlinuz-linux-cachyos-lts'))
        current_default = self.config.read_text()
        (self.root / 'boot/EFI/Linux' / bf.RECOVERY_UKI).unlink()
        with self.assertRaises(bf.Refusal) as caught:
            self.enable()
        self.assertEqual(caught.exception.code, 'no-fallback-entry')
        self.assertEqual(self.config.read_text(), current_default)
        self.assertFalse((self.root / bf.STATE).exists())

    def test_nothing_without_state_file(self):
        self.assertEqual(self.start(), {'action': 'not-enabled'})
        self.assertEqual(bf.bless(self.root), {'action': 'not-enabled'})
        self.assertEqual(bf.refresh(self.root), {'action': 'idle'})
        self.assertEqual(self.config.read_text(), self.pristine)

    def test_counts_to_n_then_arms_for_the_next_boot(self):
        self.enable()
        self.assertEqual(self.start(), {'action': 'counted', 'count': 1})
        self.assertEqual(self.start(), {'action': 'counted', 'count': 2})
        self.assertEqual(self.config.read_text(), self.pristine)         # still nothing written to the ESP
        self.assertEqual(self.start(), {'action': 'armed', 'count': 3})
        self.assertEqual(self.config.read_text(), self.armed_text('lts'))
        self.assertTrue(self.state()['armed'])
        self.assertEqual((self.root / bf.BACKUP_DIR / self.config.name).with_name(self.config.name + '.pre-arm').read_text(), self.pristine)

    def test_boot_start_twice_in_one_boot_counts_once(self):
        self.enable()
        self.assertEqual(bf.boot_start(self.root, boot_id='same', secure_boot=False, cmdline='')['action'], 'counted')
        self.assertEqual(bf.boot_start(self.root, boot_id='same', secure_boot=False, cmdline='')['action'], 'already-counted')
        self.assertEqual(self.state()['count'], 1)

    def test_bless_resets_count_and_restores_default(self):
        self.enable()
        self.start(); self.start()
        bf.bless(self.root)
        self.assertEqual(self.state()['count'], 0)
        self.start(); self.start(); self.start()                          # armed again after three new unblessed boots
        self.assertEqual(self.config.read_text(), self.armed_text('lts'))
        bf.bless(self.root)                                                # slow login on the third boot still blesses
        self.assertEqual(self.config.read_text(), self.pristine)
        self.assertEqual((self.state()['armed'], self.state()['count']), (False, 0))

    def test_fallback_boot_disarms_and_restarts_counting(self):
        self.enable()
        for _ in range(3):
            self.start()
        self.assertEqual(self.start(), {'action': 'fallback-boot', 'count': 1})   # the boot after arming
        self.assertEqual(self.config.read_text(), self.pristine)
        self.assertTrue(self.state()['escalate'])                          # LTS was tried
        self.start(); self.assertEqual(self.start()['action'], 'armed')
        self.assertEqual(self.config.read_text(), self.armed_text('recovery'))   # second round escalates to the recovery image
        bf.bless(self.root)
        self.assertFalse(self.state()['escalate'])
        for _ in range(3):
            self.start()
        self.assertEqual(self.config.read_text(), self.armed_text('lts'))  # after a blessing the chain starts at LTS again

    def test_loop_of_failing_boots_keeps_the_machine_reachable(self):
        self.enable()
        seen = []
        for _ in range(12):
            seen.append(self.start()['action'])
            self.assertIn(self.config.read_text(), (self.pristine, self.armed_text('lts'), self.armed_text('recovery')))
        self.assertEqual((seen.count('armed'), seen.count('fallback-boot')), (4, 3))   # a cycle is three boots: two plain, one fallback

    def test_opt_out_wins_everywhere(self):
        self.enable()
        for _ in range(3):
            self.start()
        (self.root / bf.OPT_OUT).parent.mkdir(parents=True, exist_ok=True)
        (self.root / bf.OPT_OUT).write_text('')
        self.assertEqual(self.start(), {'action': 'opt-out'})
        self.assertEqual(self.config.read_text(), self.pristine)         # an armed default is taken back
        self.assertFalse(self.state()['armed'])
        before = self.state()
        self.start(); self.start(); self.start()
        self.assertEqual(self.state(), before)                            # and nothing is counted any more
        with self.assertRaises(bf.Refusal) as caught:
            self.enable()
        self.assertEqual(caught.exception.code, 'opt-out')
        self.assertEqual(bf.status(self.root, secure_boot=False)['reason'], 'opt-out')

    def test_refresh_follows_menu_changes_while_armed(self):
        self.enable()
        for _ in range(3):
            self.start()
        self.assertEqual(bf.refresh(self.root, secure_boot=False), {'action': 'rearmed'})
        self.assertEqual(self.config.read_text(), self.armed_text('lts'))
        self.assertEqual(bf.refresh(self.root, secure_boot=False), {'action': 'rearmed'})
        self.assertEqual(self.config.read_text(), self.armed_text('lts'))     # idempotent

    def test_refresh_disarms_when_the_fallback_vanished(self):
        self.enable()
        for _ in range(3):
            self.start()
        self.remove_lts()
        result = bf.refresh(self.root, secure_boot=False)
        # the LTS entry is gone, the recovery image is still there: it takes over, nothing dangling
        self.assertEqual(result, {'action': 'rearmed'})
        self.assertEqual(self.state()['armed_target'], 'recovery')
        self.assertEqual(self.config.read_text().count(bf.MARKER), 1)
        self.remove_recovery()
        self.assertEqual(bf.refresh(self.root, secure_boot=False)['action'], 'disarmed:no-fallback-entry')
        self.assertFalse(self.state()['armed'])

    def test_foreign_edit_while_armed_is_not_overwritten(self):
        self.enable()
        for _ in range(3):
            self.start()
        edited = self.pristine                                              # limine-update / the user rewrote the file
        self.config.write_text(edited)
        self.assertEqual(bf.bless(self.root), {'action': 'blessed'})
        self.assertEqual(self.config.read_text(), edited)
        self.assertEqual(self.state()['error'], 'external-default')

    def test_live_session_and_snapshot_boots_do_nothing(self):
        self.enable()
        self.assertEqual(bf.boot_start(self.root, boot_id='a', secure_boot=False, cmdline='root=x rootflags=subvol=@/.snapshots/3/snapshot')['action'], 'skipped')
        (self.root / bf.LIVE_MARKER).parent.mkdir(parents=True, exist_ok=True)
        (self.root / bf.LIVE_MARKER).write_text('')
        self.assertEqual(self.start()['action'], 'skipped')
        self.assertEqual(self.state()['count'], 0)

    def test_unwritable_loader_config_is_reported_not_raised(self):
        self.enable()
        original = bf.atomic_write
        def broken(path, text, backup_dir=None):
            if Path(path).name == self.config.name:
                raise OSError('read-only file system')
            return original(path, text, backup_dir)
        bf.atomic_write = broken
        self.addCleanup(setattr, bf, 'atomic_write', original)
        for _ in range(3):
            try:
                self.start()
            except OSError:
                self.fail('boot-start must not raise')
        self.assertEqual(self.state()['error'], 'write-failed')
        self.assertEqual(self.config.read_text(), self.pristine)

    def test_status(self):
        self.assertEqual(bf.status(self.root, secure_boot=False)['enabled'], False)
        self.enable()
        report = bf.status(self.root, secure_boot=False)
        self.assertEqual((report['loader'], report['enabled'], report['supported'], report['limit'], report['armed']),
                         (self.loader, True, True, 3, False))

    def test_installer_configure(self):
        self.assertEqual(bf.configure(self.loader, 'efi', self.root), [str(self.root / bf.STATE)])
        self.assertEqual(bf.configure(self.loader, 'efi', self.root), [])      # already configured: nothing again
        self.assertEqual(bf.configure(self.loader, 'bios', self.root), [])
        self.assertEqual(bf.configure('grub', 'efi', self.root), [])
        self.assertEqual(bf.configure('systemd-boot', 'efi', self.root), [])
        self.assertEqual(self.config.read_text(), self.pristine)

    def test_unknown_layout_does_nothing_and_says_why(self):
        self.config.write_text('# empty\n')
        with self.assertRaises(bf.Refusal) as caught:
            self.enable()
        self.assertEqual(caught.exception.code, 'unknown-layout')
        self.assertEqual(bf.configure(self.loader, 'efi', self.root), [])
        self.assertFalse((self.root / bf.STATE).exists())
        self.assertEqual(bf.status(self.root, secure_boot=False)['reason'], 'unknown-layout')

    def test_no_health_service_no_fallback(self):
        (self.root / 'usr/bin/windoesnot-boot-health').unlink()
        with self.assertRaises(bf.Refusal) as caught:
            self.enable()
        self.assertEqual(caught.exception.code, 'no-health-service')

    def test_cli_status_and_usage(self):
        self.assertEqual(bf.main([]), 2)


class LimineState(Common, Case):
    loader = 'limine'

    def remove_lts(self):
        self.config.write_text(self.config.read_text().replace('//linux-cachyos-lts', '//other').replace('vmlinuz-linux-cachyos-lts', 'vmlinuz-x'))

    def remove_recovery(self):
        self.config.write_text(self.config.read_text().replace('cachyos-recovery.efi', 'x.efi'))

    def test_secure_boot_refuses_at_arm_time_and_keeps_counting_safe(self):
        self.enable()
        for _ in range(2):
            self.start()
        self.counter += 1
        result = bf.boot_start(self.root, boot_id='sb', secure_boot=True, cmdline='')
        self.assertEqual(result['action'], 'refused:secure-boot')
        self.assertEqual(self.config.read_text(), self.pristine)
        self.assertEqual(self.state()['error'], 'secure-boot')
        self.assertFalse(self.state()['armed'])


class RefindState(Common, Case):
    loader = 'refind'

    def remove_lts(self):
        path = self.config.with_name('windoesnot-linux.conf')
        path.write_text(fx.REFIND_LINUX.split('\n\n')[0] + '\n')

    def remove_recovery(self):
        path = self.config.with_name('windoesnot-recovery.conf')
        path.write_text('')

    def test_secure_boot_does_not_matter_for_refind(self):
        self.enable()
        for _ in range(3):
            bf.boot_start(self.root, boot_id=str(_), secure_boot=True, cmdline='')
        self.assertEqual(self.config.read_text(), fx.REFIND_ARMED_LTS)


class HealthBranch(unittest.TestCase):
    """windoesnot-boot-health: the Limine/rEFInd branch runs only when the state file exists."""
    def test_bless_fallback_only_with_state_file(self):
        import importlib.util
        from importlib.machinery import SourceFileLoader
        path = fx.ROOT / 'desktop/bin/windoesnot-boot-health'
        spec = importlib.util.spec_from_loader('health', SourceFileLoader('health', str(path)))
        health = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(health)
        import subprocess, tempfile
        calls = []

        def runner(*argv):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, '', '')
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary) / 'boot-fallback.json'
            self.assertFalse(health.bless_fallback(str(state), runner))
            self.assertEqual(calls, [])
            state.write_text('{}')
            self.assertTrue(health.bless_fallback(str(state), runner))
            self.assertEqual(calls, [('/usr/bin/python3', '-I', '/usr/lib/windoesnot/boot_fallback.py', 'bless')])


if __name__ == '__main__':
    unittest.main()
