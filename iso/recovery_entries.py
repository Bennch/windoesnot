#!/usr/bin/env python3
"""Boot menu entries for the recovery image (UEFI), branded for WinDoesNot, in all four bootloaders.

CachyOS ships the recovery image as a unified kernel image, <boot filesystem>/EFI/Linux/cachyos-recovery.efi, whose own
name is CachyOS-branded and which we cannot rebuild. Every function here is pure (inputs -> file contents);
`configure()` is the only one that touches files, and it never raises: an entry is an extra and must never abort an
installation. Nothing happens on BIOS or when the image is missing.

Assumptions about each loader (not verified on real hardware):
  systemd-boot  auto-discovers the UKI as "CachyOS Recovery". Our type 1 entry file cachyos-recovery.efi.conf was meant to
                replace it, but it does not (measured 2026-11-30 in a VM install: both entries are listed, also under the
                id without '.efi'). The discovered one sorts first, so `default @saved` booted it on the first start:
                loader.conf therefore gets `default linux-cachyos*` (see sdboot_loader_conf).
  GRUB          chainloads the UKI; the firmware then finds the root.addon.efi in cachyos-recovery.efi.extra.d itself.
  Limine        limine-entry-tool adds its own entry; we only rename it (or add one when none exists).
  rEFInd        a manual stanza; its volume is set to the filesystem that holds the UKI.
"""
import os
from pathlib import Path
import re
import subprocess
import sys

UKI = '/EFI/Linux/cachyos-recovery.efi'
IMAGE = 'usr/lib/cachyos-recovery/cachyos-recovery.efi'
TITLES = {'en': 'WinDoesNot Recovery', 'de': 'WinDoesNot Wiederherstellung'}
SDBOOT_ENTRY = 'linux-cachyos-recovery.conf'
LEGACY_SDBOOT_ENTRY = 'cachyos-recovery.efi.conf'
GRUB_SCRIPT = 'etc/grub.d/45_windoesnot_recovery'
REFIND_FILE = 'windoesnot-recovery.conf'
REFIND_ICON = '/EFI/refind/themes/windoesnot/icons/os_linux.png'


def language(locale):
    """'de_DE.UTF-8' -> 'de'; anything else -> 'en'."""
    return 'de' if str(locale or '').lower().startswith('de') else 'en'


def title(lang):
    return TITLES.get(lang, TITLES['en'])


def sdboot_entry(name):
    # This ID matches loader.conf's linux-cachyos* glob. The ordered sort keys
    # of main/recovery/LTS make recovery the next *eligible* entry after main
    # reaches +0-N; the separate, auto-discovered UKI cannot match that glob.
    return 'title ' + name + '\nsort-key windoesnot-2-recovery\nefi ' + UKI + '\n'


def sdboot_counting_ready(root):
    entries = root / 'boot/loader/entries'
    for filename, key in (('linux-cachyos.conf', 'windoesnot-1-main'),
                          ('linux-cachyos-lts.conf', 'windoesnot-3-lts')):
        path = entries / filename
        if not path.is_file() or path.is_symlink() or 'sort-key ' + key not in path.read_text():
            return False
    return True


def grub_script(name, boot_uuid, mountpoint='/boot'):
    """/etc/grub.d drop-in, searching the filesystem that actually holds the UKI."""
    if not re.fullmatch(r'[0-9A-Za-z-]+', boot_uuid or ''):
        raise ValueError('Invalid recovery filesystem UUID')
    if mountpoint not in ('/boot', '/boot/efi'):
        raise ValueError('Invalid recovery mountpoint')
    quoted = "'" + name.replace("'", "'\\''") + "'"
    return ('#!/bin/sh\n# WinDoesNot: recovery image on ' + mountpoint + '. Written by installation.py.\n'
            '[ -f ' + mountpoint + UKI + ' ] || exit 0\n'
            "cat <<'EOF'\n"
            'menuentry ' + quoted + ' --class windoesnot --class recovery --id windoesnot-recovery {\n'
            '    insmod part_gpt\n    insmod fat\n    insmod chain\n'
            '    search --no-floppy --fs-uuid --set=root ' + boot_uuid + '\n'
            '    chainloader ' + UKI + '\n'
            '}\nEOF\n')


def refind_stanza(name, partuuid=None):
    volume = '    volume ' + partuuid + '\n' if partuuid and re.fullmatch(r'[0-9A-Fa-f-]+', partuuid) else ''
    return ('# Written by WinDoesNot; rEFInd would otherwise list the CachyOS-named image a second time.\n'
            'dont_scan_files +,cachyos-recovery.efi\n'
            'menuentry "' + name + '" {\n'
            '    icon ' + REFIND_ICON + '\n' + volume +
            '    loader ' + UKI + '\n}\n')


def limine_entry(name):
    return '/' + name + '\n    protocol: efi\n    path: boot():' + UKI + '\n'


