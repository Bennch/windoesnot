#!/usr/bin/env python3
"""Offline checks for tools/vm-test/run-matrix.py and tests/cases/install.json: no VM, no KVM, no QEMU is started."""
import ast
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('run_matrix', ROOT / 'tools/vm-test/run-matrix.py')
rm = importlib.util.module_from_spec(spec)
sys.modules["run_matrix"] = rm
spec.loader.exec_module(rm)

FW = rm.Firmware('/fw/CODE.fd', '/fw/VARS.fd', False)
FW_SECURE = rm.Firmware('/fw/CODE.secboot.fd', '/fw/VARS.ms.fd', True)


def case(**over):
    data = {'cases': [{'id': 'x', **over}], 'defaults': json.loads((ROOT / 'tests/cases/install.json').read_text())['defaults']}
    return rm.expand(data)[0]


def plan(c, golden='/g.qcow2', kvm=True, iso='/i.iso'):
    paths = rm.make_paths(ROOT, Path('/res'), 'run1', c['id'])
    fw = None if c['firmware'] == 'bios' else (FW_SECURE if c['firmware'] == 'uefi-secureboot' else FW)
    return rm.case_plan(c, paths, fw, iso, kvm, golden), paths


class CaseFile(unittest.TestCase):
    def setUp(self):
        self.cases = rm.load_cases()

    def test_shipped_file_is_valid_and_sized(self):
        ids = [c['id'] for c in self.cases]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(25 <= len(ids) <= 40, len(ids))
        smoke = [c for c in self.cases if c['priority'] == 'smoke']
        self.assertTrue(5 <= len(smoke) <= 8, [c['id'] for c in smoke])
        self.assertTrue(all(c['mode'] == 'erase' and not c['manual'] for c in smoke))

    def test_all_axes_are_covered(self):
        for axis, values in rm.AXES.items():
            if axis == 'firmware':
                continue
            self.assertEqual({c[axis] for c in self.cases}, set(values), axis)
        self.assertEqual({c['firmware'] for c in self.cases}, set(rm.AXES['firmware']))
        for loader in rm.AXES['bootloader']:
            self.assertTrue(any(c['bootloader'] == loader and c['mode'] == 'alongside' for c in self.cases), loader)
            self.assertTrue(any(c['bootloader'] == loader and c['encryption'] == 'luks2' for c in self.cases), loader)

    def test_bios_is_grub_only(self):
        self.assertTrue(all(c['bootloader'] == 'grub' for c in self.cases if c['firmware'] == 'bios'))

    def test_expectations_follow_the_case(self):
        by_id = {c['id']: c for c in self.cases}
        names = lambda cid: [e['check'] for e in by_id[cid]['expect']]
        self.assertIn('snapshot_present', names('uefi-grub-btrfs-en'))
        self.assertNotIn('snapshot_present', names('uefi-grub-ext4-en'))
        self.assertNotIn('recovery_entry', names('bios-grub-btrfs-en'))
        self.assertIn('recovery_entry', names('uefi-limine-btrfs-en'))
        self.assertIn('luks_active', names('uefi-refind-btrfs-luks2'))
        self.assertIn('windows_boot_entry', names('uefi-limine-alongside-windows'))
        self.assertEqual(names('uefi-grub-too-small-disk'), [])

    def test_matrix_skip_is_honoured(self):
        self.assertNotIn('uefi-systemd-boot-btrfs-en', {c['id'] for c in self.cases})
        self.assertIn('uefi-systemd-boot-btrfs-de', {c['id'] for c in self.cases})

    def test_select(self):
        self.assertEqual(len(rm.select(self.cases, None, True)), 6)
        self.assertEqual([c['id'] for c in rm.select(self.cases, ['uefi-limine-*-luks2'], False)], ['uefi-limine-btrfs-luks2'])
        with self.assertRaises(rm.MatrixError):
            rm.select(self.cases, ['no-such-case'], False)


