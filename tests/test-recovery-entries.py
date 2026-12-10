#!/usr/bin/env python3
"""Branded recovery entries for all four bootloaders: golden outputs, languages, idempotency, skips. No root needed."""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'iso'))
import recovery_entries as r

EN, DE = 'WinDoesNot Recovery', 'WinDoesNot Wiederherstellung'
assert r.title(r.language('de_DE.UTF-8')) == DE and r.title(r.language('en_US.UTF-8')) == EN
assert r.title(r.language(None)) == EN and r.title(r.language('')) == EN

assert r.sdboot_entry(DE) == ('title WinDoesNot Wiederherstellung\nsort-key windoesnot-2-recovery\n'
                              'efi /EFI/Linux/cachyos-recovery.efi\n')
grub = r.grub_script(EN, 'ABCD-1234')
assert "menuentry 'WinDoesNot Recovery' --class windoesnot --class recovery --id windoesnot-recovery {" in grub
assert 'search --no-floppy --fs-uuid --set=root ABCD-1234\n    chainloader /EFI/Linux/cachyos-recovery.efi\n' in grub
assert grub.startswith('#!/bin/sh\n') and 'CachyOS' not in grub.replace('cachyos-recovery', '')
for bad in ('', None, 'a b', 'x;rm'):
    try:
        r.grub_script(EN, bad)
        raise AssertionError('accepted ' + repr(bad))
    except ValueError:
        pass
assert r.refind_stanza(DE, '1234-ab') == (
    '# Written by WinDoesNot; rEFInd would otherwise list the CachyOS-named image a second time.\n'
    'dont_scan_files +,cachyos-recovery.efi\n'
    'menuentry "WinDoesNot Wiederherstellung" {\n'
    '    icon /EFI/refind/themes/windoesnot/icons/os_linux.png\n    volume 1234-ab\n'
    '    loader /EFI/Linux/cachyos-recovery.efi\n}\n')
assert 'volume' not in r.refind_stanza(EN, None) and 'volume' not in r.refind_stanza(EN, 'x;y')

# Limine: rename the tool's entry, add ours when absent, never duplicate.
tool = 'timeout: 5\n/+WinDoesNot\n    comment: x\n\n/CachyOS Recovery\n    protocol: efi\n    path: boot():/EFI/Linux/cachyos-recovery.efi\n'
renamed = r.limine_apply(tool, DE)
assert '/WinDoesNot Wiederherstellung\n' in renamed and 'CachyOS Recovery' not in renamed
assert renamed.count('cachyos-recovery.efi') == 1 and r.limine_apply(renamed, DE) == renamed
added = r.limine_apply('timeout: 5\n/+WinDoesNot\n', EN)
assert added.endswith('/WinDoesNot Recovery\n    protocol: efi\n    path: boot():/EFI/Linux/cachyos-recovery.efi\n')
assert r.limine_apply(added, EN) == added
assert r.limine_apply(added, DE).count('cachyos-recovery.efi') == 1  # language change renames, no duplicate

def ids(mount):
    assert mount == '/boot'
    return 'ABCD-1234', 'ab12-34'

def tree(directory, image=True):
    root = Path(directory)
    if image:
        (root / r.IMAGE).parent.mkdir(parents=True)
        (root / r.IMAGE).touch()
        deployed = root / 'boot' / r.UKI.lstrip('/')
        deployed.parent.mkdir(parents=True, exist_ok=True)
        deployed.touch()
        addon = root / 'boot/EFI/Linux/cachyos-recovery.efi.extra.d/root.addon.efi'
        addon.parent.mkdir(parents=True, exist_ok=True)
        addon.touch()
    (root / 'boot/EFI/refind').mkdir(parents=True)
    (root / 'boot/EFI/refind/refind.conf').write_text('timeout 20\n')
    (root / 'boot/limine.conf').write_text('timeout: 5\n/+WinDoesNot\n')
    (root / 'boot/loader').mkdir(parents=True, exist_ok=True)
    (root / 'boot/loader/loader.conf').write_text('default @saved\ntimeout 5\nconsole-mode keep\n')
    return root