def limine_apply(text, name):
    """Rename the CachyOS-branded recovery entry; add ours when limine-entry-tool left none. Idempotent."""
    lines = text.split('\n')
    found = False
    for index, line in enumerate(lines):
        heading = re.match(r'^(/+)[ \t]*(.*)$', line)
        if heading and re.search(r'recovery', heading[2], re.I) and re.search(r'cachyos|windoesnot', heading[2], re.I):
            lines[index] = heading[1] + name
            found = True
        elif line.startswith('comment:') and re.search(r'cachyos recovery', line, re.I):
            lines[index] = re.sub(r'(?i)cachyos recovery', name, line)
    result = '\n'.join(lines)
    # An entry the tool wrote with an unexpected heading is left alone: a duplicate would be worse.
    if not found and 'cachyos-recovery.efi' not in result:
        result = result.rstrip('\n') + '\n\n' + limine_entry(name)
    return result if result.endswith('\n') else result + '\n'


SDBOOT_DEFAULT = 'default linux-cachyos*'


def sdboot_loader_conf(text):
    """loader.conf with the default pointing at the normal kernel entries.

    The CachyOS installer writes `default @saved` (the entry booted last). A fresh installation has none saved, so
    systemd-boot takes the first entry of the menu: since the recovery image exists, that is the auto-discovered
    "CachyOS Recovery" UKI, and the new system booted into the recovery menu (found 2026-11-30 in a VM install).
    The glob picks linux-cachyos.conf, or linux-cachyos-lts.conf when that is the only kernel. A default somebody set
    on purpose (anything other than @saved) stays."""
    lines = text.splitlines()
    result, seen = [], False
    for line in lines:
        match = re.match(r'\s*default\s+(\S+)', line)
        if match:
            seen = True
            result.append(SDBOOT_DEFAULT if match.group(1) == '@saved' else line)
        else:
            result.append(line)
    if not seen:
        result.insert(0, SDBOOT_DEFAULT)
    return '\n'.join(result) + '\n'


def write_if_changed(path, text, mode=0o644):
    path = Path(path)
    if path.is_file() and path.read_text() == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    return True


def esp_ids(target=None):
    if target is None:
        target = '/boot'
    out = subprocess.run(['findmnt', '-n', '-o', 'UUID,PARTUUID', '--target', target], capture_output=True,
                         text=True, timeout=30, check=False).stdout.split()
    return (out[0] if out else None), (out[1] if len(out) > 1 else None)


def installed_image_mount(root):
    """Find the deployed image, never infer its location from the source package."""
    for mount in ('/boot', '/boot/efi'):
        if (root / mount.lstrip('/') / UKI.lstrip('/')).is_file() and (root / mount.lstrip('/') / 'EFI/Linux/cachyos-recovery.efi.extra.d/root.addon.efi').is_file():
            return mount
    return None


def configure(bootloader, firmware, root=Path('/'), locale=None, ids=esp_ids):
    """Returns the changed paths (strings); [] when nothing applies or anything failed."""
    root = Path(root)
    mount = installed_image_mount(root)
    if firmware != 'efi' or not mount:
        return []
    name = title(language(locale))
    changed = []
    try:
        if bootloader == 'systemd-boot':
            ready = sdboot_counting_ready(root)
            path = root / 'boot/loader/entries' / (SDBOOT_ENTRY if ready else LEGACY_SDBOOT_ENTRY)
            entry_text = sdboot_entry(name) if ready else 'title ' + name + '\nsort-key windoesnot-z-recovery\nefi ' + UKI + '\n'
            if write_if_changed(path, entry_text):
                changed.append(str(path))
            conf = root / 'boot/loader/loader.conf'
            if conf.is_file() and write_if_changed(conf, sdboot_loader_conf(conf.read_text())):
                changed.append(str(conf))
        elif bootloader == 'grub':
            uuid = ids(mount)[0]
            if not uuid:
                raise RuntimeError('Recovery filesystem UUID unknown')
            path = root / GRUB_SCRIPT
            if write_if_changed(path, grub_script(name, uuid, mount), 0o755):
                changed.append(str(path))
        elif bootloader == 'limine':
            path = root / 'boot/limine.conf'
            text = path.read_text()
            result = limine_apply(text, name)
            if result != text:
                path.write_text(result)
                changed.append(str(path))
        elif bootloader == 'refind':
            directory = root / 'boot/EFI/refind'
            path = directory / REFIND_FILE
            if write_if_changed(path, refind_stanza(name, ids(mount)[1])):
                changed.append(str(path))
            main = directory / 'refind.conf'
            text = main.read_text()
            if not re.search(r'(?m)^\s*include\s+' + re.escape(REFIND_FILE) + r'\s*$', text):
                main.write_text(text.rstrip() + '\ninclude ' + REFIND_FILE + '\n')
                changed.append(str(main))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print('Recovery boot entry not configured:', error, file=sys.stderr)
        return []
    return changed