class Validation(unittest.TestCase):
    def reject(self, text, **over):
        problems = rm.validate_case(case(**over))
        self.assertTrue(any(text in p for p in problems), problems)

    def test_impossible_combinations(self):
        self.reject('BIOS only allows grub', firmware='bios', bootloader='limine')
        self.reject('BIOS only allows grub', firmware='bios', bootloader='systemd-boot')
        self.reject('Windows fixture', firmware='bios', mode='alongside')
        self.reject('not automatable', mode='manual', encryption='luks2')
        self.reject('mark the case manual', network='wifi')
        self.reject('nothing to check', outcome='installer-refuses')
        self.reject('is not one of', filesystem='xfs')
        self.reject('is not one of', language='fr')
        self.reject('unknown key', colour='red')
        self.reject('only makes sense for filesystem', filesystem='ext4', expect=[{'check': 'snapshot_present'}])
        self.reject('only makes sense for encryption', expect=[{'check': 'luks_active'}])
        self.reject('unknown check', expect=['nope'])
        self.reject('needs "units"', expect=[{'check': 'journal_clean'}])
        self.reject('id must be', id='Bad_ID')

    def test_valid_case_has_no_problems(self):
        self.assertEqual(rm.validate_case(case(bootloader='limine')), [])
        self.assertEqual(rm.validate_case(case(firmware='bios')), [])

    def test_one_message_lists_every_problem(self):
        data = {'defaults': json.loads((ROOT / 'tests/cases/install.json').read_text())['defaults'],
                'cases': [{'id': 'a', 'firmware': 'bios', 'bootloader': 'refind'}, {'id': 'a'}]}
        with self.assertRaises(rm.MatrixError) as ctx:
            rm.validate_cases(rm.expand(data))
        self.assertIn('BIOS only allows grub', str(ctx.exception))
        self.assertIn('duplicate case id', str(ctx.exception))


