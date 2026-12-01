#!/usr/bin/env python3
"""Offline arming and fail-safe checks for systemd-boot boot counting."""
import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path
import tempfile

SOURCE = Path(__file__).resolve().parents[1] / 'desktop/lib/windoesnot/boot_entry_migration.py'
spec = importlib.util.spec_from_file_location('boot_counting', SOURCE)
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)
notice_path = Path(__file__).resolve().parents[1] / 'desktop/bin/windoesnot-boot-fallback-notice'
notice_spec = importlib.util.spec_from_loader('fallback_notice', SourceFileLoader('fallback_notice', str(notice_path)))
notice = importlib.util.module_from_spec(notice_spec)
notice_spec.loader.exec_module(notice)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    entries = root / 'boot/loader/entries'
    entries.mkdir(parents=True)
    (root / 'boot/EFI/systemd').mkdir(parents=True)
    (root / 'boot/loader/loader.conf').write_text('default linux-cachyos*\n')
    (root / 'boot/EFI/Linux').mkdir(parents=True)
    (root / 'boot/EFI/Linux/cachyos-recovery.efi').write_bytes(b'uki')
    (entries / 'linux-cachyos-recovery.conf').write_text('title Recovery\nsort-key windoesnot-2-recovery\nefi /EFI/Linux/cachyos-recovery.efi\n')
    for name, key in [('linux-cachyos', 'windoesnot-1-main'), ('linux-cachyos-lts', 'windoesnot-3-lts')]:
        (root / 'boot' / ('vmlinuz-' + name)).write_bytes(b'kernel')
        (root / 'boot' / ('initramfs-' + name + '.img')).write_bytes(b'initrd')
        (entries / (name + '.conf')).write_text('title Test\nsort-key ' + key + '\nlinux /vmlinuz-' + name +
                                                '\ninitrd /initramfs-' + name + '.img\noptions root=UUID=x rw\n')
    assert boot.arm_boot_count(root) == 'health service not enabled'
    script = root / 'usr/bin/windoesnot-boot-health'
    script.parent.mkdir(parents=True)
    script.write_text('script')
    enabled = root / 'etc/systemd/system/boot-complete.target.requires/windoesnot-boot-health.service'
    enabled.parent.mkdir(parents=True)
    enabled.write_text('[Unit]\nBefore=boot-complete.target\n[Service]\nExecStart=/usr/bin/windoesnot-boot-health\n')
    assert boot.arm_boot_count(root) == 'armed'
    assert (entries / 'linux-cachyos+3.conf').is_file()
    assert boot.arm_boot_count(root) == 'already counted'
    assert (entries / 'linux-cachyos-lts.conf').is_file()
    (entries / 'linux-cachyos+3.conf').rename(entries / 'linux-cachyos+0-3.conf')
    assert boot.arm_boot_count(root) == 'already counted'
    assert (entries / 'linux-cachyos+0-3.conf').is_file()
    assert notice.failed_entry(entries, '6.12-lts', 'root=UUID=x') == entries / 'linux-cachyos+0-3.conf'
    assert notice.failed_entry(entries, '6.12-cachyos', 'root=UUID=x') is None
    assert notice.failed_entry(entries, '6.12-lts', 'windoesnot.recovery=1') is None
    (root / boot.COUNT_OPT_OUT).parent.mkdir(parents=True, exist_ok=True)
    (root / boot.COUNT_OPT_OUT).touch()
    assert boot.arm_boot_count(root) == 'skipped'
print('PASS: count arming, no health service, idempotency, exhausted entry and opt-out')
