"""Shared fixtures for the boot fallback tests: golden Limine and rEFInd configurations and a fake installed tree."""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import boot_fallback as bf  # noqa: E402

LIMINE = '''wallpaper: boot():/EFI/limine/background.png
interface_branding_color: fe6f2d
timeout: 5

/+WinDoesNot
comment: machine-id=0123456789abcdef0123456789abcdef
//linux-cachyos
    protocol: linux
    path: boot():/vmlinuz-linux-cachyos
    cmdline: root=UUID=1111 rw quiet
    module_path: boot():/initramfs-linux-cachyos.img
//linux-cachyos-lts
    protocol: linux
    path: boot():/vmlinuz-linux-cachyos-lts
    cmdline: root=UUID=1111 rw quiet
    module_path: boot():/initramfs-linux-cachyos-lts.img

/WinDoesNot Recovery
    protocol: efi
    path: boot():/EFI/Linux/cachyos-recovery.efi
'''

LIMINE_ARMED_LTS = bf.MARKER + '\ndefault_entry: 3\n' + LIMINE
LIMINE_ARMED_RECOVERY = bf.MARKER + '\ndefault_entry: 4\n' + LIMINE

LIMINE_WITH_DEFAULT = LIMINE.replace('timeout: 5\n', 'timeout: 5\ndefault_entry: 2\n')
LIMINE_WITH_DEFAULT_ARMED = LIMINE.replace('timeout: 5\n', 'timeout: 5\n' + bf.MARKER + '\ndefault_entry: 3\n')

REFIND = '''timeout 10
use_graphics_for linux
include themes/windoesnot/theme.conf
include windoesnot-linux.conf
default_selection "WinDoesNot (linux-cachyos)"
include windoesnot-recovery.conf
'''
REFIND_LINUX = '''menuentry "WinDoesNot (linux-cachyos)" {
    loader /vmlinuz-linux-cachyos
    initrd /initramfs-linux-cachyos.img
    options "root=UUID=1111 rw"
}

menuentry "WinDoesNot (linux-cachyos-lts)" {
    loader /vmlinuz-linux-cachyos-lts
    initrd /initramfs-linux-cachyos-lts.img
    options "root=UUID=1111 rw"
}
'''
REFIND_RECOVERY = '''# Written by WinDoesNot
dont_scan_files +,cachyos-recovery.efi
menuentry "WinDoesNot Recovery" {
    icon /EFI/refind/themes/windoesnot/icons/os_linux.png
    loader /EFI/Linux/cachyos-recovery.efi
}
'''
REFIND_ARMED_LTS = REFIND.replace('default_selection "WinDoesNot (linux-cachyos)"\n',
                                  bf.MARKER + '\ndefault_selection "WinDoesNot (linux-cachyos-lts)"\n')
REFIND_ARMED_RECOVERY = REFIND.replace('default_selection "WinDoesNot (linux-cachyos)"\n',
                                       bf.MARKER + '\ndefault_selection "WinDoesNot Recovery"\n')


def make_root(loader, config=None, health=True, health_enabled=False, extra=None):
    """Returns (TemporaryDirectory, root Path) with the files the helper looks at."""
    handle = tempfile.TemporaryDirectory(prefix='wdn-fallback-')
    root = Path(handle.name)
    (root / 'var/lib/windoesnot').mkdir(parents=True)
    (root / 'var/lib/windoesnot/installation.json').write_text(json.dumps({'bootloader': loader}))
    if health:
        (root / 'usr/bin').mkdir(parents=True)
        (root / 'usr/bin/windoesnot-boot-health').write_text('#!/bin/sh\n')
    if health_enabled:
        target = root / bf.HEALTH_ENABLED
        target.parent.mkdir(parents=True)
        target.write_text('x')
    if loader == 'limine':
        (root / 'boot').mkdir()
        (root / bf.LIMINE_CONF).write_text(LIMINE if config is None else config)
    else:
        directory = root / 'boot/EFI/refind'
        directory.mkdir(parents=True)
        (directory / 'refind.conf').write_text(REFIND if config is None else config)
        (directory / 'windoesnot-linux.conf').write_text(REFIND_LINUX)
        (directory / 'windoesnot-recovery.conf').write_text(REFIND_RECOVERY)
    for name in (bf.NORMAL_KERNEL, bf.LTS_KERNEL, 'initramfs-linux-cachyos.img',
                 'initramfs-linux-cachyos-lts.img', 'EFI/Linux/' + bf.RECOVERY_UKI):
        path = root / 'boot' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'boot image')
    for name, text in (extra or {}).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return handle, root


class Systemctl:
    """Replaces bf.systemctl: records the calls."""
    def __init__(self, code=0):
        self.calls, self.code = [], code

    def __call__(self, root, *args):
        self.calls.append(args)
        import subprocess
        return subprocess.CompletedProcess(args, self.code, '', 'failed' if self.code else '')
