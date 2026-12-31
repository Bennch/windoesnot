"""Shared fixtures for the rescue tests: fake lsblk data, fake runner, and an installed-system tree."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
sys.path.insert(0, str(ROOT / 'iso'))
import rescue  # noqa: E402

ESP_TYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
ESP_PARTUUID = 'aaaaaaaa-0000-4000-8000-000000000001'
LSBLK = {'blockdevices': [{'path': '/dev/vda', 'type': 'disk', 'size': 100, 'children': [
    {'path': '/dev/vda1', 'type': 'part', 'fstype': 'vfat', 'uuid': 'ABCD-1234', 'partuuid': ESP_PARTUUID, 'parttype': ESP_TYPE, 'size': 10, 'pkname': '/dev/vda'},
    {'path': '/dev/vda2', 'type': 'part', 'fstype': 'ext4', 'uuid': '11111111-2222-3333-4444-555555555555', 'partuuid': 'bbbb', 'size': 90, 'pkname': '/dev/vda'}]},
    {'path': '/dev/sr0', 'type': 'rom', 'fstype': 'squashfs', 'uuid': '2026-01-01', 'size': 5, 'mountpoints': ['/run/archiso/bootmnt']},
    {'path': '/dev/loop0', 'type': 'loop', 'fstype': 'ext4', 'uuid': '99999999-9999-9999-9999-999999999999', 'size': 5, 'mountpoints': ['/']}]}
SYSTEM_ID = '11111111-2222-3333-4444-555555555555'


def lsblk():
    return json.loads(json.dumps(LSBLK))


class Runner:
    """Records every argv; `fail` maps a command word to a return code; `files` copies a fixture on mount."""
    def __init__(self, fail=None, outputs=None):
        self.calls, self.inputs, self.fail, self.outputs = [], [], fail or {}, outputs or {}

    def __call__(self, argv, input=None, timeout=120):
        self.calls.append([str(a) for a in argv])
        self.inputs.append(input)
        code = 0
        for word, value in self.fail.items():
            if word in argv:
                code = value
        return subprocess.CompletedProcess(argv, code, self.outputs.get(argv[0] if argv[0] != 'chroot' else 'chroot', ''), 'boom' if code else '')


def make_system(root, bootloader='systemd-boot', firmware='efi', with_esp=True):
    root = Path(root)
    shutil.rmtree(root, ignore_errors=True)
    (root / 'etc').mkdir(parents=True, exist_ok=True)
    (root / 'etc/os-release').write_text('PRETTY_NAME="WinDoesNot"\n')
    (root / 'etc/fstab').write_text('UUID=ABCD-1234 /boot vfat rw 0 2\nUUID=11111111-2222-3333-4444-555555555555 / ext4 rw 0 1\n')
    (root / 'etc/passwd').write_text('root:x:0:0::/root:/bin/bash\nanna:x:1000:1000::/home/anna:/bin/bash\n'
                                     'daemon:x:2:2::/:/usr/bin/nologin\nbot:x:1001:1001::/home/bot:/usr/bin/nologin\n')
    (root / 'var/lib/windoesnot').mkdir(parents=True)
    (root / 'var/lib/windoesnot/installation.json').write_text(json.dumps({'schema_version': 1, 'mode': 'offline', 'bootloader': bootloader, 'firmware': firmware, 'filesystem': 'ext4'}))
    boot = root / 'boot'
    boot.mkdir()
    if with_esp:
        for k in ('linux-cachyos', 'linux-cachyos-lts'):
            (boot / ('vmlinuz-' + k)).write_bytes(b'k')
            (boot / ('initramfs-' + k + '.img')).write_bytes(b'i')
        if bootloader == 'systemd-boot':
            (boot / 'loader/entries').mkdir(parents=True)
            (boot / 'loader/entries/linux-cachyos.conf').write_text('title X\nlinux /vmlinuz-linux-cachyos\ninitrd /initramfs-linux-cachyos.img\n')
            (boot / 'EFI/systemd').mkdir(parents=True)
            (boot / 'EFI/systemd/systemd-bootx64.efi').write_bytes(b'e')
    return root
