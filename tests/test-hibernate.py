#!/usr/bin/env python3
"""hibernate.py (planning, preflight, fstab, status, UPower policy) and its system_tools entry points. No root, no real system."""
import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'desktop/lib/windoesnot'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


h = load('hibernate', LIB / 'hibernate.py')
UUID = '0a1b2c3d-1111-2222-3333-444455556666'
GIB, MIB = h.GIB, h.MIB


class Planning(unittest.TestCase):
    def test_size_is_ram_plus_ten_percent_rounded_up(self):
        self.assertEqual(h.swap_size(16 * GIB) % MIB, 0)
        self.assertGreaterEqual(h.swap_size(16 * GIB), int(16 * GIB * 1.1))
        self.assertLess(h.swap_size(16 * GIB), int(16 * GIB * 1.1) + MIB)
        for bad in (0, -1, 1.5, '8', 100):
            with self.assertRaises(h.HibernateError):
                h.swap_size(bad)

    def test_preflight_refusals(self):
        h.preflight(500 * GIB, 300 * GIB, 18 * GIB)
        with self.assertRaises(h.HibernateError):   # would drop below 15 %
            h.preflight(500 * GIB, 90 * GIB, 18 * GIB)
        with self.assertRaises(h.HibernateError):   # above 15 % of a small disk but below 10 GiB
            h.preflight(60 * GIB, 25 * GIB, 18 * GIB)
        with self.assertRaises(h.HibernateError):
            h.preflight(100 * GIB, 200 * GIB, 18 * GIB)

    def test_btrfs_plan_uses_dedicated_subvolume_and_mkswapfile(self):
        size = h.swap_size(8 * GIB)
        plan = h.plan_enable('btrfs', size, UUID, '/run/top')
        self.assertEqual(plan['prepare'][0][-2:], ['UUID=' + UUID, '/run/top'])
        self.assertIn('subvolid=5', plan['prepare'][0][4])
        self.assertEqual(plan['subvolume'], ['/usr/bin/btrfs', 'subvolume', 'create', '/run/top/@swap'])
        self.assertEqual(plan['file'], [['/usr/bin/btrfs', 'filesystem', 'mkswapfile', '--size', str(size), '/swap/swapfile']])
        self.assertEqual(h.plan_activate(plan['swapfile']), [['/usr/bin/swapon', '/swap/swapfile']])

    def test_ext4_plan(self):
        size = h.swap_size(8 * GIB)
        plan = h.plan_enable('ext4', size)
        self.assertEqual(plan['file'][0], ['/usr/bin/fallocate', '-l', str(size), '/swapfile'])
        self.assertEqual(plan['file'][1], ['/usr/bin/chmod', '600', '/swapfile'])
        self.assertEqual(plan['file'][2], ['/usr/bin/mkswap', '/swapfile'])

    def test_plan_validation(self):
        for call in (lambda: h.plan_enable('xfs', 10 * GIB), lambda: h.plan_enable('btrfs', 10 * GIB, 'not-a-uuid'),
                     lambda: h.plan_enable('btrfs', 10 * GIB + 1, UUID), lambda: h.plan_enable('ext4', 5),
                     lambda: h.plan_disable('btrfs', uuid='../x')):
            with self.assertRaises(h.HibernateError):
                call()
        for argv in [*h.plan_enable('btrfs', 10 * GIB, UUID)['prepare'], *h.plan_disable('ext4')['off']]:
            self.assertTrue(all(type(a) is str for a in argv) and argv[0].startswith('/usr/bin/'))

    def test_btrfs_options_follow_root_mount(self):
        self.assertEqual(h.btrfs_mount_options('rw,noatime,compress=zstd:3,ssd,subvolid=256,subvol=/@'),
                         'defaults,rw,noatime,compress=zstd:3,ssd,subvol=/@swap')


