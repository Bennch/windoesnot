#!/usr/bin/env python3
"""Boot diagnosis: fixture trees for ok / warn / bad, efibootmgr parsing, fstab resolution, mount flags."""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rescue_fixtures as fx
from rescue_fixtures import rescue

EFI = ('BootCurrent: 0001\nBoot0001* WinDoesNot\tHD(1,GPT,' + fx.ESP_PARTUUID.upper() + ',0x800,0x100000)/File(\\EFI\\systemd\\systemd-bootx64.efi)\n'
       'Boot0002  Old\tHD(1,GPT,' + fx.ESP_PARTUUID + ',0x800,0x100000)/File(\\EFI\\BOOT\\BOOTX64.EFI)\n')
flat = rescue.flatten(fx.lsblk())
esp = [d for d in flat if d['path'] == '/dev/vda1'][0]


def status(results):
    return {r['id']: r['status'] for r in results}


def checks(root, **kw):
    record = rescue.read_record(Path(root))
    fstab = rescue.parse_fstab((Path(root) / 'etc/fstab').read_text())
    args = dict(esp_item=esp, esp_mounted=True, efi_live=True, efibootmgr_text=EFI, root_mounts=True)
    args.update(kw)
    return rescue.run_checks(Path(root), record, args['esp_item'], args['esp_mounted'], fstab, flat, args['efi_live'], args['efibootmgr_text'], args['root_mounts'])


assert [d['uuid'] for d in rescue.candidates(flat)] == [fx.SYSTEM_ID], 'live system, squashfs and ESP must not be candidates'
entries = rescue.parse_efibootmgr(EFI)
assert entries[0] == {'num': '0001', 'active': True, 'label': 'WinDoesNot', 'partuuid': fx.ESP_PARTUUID, 'loader': '/efi/systemd/systemd-bootx64.efi'}
assert not entries[1]['active']
assert rescue.ro_options('ext4').endswith('noload') and 'norecovery' in rescue.ro_options('xfs') and 'nologreplay' in rescue.ro_options('btrfs')
assert all(rescue.ro_options(f).startswith('ro,') for f in ('ext4', 'xfs', 'btrfs', 'vfat'))

with tempfile.TemporaryDirectory() as tmp:
    root = fx.make_system(tmp)
    result = status(checks(root))
    assert result == {'mount': 'ok', 'kernel': 'ok', 'entries': 'ok', 'loader': 'ok', 'firmware': 'ok', 'fstab': 'ok'}, result
    assert rescue.worst(checks(root)) == 'ok'
    # no active matching firmware entry
    result = status(checks(root, efibootmgr_text='Boot0002* Other\tHD(1,GPT,' + fx.ESP_PARTUUID + ',0x800,0x1)/File(\\EFI\\foo.efi)\n'))
    assert result['firmware'] == 'bad'
    # entry on a different partition does not count
    other = EFI.replace(fx.ESP_PARTUUID.upper(), 'cccccccc-0000-4000-8000-000000000009')
    assert status(checks(root, efibootmgr_text=other))['firmware'] == 'bad'
    # legacy boot session: cannot check, warn only
    assert status(checks(root, efi_live=False))['firmware'] == 'warn'
    # missing initramfs
    (root / 'boot/initramfs-linux-cachyos-lts.img').unlink()
    assert status(checks(root))['kernel'] == 'bad'
    (root / 'boot/initramfs-linux-cachyos-lts.img').write_bytes(b'i')
    # entry pointing at a missing kernel
    (root / 'boot/loader/entries/linux-cachyos.conf').write_text('title X\nlinux /vmlinuz-gone\n')
    assert status(checks(root))['entries'] == 'bad'
    # loader file missing (ESP file names are matched case-insensitively)
    (root / 'boot/EFI/systemd/systemd-bootx64.efi').rename(root / 'boot/EFI/systemd/SYSTEMD-BOOTX64.EFI')
    assert status(checks(root))['loader'] == 'ok'
    (root / 'boot/EFI/systemd/SYSTEMD-BOOTX64.EFI').unlink()
    assert status(checks(root))['loader'] == 'bad'
    # fstab: unknown UUID is bad, with nofail only a warning
    (root / 'etc/fstab').write_text('UUID=DEAD-BEEF /data ext4 rw 0 2\n')
    assert status(checks(root))['fstab'] == 'bad'
    (root / 'etc/fstab').write_text('UUID=DEAD-BEEF /data ext4 rw,nofail 0 2\nLABEL=x /y ext4 rw 0 2\n')
    assert status(checks(root))['fstab'] == 'bad'
    (root / 'etc/fstab').write_text('UUID=DEAD-BEEF /data ext4 rw,nofail 0 2\ntmpfs /tmp tmpfs rw 0 0\n')
    assert status(checks(root))['fstab'] == 'warn'
    # ESP unreadable: kernels are not visible, and the message says why
    esp_missing = fx.make_system(tempfile.mkdtemp(), with_esp=False)
    result = checks(esp_missing, esp_mounted=False)
    assert status(result)['kernel'] == 'bad' and 'ESP' in [r for r in result if r['id'] == 'kernel'][0]['text']
    assert status(checks(root, root_mounts=False))['mount'] == 'bad'

# GRUB BIOS tree
with tempfile.TemporaryDirectory() as tmp:
    root = fx.make_system(tmp, 'grub', 'bios')
    result = status(checks(root, esp_item=None, esp_mounted=False))
    assert result['entries'] == 'bad' and 'loader' not in result and 'firmware' not in result
    (root / 'boot/grub/i386-pc').mkdir(parents=True)
    (root / 'boot/grub/grub.cfg').write_text('menuentry "x" {\n}\n')
    assert status(checks(root, esp_item=None, esp_mounted=False))['entries'] == 'ok'

# diagnose() end to end with a fake runner: read-only mounts, in order, root first, ESP on the fstab mount point
with tempfile.TemporaryDirectory() as tmp:
    fx.make_system(Path(tmp) / 'root')
    runner = fx.Runner(outputs={'efibootmgr': EFI})
    class Dirs:
        n = 0
        def __call__(self):
            Dirs.n += 1
            class T:
                def __enter__(s): return str(Path(tmp) / 'root')
                def __exit__(s, *a): return False
            return T()
    env = rescue.Env(lsblk=fx.lsblk, runner=runner, tempdir=Dirs(), efi_present=lambda: True)
    data = rescue.diagnose(env, fx.SYSTEM_ID)
    assert data['ok'] and data['worst'] == 'ok' and data['can_repair'] and len(data['token']) == 32, data
    mounts = [c for c in runner.calls if c[0] == 'mount']
    assert mounts[0][:3] == ['mount', '-o', 'ro,nodev,noexec,nosuid,noload'] and mounts[0][3] == '/dev/vda2', mounts
    assert mounts[1][3] == '/dev/vda1' and mounts[1][4].endswith('/boot') and 'ro,' in mounts[1][2]
    assert not any('rw' in c[2].split(',') for c in mounts), 'diagnosis must never mount read-write'
    assert [c[0] for c in runner.calls if c[0] in ('mount', 'umount')] == ['mount', 'mount', 'umount', 'umount']
    try:
        rescue.diagnose(env, 'not-a-system')
    except (ValueError, rescue.RescueError):
        pass
    else:
        raise AssertionError('unknown system accepted')
print('PASS: rescue diagnosis (ok/warn/bad fixtures, efibootmgr, fstab, case-insensitive ESP, read-only mounts)')
