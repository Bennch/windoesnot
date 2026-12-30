#!/usr/bin/env python3
"""Hybrid graphics detector: lspci/sysfs fixtures for Intel+NVIDIA, AMD+AMD, Intel+AMD, single GPU, no GPU."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import hybrid_gpu

INTEL = '00:02.0 VGA compatible controller [0300]: Intel Corporation TigerLake-LP GT2 [Iris Xe Graphics] [8086:9a49] (rev 01)\n\tSubsystem: Dell Device [1028:0a5d]\n\tKernel driver in use: i915\n\tKernel modules: i915\n'
NVIDIA = '01:00.0 3D controller [0302]: NVIDIA Corporation GA107M [GeForce RTX 3050 Mobile] [10de:25a2] (rev a1)\n\tKernel driver in use: {driver}\n'
AMD_IGPU = 'c4:00.0 VGA compatible controller [0300]: Advanced Micro Devices, Inc. [AMD/ATI] Phoenix1 [1002:15bf] (rev c4)\n\tKernel driver in use: amdgpu\n'
AMD_DGPU = '03:00.0 VGA compatible controller [0300]: Advanced Micro Devices, Inc. [AMD/ATI] Navi 33 [Radeon RX 7600M XT] [1002:7480] (rev c1)\n\tKernel driver in use: amdgpu\n'
OTHER = '00:1f.3 Audio device [0403]: Intel Corporation Tiger Lake-LP Smart Sound [8086:a0c8]\n\tKernel driver in use: snd_hda_intel\n'


def build(root, devices):
    """devices: {slot: dict(boot_vga=, runtime=, control=, vram=, card=, outputs=[])}. Returns (sysfs, drm)."""
    sysfs, drm = Path(root) / 'pci', Path(root) / 'drm'
    import shutil; shutil.rmtree(sysfs, ignore_errors=True); shutil.rmtree(drm, ignore_errors=True)
    sysfs.mkdir(); drm.mkdir()
    for slot, info in devices.items():
        base = sysfs / slot
        (base / 'power').mkdir(parents=True)
        (base / 'boot_vga').write_text('1\n' if info.get('boot_vga') else '0\n')
        if info.get('runtime'):
            (base / 'power/runtime_status').write_text(info['runtime'] + '\n')
        if info.get('control'):
            (base / 'power/control').write_text(info['control'] + '\n')
        if info.get('vram'):
            (base / 'mem_info_vram_total').write_text('%d\n' % info['vram'])
        if info.get('card'):
            (drm / info['card']).mkdir()
            (drm / info['card'] / 'device').symlink_to(base)
            for output in info.get('outputs', []):
                (drm / ('%s-%s' % (info['card'], output))).mkdir()
                (drm / ('%s-%s' % (info['card'], output)) / 'status').write_text('connected\n')
    return sysfs, drm


class Detect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def detect(self, lspci, devices, env=None, tools=()):
        sysfs, drm = build(self.root, devices)
        return hybrid_gpu.detect(lspci, str(sysfs), str(drm), env or {}, which=lambda n: '/usr/bin/' + n if n in tools else None, unit_dirs=())

    def test_intel_plus_nvidia_integrated_draws_desktop_dgpu_sleeps(self):
        data = self.detect(INTEL + NVIDIA.format(driver='nvidia') + OTHER, {
            '0000:00:02.0': dict(boot_vga=True, card='card1', outputs=['eDP-1']),
            '0000:01:00.0': dict(runtime='suspended', control='auto', card='card0')})
        self.assertTrue(data['hybrid'])
        self.assertEqual([(g['vendor'], g['kind']) for g in data['gpus']], [('intel', 'integrated'), ('nvidia', 'discrete')])
        self.assertEqual((data['desktopGpu'], data['desktopSource'], data['desktopOnDiscrete']), ('0000:00:02.0', 'boot_vga', False))
        self.assertIs(data['dgpuSleeps'], True)
        self.assertEqual(data['gpus'][0]['outputs'], ['eDP-1'])
        self.assertEqual(data['offload']['command'], hybrid_gpu.NVIDIA_ENV + ' <app>')
        self.assertTrue(data['offload']['installable'])
        self.assertEqual(data['offload']['package'], 'nvidia-prime')

    def test_prime_run_present_is_the_command_and_not_installable(self):
        data = self.detect(INTEL + NVIDIA.format(driver='nvidia'), {'0000:00:02.0': dict(boot_vga=True), '0000:01:00.0': dict(runtime='active')}, tools=('prime-run', 'switcherooctl'))
        self.assertEqual(data['offload']['command'], 'prime-run <app>')
        self.assertFalse(data['offload']['installable'])
        self.assertIs(data['dgpuSleeps'], False)
        self.assertTrue(data['tools']['prime_run'] and data['tools']['switcheroo'] and not data['tools']['supergfxctl'])

    def test_nouveau_uses_dri_prime(self):
        data = self.detect(INTEL + NVIDIA.format(driver='nouveau'), {'0000:00:02.0': dict(boot_vga=True), '0000:01:00.0': {}})
        self.assertEqual(data['offload']['command'], 'DRI_PRIME=1 <app>')
        self.assertFalse(data['offload']['installable'])

    def test_aq_drm_devices_decides_which_gpu_draws_the_desktop(self):
        devices = {'0000:00:02.0': dict(boot_vga=True, card='card1'), '0000:01:00.0': dict(card='card0')}
        data = self.detect(INTEL + NVIDIA.format(driver='nvidia'), devices, env={'AQ_DRM_DEVICES': '/dev/dri/card0:/dev/dri/card1'})
        self.assertEqual((data['desktopGpu'], data['desktopSource'], data['desktopOnDiscrete']), ('0000:01:00.0', 'AQ_DRM_DEVICES', True))

    def test_aq_drm_devices_by_path_with_colons(self):
        devices = {'0000:00:02.0': dict(boot_vga=True), '0000:01:00.0': {}}
        env = {'AQ_DRM_DEVICES': '/dev/dri/by-path/pci-0000:01:00.0-card:/dev/dri/by-path/pci-0000:00:02.0-card'}
        data = self.detect(INTEL + NVIDIA.format(driver='nvidia'), devices, env=env)
        self.assertEqual(data['desktopGpu'], '0000:01:00.0')

    def test_amd_plus_amd_by_vram(self):
        devices = {'0000:c4:00.0': dict(boot_vga=True, vram=512 << 20), '0000:03:00.0': dict(runtime='suspended', vram=8 << 30)}
        data = self.detect(AMD_IGPU + AMD_DGPU, devices)
        kinds = {g['slot']: g['kind'] for g in data['gpus']}
        self.assertEqual(kinds, {'0000:c4:00.0': 'integrated', '0000:03:00.0': 'discrete'})
        self.assertTrue(data['hybrid'])
        self.assertEqual(data['offload']['command'], 'DRI_PRIME=1 <app>')
        self.assertEqual(data['offload']['package'], '')
        self.assertEqual(data['desktopGpu'], '0000:c4:00.0')

    def test_intel_plus_amd_and_amd_plus_nvidia(self):
        data = self.detect(INTEL + AMD_DGPU, {'0000:00:02.0': dict(boot_vga=True), '0000:03:00.0': {}})
        self.assertEqual([g['kind'] for g in data['gpus']], ['integrated', 'discrete'])
        data = self.detect(AMD_IGPU + NVIDIA.format(driver='nvidia'), {'0000:c4:00.0': dict(boot_vga=True), '0000:01:00.0': {}})
        self.assertEqual([g['kind'] for g in data['gpus']], ['integrated', 'discrete'])

    def test_single_gpu_is_not_hybrid_and_has_no_offload(self):
        data = self.detect(INTEL + OTHER, {'0000:00:02.0': dict(boot_vga=True)})
        self.assertFalse(data['hybrid'])
        self.assertEqual(len(data['gpus']), 1)
        self.assertEqual(data['offload']['command'], '')
        self.assertIsNone(data['dgpuSleeps'])
        data = self.detect(NVIDIA.format(driver='nvidia'), {'0000:01:00.0': dict(boot_vga=True)})   # desktop PC: no integrated GPU
        self.assertFalse(data['hybrid'])
        self.assertEqual(data['offload']['command'], '')

    def test_no_gpu_and_missing_sysfs(self):
        data = self.detect(OTHER, {})
        self.assertEqual((data['gpus'], data['hybrid'], data['desktopGpu']), ([], False, ''))
        data = hybrid_gpu.detect('', '/nonexistent/pci', '/nonexistent/drm', {}, which=lambda n: None, unit_dirs=())
        self.assertEqual(data['gpus'], [])
        data = hybrid_gpu.detect(INTEL + NVIDIA.format(driver='nvidia'), '/nonexistent/pci', '/nonexistent/drm', {}, which=lambda n: None, unit_dirs=())
        self.assertEqual(len(data['gpus']), 2)                       # no sysfs: still lists them, sleep state unknown
        self.assertIsNone(data['dgpuSleeps'])
        self.assertEqual(data['desktopSource'], 'unknown')

    def test_lspci_short_slot_and_class_filter(self):
        parsed = hybrid_gpu.parse_lspci(INTEL + OTHER)
        self.assertEqual([g['slot'] for g in parsed], ['0000:00:02.0'])
        self.assertEqual(parsed[0]['driver'], 'i915')
        self.assertEqual(hybrid_gpu.parse_lspci('garbage\n\tKernel driver in use: x\n'), [])

    def test_read_only_and_wired_in(self):
        source = (ROOT / 'desktop/lib/windoesnot/hybrid_gpu.py').read_text()
        self.assertNotIn('.write', source)
        card = (ROOT / 'desktop/config/quickshell/default/settings/KernelCategory.qml').read_text()
        self.assertIn('Tools.HybridGpuCard', card)
        self.assertIn('hybrid_gpu.py', (ROOT / 'packaging/PKGBUILD.in').read_text())


if __name__ == '__main__':
    unittest.main()