with tempfile.TemporaryDirectory(prefix='wdn-recovery-entries-') as tmp:
    root = tree(tmp)
    sd = r.configure('systemd-boot', 'efi', root, 'de_DE.UTF-8', ids)
    assert sd == [str(root / 'boot/loader/entries/cachyos-recovery.efi.conf'), str(root / 'boot/loader/loader.conf')]
    # A fresh install has no saved entry: `default @saved` would pick the first menu entry, the auto-discovered recovery UKI
    assert (root / 'boot/loader/loader.conf').read_text() == 'default linux-cachyos*\ntimeout 5\nconsole-mode keep\n'
    assert 'sort-key windoesnot-z-recovery' in (root / 'boot/loader/entries/cachyos-recovery.efi.conf').read_text()
    assert r.configure('systemd-boot', 'efi', root, 'de_DE.UTF-8', ids) == []  # idempotent
    assert len(r.configure('systemd-boot', 'efi', root, 'en_US.UTF-8', ids)) == 1  # language change rewrites (loader.conf is final)
    entries = root / 'boot/loader/entries'
    (entries / 'linux-cachyos.conf').write_text('title Main\nsort-key windoesnot-1-main\nlinux /vmlinuz-linux-cachyos\n')
    (entries / 'linux-cachyos-lts.conf').write_text('title LTS\nsort-key windoesnot-3-lts\nlinux /vmlinuz-linux-cachyos-lts\n')
    changed = r.configure('systemd-boot', 'efi', root, 'en_US.UTF-8', ids)
    assert changed == [str(entries / r.SDBOOT_ENTRY)]
    assert (entries / r.SDBOOT_ENTRY).read_text() == r.sdboot_entry(EN)
    assert r.configure('grub', 'efi', root, 'de_DE.UTF-8', ids) == [str(root / r.GRUB_SCRIPT)]
    assert (root / r.GRUB_SCRIPT).stat().st_mode & 0o111 and r.configure('grub', 'efi', root, 'de_DE.UTF-8', ids) == []
    assert len(r.configure('limine', 'efi', root, 'en_US.UTF-8', ids)) == 1
    assert r.configure('limine', 'efi', root, 'en_US.UTF-8', ids) == []
    assert len(r.configure('refind', 'efi', root, 'de_DE.UTF-8', ids)) == 2
    assert r.configure('refind', 'efi', root, 'de_DE.UTF-8', ids) == []
    main = (root / 'boot/EFI/refind/refind.conf').read_text()
    assert main.count('include windoesnot-recovery.conf') == 1
    assert 'volume ab12-34' in (root / 'boot/EFI/refind' / r.REFIND_FILE).read_text()
    # Failures never raise: unknown ESP UUID, unreadable config.
    (root / r.GRUB_SCRIPT).unlink()
    assert r.configure('grub', 'efi', root, None, lambda mount: (None, None)) == []
    (root / 'boot/limine.conf').unlink()
    assert r.configure('limine', 'efi', root, None, ids) == []

with tempfile.TemporaryDirectory(prefix='wdn-recovery-entries-') as tmp:
    root = tree(tmp, image=False)
    for loader in ('systemd-boot', 'grub', 'limine', 'refind'):
        assert r.configure(loader, 'efi', root, 'de', ids) == []  # image missing
    assert not (root / 'boot/loader/entries').exists() and not (root / r.GRUB_SCRIPT).exists()
    assert (root / 'boot/loader/loader.conf').read_text() == 'default @saved\ntimeout 5\nconsole-mode keep\n'  # untouched
with tempfile.TemporaryDirectory(prefix='wdn-recovery-entries-') as tmp:
    root = tree(tmp)
    for loader in ('systemd-boot', 'grub', 'limine', 'refind'):
        assert r.configure(loader, 'bios', root, 'de', ids) == []  # BIOS skipped
    assert not (root / 'boot/loader/entries').exists() and 'WinDoesNot Recovery' not in (root / 'boot/limine.conf').read_text()

# esp_ids: bounded subprocess, tolerant of empty output.
with patch.object(r.subprocess, 'run') as run:
    run.return_value.stdout = 'ABCD-1234 ab12-34\n'
    assert r.esp_ids() == ('ABCD-1234', 'ab12-34') and run.call_args.kwargs['timeout'] == 30
    run.return_value.stdout = ''
    assert r.esp_ids() == (None, None)
# The image is on /boot even when an existing ESP is mounted at /boot/efi.
with patch.object(r.subprocess, 'run') as run:
    run.return_value.stdout = 'ABCD-1234 ab12-34\n'
    r.esp_ids()
    assert run.call_args.args[0][-1] == '/boot'
with tempfile.TemporaryDirectory(prefix='wdn-recovery-split-') as tmp:
    root = tree(tmp)
    foreign = root / 'boot/efi/EFI/Linux'; foreign.mkdir(parents=True)
    (foreign / 'foreign.efi').write_text('keep')
    called = []
    def split_ids(mount):
        called.append(mount)
        return 'BOOT-1234', 'boot-partuuid'
    assert r.configure('grub', 'efi', root, 'de', split_ids)
    assert called == ['/boot']
    script = (root / r.GRUB_SCRIPT).read_text()
    assert 'BOOT-1234' in script and '[ -f /boot/EFI/Linux/cachyos-recovery.efi ]' in script
    assert (foreign / 'foreign.efi').read_text() == 'keep'
assert r.sdboot_loader_conf('default @saved\ntimeout 5\n') == 'default linux-cachyos*\ntimeout 5\n'
assert r.sdboot_loader_conf('timeout 5\n') == 'default linux-cachyos*\ntimeout 5\n'          # no default at all
assert r.sdboot_loader_conf('default windoesnot-custom.conf\ntimeout 5\n') == 'default windoesnot-custom.conf\ntimeout 5\n'  # a chosen default stays
assert r.sdboot_loader_conf(r.sdboot_loader_conf('default @saved\n')) == 'default linux-cachyos*\n'  # idempotent
print('PASS: recovery entries are branded, idempotent and UEFI-only in systemd-boot, GRUB, Limine and rEFInd')