class Qemu(unittest.TestCase):
    def argv(self, phase='install', **over):
        c = case(**over)
        p, _ = plan(c)
        return p[phase]

    def pair(self, argv, flag, value):
        return any(argv[i] == flag and argv[i + 1] == value for i in range(len(argv) - 1))

    def test_bios_has_no_pflash(self):
        argv = self.argv(firmware='bios')
        self.assertFalse(any('pflash' in a for a in argv))
        self.assertIn('q35', argv)

    def test_uefi_pair_and_private_vars(self):
        argv = self.argv()
        self.assertTrue(any(a.startswith('if=pflash,format=raw,readonly=on,file=/fw/CODE.fd') for a in argv))
        self.assertTrue(any(a.startswith('if=pflash,format=raw,file=/res/run1/x/disks/OVMF_VARS.fd') for a in argv))

    def test_secure_boot_variant(self):
        argv = self.argv(firmware='uefi-secureboot')
        self.assertIn('q35,smm=on', argv)
        self.assertTrue(self.pair(argv, '-global', 'driver=cfi.pflash01,property=secure,value=on'))
        self.assertTrue(any('CODE.secboot.fd' in a for a in argv))
        self.assertNotIn('smm=on', ' '.join(self.argv()))

    def test_tpm_variant(self):
        with_tpm, without = self.argv(tpm=True), self.argv()
        self.assertTrue(self.pair(with_tpm, '-tpmdev', 'emulator,id=tpm0,chardev=chrtpm'))
        self.assertIn('tpm-tis,tpmdev=tpm0', with_tpm)
        self.assertFalse(any('tpm' in a for a in without))
        p, paths = plan(case(tpm=True))
        self.assertEqual(p['swtpm'][:3], ['swtpm', 'socket', '--tpm2'])
        self.assertIn(f'type=unixio,path={paths.tpm_sock}', p['swtpm'])
        self.assertIsNone(plan(case())[0]['swtpm'])

    def test_kvm_flag(self):
        c = case()
        p, _ = plan(c, kvm=True)
        self.assertTrue(self.pair(p['install'], '-accel', 'kvm'))
        p, _ = plan(c, kvm=False)
        self.assertTrue(self.pair(p['install'], '-accel', 'tcg,thread=multi'))
        self.assertNotIn('kvm', p['install'])

    def test_sockets_logs_and_resources(self):
        c = case(memory_mb=6144, cpus=4)
        p, paths = plan(c)
        argv = p['install']
        self.assertTrue(self.pair(argv, '-m', '6144'))
        self.assertTrue(self.pair(argv, '-smp', '4'))
        self.assertTrue(self.pair(argv, '-serial', 'file:/res/run1/x/serial-install.log'))
        self.assertTrue(self.pair(p['boot'], '-serial', 'file:/res/run1/x/serial.log'))
        self.assertTrue(any(a == f'unix:{paths.qmp},server=on,wait=off' for a in argv))
        self.assertTrue(paths.qmp.startswith(str(ROOT / 'vm' / paths.vm_name)))  # where vmctl looks
        self.assertLess(len(paths.agent), 107)
        self.assertEqual(p['screenshot_interval'], 30)

    def test_install_boots_iso_then_disk(self):
        p, _ = plan(case())
        self.assertTrue(any('media=cdrom' in a for a in p['install']))
        self.assertFalse(any('cdrom' in a for a in p['boot']))
        self.assertIn('bootindex=0', ' '.join(p['boot']))

    def test_network(self):
        self.assertTrue(self.pair(self.argv(), '-nic', 'none'))
        self.assertTrue(self.pair(self.argv(network='online'), '-netdev', 'user,id=net0'))

    def test_disk_plans(self):
        self.assertEqual([d['kind'] for d in plan(case())[0]['disks']], ['blank'])
        self.assertEqual([(d['kind'], d['target']) for d in plan(case(mode='alongside'))[0]['disks']], [('overlay', True)])
        two = plan(case(mode='separate-esp'))[0]['disks']
        self.assertEqual([(d['kind'], d['target']) for d in two], [('blank', True), ('overlay', False)])
        self.assertEqual(plan(case(mode='alongside'))[0]['qemu_img'][0][:6], ['qemu-img', 'create', '-f', 'qcow2', '-b', '/g.qcow2'])
        self.assertEqual(plan(case(disk_gb=20))[0]['qemu_img'][0][-1], '20G')

    def test_missing_firmware_is_an_error_not_a_guess(self):
        c = case()
        with self.assertRaises(rm.MatrixError):
            rm.qemu_argv(c, rm.make_paths(ROOT, Path('/r'), 'r', 'x'), [], None, 'boot', None, True)

    def test_firmware_search(self):
        files = {'/a/OVMF_CODE.4m.fd', '/a/OVMF_VARS.4m.fd', '/a/OVMF_CODE.secboot.4m.fd', '/a/OVMF_VARS.ms.4m.fd'}
        exists = files.__contains__
        plain = rm.find_firmware(False, exists, ('/b', '/a'))
        self.assertEqual((plain.code, plain.vars_template), ('/a/OVMF_CODE.4m.fd', '/a/OVMF_VARS.4m.fd'))
        secure = rm.find_firmware(True, exists, ('/a',))
        self.assertEqual((secure.code, secure.vars_template), ('/a/OVMF_CODE.secboot.4m.fd', '/a/OVMF_VARS.ms.4m.fd'))
        self.assertIsNone(rm.find_firmware(True, {'/a/OVMF_CODE.4m.fd', '/a/OVMF_VARS.4m.fd'}.__contains__, ('/a',)))

    def test_kvm_gate(self):
        self.assertEqual(rm.require_kvm(True, False), (True, None))
        with self.assertRaises(rm.MatrixError) as ctx:
            rm.require_kvm(False, False)
        self.assertIn('/dev/kvm', str(ctx.exception))
        use, warning = rm.require_kvm(False, True)
        self.assertFalse(use)
        self.assertIn('UNRELIABLE', warning)

    def test_sendkey(self):
        self.assertEqual(rm.sendkey_names('aB-1 '), ['a', 'shift-b', 'minus', '1', 'spc', 'ret'])
        with self.assertRaises(rm.MatrixError):
            rm.sendkey_names('ä')


