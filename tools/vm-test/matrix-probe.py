#!/usr/bin/env python3
"""Runs inside the installed guest (as root, pushed by run-matrix.py) and prints ONE JSON object with facts.

It only collects; run-matrix.py judges the facts against the case's expectations. Every probe is guarded, a missing
tool gives null/empty values and never an exception. Usage: matrix-probe.py [unit ...]  (units whose journal errors count)
"""
import glob
import json
import os
import re
import subprocess
import sys


def run(*argv, timeout=20):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return done.returncode, done.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 127, ''


def read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read()
    except OSError:
        return ''


def titles(patterns, regex):
    found = []
    for pattern in patterns:
        for path in glob.glob(pattern):
            found += re.findall(regex, read(path), re.M)
    return sorted(set(item.strip().strip('"') for item in found))


def main(units):
    code, fstype = run('findmnt', '-n', '-o', 'FSTYPE', '/')
    _, subvols = run('btrfs', 'subvolume', 'list', '/')
    _, snaps = run('snapper', '-c', 'root', 'list', '--columns', 'number')
    _, lsblk = run('lsblk', '-J', '-o', 'NAME,TYPE,FSTYPE,MOUNTPOINTS')
    try:
        devices = json.loads(lsblk).get('blockdevices', [])
    except ValueError:
        devices = []
    crypt, ntfs = [], []

    def walk(items):
        for item in items:
            if item.get('type') == 'crypt':
                crypt.append(item['name'])
            if item.get('fstype') == 'ntfs':
                ntfs.append(item['name'])
            walk(item.get('children') or [])
    walk(devices)
    boot = '/boot' if os.path.isdir('/boot/loader') or os.path.isdir('/boot/EFI') else '/boot'
    entries = {
        'grub': titles(['/boot/grub/grub.cfg'], r"^\s*(?:menuentry|submenu)\s+['\"]([^'\"]+)"),
        'systemd-boot': titles([boot + '/loader/entries/*.conf'], r'^title\s+(.+)$')
                        + [os.path.basename(p) for p in glob.glob(boot + '/EFI/Linux/*.efi')],
        'limine': titles([boot + '/limine.conf', boot + '/limine/limine.conf', boot + '/EFI/limine/limine.conf'], r'^\s*/+\s*(.+)$'),
        'refind': titles([boot + '/EFI/refind/refind.conf', boot + '/EFI/refind/*.conf', boot + '/EFI/refind/*/*.conf'], r'^\s*menuentry\s+"([^"]+)"'),
    }
    _, efi = run('efibootmgr', '-v')
    errors = {}
    for unit in units:
        _, text = run('journalctl', '-b', '-p', 'err', '-u', unit, '--no-pager', '-q')
        errors[unit] = [line for line in text.splitlines() if line.strip()][:20]
    _, state = run('systemctl', 'is-system-running')
    _, sddm = run('systemctl', 'is-active', 'sddm.service')
    _, target = run('systemctl', 'is-active', 'graphical.target')
    _, sb = run('bootctl', 'status')
    nm_code, _ = run('ping', '-c', '1', '-W', '3', '1.1.1.1')
    print(json.dumps({
        'root_fstype': fstype.strip(),
        'subvolumes': sorted(m.group(1) for m in re.finditer(r'path (?:<FS_TREE>/)?(\S+)', subvols)),
        'snapshots': [line.strip() for line in snaps.splitlines()[2:] if line.strip() and line.strip() != '0'],
        'luks_devices': crypt,
        'ntfs_partitions': ntfs,
        'boot_entries': entries,
        'efibootmgr': efi,
        'journal_errors': errors,
        'system_state': state.strip(),
        'sddm_active': sddm.strip() == 'active',
        'graphical_target': target.strip() == 'active',
        'secure_boot': next((l.split(':', 1)[1].strip() for l in sb.splitlines() if 'Secure Boot' in l), ''),
        'network_up': nm_code == 0,
        'installation_record': read('/var/lib/windoesnot/installation.json'),
    }))


if __name__ == '__main__':
    main(sys.argv[1:])
