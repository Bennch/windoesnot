#!/usr/bin/env python3
"""Boot once into recovery from the running system, for all four loaders (rescue.boot_once_recovery)."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rescue_fixtures  # noqa: E402,F401  (puts desktop/lib on sys.path)
import rescue  # noqa: E402

UKI = 'boot/EFI/Linux/cachyos-recovery.efi'
GRUB_CFG = '''menuentry 'WinDoesNot' --class arch $menuentry_id_option 'gnulinux-simple-abcd-1234' {
}
submenu 'Advanced options for WinDoesNot' $menuentry_id_option 'gnulinux-advanced-abcd-1234' {
\tmenuentry 'WinDoesNot, with Linux linux-cachyos' --class arch $menuentry_id_option 'gnulinux-linux-cachyos-advanced-abcd-1234' {
\t}
\tmenuentry 'WinDoesNot, with Linux linux-cachyos-lts' --class arch $menuentry_id_option 'gnulinux-linux-cachyos-lts-advanced-abcd-1234' {
\t}
\tmenuentry 'WinDoesNot, with Linux linux-cachyos-lts (fallback initramfs)' --class arch $menuentry_id_option 'gnulinux-linux-cachyos-lts-fallback-abcd-1234' {
\t}
}
menuentry 'WinDoesNot Recovery' --class windoesnot --class recovery --id windoesnot-recovery {
}
'''
LISTING = 'BootCurrent: 0001\nBootOrder: 0001,0000\nBoot0000* UEFI Shell\tFvVol(x)\nBoot0001* WinDoesNot\tHD(1,GPT,aaaa1111-0000-4000-8000-000000000001,0x800,0x100000)/File(\\EFI\\limine\\limine_x64.efi)\n'
LISTING_WITH = LISTING + 'Boot0005* WinDoesNot Recovery\tHD(1,GPT,aaaa1111-0000-4000-8000-000000000001,0x800,0x100000)/File(\\EFI\\Linux\\cachyos-recovery.efi)\n'


class Runner:
    def __init__(self, listings=(LISTING,), fail=()):
        self.calls, self.listings, self.fail = [], list(listings), fail

    def __call__(self, argv, input=None, timeout=120):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        out = ''
        if argv[0] == 'findmnt':
            out = '/dev/vda1\n'
        elif argv[0] == 'lsblk':
            out = 'PKNAME="vda" PARTUUID="AAAA1111-0000-4000-8000-000000000001"\n'
        elif argv[:2] == ['efibootmgr', '-v']:
            out = self.listings.pop(0) if len(self.listings) > 1 else self.listings[0]
        code = 1 if argv[0] in self.fail else 0
        return subprocess.CompletedProcess(argv, code, out, 'boom' if code else '')


class Once(unittest.TestCase):
    def setUp(self):
        self.handle = tempfile.TemporaryDirectory()
        self.addCleanup(self.handle.cleanup)
        self.root = Path(self.handle.name)
        self.sysfs = self.root / 'sysfs/vda1'
        self.sysfs.mkdir(parents=True)
        (self.sysfs / 'partition').write_text('1\n')
        self._sysfs = rescue.SYSFS_BLOCK
        rescue.SYSFS_BLOCK = self.root / 'sysfs'
        self.addCleanup(setattr, rescue, 'SYSFS_BLOCK', self._sysfs)

    def image(self):
        (self.root / UKI).parent.mkdir(parents=True)
        (self.root / UKI).write_bytes(b'uki')

    def run_once(self, loader, runner, firmware='efi', prefer='recovery'):
        return rescue.boot_once_recovery(rescue.Env(runner=runner, efi_present=lambda: firmware == 'efi'), loader, firmware, self.root, prefer)

    def test_systemd_boot(self):
        self.image()
        entries = self.root / 'boot/loader/entries'
        entries.mkdir(parents=True)
        (entries / 'linux-cachyos-recovery.conf').write_text('title r\n')
        (entries / 'linux-cachyos-lts.conf').write_text('title l\n')
        runner = Runner()
        self.assertEqual(self.run_once('systemd-boot', runner), {'target': 'recovery', 'method': 'bootctl', 'entry': 'linux-cachyos-recovery.conf'})
        self.assertEqual(runner.calls, [['bootctl', 'set-oneshot', 'linux-cachyos-recovery.conf']])
        self.assertEqual(self.run_once('systemd-boot', Runner(), prefer='lts')['entry'], 'linux-cachyos-lts.conf')
        (entries / 'linux-cachyos-recovery.conf').unlink()
        with self.assertRaises(rescue.RescueError):
            self.run_once('systemd-boot', Runner())

    def test_grub_uefi_and_bios(self):
        (self.root / 'boot/grub').mkdir(parents=True)
        (self.root / 'boot/grub/grub.cfg').write_text(GRUB_CFG)
        self.image()
        runner = Runner()
        self.assertEqual(self.run_once('grub', runner)['entry'], 'windoesnot-recovery')
        self.assertEqual(runner.calls, [['grub-reboot', 'windoesnot-recovery']])
        lts = self.run_once('grub', Runner(), prefer='lts')
        self.assertEqual(lts['entry'], 'gnulinux-advanced-abcd-1234>gnulinux-linux-cachyos-lts-advanced-abcd-1234')   # never the fallback-initramfs entry
        (self.root / UKI).unlink()
        bios = self.run_once('grub', Runner(), firmware='bios')                   # no UEFI image on BIOS: the LTS kernel instead, honestly labelled
        self.assertEqual((bios['target'], bios['entry']), ('lts', lts['entry']))
        (self.root / 'boot/grub/grub.cfg').write_text("menuentry 'x' {\n}\n")
        with self.assertRaises(rescue.RescueError):
            self.run_once('grub', Runner())

    def test_limine_and_refind_use_a_firmware_entry_and_bootnext(self):
        self.image()
        for loader in ('limine', 'refind'):
            runner = Runner([LISTING_WITH])
            self.assertEqual(self.run_once(loader, runner), {'target': 'recovery', 'method': 'efibootmgr', 'entry': '0005'})
            self.assertEqual(runner.calls[-1], ['efibootmgr', '--bootnext', '0005'])
            self.assertFalse(any('--create' in call for call in runner.calls))

    def test_firmware_entry_is_created_without_touching_bootorder(self):
        self.image()
        runner = Runner([LISTING, LISTING_WITH])
        self.run_once('limine', runner)
        create = next(call for call in runner.calls if '--create-only' in call)
        self.assertEqual(create, ['efibootmgr', '--create-only', '--disk', '/dev/vda', '--part', '1', '--loader', '\\EFI\\Linux\\cachyos-recovery.efi', '--label', 'WinDoesNot Recovery'])
        self.assertNotIn('--create', create)
        self.assertEqual(runner.calls[-1], ['efibootmgr', '--bootnext', '0005'])

    def test_limine_and_refind_cannot_do_it_without_the_image_or_for_lts(self):
        for loader in ('limine', 'refind'):
            with self.assertRaises(rescue.RescueError):
                self.run_once(loader, Runner())                                    # no image
            with self.assertRaises(rescue.RescueError):
                self.run_once(loader, Runner(), firmware='bios')
        self.image()
        with self.assertRaises(rescue.RescueError):
            self.run_once('limine', Runner([LISTING_WITH]), prefer='lts')

    def test_failures_are_reported(self):
        self.image()
        with self.assertRaises(rescue.RescueError):
            self.run_once('limine', Runner([LISTING_WITH], fail=('efibootmgr',)))
        with self.assertRaises(rescue.RescueError):
            self.run_once('limine', Runner([LISTING, LISTING]))                    # the entry did not appear after --create-only
        with self.assertRaises(rescue.RescueError):
            self.run_once('nothing', Runner())

    def test_every_subprocess_call_has_a_timeout(self):
        self.image()
        calls = []

        def spy(argv, input=None, timeout=None):
            calls.append(timeout)
            return Runner([LISTING_WITH])(argv, input, timeout)
        self.run_once('limine', spy)
        self.assertTrue(calls and all(isinstance(t, int) for t in calls))


if __name__ == '__main__':
    unittest.main()