class Fstab(unittest.TestCase):
    BASE = 'UUID=%s / btrfs subvol=/@,noatime 0 0\nUUID=ABCD /boot/efi vfat defaults 0 2\n' % UUID

    def test_add_is_idempotent_and_removal_restores(self):
        block = h.fstab_block('btrfs', UUID, 'rw,noatime,subvol=/@')
        once = h.fstab_with_block(self.BASE, block)
        twice = h.fstab_with_block(once, block)
        self.assertEqual(once, twice)
        self.assertEqual(once.count(h.FSTAB_BEGIN), 1)
        self.assertIn('/swap/swapfile none swap defaults,pri=0 0 0', once)   # below zram's 100
        self.assertEqual(h.fstab_without_block(once), self.BASE)
        self.assertEqual(h.fstab_without_block(self.BASE), self.BASE)

    def test_foreign_swap_entry_is_refused_but_zram_is_not(self):
        with self.assertRaises(h.HibernateError):
            h.fstab_with_block(self.BASE + '/swapfile none swap defaults 0 0\n', h.fstab_block('ext4'))
        h.fstab_with_block(self.BASE + '/dev/zram0 none swap pri=100 0 0\n', h.fstab_block('ext4'))

    def test_unterminated_block_is_an_error(self):
        with self.assertRaises(h.HibernateError):
            h.fstab_without_block(self.BASE + h.FSTAB_BEGIN + '\n')

    def test_atomic_write(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'fstab'; path.write_text('old')
            h.write_atomic(path, 'new\n')
            self.assertEqual(path.read_text(), 'new\n')
            self.assertEqual([p.name for p in Path(d).iterdir()], ['fstab'])


class Status(unittest.TestCase):
    def fixture(self, d, efi=True, hooks='base systemd autodetect', fs='btrfs', swaps=False, fstab_block=False, lockdown='[none] integrity confidentiality',
                state='freeze mem disk', live=False):
        root = Path(d)
        def put(rel, text):
            (root / rel).parent.mkdir(parents=True, exist_ok=True); (root / rel).write_text(text)
        put('proc/meminfo', 'MemTotal:       16384000 kB\n')
        put('proc/self/mountinfo', f'36 1 0:30 /@ / rw - {fs} /dev/nvme0n1p2 rw\n')
        put('proc/swaps', 'Filename Type Size Used Priority\n' + ('/swap/swapfile file 1 0 0\n' if swaps else '/dev/zram0 partition 1 0 100\n'))
        put('etc/fstab', 'UUID=x / btrfs defaults 0 0\n' + ('\n'.join(h.fstab_block('btrfs', UUID, 'rw')) + '\n' if fstab_block else ''))
        put('etc/mkinitcpio.conf', f'HOOKS=({hooks})\n')
        put('sys/power/state', state + '\n')
        put('sys/kernel/security/lockdown', lockdown + '\n')
        if efi: (root / 'sys/firmware/efi').mkdir(parents=True)
        if live: put('etc/windoesnot-image-build', '')
        return root

    def run_for(self, root, can='yes', version='systemd 258 (258.1-1-arch)', free=400, total=500):
        def run(argv):
            return (0, version) if argv[1] == '--version' else (0 if can == 'yes' else 1, can)
        Stat = namedtuple('Stat', 'f_blocks f_frsize f_bavail')
        return h.status(root, run, lambda p: Stat(total * 1024, MIB, free * 1024))

    def test_matrix(self):
        cases = [
            (dict(), {}, 'not-enabled', True, False),
            (dict(efi=False), {}, 'no-uefi', False, False),
            (dict(hooks='base udev autodetect'), {}, 'initramfs-not-systemd', False, False),
            (dict(), {'version': 'systemd 252 (x)'}, 'systemd-too-old', False, False),
            (dict(state='freeze mem'), {}, 'kernel-no-hibernate', False, False),
            (dict(lockdown='none [integrity] confidentiality'), {}, 'lockdown', False, False),
            (dict(fs='xfs'), {}, 'fs-unsupported', False, False),
            (dict(live=True), {}, 'live-session', False, False),
            (dict(), {'free': 60}, 'no-space', False, False),
            (dict(swaps=True, fstab_block=True), {}, 'ready', True, True),
            (dict(swaps=True, fstab_block=True), {'can': 'no'}, 'not-possible', True, False),
        ]
        for kwargs, run_kwargs, reason, supported, available in cases:
            with self.subTest(reason=reason, **kwargs), tempfile.TemporaryDirectory() as d:
                result = self.run_for(self.fixture(d, **kwargs), **run_kwargs)
                self.assertEqual((result['reason'], result['supported'], result['available']), (reason, supported, available))
                self.assertEqual(result['enabled'], kwargs.get('swaps', False) and kwargs.get('fstab_block', False))
                self.assertEqual(set(result) >= {'available', 'enabled', 'reason'}, True)

    def test_foreign_swap(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.fixture(d)
            (root / 'etc/fstab').write_text('/swapfile none swap defaults 0 0\n')
            self.assertEqual(self.run_for(root)['reason'], 'swap-exists')

    def test_sizes_reported(self):
        with tempfile.TemporaryDirectory() as d:
            result = self.run_for(self.fixture(d))
            self.assertEqual(result['ramBytes'], 16384000 * 1024)
            self.assertEqual(result['sizeBytes'], h.swap_size(16384000 * 1024))


class UPowerPolicy(unittest.TestCase):
    def test_critical_action_never_plain_suspend(self):
        self.assertEqual(h.critical_action('auto', True), 'Hibernate')
        self.assertEqual(h.critical_action('auto', False), 'PowerOff')
        self.assertEqual(h.critical_action('hibernate', False), 'PowerOff')
        self.assertEqual(h.critical_action('hybrid-sleep', True), 'HybridSleep')
        self.assertEqual(h.critical_action('poweroff', True), 'PowerOff')
        for bad in ('suspend', '', 'Hibernate', None):
            with self.assertRaises(h.HibernateError):
                h.critical_action(bad, True)

    def test_conf_rewrite_keeps_other_lines_and_is_idempotent(self):
        original = '# comment\n[UPower]\nEnableWattsUpPro=false\nPercentageLow=15\nCriticalPowerAction=HybridSleep\nIgnoreLid=false\n'
        new = h.upower_conf_with(original, 'PowerOff')
        values = h.parse_upower_conf(new)
        self.assertEqual((values['CriticalPowerAction'], values['PercentageLow'], values['PercentageAction'], values['EnableWattsUpPro']), ('PowerOff', '20', '3', 'false'))
        self.assertIn('IgnoreLid=false', new)
        self.assertEqual(h.upower_conf_with(new, 'PowerOff'), new)
        self.assertEqual(h.parse_upower_conf(h.upower_conf_with('', 'Hibernate'))['CriticalPowerAction'], 'Hibernate')
        self.assertTrue(int(values['PercentageLow']) > int(values['PercentageCritical']) > int(values['PercentageAction']))


class SystemToolsEntry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load('system_tools', LIB / 'system_tools.py')

    def test_validators(self):
        for action in ('hibernate-status', 'hibernate-enable', 'hibernate-disable'):
            self.m.validate(action, {})
            with self.assertRaises(ValueError):
                self.m.validate(action, {'x': 1})
        for choice in h.CRITICAL_CHOICES:
            self.m.validate('battery-critical-set', {'action': choice})
        for bad in ({}, {'action': 'suspend'}, {'action': 'poweroff', 'x': 1}, {'action': 5}):
            with self.assertRaises(ValueError):
                self.m.validate('battery-critical-set', bad)

    def test_policy_entries(self):
        policy = ET.parse(ROOT / 'desktop/share/polkit-1/actions/org.windoesnot.system.policy')
        found = {}
        for action in policy.findall('action'):
            argv1 = [a.text for a in action.findall('annotate') if a.attrib['key'].endswith('argv1')][0]
            found[argv1] = action.find('defaults/allow_active').text
        for name in ('hibernate-enable', 'hibernate-disable', 'battery-critical-set'):
            self.assertEqual(found[name], 'auth_admin_keep')
        self.assertNotIn('hibernate-status', found)   # read-only, runs unprivileged

    def test_existing_installs_are_not_touched_without_a_choice(self):
        m = self.m
        with tempfile.TemporaryDirectory() as d:
            m.hibernate.CRITICAL_POLICY_FILE = Path(d) / 'missing'
            m.hibernate.UPOWER_CONF = Path(d) / 'UPower.conf'
            m.hibernate.UPOWER_CONF.write_text('[UPower]\nCriticalPowerAction=HybridSleep\n')
            self.assertEqual(m.critical_policy(), '')
            self.assertEqual(m.battery_critical_sync(), '')
            self.assertEqual(m.hibernate.UPOWER_CONF.read_text(), '[UPower]\nCriticalPowerAction=HybridSleep\n')
            self.assertEqual(m.critical_upower_action(), 'HybridSleep')

    def test_no_swap_creation_in_status_paths(self):
        source = (LIB / 'hibernate.py').read_text()
        status_body = source[source.index('def status('):source.index('# ---------------------------------------------------------------- critical battery')]
        self.assertNotIn('subprocess', status_body)
        self.assertNotIn('write_text', status_body)

    def test_installer_sets_policy_for_new_installs_only(self):
        text = (ROOT / 'iso/installation.py').read_text()
        self.assertIn("critical_action('auto', False)", text)
        self.assertIn('configure_battery_policy(root)', text)


if __name__ == '__main__':
    unittest.main()
