# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate bootloader choices and install their exact target dependencies."""
import json
import subprocess

import libcalamares
from pathlib import Path

XBOOTLDR = 'bc13c2ff-59e6-4262-a352-b275fd6f7172'


def mark_separate_boot(root):
    """Next to a small existing ESP the installer creates its own FAT /boot (kernels). Windows would give that
    plain "basic data" partition a drive letter, so mark it as the Extended Boot Loader partition. Best effort."""
    try:
        if subprocess.run(['findmnt', '--mountpoint', str(root / 'boot/efi')], capture_output=True, timeout=30).returncode:
            return
        info = json.loads(subprocess.run(['findmnt', '--json', '--mountpoint', str(root / 'boot'), '--output', 'SOURCE,FSTYPE'],
                                         capture_output=True, text=True, timeout=30, check=True).stdout)['filesystems'][0]
        if info['fstype'] != 'vfat':
            return
        part = subprocess.run(['lsblk', '--json', '--output', 'PKNAME,PARTN,PTTYPE', info['source']], capture_output=True,
                              text=True, timeout=30, check=True).stdout
        entry = json.loads(part)['blockdevices'][0]
        if entry.get('pttype') != 'gpt' or not entry.get('pkname') or not entry.get('partn'):
            return
        subprocess.run(['sfdisk', '--part-type', '/dev/' + entry['pkname'], str(entry['partn']), XBOOTLDR],
                       capture_output=True, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError) as error:
        libcalamares.utils.warning('Could not mark /boot as boot loader partition: ' + str(error))


def pretty_name():
    return 'Bootloader vorbereiten' if str(libcalamares.globalstorage.value('locale')).startswith('de') else 'Prepare bootloader'


def run():
    bootloader = libcalamares.globalstorage.value('packagechooser_bootloader')
    firmware = libcalamares.globalstorage.value('firmwareType')
    mode = libcalamares.job.configuration.get('mode')
    if bootloader not in ('grub', 'refind', 'systemd-boot', 'limine') or firmware not in ('efi', 'bios') or mode not in ('offline', 'online'):
        return ('Invalid installation choices', 'Return to the bootloader page and select a supported option.')
    if firmware != 'efi' and bootloader in ('refind', 'systemd-boot', 'limine'):
        return ('UEFI required', 'Choose GRUB for a BIOS installation.')
    if mode == 'online':
        # unpackfs contains a clean, empty resolver. networkcfg runs later; use
        # the live connection's resolver for this first target download too.
        value = libcalamares.globalstorage.value('rootMountPoint')
        if not isinstance(value, str) or not value:
            return ('Installation target is missing', 'No root mount point was provided.')
        target = Path(value).resolve()
        if target == Path('/') or not (target / 'etc/windoesnot-image-build').is_file():
            return ('Invalid installation target', 'Refusing to modify the live root.')
        resolver = target / 'etc/resolv.conf'
        contents = Path('/etc/resolv.conf').read_bytes()
        resolver.unlink(missing_ok=True)
        resolver.write_bytes(contents)
    command = ['/usr/bin/env', 'WINDOESNOT_INSTALL_TARGET=1', '/usr/bin/python3', '/usr/share/windoesnot/iso/installation.py', 'prepare', '--bootloader', bootloader, '--firmware', firmware, '--mode', mode]
    try:
        result = libcalamares.utils.target_env_call(command)
        if result:
            return ('Bootloader preparation failed', 'Required packages could not be installed. See the log; online mode requires access to the ISO snapshot packages.')
    except Exception as error:
        return ('Bootloader preparation failed', str(error))
    value = libcalamares.globalstorage.value('rootMountPoint')
    if isinstance(value, str) and value:
        mark_separate_boot(Path(value))
    return None
