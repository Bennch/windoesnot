#!/usr/bin/env python3
"""Limine software fallback: golden limine.conf before/after, default_entry numbering, refusals, Secure Boot."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot_fallback_fixtures as fx  # noqa: E402
bf = fx.bf


class Parse(unittest.TestCase):
    def test_indexes_count_every_heading(self):
        entries, global_lines = bf.limine_parse(fx.LIMINE)
        self.assertEqual([(e['index'], e['title'], e['dir']) for e in entries],
                         [(1, 'WinDoesNot', True), (2, 'linux-cachyos', False), (3, 'linux-cachyos-lts', False), (4, 'WinDoesNot Recovery', False)])
        self.assertEqual(entries[1]['parent'], 1)
        self.assertEqual(len(global_lines), 4)
        found = bf.limine_candidates(entries)
        self.assertEqual({k: [e['index'] for e in v] for k, v in found.items()}, {'normal': [2], 'lts': [3], 'recovery': [4]})


class Arm(unittest.TestCase):
    def test_golden_lts_and_recovery(self):
        text, record = bf.limine_arm(fx.LIMINE, 'lts', {})
        self.assertEqual(text, fx.LIMINE_ARMED_LTS)
        self.assertEqual(record, {'written': '3', 'armed_target': 'lts', 'original': None, 'identity': None})
        text, record = bf.limine_arm(fx.LIMINE, 'recovery', {})
        self.assertEqual(text, fx.LIMINE_ARMED_RECOVERY)

    def test_disarm_restores_exactly(self):
        for source in (fx.LIMINE, fx.LIMINE_WITH_DEFAULT):
            armed, record = bf.limine_arm(source, 'lts', {})
            self.assertEqual(bf.limine_disarm(armed, record), source)
        armed, record = bf.limine_arm(fx.LIMINE_WITH_DEFAULT, 'lts', {})
        self.assertEqual(armed, fx.LIMINE_WITH_DEFAULT_ARMED)
        self.assertEqual(record['original'], '2')
        self.assertEqual(record['identity'], {'title': 'linux-cachyos', 'path': 'boot():/vmlinuz-linux-cachyos'})

    def test_rearm_is_idempotent_and_updates_index(self):
        armed, record = bf.limine_arm(fx.LIMINE_WITH_DEFAULT, 'lts', {})
        again, more = bf.limine_arm(armed, 'lts', record)
        self.assertEqual(again, armed)
        self.assertNotIn('original', more)              # the first original survives in the state
        shifted = armed.replace('/WinDoesNot Recovery', '/Extra\n    protocol: efi\n    path: boot():/EFI/x.efi\n\n/WinDoesNot Recovery')
        shifted = shifted.replace('/+WinDoesNot\n', '/Other\n    protocol: efi\n    path: boot():/EFI/y.efi\n\n/+WinDoesNot\n')
        moved, record2 = bf.limine_arm(shifted, 'lts', record)
        self.assertIn('default_entry: 4\n', moved)       # one heading was added in front: LTS moved from 3 to 4
        restored = bf.limine_disarm(moved, {**record, **record2})
        self.assertIn('default_entry: 3\n', restored)    # the original (linux-cachyos) moved from 2 to 3 as well
        self.assertNotIn(bf.MARKER, restored)

    def test_disarm_leaves_foreign_edit_alone(self):
        armed, record = bf.limine_arm(fx.LIMINE, 'lts', {})
        with self.assertRaises(bf.Refusal) as caught:
            bf.limine_disarm(armed.replace('default_entry: 3', 'default_entry: 2'), record)
        self.assertEqual(caught.exception.code, 'external-default')
        with self.assertRaises(bf.Refusal):
            bf.limine_disarm(fx.LIMINE, record)          # limine-update rewrote the file: nothing to undo

    def test_refusals(self):
        def refused(text, code, kind='lts'):
            with self.assertRaises(bf.Refusal) as caught:
                bf.limine_arm(text, kind, {})
            self.assertEqual(caught.exception.code, code, text[:40])
        refused(fx.LIMINE.replace('timeout: 5', 'timeout: 5\nremember_last_entry: yes'), 'remember-last-entry')
        refused(fx.LIMINE.replace('timeout: 5', 'default_entry: 2\ndefault_entry: 3'), 'unknown-layout')
        refused('timeout: 5\n', 'unknown-layout')
        refused(fx.LIMINE.replace('//linux-cachyos-lts', '//linux-cachyos-lts-x', 1).replace('vmlinuz-linux-cachyos-lts', 'vmlinuz-other'), 'no-lts-entry')
        doubled = fx.LIMINE + '/Copy\n    protocol: linux\n    path: boot():/vmlinuz-linux-cachyos-lts\n'
        refused(doubled, 'ambiguous-entries')
        collapsed = fx.LIMINE.replace('/+WinDoesNot\n', '/Old\n    comment: x\n//Old kernel\n    protocol: linux\n    path: boot():/old\n/+WinDoesNot\n')
        refused(collapsed, 'unknown-layout')

    def test_snapshot_entries_are_not_candidates(self):
        snapshots = fx.LIMINE + '/Snapshots\n//Snapshot 12\n    protocol: linux\n    path: boot():/vmlinuz-linux-cachyos-lts\n'
        text, record = bf.limine_arm(snapshots, 'lts', {})
        self.assertEqual(record['written'], '3')
        self.assertEqual(text.count('default_entry'), 1)


class SecureBoot(unittest.TestCase):
    def test_refuses_when_hash_may_be_enrolled(self):
        handle, root = fx.make_root('limine')
        self.addCleanup(handle.cleanup)
        for secure in (True, None):
            with self.assertRaises(bf.Refusal) as caught:
                bf.plan(root, secure_boot=secure)
            self.assertEqual(caught.exception.code, 'secure-boot')
        (root / bf.LIMINE_DEFAULTS).parent.mkdir(parents=True)
        (root / bf.LIMINE_DEFAULTS).write_text('ENABLE_ENROLL_LIMINE_CONFIG=yes\n')
        with self.assertRaises(bf.Refusal):
            bf.plan(root, secure_boot=False)
        (root / bf.LIMINE_DEFAULTS).write_text('ENABLE_ENROLL_LIMINE_CONFIG=no\nENABLE_VERIFICATION=no\n')
        self.assertEqual(bf.plan(root, secure_boot=False), {'loader': 'limine', 'target': 'lts'})

    def test_secure_boot_variable(self):
        handle, root = fx.make_root('limine')
        self.addCleanup(handle.cleanup)
        self.assertIs(bf.secure_boot_state(root), False)                      # no EFI directory: BIOS
        variable = root / bf.SECURE_BOOT_VAR
        variable.parent.mkdir(parents=True)
        self.assertIs(bf.secure_boot_state(root), False)                      # variable absent: firmware without Secure Boot
        variable.write_bytes(bytes([6, 0, 0, 0, 1]))
        self.assertIs(bf.secure_boot_state(root), True)
        variable.write_bytes(bytes([6, 0, 0, 0, 0]))
        self.assertIs(bf.secure_boot_state(root), False)

    def test_refusal_writes_nothing(self):
        handle, root = fx.make_root('limine')
        self.addCleanup(handle.cleanup)
        bf.save_state(root, bf.new_state('limine'))
        state = bf.load_state(root)
        with self.assertRaises(bf.Refusal):
            bf.arm(root, state, secure_boot=True)
        self.assertEqual((root / bf.LIMINE_CONF).read_text(), fx.LIMINE)
        self.assertFalse((root / bf.BACKUP_DIR).exists())


if __name__ == '__main__':
    unittest.main()