class Driver(unittest.TestCase):
    def test_ocr_driver_gets_every_axis(self):
        argv = rm.driver_plan(case(bootloader='refind', language='de', encryption='luks2', filesystem='ext4'), 'mx-1', '/py')['argv']
        for expected in ('--lang', 'de', '--loader', 'rEFInd', '--filesystem', 'ext4', '--encrypt', '--mode', 'erase'):
            self.assertIn(expected, argv)
        self.assertIn('--expect-refusal', rm.driver_plan(case(outcome='installer-refuses', expect=[]), 'mx-1')['argv'])

    def test_manual_modes_are_reported_unsupported(self):
        for mode in ('manual', 'shared-esp'):
            self.assertIn('manual partitioning', rm.driver_plan(case(mode=mode), 'mx-1')['unsupported'])

    def test_environment_per_case(self):
        env = rm.driver_plan(case(bootloader='limine', language='de'), 'mx-9')['env']
        self.assertEqual((env['WDN_CASE_VM'], env['WDN_CASE_BOOTLOADER'], env['WDN_CASE_LANGUAGE']), ('mx-9', 'limine', 'de'))

    def test_legacy_driver_only_for_what_it_can_express(self):
        import os
        os.environ['WDN_DRIVER'] = 'legacy'
        try:
            ok = rm.driver_plan(case(bootloader='systemd-boot', language='de'), 'mx-1')
            self.assertTrue(ok['argv'][1].endswith('drive-install-de.sh'))
            self.assertEqual(ok['argv'][-1], '536')
            self.assertTrue(rm.driver_plan(case(encryption='luks2'), 'mx-1')['unsupported'])
        finally:
            del os.environ['WDN_DRIVER']

    def test_driver_scripts_exist(self):
        for name in ('ocr-install.py', 'drive-install-en.sh', 'drive-install-de.sh', 'matrix-probe.py'):
            self.assertTrue((ROOT / 'tools/vm-test' / name).is_file(), name)


class Judging(unittest.TestCase):
    PROBE = {'sddm_active': True, 'graphical_target': True, 'root_fstype': 'btrfs', 'subvolumes': ['@', '@home', '@log', '@/.snapshots/1/snapshot'],
             'snapshots': ['1'], 'luks_devices': [], 'ntfs_partitions': [], 'efibootmgr': 'Boot0001* Linux Boot Manager',
             'boot_entries': {'grub': ['WinDoesNot', 'WinDoesNot Recovery'], 'limine': []}, 'journal_errors': {'sddm.service': []},
             'network_up': False, 'secure_boot': ''}

    def verdict(self, c, probe=None):
        checks = rm.evaluate_checks(c, {**self.PROBE, **(probe or {})})
        return checks, rm.decide(c, checks)

    def test_healthy_install_passes(self):
        checks, (status, _) = self.verdict(case(expect=['sddm_login', 'root_fs', {'check': 'subvolumes', 'names': ['@', '@home']},
                                                         'snapshot_present', 'bootloader_entry', 'recovery_entry']))
        self.assertEqual(status, 'passed', checks)

    def test_each_failure_is_named(self):
        c = case(expect_when=[], expect=['sddm_login', 'root_fs', 'bootloader_entry', {'check': 'journal_clean', 'units': ['sddm.service']}])
        checks, (status, reason) = self.verdict(c, {'sddm_active': False, 'root_fstype': 'ext4', 'boot_entries': {'grub': []},
                                                    'journal_errors': {'sddm.service': ['boom']}})
        self.assertEqual(status, 'failed')
        self.assertEqual([x['name'] for x in checks if not x['ok']], ['sddm_login', 'root_fs', 'bootloader_entry', 'journal_clean'])
        self.assertIn('sddm_login', reason)

    def test_recovery_title_is_language_specific_and_missing_fails(self):
        c = case(language='de', expect=['recovery_entry'])
        self.assertTrue(self.verdict(c, {'boot_entries': {'grub': ['WinDoesNot Wiederherstellung']}})[0][0]['ok'])
        self.assertFalse(self.verdict(c, {'boot_entries': {'grub': ['WinDoesNot']}})[0][0]['ok'])

    def test_windows_entry_from_firmware_or_menu(self):
        c = case(mode='alongside', expect=['windows_boot_entry'])
        self.assertFalse(self.verdict(c)[0][0]['ok'])
        self.assertTrue(self.verdict(c, {'efibootmgr': 'Boot0000* Windows Boot Manager'})[0][0]['ok'])
        self.assertTrue(self.verdict(c, {'boot_entries': {'grub': ['Windows 11 (on /dev/vda1)']}})[0][0]['ok'])

    def test_missing_probe_data_never_passes(self):
        checks = rm.evaluate_checks(case(expect=['luks_active', {'check': 'journal_clean', 'units': ['a.service']}], encryption='luks2'), {})
        self.assertFalse(any(x['ok'] for x in checks))

    def test_report_only_never_fails(self):
        c = case(firmware='uefi-secureboot', report_only=True, expect=['sddm_login', 'secureboot_state'])
        checks, (status, reason) = self.verdict(c, {'sddm_active': False})
        self.assertEqual(status, 'observed')
        self.assertIn('sddm_login', reason)

    def test_journal_units_collected(self):
        c = case(expect=[{'check': 'journal_clean', 'units': ['b.service', 'a.service']}, {'check': 'journal_clean', 'units': ['a.service']}])
        self.assertEqual(rm.journal_units(c), ['a.service', 'b.service'])


