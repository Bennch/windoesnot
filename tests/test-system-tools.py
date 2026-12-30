#!/usr/bin/env python3
"""Host-safe security and state tests; no real system commands are executed."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('system_tools', ROOT/'desktop/lib/windoesnot/system_tools.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

class SystemTools(unittest.TestCase):
    def test_taskmgr_privileged_payloads(self):
        valid = {
            'taskmgr-service-control': {'unit': 'demo@user.service', 'verb': 'restart'},
            'taskmgr-process-signal': {'pid': 123, 'start': 42, 'signal': 'TERM'},
            'taskmgr-session-end': {'session': '12'},
        }
        for action, payload in valid.items(): m.validate(action, payload)
        bad = {
            'taskmgr-service-control': [
                {'unit': '../demo.service', 'verb': 'start'}, {'unit': 'demo.target', 'verb': 'stop'},
                {'unit': 'demo.service', 'verb': 'daemon-reexec'}, {'unit': 'demo.service;id', 'verb': 'start'},
                {'unit': 'demo.service', 'verb': 'start', 'extra': 1}],
            'taskmgr-process-signal': [
                {'pid': 1, 'start': 42, 'signal': 'TERM'}, {'pid': True, 'start': 42, 'signal': 'TERM'},
                {'pid': 123, 'start': 0, 'signal': 'TERM'}, {'pid': 123, 'start': 42, 'signal': 'USR1'},
                {'pid': 123, 'start': 42, 'signal': 'TERM', 'extra': 1}],
            'taskmgr-session-end': [{'session': '../1'}, {'session': '0'}, {'session': 1}, {'session': '1;id'}],
        }
        for action, cases in bad.items():
            for payload in cases:
                with self.subTest(action=action, payload=payload), self.assertRaises(ValueError):
                    m.validate(action, payload)
        with patch.object(m.signal, 'pidfd_send_signal') as send:
            with self.assertRaises(ValueError):
                m.apply('taskmgr-process-signal', {'pid': os.getpid(), 'start': 1, 'signal': 'TERM'})
            send.assert_not_called()
        with patch.object(m, 'command') as command:
            m.apply('taskmgr-service-control', {'unit': 'demo.service', 'verb': 'restart'})
            command.assert_called_once_with('/usr/bin/systemctl', 'restart', 'demo.service')
        with patch.object(m, 'command') as command:
            m.apply('taskmgr-session-end', {'session': '12'})
            command.assert_called_once_with('/usr/bin/loginctl', 'terminate-session', '12')

    def test_lite_mode_flag_is_fixed_path_and_toggled(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = Path(tmp) / 'etc/windoesnot/lite-mode'
            previous = m.LITE_MODE_FLAG
            try:
                m.LITE_MODE_FLAG = flag
                m.validate('lite-mode-set', {'enabled': True})
                self.assertTrue(m.apply('lite-mode-set', {'enabled': True})['reboot'])
                self.assertTrue(flag.is_file())
                m.validate('lite-mode-set', {'enabled': False})
                m.apply('lite-mode-set', {'enabled': False})
                self.assertFalse(flag.exists())
                with self.assertRaises(ValueError):
                    m.validate('lite-mode-set', {'enabled': 1})
            finally:
                m.LITE_MODE_FLAG = previous

    def test_gaming_session_one_time_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / 'sddm.conf.d/zz-windoesnot-next-session.conf'
            sessions = Path(tmp) / 'sessions'; sessions.mkdir()
            (sessions / m.GAMING_SESSION).write_text('[Desktop Entry]\n')
            real_is_file = Path.is_file
            def fake_is_file(path):
                return real_is_file(sessions / m.GAMING_SESSION) if path.name == m.GAMING_SESSION else real_is_file(path)
            m.validate('gaming-next-set', {}); m.validate('gaming-next-clear', {})
            with self.assertRaises(ValueError):
                m.validate('gaming-next-set', {'session': 'x'})
            with patch.object(m, 'NEXT_SESSION_CONF', conf), patch.object(m, 'caller_account', return_value='benni'), \
                 patch.object(m, 'available', return_value=True), patch.object(Path, 'is_file', fake_is_file), \
                 patch.object(m.os.path, 'realpath', return_value='/usr/lib/systemd/system/sddm.service'):
                m.apply('gaming-next-set', {})
                text = conf.read_text()
                self.assertIn('[Autologin]\nUser=benni\nSession=windoesnot-gaming.desktop\nRelogin=false\n', text)
                with patch.object(m, 'available', return_value=False), self.assertRaises(ValueError):
                    m.apply('gaming-next-set', {})
                m.apply('gaming-next-clear', {})
                self.assertFalse(conf.exists())
                m.apply('gaming-next-clear', {})
                with patch.object(m.os.path, 'realpath', return_value='/usr/lib/systemd/system/gdm.service'), \
                     self.assertRaises(ValueError):
                    m.apply('gaming-next-set', {})
                self.assertFalse(conf.exists())

    def test_controller_stick_centre_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = Path(tmp) / 'dstx/nsw-no-autocenter'
            with patch.object(m, 'CONTROLLER_NO_AUTOCENTER', flag):
                m.validate('controller-autocenter-set', {'enabled': False})
                m.apply('controller-autocenter-set', {'enabled': False})
                self.assertTrue(flag.is_file())
                m.apply('controller-autocenter-set', {'enabled': True})
                self.assertFalse(flag.exists())
                m.apply('controller-autocenter-set', {'enabled': True})
                for bad in ({'enabled': 1}, {}, {'enabled': True, 'path': '/etc/passwd'}):
                    with self.assertRaises(ValueError):
                        m.validate('controller-autocenter-set', bad)

    def test_shell_allowlist_and_calling_account(self):
        m.validate('shell-set', {'shell': 'fish'})
        for value in ['/bin/sh', 'bash;id', '', 'root']:
            with self.assertRaises(ValueError): m.validate('shell-set', {'shell': value})
        with patch.dict(m.os.environ, {'PKEXEC_UID': '0'}):
            with self.assertRaises(ValueError): m.shell_account()
        with patch.object(m, 'shell_account') as account, patch.object(m, 'shell_status', return_value={'available': ['fish']}), patch.object(m, 'command') as command:
            account.return_value.pw_name = 'test-user'
            m.set_shell('fish')
            command.assert_called_once_with('/usr/bin/usermod', '--shell', '/usr/bin/fish', '--', 'test-user')
            with self.assertRaises(ValueError): m.set_shell('zsh')

    def test_offline_and_partially_available_kernel_catalogue(self):
        self.assertEqual(len(m.KERNELS), 20)
        self.assertIn('linux', m.KERNELS)
        self.assertNotIn('linux-cachyos-eac', m.KERNELS)
        missing = m.subprocess.CompletedProcess([], 1, '', "error: package was not found")
        found = m.subprocess.CompletedProcess([], 0, 'Name : linux-cachyos\nVersion : 7.2.7\n', '')
        with patch.object(m.subprocess, 'run', return_value=missing) as run:
            self.assertEqual(m.repository_packages(m.KERNELS), {})
            self.assertEqual(run.call_count, len(m.KERNELS))
            self.assertTrue(all(call.args[0][1] == '-Si' for call in run.call_args_list))
        with patch.object(m.subprocess, 'run', side_effect=[found, missing]):
            self.assertEqual(m.repository_packages(m.KERNELS[:2]), {'linux-cachyos': '7.2.7'})

    def test_missing_catalogue_keeps_installed_kernel_status(self):
        with patch.object(m, 'packages', return_value={'linux-cachyos': '7.2.7'}), \
             patch.object(m, 'repository_packages', return_value={}), \
             patch.object(m, 'kernel_state', return_value=('7.2.7', 'linux-cachyos', {'linux-cachyos'})), \
             patch.object(m, 'driver_state', return_value=('qemu', False)), \
             patch.object(m, 'query', return_value='cachyos-v3'), \
             patch.object(m, 'cpu_level', return_value='v3'), \
             patch.object(m, 'read_setup', return_value=None), \
             patch.object(m, 'bootloader', return_value='grub'), \
             patch.object(m, 'scx_status', return_value={'supported': True}):
            status = m.kernel_status()
        self.assertFalse(status['catalogAvailable'])
        self.assertEqual(status['kernels'][0]['installed'], '7.2.7')
        self.assertTrue(status['kernels'][0]['running'])
        self.assertTrue(status['scx']['supported'])

    def test_strict_action_arguments(self):
        for action, payload in [('shell', {}), ('kernel-install', {'kernel': '--help'}),
                ('kernel-remove', {'kernel': 'linux-cachyos;id'}),
                ('kernel-status', {'anything': 1}), ('scx-install', {'packages': ['bash']}),
                ('scx-set', {'scheduler': 'scx_lavd', 'mode': 'Auto', 'onBoot': 1}),
                ('scx-set', {'scheduler': 'scx_lavd', 'mode': '--help', 'onBoot': True}),
                ('kernel-install', []), ('kernel-install', {'kernel': ['linux-cachyos']}),
                ('kernel-install', {'kernel': 'linux-cachyos', 'extra': '--overwrite'})]:
            with self.subTest(action=action, payload=payload), self.assertRaises(ValueError):
                m.validate(action, payload)
        m.validate('scx-set', {'scheduler':'scx_lavd', 'mode':'Auto', 'onBoot':True})
        m.validate('kernel-install', {'kernel':'linux-cachyos'})

    def test_installer_json(self):
        data = {'schema_version':1,'cpu_level':'v3','repositories':['cachyos-v3'],
                'drivers':'pending','driver_profiles':[], 'mirrors_ranked':False}
        self.assertEqual(m.parse_setup(json.dumps(data))['drivers'], 'pending')
        for raw in ['null', '[]', '{}', '{', json.dumps({**data,'driver_profiles':'nvidia'}),
                    json.dumps({**data,'cpu_level':'$(id)'}), json.dumps({**data,'mirrors_ranked':1})]:
            with self.subTest(raw=raw), self.assertRaises(ValueError): m.parse_setup(raw)
        with patch.object(m,'SETUP',Path('/nonexistent/windoesnot/setup.json')):
            self.assertIsNone(m.read_setup())

    def test_running_last_and_unknown_kernel_are_protected(self):
        with patch.object(m,'packages',return_value={'linux-cachyos':'1','linux-cachyos-lts':'2'}):
            for running, bases, target in [('linux-cachyos',{'linux-cachyos','linux-cachyos-lts'},'linux-cachyos'),
                    ('linux-cachyos',{'linux-cachyos'},'linux-cachyos'),
                    ('',{'linux-cachyos','linux-cachyos-lts'},'linux-cachyos-lts'),
                    ('linux',{'linux-cachyos','linux-cachyos-lts'},'linux-cachyos-lts')]:
                with self.subTest(running=running), patch.object(m,'kernel_state',return_value=('1',running,bases)), self.assertRaises(ValueError):
                    m.kernel_packages(target,False)

    def test_removal_keeps_unrelated_packages(self):
        with patch.object(m,'packages',return_value={'linux-cachyos':'1','linux-cachyos-lts':'2',
                'linux-cachyos-lts-headers':'2','nvidia-open-dkms':'1'}), patch.object(m,'kernel_state',return_value=('1','linux-cachyos',{'linux-cachyos','linux-cachyos-lts'})):
            self.assertEqual(m.kernel_packages('linux-cachyos-lts',False),['linux-cachyos-lts','linux-cachyos-lts-headers'])

    def test_headers_and_nvidia_required(self):
        wanted=['linux-cachyos-bore','linux-cachyos-bore-headers','linux-cachyos-bore-nvidia-open']
        with patch.object(m,'packages',return_value={}), patch.object(m,'kernel_state',return_value=('1','linux',{'linux'})), patch.object(m,'driver_state',return_value=('nvidia',True)), patch.object(m,'repository_packages',return_value=dict.fromkeys(wanted,'1')) as repo:
            self.assertEqual(m.kernel_packages('linux-cachyos-bore',True),wanted)
            repo.assert_called_once_with(wanted)
            repo.return_value={wanted[0]:'1',wanted[1]:'1'}
            with self.assertRaises(ValueError): m.kernel_packages('linux-cachyos-bore',True)

    def test_nvidia_names_and_dkms(self):
        self.assertEqual(m.kernel_nvidia('linux'), 'nvidia-open')
        self.assertEqual(m.kernel_nvidia('linux-lts'), 'nvidia-open-lts')
        self.assertEqual(m.kernel_nvidia('linux-cachyos-bore'), 'linux-cachyos-bore-nvidia-open')
        for name in ('linux', 'linux-cachyos-bore'):
            wanted = [name, name + '-headers']
            with self.subTest(name=name), patch.object(m, 'packages', return_value={'nvidia-open-dkms': '1'}), \
                 patch.object(m, 'kernel_state', return_value=('1', 'linux', {'linux'})), \
                 patch.object(m, 'driver_state', return_value=('nvidia', True)), \
                 patch.object(m, 'repository_packages', return_value=dict.fromkeys(wanted, '1')) as repo:
                self.assertEqual(m.kernel_packages(name, True), wanted)
                repo.assert_called_once_with(wanted)

    def test_kernel_check_and_version(self):
        checked = subprocess.CompletedProcess([], 0, 'linux 7.3.1 -> 7.3.5\nother 1 -> 2', '')
        with patch.object(m.subprocess, 'run', return_value=checked) as run:
            self.assertEqual(m.kernel_check()['updates'], {'linux': {'from': '7.3.1', 'to': '7.3.5'}})
            first = run.call_args_list[0]
            self.assertEqual(first.args[0], ['/usr/bin/checkupdates', '--nocolor'])
            self.assertEqual(first.kwargs['timeout'], 60)
            self.assertIn('CHECKUPDATES_DB', first.kwargs['env'])
        # the newest versions of all kernels come from the same private database, not the (possibly old) system one
        pacman_info = 'Name : linux-cachyos\nVersion : 7.3.7-2\n\nName : linux-cachyos-lts\nVersion : 6.18.66-2\n'
        def fake_run(command, **kwargs):
            if command[0] == '/usr/bin/checkupdates':
                Path(kwargs['env']['CHECKUPDATES_DB']).mkdir(parents=True)  # checkupdates creates its private database
                return subprocess.CompletedProcess([], 2, '', '')
            self.assertEqual(list(command[:2]), ['/usr/bin/pacman', '--dbpath'])
            self.assertTrue(command[2].endswith('/db'))
            self.assertTrue(Path(command[2]).is_dir(), 'the private database must still exist when it is queried')
            return subprocess.CompletedProcess([], 0, pacman_info if command[-1] == 'linux-cachyos' else '', '')
        with patch.object(m.subprocess, 'run', fake_run):
            checked = m.kernel_check()
        self.assertEqual(checked['available'], {'linux-cachyos': '7.3.7-2', 'linux-cachyos-lts': '6.18.66-2'})
        self.assertEqual(checked['error'], '')
        with patch.object(m.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', 'offline')):
            self.assertIn('offline', m.kernel_check()['error'])
        with patch.object(m, 'query', return_value='-1'):
            self.assertTrue(m.package_newer('1', '2'))
        self.assertFalse(m.package_newer('', '2'))
        with tempfile.TemporaryDirectory() as tmp, patch.object(m, 'Path', wraps=Path):
            self.assertTrue(m.restart_needed('nonexistent-test-release'))

    def test_kernel_update_and_eac_install(self):
        m.validate('kernel-update', {'kernel': 'linux'})
        m.validate('eac-tools-install', {})
        for action, payload in [('kernel-update', {'kernel': 'unknown'}), ('eac-tools-install', {'extra': 1})]:
            with self.assertRaises(ValueError): m.validate(action, payload)
        with patch.object(m, 'check_bootloader'), patch.object(m, 'bootloader', return_value='grub'), \
             patch.object(m, 'packages', return_value={'linux': '1'}), \
             patch.object(m, 'kernel_packages', return_value=['linux', 'linux-headers']), \
             patch.object(m, 'update_system') as update, patch.object(m, 'refresh_bootloader') as refresh:
            self.assertTrue(m.apply('kernel-update', {'kernel': 'linux'})['reboot'])
            update.assert_called_once_with(['linux', 'linux-headers'])
            refresh.assert_called_once()
        with patch.object(m, 'packages', return_value={}), patch.object(m, 'check_bootloader'), patch.object(m, 'bootloader', return_value='grub'):
            with self.assertRaises(ValueError): m.apply('kernel-update', {'kernel': 'linux'})
        with patch.object(m, 'update_system') as update:
            self.assertFalse(m.apply('eac-tools-install', {})['reboot'])
            update.assert_called_once_with(['cachyos-settings'])

    def test_fresh_install_syncs_before_kernel_package_check(self):
        with patch.object(Path, 'glob', return_value=iter(())), patch.object(m, 'command') as command:
            m.ensure_kernel_catalogue()
            command.assert_called_once_with('/usr/bin/pacman', '-Sy', '--noconfirm', timeout=180)
        order = []
        with patch.object(m, 'check_bootloader'), patch.object(m, 'bootloader', return_value='refind'), \
             patch.object(m, 'ensure_kernel_catalogue', side_effect=lambda: order.append('sync')) as sync, \
             patch.object(m, 'kernel_packages', side_effect=lambda *a: (order.append('packages') or ['linux', 'linux-headers'])) as packages, \
             patch.object(m, 'update_system', side_effect=lambda *a: order.append('update')) as update, \
             patch.object(m, 'refresh_bootloader'):
            m.apply('kernel-install', {'kernel': 'linux'})
            self.assertEqual(order, ['sync', 'packages', 'update'])
            sync.assert_called_once_with()
            packages.assert_called_once_with('linux', True)
            update.assert_called_once_with(['linux', 'linux-headers'])

    def test_refind_installer_menu_tracks_installed_kernels(self):
        entry = lambda name: (f'menuentry "WinDoesNot ({name})" {{\n'
                              f'    loader /vmlinuz-{name}\n'
                              f'    initrd /initramfs-{name}.img\n'
                              '    options "root=UUID=test rw"\n}\n')
        with tempfile.TemporaryDirectory() as tmp:
            menu = Path(tmp) / 'windoesnot-linux.conf'
            menu.write_text(entry('linux-cachyos') + '\n' + entry('linux-cachyos-lts')
                            + '\nmenuentry "Custom" {\n    loader /custom.efi\n}\n')
            with patch.object(m, 'REFIND_MENU', menu), patch.object(m, 'packages', return_value={
                    'linux-cachyos': '1', 'linux-cachyos-bore': '1'}), \
                 patch.object(Path, 'is_file', return_value=True):
                m.refresh_refind_menu()
            result = menu.read_text()
            self.assertIn('menuentry "WinDoesNot (linux-cachyos-bore)"', result)
            self.assertNotIn('menuentry "WinDoesNot (linux-cachyos-lts)"', result)
            self.assertIn('menuentry "Custom"', result)
            before = result
            with patch.object(m, 'REFIND_MENU', menu), patch.object(m, 'packages', return_value={
                    'linux-cachyos': '1', 'linux-cachyos-bore': '1'}), \
                 patch.object(Path, 'is_file', return_value=True):
                m.refresh_refind_menu()
            self.assertEqual(menu.read_text(), before)

    def test_no_partial_update(self):
        with patch.object(m,'command') as command:
            m.update_system(['linux-cachyos'])
            self.assertEqual(command.call_args.args,('/usr/bin/pacman','-Syu','--needed','--noconfirm','--','linux-cachyos'))

    def test_config_preserves_custom_flags_and_validates(self):
        text='# custom\ndefault_sched = "scx_rusty"\ndefault_mode = "Auto"\n[scheds.scx_rusty]\nauto_mode = ["--custom"]\n'
        updated=m.replace_scx_defaults(text,'scx_lavd','Gaming')
        self.assertIn('# custom',updated); self.assertIn('auto_mode = ["--custom"]',updated)
        config=m.tomllib.loads(updated)
        self.assertEqual(config['default_sched'],'scx_lavd')
        self.assertEqual(config['default_mode'],'Gaming')
        with self.assertRaises(ValueError): m.replace_scx_defaults('[invalid','scx_lavd','Auto')

    def test_bootloader_generators(self):
        with patch.object(m,'command') as command:
            for loader, expected in [('grub',('/usr/bin/grub-mkconfig','-o','/boot/grub/grub.cfg')),
                    ('limine',('/usr/bin/limine-update',)), ('systemd-boot',('/usr/bin/python3','/usr/share/windoesnot/iso/bootnames/bootnames.py','sdboot'))]:
                m.refresh_bootloader(loader); self.assertEqual(command.call_args.args,expected)
            with self.assertRaises(ValueError): m.refresh_bootloader('unknown')

    def test_firmware_only_is_not_an_active_nvidia_profile(self):
        with patch.object(m,'available',return_value=False):
            self.assertFalse(m.driver_state({'linux-firmware-nvidia':'1'})[1])
            self.assertTrue(m.driver_state({'linux-cachyos-nvidia-open':'1'})[1])
            self.assertTrue(m.driver_state({'nvidia-open-dkms':'1'})[1])

    def test_kernel_transaction_uses_only_validated_packages(self):
        with patch.object(m,'check_bootloader'), patch.object(m,'bootloader',return_value='grub'), patch.object(m,'kernel_packages',return_value=['linux-cachyos-bore','linux-cachyos-bore-headers']), patch.object(m,'update_system') as update, patch.object(m,'refresh_bootloader') as refresh:
            self.assertTrue(m.apply('kernel-install',{'kernel':'linux-cachyos-bore'})['reboot'])
            update.assert_called_once_with(['linux-cachyos-bore','linux-cachyos-bore-headers'])
            refresh.assert_called_once_with('grub')

    def test_no_bootloader_means_no_transaction(self):
        with patch.object(m,'bootloader',return_value=''), patch.object(m,'command') as command, self.assertRaises(ValueError):
            m.apply('kernel-install',{'kernel':'linux-cachyos'})
        command.assert_not_called()

    def test_refind_retains_custom_versions_and_adds_all_variants(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(m,'REFIND_CONF',Path(temp)/'refind.conf'):
            m.REFIND_CONF.write_text('timeout 5\nextra_kernel_version_strings "custom,linux" # own kernels\n')
            m.refresh_refind_versions()
            text=m.REFIND_CONF.read_text()
            self.assertIn('timeout 5',text)
            self.assertIn('custom',text)
            for kernel in m.KERNELS:self.assertIn(kernel,text)
            self.assertLess(text.index('linux-cachyos-rt-bore'),text.index(',linux"'))
            m.refresh_refind_versions();self.assertEqual(m.REFIND_CONF.read_text(),text)

    def test_current_profiles_override_staged_nvidia_modules(self):
        with patch.object(m,'available',return_value=True), patch.object(m,'query',return_value='│ qemu ┆ 5 │'):
            self.assertFalse(m.driver_state({'linux-cachyos-nvidia-open':'1'})[1])
        with patch.object(m,'available',return_value=True), patch.object(m,'query',return_value='│ nvidia-open-dkms.prime ┆ 5 │'):
            self.assertTrue(m.driver_state({})[1])

    def test_sddm_set_theme_rejects_unknown_theme_or_preset(self):
        for payload in [{'theme': 'windoesnot', 'preset': 'nope'}, {'theme': 'nope', 'preset': 'cinder'},
                        {'theme': 'silentsddm', 'preset': 'fire'}, {'theme': 'windoesnot'}, {}]:
            with self.assertRaises(ValueError): m.validate('sddm-set-theme', payload)
        m.validate('sddm-set-theme', {'theme': 'windoesnot', 'preset': 'fire'})
        m.validate('sddm-set-theme', {'theme': 'silentsddm', 'preset': 'default'})

    def test_sddm_write_conf_sets_theme_and_strips_stale_greeter_env(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(m, 'SDDM_CONF', Path(temp)/'windoesnot.conf'):
            m.SDDM_CONF.write_text('[General]\nDisplayServer=x11\nInputMethod=qtvirtualkeyboard\n'
                                    'GreeterEnvironment=stale\n[Theme]\nCurrent=silentsddm\n')
            m.sddm_write_conf('windoesnot', {})
            parser = m._ini_parser(); parser.read(m.SDDM_CONF)
            self.assertEqual(parser.get('Theme', 'Current'), 'windoesnot')
            self.assertEqual(parser.get('X11', 'DisplayCommand'), '/usr/share/sddm/themes/windoesnot/Xsetup')
            self.assertFalse(parser.has_option('General', 'InputMethod'))
            self.assertFalse(parser.has_option('General', 'GreeterEnvironment'))
            m.sddm_write_conf('silentsddm', {'InputMethod': 'qtvirtualkeyboard', 'GreeterEnvironment': 'QML2_IMPORT_PATH=x'})
            parser = m._ini_parser(); parser.read(m.SDDM_CONF)
            self.assertEqual(parser.get('General', 'InputMethod'), 'qtvirtualkeyboard')
            self.assertEqual(parser.get('Theme', 'Current'), 'silentsddm')

    def test_sddm_theme_status_reads_preset_marker_and_falls_back(self):
        with tempfile.TemporaryDirectory() as temp:
            themes = Path(temp)/'themes'; (themes/'windoesnot').mkdir(parents=True)
            conf = Path(temp)/'windoesnot.conf'
            with patch.object(m, 'SDDM_THEMES_DIR', themes), patch.object(m, 'SDDM_CONF', conf):
                self.assertEqual(m.sddm_theme_status()['preset'], 'cinder')
                conf.write_text('[Theme]\nCurrent=windoesnot\n')
                (themes/'windoesnot/theme.conf.user').write_text('; windoesnot-preset: fire\n[General]\n')
                self.assertEqual(m.sddm_theme_status()['preset'], 'fire')
                conf.write_text('[Theme]\nCurrent=not-a-real-theme\n')
                self.assertEqual(m.sddm_theme_status()['theme'], 'windoesnot')

    def test_sddm_wallpaper_source_prefers_primary_monitor(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp); hypr = home/'.config/hypr'; hypr.mkdir(parents=True)
            (hypr/'lua').mkdir()
            encoded = m.base64.b64encode(m.json.dumps({'primary_monitor': 'DP-2'}).encode()).decode()
            (hypr/'lua/state.lua').write_text('-- state-json:' + encoded + '\nreturn {}\n')
            (hypr/'hyprpaper.conf').write_text(
                'wallpaper {\n    monitor = HDMI-A-1\n    path = /pics/a.jpg\n    fit_mode = cover\n}\n'
                'wallpaper {\n    monitor = DP-2\n    path = /pics/b.jpg\n    fit_mode = cover\n}\n')
            account = type('Account', (), {'pw_dir': str(home)})()
            self.assertEqual(m.sddm_wallpaper_source(account), Path('/pics/b.jpg'))

    def test_sddm_wallpaper_source_without_state_falls_back_to_any(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp); hypr = home/'.config/hypr'; hypr.mkdir(parents=True)
            (hypr/'hyprpaper.conf').write_text('wallpaper {\n    monitor = HDMI-A-1\n    path = /pics/a.jpg\n}\n')
            account = type('Account', (), {'pw_dir': str(home)})()
            self.assertEqual(m.sddm_wallpaper_source(account), Path('/pics/a.jpg'))

    def test_sddm_wallpaper_source_missing_config_returns_none(self):
        with tempfile.TemporaryDirectory() as temp:
            account = type('Account', (), {'pw_dir': temp})()
            # Without any desktop config the shipped default wallpaper counts as the desktop wallpaper (when it is installed).
        default = Path('/usr/share/backgrounds/windoesnot/windoesnot-fire.jpg')
        self.assertEqual(m.sddm_wallpaper_source(account), default if default.is_file() else None)

    def test_sddm_set_theme_windoesnot_writes_marked_preset(self):
        with tempfile.TemporaryDirectory() as temp:
            themes = Path(temp)/'themes'
            (themes/'windoesnot/presets').mkdir(parents=True)
            (themes/'windoesnot/presets/fire.conf').write_text('[General]\nBackground="fire.jpg"\n')
            conf = Path(temp)/'windoesnot.conf'
            cache = Path(temp)/'cache'
            with patch.object(m, 'SDDM_THEMES_DIR', themes), patch.object(m, 'SDDM_CONF', conf), \
                 patch.object(m, 'SDDM_WALLPAPER_DIR', cache), patch.object(m, 'SDDM_WALLPAPER_STATE', cache/'state.json'), \
                 patch.object(m, 'shell_account') as account:
                account.return_value.pw_uid = 1000; account.return_value.pw_gid = 1000
                account.return_value.pw_dir = temp
                m.sddm_set_theme({'theme': 'windoesnot', 'preset': 'fire'})
                written = (themes/'windoesnot/theme.conf.user').read_text()
                self.assertTrue(written.startswith('; windoesnot-preset: fire\n'))
                self.assertIn('fire.jpg', written)
                parser = m._ini_parser(); parser.read(conf)
                self.assertEqual(parser.get('Theme', 'Current'), 'windoesnot')

    def test_sddm_set_theme_silentsddm_forces_current_jpg_background_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            themes = Path(temp)/'themes'
            (themes/'silentsddm/configs').mkdir(parents=True)
            (themes/'silentsddm/configs/default.conf').write_text(
                '[LoginScreen]\nbackground = "smoky.jpg"\nblur = 0\n[LockScreen]\nbackground = "smoky.jpg"\n')
            cache = Path(temp)/'cache'; conf = Path(temp)/'windoesnot.conf'
            source = Path(temp)/'wallpaper.jpg'
            subprocess.run(['/usr/bin/magick', '-size', '2x2', 'xc:#fe6f2d', str(source)], check=True)
            with patch.object(m, 'SDDM_THEMES_DIR', themes), patch.object(m, 'SDDM_CONF', conf), \
                 patch.object(m, 'SDDM_WALLPAPER_DIR', cache), \
                 patch.object(m, 'SDDM_WALLPAPER_STATE', cache/'state.json'), \
                 patch.object(m, 'shell_account') as account, \
                 patch.object(m, 'sddm_wallpaper_source', return_value=source):
                account.return_value.pw_uid = os.getuid(); account.return_value.pw_gid = os.getgid()
                m.sddm_set_theme({'theme': 'silentsddm', 'preset': 'default'})
                written = (themes/'silentsddm/theme.conf.user').read_text()
                self.assertIn('background = "current.jpg"', written)
                self.assertNotIn('smoky.jpg', written)
                self.assertIn('blur = 0', written)  # untouched keys survive the merge
                link = themes/'silentsddm/backgrounds/current.jpg'
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.resolve(), (cache/'current.jpg').resolve())
                self.assertEqual((cache/'current.jpg').read_bytes()[:3], b'\xff\xd8\xff')
                parser = m._ini_parser(); parser.read(conf)
                self.assertEqual(parser.get('Theme', 'Current'), 'silentsddm')
                self.assertEqual(parser.get('General', 'InputMethod'), 'qtvirtualkeyboard')
                self.assertIn('QML2_IMPORT_PATH', parser.get('General', 'GreeterEnvironment'))
                # Re-running must not choke on the symlink already existing.
                m.sddm_set_theme({'theme': 'silentsddm', 'preset': 'default'})

    def test_policy_has_exact_entry_points(self):
        policy=ET.parse(ROOT/'desktop/share/polkit-1/actions/org.windoesnot.system.policy')
        for action in policy.findall('action'):
            # The login screen theme and wallpaper only pick a shipped preset or copy an image of the caller's own account
            # (both validated in system_tools): no password. Changing the PAM stack (fingerprint-pam-set) and the Secure Boot keys (secureboot-step) ask every time. Cancelling the gaming session start only deletes our own file.
            expected = ('auth_admin' if action.attrib['id'].endswith(('.locale-set', '.account-delete', '.fingerprint-pam-set', '.secureboot-step'))
                        else 'yes' if action.attrib['id'].endswith(('.sddm-set-wallpaper', '.sddm-set-theme', '.gaming-next-clear')) else 'auth_admin_keep')
            self.assertEqual(action.findtext('defaults/allow_active'), expected)
            annotations={a.attrib['key']:a.text for a in action.findall('annotate')}
            self.assertEqual(annotations['org.freedesktop.policykit.exec.path'],'/usr/lib/windoesnot/system_tools.py')
            self.assertEqual(action.attrib['id'],'org.windoesnot.system.'+annotations['org.freedesktop.policykit.exec.argv1'])

if __name__ == '__main__': unittest.main()
