#!/usr/bin/env python3
"""rEFInd software fallback: golden refind.conf before/after, default_selection forms, includes, refusals."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot_fallback_fixtures as fx  # noqa: E402
bf = fx.bf


def reader_for(files):
    return lambda path: files.get(Path(path).name)


DIRECTORY = Path('/boot/EFI/refind')
FILES = {'windoesnot-linux.conf': fx.REFIND_LINUX, 'windoesnot-recovery.conf': fx.REFIND_RECOVERY,
         'theme.conf': 'banner x.png\n'}


def arm(text, kind, state=None, files=None):
    return bf.refind_arm(text, kind, state or {}, DIRECTORY, reader_for(files or FILES))


class Parse(unittest.TestCase):
    def test_entries_and_candidates(self):
        texts = bf.refind_texts(DIRECTORY, fx.REFIND, reader_for(FILES))
        self.assertEqual([name for name, _ in texts], ['refind.conf', 'themes/windoesnot/theme.conf', 'windoesnot-linux.conf', 'windoesnot-recovery.conf'])
        entries = bf.refind_entries(texts)
        self.assertEqual([e['title'] for e in entries], ['WinDoesNot (linux-cachyos)', 'WinDoesNot (linux-cachyos-lts)', 'WinDoesNot Recovery'])
        found = bf.refind_candidates(entries)
        self.assertEqual({k: [e['title'] for e in v] for k, v in found.items()},
                         {'normal': ['WinDoesNot (linux-cachyos)'], 'lts': ['WinDoesNot (linux-cachyos-lts)'], 'recovery': ['WinDoesNot Recovery']})


class Arm(unittest.TestCase):
    def test_golden(self):
        text, record = arm(fx.REFIND, 'lts')
        self.assertEqual(text, fx.REFIND_ARMED_LTS)
        self.assertEqual(record['original'], 'default_selection "WinDoesNot (linux-cachyos)"')
        text, record = arm(fx.REFIND, 'recovery')
        self.assertEqual(text, fx.REFIND_ARMED_RECOVERY)

    def test_roundtrip_for_every_original_form(self):
        for original in ('default_selection "WinDoesNot (linux-cachyos)"', 'default_selection +', 'default_selection "+,WinDoesNot"',
                         '  default_selection 2', 'default_selection "Microsoft" 10:00 14:00'):
            source = fx.REFIND.replace('default_selection "WinDoesNot (linux-cachyos)"', original)
            armed, record = arm(source, 'lts')
            self.assertNotEqual(armed, source)
            self.assertEqual(bf.refind_disarm(armed, record), source, original)

    def test_without_default_selection_a_line_is_appended_and_removed(self):
        source = fx.REFIND.replace('default_selection "WinDoesNot (linux-cachyos)"\n', '')
        armed, record = arm(source, 'lts')
        self.assertTrue(armed.endswith(bf.MARKER + '\ndefault_selection "WinDoesNot (linux-cachyos-lts)"\n'))
        self.assertIsNone(record['original'])
        self.assertEqual(bf.refind_disarm(armed, record), source)

    def test_rearm_idempotent(self):
        armed, record = arm(fx.REFIND, 'lts')
        again, _ = arm(armed, 'lts', record)
        self.assertEqual(again, armed)
        switched, _ = arm(armed, 'recovery', record)
        self.assertEqual(switched, fx.REFIND_ARMED_RECOVERY)

    def test_foreign_edit_is_not_touched(self):
        armed, record = arm(fx.REFIND, 'lts')
        with self.assertRaises(bf.Refusal) as caught:
            bf.refind_disarm(armed.replace('(linux-cachyos-lts)"', '(linux-cachyos)"'), record)
        self.assertEqual(caught.exception.code, 'external-default')
        with self.assertRaises(bf.Refusal):
            bf.refind_disarm(fx.REFIND, record)

    def test_refusals(self):
        def refused(text, code, kind='lts', files=None):
            with self.assertRaises(bf.Refusal) as caught:
                arm(text, kind, files=files)
            self.assertEqual(caught.exception.code, code)
        refused(fx.REFIND + 'default_selection 1\n', 'unknown-layout')
        refused(fx.REFIND, 'unknown-layout', files={**FILES, 'windoesnot-recovery.conf': fx.REFIND_RECOVERY + 'default_selection "x"\n'})
        refused(fx.REFIND, 'no-lts-entry', files={**FILES, 'windoesnot-linux.conf': fx.REFIND_LINUX.split('\n\n')[0] + '\n'})
        # the substring rule: a second title that contains the first makes default_selection ambiguous
        twin = fx.REFIND_RECOVERY + 'menuentry "WinDoesNot Recovery (old)" {\n    loader /EFI/other.efi\n}\n'
        refused(fx.REFIND, 'ambiguous-entries', 'recovery', files={**FILES, 'windoesnot-recovery.conf': twin})
        double = fx.REFIND_LINUX + '\nmenuentry "Again" {\n    loader /vmlinuz-linux-cachyos-lts\n}\n'
        refused(fx.REFIND, 'ambiguous-entries', files={**FILES, 'windoesnot-linux.conf': double})

    def test_snapshot_stanzas_are_ignored(self):
        snapshot = fx.REFIND_LINUX + '\nmenuentry "WinDoesNot (linux-cachyos-lts) snapshot 5" {\n    loader /vmlinuz-linux-cachyos-lts\n}\n'
        text, record = arm(fx.REFIND, 'lts', files={**FILES, 'windoesnot-linux.conf': snapshot})
        self.assertEqual(text, fx.REFIND_ARMED_LTS)


class OnDisk(unittest.TestCase):
    def test_arm_writes_atomically_with_backup(self):
        handle, root = fx.make_root('refind')
        self.addCleanup(handle.cleanup)
        bf.save_state(root, bf.new_state('refind'))
        state = bf.load_state(root)
        self.assertEqual(bf.arm(root, state), 'lts')
        config = root / bf.REFIND_CONF
        self.assertEqual(config.read_text(), fx.REFIND_ARMED_LTS)
        self.assertEqual((root / bf.BACKUP_DIR / 'refind.conf.pre-arm').read_text(), fx.REFIND)
        self.assertEqual(sorted(p.name for p in config.parent.iterdir() if p.name.startswith('.')), [])
        bf.disarm(root, state)
        self.assertEqual(config.read_text(), fx.REFIND)
        self.assertFalse(state['armed'])


if __name__ == '__main__':
    unittest.main()