class Reports(unittest.TestCase):
    RESULTS = [
        {'id': 'a', 'status': 'passed', 'seconds': 10.0},
        {'id': 'b', 'status': 'failed', 'seconds': 5.5, 'reason': 'failed checks: root_fs', 'checks': [{'name': 'root_fs', 'ok': False, 'detail': 'x'}]},
        {'id': 'c', 'status': 'error', 'seconds': 1, 'reason': 'infrastructure: qemu died'},
        {'id': 'd', 'status': 'skipped', 'reason': 'no golden'},
        {'id': 'e', 'status': 'manual', 'reason': 'human'},
        {'id': 'f', 'status': 'observed', 'reason': 'report-only; all checks held'},
    ]

    def test_summary_counts_and_ok(self):
        s = rm.summarize(self.RESULTS, 'r', 'kvm')
        self.assertEqual(s['counts'], {'passed': 1, 'failed': 1, 'error': 1, 'skipped': 1, 'manual': 1, 'observed': 1})
        self.assertFalse(s['ok'])
        self.assertTrue(rm.summarize(self.RESULTS[:1] + self.RESULTS[3:], 'r', 'kvm')['ok'])

    def test_junit_is_well_formed(self):
        s = rm.summarize(self.RESULTS, 'r', 'kvm')
        suite = ET.fromstring(rm.junit_xml(s).split('?>', 1)[1])
        self.assertEqual((suite.get('tests'), suite.get('failures'), suite.get('errors'), suite.get('skipped')), ('6', '1', '1', '2'))
        by = {t.get('name'): t for t in suite}
        self.assertIsNotNone(by['b'].find('failure'))
        self.assertIsNotNone(by['c'].find('error'))
        self.assertIsNotNone(by['d'].find('skipped'))
        self.assertEqual(len(by['a']), 0)

    def test_writers(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = rm.summarize(self.RESULTS, 'r', 'kvm')
            rm.write_summary(Path(tmp) / 'summary.json', s)
            rm.write_junit(Path(tmp) / 'junit.xml', s)
            self.assertEqual(json.loads((Path(tmp) / 'summary.json').read_text())['total'], 6)
            self.assertTrue((Path(tmp) / 'junit.xml').read_text().startswith('<?xml'))


class CleanDisks(unittest.TestCase):
    def test_only_files_under_the_run_directory_of_this_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            results, outside = Path(tmp) / 'results', Path(tmp) / 'precious'
            outside.mkdir()
            keep = outside / 'important.qcow2'
            keep.write_text('data')
            run = rm.new_run_dir(results, 'run1')
            disks = run / 'case-a' / 'disks'
            disks.mkdir(parents=True)
            (disks / 'disk0.qcow2').write_text('x')
            (disks / 'link.qcow2').symlink_to(keep)
            (run / 'case-a' / 'serial.log').write_text('log')
            (run / 'case-b').mkdir()
            (run / 'case-b' / 'disks').symlink_to(outside)
            removed = rm.clean_disks(results, 'run1')
            self.assertEqual([Path(r).name for r in removed], ['disk0.qcow2'])
            self.assertTrue(keep.exists())
            self.assertTrue((disks / 'link.qcow2').is_symlink())
            self.assertTrue((run / 'case-a' / 'serial.log').exists())

    def test_refuses_foreign_or_unmarked_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = Path(tmp)
            (results / 'other' / 'c' / 'disks').mkdir(parents=True)
            (results / 'other' / 'c' / 'disks' / 'd.qcow2').write_text('x')
            with self.assertRaises(rm.MatrixError):
                rm.clean_disks(results, 'other')
            self.assertTrue((results / 'other' / 'c' / 'disks' / 'd.qcow2').exists())
            for bad in ('..', '.', '../x', 'a/b'):
                with self.assertRaises(rm.MatrixError):
                    rm.clean_disks(results, bad)
            (results / 'liar').mkdir()
            (results / 'liar' / rm.MARKER).write_text(json.dumps({'run_id': 'someone-else'}))
            with self.assertRaises(rm.MatrixError):
                rm.clean_disks(results, 'liar')

    def test_cli_clean_disks(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = rm.new_run_dir(Path(tmp), 'r9')
            (run / 'c' / 'disks').mkdir(parents=True)
            (run / 'c' / 'disks' / 'disk0.qcow2').write_text('x')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(rm.main(['clean-disks', '--results-dir', tmp, '--run-id', 'r9']), 0)
            self.assertIn('Removed 1', out.getvalue())
            self.assertFalse((run / 'c' / 'disks').exists())


class CommandLine(unittest.TestCase):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = rm.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_list_and_smoke(self):
        code, out, _ = self.run_main('--list', '--smoke')
        self.assertEqual(code, 0)
        self.assertIn('6 cases, 6 smoke', out)

    def test_dry_run_prints_plan_and_starts_nothing(self):
        code, out, _ = self.run_main('--dry-run', '--case', 'uefi-limine-btrfs-luks2', '--run-id', 'dry1')
        self.assertEqual(code, 0)
        for text in ('Dry run, nothing is started', 'qemu-system-x86_64', 'qemu-img create', 'ocr-install.py', '--encrypt', 'luks_active'):
            self.assertIn(text, out)
        self.assertFalse((ROOT / 'test-results' / 'dry1').exists())

    def test_real_run_needs_iso_and_kvm(self):
        code, _, err = self.run_main('--case', 'bios-grub-btrfs-en')
        self.assertEqual(code, 2)
        self.assertIn('--iso', err)
        with tempfile.NamedTemporaryFile(suffix='.iso') as iso:
            real = rm.os.access
            rm.os.access = lambda path, mode: False if path == '/dev/kvm' else real(path, mode)
            try:
                code, _, err = self.run_main('--iso', iso.name, '--case', 'bios-grub-btrfs-en', '--results-dir', tempfile.gettempdir() + '/never-created')
            finally:
                rm.os.access = real
        self.assertEqual(code, 2)
        self.assertIn('/dev/kvm', err)
        self.assertFalse(Path(tempfile.gettempdir(), 'never-created').exists())

    def test_bad_case_file_is_rejected_with_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'bad.json'
            bad.write_text(json.dumps({'schema_version': 1, 'defaults': json.loads((ROOT / 'tests/cases/install.json').read_text())['defaults'],
                                       'cases': [{'id': 'oops', 'firmware': 'bios', 'bootloader': 'limine'}]}))
            code, _, err = self.run_main('--list', '--cases', str(bad))
            self.assertEqual(code, 2)
            self.assertIn('BIOS only allows grub', err)


class Hygiene(unittest.TestCase):
    def test_every_blocking_subprocess_call_has_a_timeout(self):
        for name in ('run-matrix.py', 'matrix-probe.py'):
            tree = ast.parse((ROOT / 'tools/vm-test' / name).read_text())
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                        and node.func.value.id == 'subprocess' and node.func.attr in ('run', 'call', 'check_call', 'check_output')):
                    self.assertIn('timeout', [k.arg for k in node.keywords], f'{name}:{node.lineno}')

    def test_waits_on_started_processes_are_bounded(self):
        tree = ast.parse((ROOT / 'tools/vm-test/run-matrix.py').read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('wait', 'communicate'):
                self.assertTrue(node.keywords or node.args, f'unbounded {node.func.attr} at line {node.lineno}')


if __name__ == '__main__':
    unittest.main()
