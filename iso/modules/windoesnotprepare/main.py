# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate bootloader choices and install their exact target dependencies."""
import json
import subprocess

import libcalamares
from pathlib import Path

XBOOTLDR = 'bc13c2ff-59e6-4262-a352-b275fd6f7172'


def text(de, en):
    return de if str(libcalamares.globalstorage.value('locale')).startswith('de') else en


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
    return text('Bootloader vorbereiten', 'Prepare bootloader')


def run():
    bootloader = libcalamares.globalstorage.value('packagechooser_bootloader')
    firmware = libcalamares.globalstorage.value('firmwareType')
    mode = libcalamares.job.configuration.get('mode')
    if bootloader not in ('grub', 'refind', 'systemd-boot', 'limine') or firmware not in ('efi', 'bios') or mode not in ('offline', 'online'):
        return (text('Ungültige Installationsauswahl', 'Invalid installation choices'),
                text('Gehe zurück zur Bootloader-Seite und wähle eine unterstützte Option.', 'Return to the bootloader page and select a supported option.'))
    if firmware != 'efi' and bootloader in ('refind', 'systemd-boot', 'limine'):
        return (text('UEFI erforderlich', 'UEFI required'), text('Wähle GRUB für eine BIOS-Installation.', 'Choose GRUB for a BIOS installation.'))
    if mode == 'online':
        # unpackfs contains a clean, empty resolver. networkcfg runs later; use
        # the live connection's resolver for this first target download too.
        value = libcalamares.globalstorage.value('rootMountPoint')
        if not isinstance(value, str) or not value:
            return (text('Installationsziel fehlt', 'Installation target is missing'),
                    text('Es wurde kein Einhängepunkt für das Zielsystem angegeben.', 'No root mount point was provided.'))
        target = Path(value).resolve()
        if target == Path('/') or not (target / 'etc/windoesnot-image-build').is_file():
            return (text('Ungültiges Installationsziel', 'Invalid installation target'),
                    text('Das laufende Live-System darf nicht verändert werden.', 'Refusing to modify the live root.'))
        try:
            resolver = target / 'etc/resolv.conf'
            contents = Path('/etc/resolv.conf').read_bytes()
            resolver.unlink(missing_ok=True)
            resolver.write_bytes(contents)
        except OSError as error:
            libcalamares.utils.warning('windoesnotprepare: resolver setup failed: ' + str(error))
            return (text('Bootloader-Vorbereitung fehlgeschlagen', 'Bootloader preparation failed'),
                    text('Die Netzwerkauflösung im Zielsystem konnte nicht eingerichtet werden. Einzelheiten stehen im Installationsprotokoll.',
                         'Could not set up network resolution in the installation target. See the installation log for details.'))
    command = ['/usr/bin/env', 'WINDOESNOT_INSTALL_TARGET=1', '/usr/bin/python3', '/usr/share/windoesnot/iso/installation.py', 'prepare', '--bootloader', bootloader, '--firmware', firmware, '--mode', mode]
    try:
        result = libcalamares.utils.target_env_call(command)
        if result:
            return (text('Bootloader-Vorbereitung fehlgeschlagen', 'Bootloader preparation failed'),
                    text('Benötigte Pakete konnten nicht installiert werden. Prüfe das Installationsprotokoll; der Online-Modus benötigt Zugriff auf die ISO-Snapshot-Pakete.',
                         'Required packages could not be installed. See the log; online mode requires access to the ISO snapshot packages.'))
    except Exception as error:
        libcalamares.utils.warning('windoesnotprepare: ' + str(error))
        return (text('Bootloader-Vorbereitung fehlgeschlagen', 'Bootloader preparation failed'),
                text('Einzelheiten stehen im Installationsprotokoll.', 'See the installation log for details.'))
    value = libcalamares.globalstorage.value('rootMountPoint')
    if isinstance(value, str) and value:
        mark_separate_boot(Path(value))
    return None
