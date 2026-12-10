#!/usr/bin/env python3
"""Snapshot network transactions, bootloader validation and backup initialization."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'iso'))
sys.path.insert(0,str(ROOT/'iso/software'))
import installation
import repository

for loader in installation.BOOT_PACKAGES:
    installation.validate_choice(loader,'efi','offline')
for loader in ('grub',):
    installation.validate_choice(loader,'bios','online')
for choice in [('refind','bios','offline'),('systemd-boot','bios','online'),('limine','bios','offline'),('none','efi','offline'),('refind-ai','efi','online'),('grub','efi','typo')]:
    try: installation.validate_choice(*choice)
    except ValueError: pass
    else: raise AssertionError('Unsupported boot choice accepted')

with tempfile.TemporaryDirectory(prefix='wdn-install-modes-') as temporary:
    root=Path(temporary);base=root/'base';bundle=base/'offline-apps';(bundle/'repository').mkdir(parents=True)
    package=b'package fixture';name='optional-1-1-x86_64.pkg.tar.zst'
    (bundle/'repository'/name).write_bytes(package)
    (bundle/'repository/windoesnot-apps.db').write_bytes(b'db fixture')
    (bundle/'manifest.json').write_text(json.dumps({'schema_version':1,'archives':{name:{'package':'optional','version':'1-1','sha256':hashlib.sha256(package).hexdigest(),'url':'https://packages.example.invalid/'+name}}}))
    (bundle/'pacman.conf').write_text('[windoesnot-apps]\n')
    calls=[];downloads=[]
    def run(command,**kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=1 if command[:2]==['pacman','-Q'] else 0,stdout='')
    def download(url,dest):
        downloads.append(url);dest.write_bytes(b'signature fixture' if url.endswith('.sig') else package)
    with patch.object(repository.subprocess,'run',side_effect=run),patch.object(repository.subprocess,'check_output',return_value='optional 1-1\n'),patch.object(repository,'download',side_effect=download):
        repository.install_packages(['optional'],'online',base)
    assert len(downloads)==2 and downloads[0].startswith('https://')
    install=next(c for c in calls if '-S' in c)
    assert 'windoesnot-online-' in install[install.index('--config')+1]
    assert not any('-Syu' in c for c in calls)
    downloads.clear();calls.clear()
    with patch.object(repository.subprocess,'run',side_effect=run),patch.object(repository.subprocess,'check_output',return_value='optional 1-1\n'),patch.object(repository,'download',side_effect=RuntimeError('network offline')):
        try: repository.install_packages(['optional'],'online',base)
        except RuntimeError: pass
        else: raise AssertionError('Online silently fell back to ISO cache')
    assert not any('-S' in c for c in calls)
    calls.clear()
    with patch.object(repository.subprocess,'run',side_effect=run),patch.object(repository.subprocess,'check_output',return_value='optional 1-1\n'),patch.object(repository,'download',side_effect=AssertionError('Offline accessed network')):
        repository.install_packages(['optional'],'offline',base)
    assert any('-S' in c for c in calls)
    def installed(name):return '0-1' if name=='base-library' else None
    calls.clear()
    with patch.object(repository,'package_version',side_effect=installed),patch.object(repository.subprocess,'run',side_effect=run),patch.object(repository.subprocess,'check_output',return_value='base-library 2-1\noptional 1-1\n'):
        try: repository.install_packages(['optional'],'online',base)
        except RuntimeError as error: assert 'tested ISO base' in str(error)
        else: raise AssertionError('Base replacement allowed')
    assert not any('-S' in c for c in calls)
    (bundle/'repository'/name).write_bytes(b'corrupt')
    calls.clear()
    with patch.object(repository.subprocess,'run',side_effect=run):
        try: repository.install_packages(['optional'],'offline',base)
        except RuntimeError: pass
        else: raise AssertionError('Corrupt offline archive accepted')
    assert not any('-Sy' in c for c in calls)
    # Snapper belongs only to Btrfs; initial snapshot must not contain live marker.
    marker=root/'etc/windoesnot-image-build';marker.parent.mkdir();marker.touch()
    grub_config=root/'etc/default/grub-btrfs/config';grub_config.parent.mkdir(parents=True);grub_config.write_text('# defaults\n')
    (root/'etc/mkinitcpio.conf').write_text('HOOKS=(base systemd filesystems)\n')
    calls.clear()
    def finish_run(command,**kwargs):
        if command[:5]==['snapper','--no-dbus','-c','root','create']:assert not marker.exists()
        calls.append(command);return SimpleNamespace(returncode=0)
    with patch.object(installation.subprocess,'check_output',return_value='btrfs\n'),patch.object(installation.subprocess,'run',side_effect=finish_run):
        installation.finish('grub','efi','offline',root)
    assert any('create-config' in c for c in calls)
    assert any('snapper-timeline.timer' in c for c in calls)
    limits=next(c for c in calls if 'set-config' in c)
    assert 'NUMBER_LIMIT=20' in limits and 'NUMBER_LIMIT_IMPORTANT=5' in limits
    assert ['systemctl','enable','grub-btrfsd.service'] in calls
    assert ['mkinitcpio','-P'] in calls
    assert ['grub-mkconfig','-o','/boot/grub/grub.cfg'] in calls
    calls.clear()
    with patch.object(installation.subprocess,'check_output',return_value='ext4\n'),patch.object(installation.subprocess,'run',side_effect=finish_run):
        installation.finish('grub','efi','offline',root)
    assert calls == [['/usr/lib/windoesnot/grub_quiet.py', 'filter'],
                     ['/usr/lib/windoesnot/boot_language.py', 'finish'],
                     ['systemctl', 'enable', 'windoesnot-boot-language.path']]
    assert ['/usr/lib/windoesnot/grub_quiet.py', 'mkconfig'] != calls[0]
    (root/'boot').mkdir()
    (root/'etc/default').mkdir(exist_ok=True)
    (root/'boot/limine.conf').write_text('timeout: 5\ndefault_entry: 2\ncomment: machine-id=test-id\n/+CachyOS\n')
    (root/'etc/default/limine').write_text('ESP_PATH="/boot"\n')
    def limine_run(command,**kwargs):
        if command in (['/usr/lib/windoesnot/boot_language.py', 'finish'],
                       ['systemctl', 'enable', 'windoesnot-boot-language.path']):
            return SimpleNamespace(returncode=0)
        assert command==['limine-update']
        config=(root/'boot/limine.conf').read_text()
        assert config.count('/+WinDoesNot')==1 and '/+CachyOS' not in config
        assert '/+WinDoesNot\ncomment: machine-id=test-id' in config
        assert 'TARGET_OS_NAME="WinDoesNot"' in (root/'etc/default/limine').read_text()
        return SimpleNamespace(returncode=0)
    with patch.object(installation.subprocess,'check_output',return_value='ext4\n'),patch.object(installation.subprocess,'run',side_effect=limine_run):
        installation.finish('limine','efi','offline',root)

    # Manual entries exist on non-Btrfs installs too; the exact title must
    # distinguish the normal kernel from the LTS entry and survive reruns.
    refind=root/'boot/EFI/refind';refind.mkdir(parents=True)
    config=refind/'refind.conf'
    config.write_text('timeout 20\n#default_selection 1\ndefault_selection old\ninclude snapshots.conf\n')
    (root/'boot/refind_linux.conf').write_text('"Standard" "root=UUID=test rw"\n')
    for kernel in ('linux-cachyos','linux-cachyos-lts'):
        (root/('boot/vmlinuz-'+kernel)).touch()
        (root/('boot/initramfs-'+kernel+'.img')).touch()
    with patch.object(installation,'BASE',ROOT),patch.object(installation.subprocess,'check_output',return_value='ext4\n'),patch.object(installation.subprocess,'run',return_value=SimpleNamespace(returncode=0)):
        installation.finish('refind','efi','offline',root)
        first=config.read_text()
        installation.finish('refind','efi','offline',root)
    assert config.read_text()==first
    assert first.count('default_selection "WinDoesNot (linux-cachyos)"')==1
    assert 'default_selection old' not in first and 'include snapshots.conf' in first
    assert first.count('include themes/windoesnot/theme.conf')==1
    assert first.count('include windoesnot-linux.conf')==1
    entries=(refind/'windoesnot-linux.conf').read_text()
    assert 'menuentry "WinDoesNot (linux-cachyos)"' in entries
    assert 'menuentry "WinDoesNot (linux-cachyos-lts)"' in entries

    # Branded recovery entry: written for UEFI when the image exists, GRUB regenerated with timeouts, never fatal.
    import recovery_entries
    image=root/recovery_entries.IMAGE;image.parent.mkdir(parents=True);image.touch()
    deployed=root/'boot'/recovery_entries.UKI.lstrip('/');deployed.parent.mkdir(parents=True,exist_ok=True);deployed.touch()
    addon=root/'boot/EFI/Linux/cachyos-recovery.efi.extra.d/root.addon.efi';addon.parent.mkdir(parents=True,exist_ok=True);addon.touch()
    seen=[]
    def recovery_run(command,**kwargs):
        seen.append((command,kwargs.get('timeout')));return SimpleNamespace(returncode=0,stdout='ABCD-1234 ab12\n')
    with patch.object(installation.subprocess,'check_output',return_value='ext4\n'),patch.object(installation.subprocess,'run',side_effect=recovery_run):
        installation.finish('grub','efi','offline',root,'de_DE.UTF-8')
    assert "menuentry 'WinDoesNot Wiederherstellung'" in (root/recovery_entries.GRUB_SCRIPT).read_text()
    assert (['grub-mkconfig','-o','/boot/grub/grub.cfg'],300) in seen
    assert all(timeout for command,timeout in seen if command[0] in ('grub-mkconfig',))

print('PASS: bootloader/firmware validation, HTTPS-only snapshot transactions, offline isolation, network failures, base drift rejection, Btrfs-only backups')

# Every Btrfs loader gets transaction snapshots; no other filesystem does.
for loader in installation.BOOT_PACKAGES:
    packages=installation.selected_packages(loader,'btrfs')
    assert {'snapper','snap-pac'} <= set(packages)
    assert set(packages) <= set(installation.BOOT_EXTRA_PACKAGES)
    for filesystem in ('ext4','xfs','f2fs'):
        assert installation.selected_packages(loader,filesystem)==installation.BOOT_PACKAGES[loader]
assert 'grub-btrfs' in installation.selected_packages('grub','btrfs')
assert 'limine-snapper-sync' in installation.selected_packages('limine','btrfs')
assert 'refind-btrfs' in installation.selected_packages('refind','btrfs')
assert not any('btrfs' in p or 'sync' in p for p in installation.selected_packages('systemd-boot','btrfs'))
print('PASS: Btrfs-only transaction/boot packages for all four loaders, full offline union, bounded cleanup')
