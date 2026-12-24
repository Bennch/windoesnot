#!/usr/bin/env python3
"""Patch only the generated Calamares copy, never upstream: no Btrfs root on BIOS machines.

On UEFI the kernels live on the FAT /boot (efiSystemPartition). A BIOS install has no such partition, so the
kernels sit on the root filesystem, and GRUB 2.16 fails to load them from Btrfs ("premature end of file",
also with unshared, unsparse copies; found in the 0.2.1 VM test, 2026-12-24). Until BIOS installs get their own
/boot, the partition module offers no Btrfs on BIOS and defaults to ext4 there, which boots. UEFI keeps Btrfs.
"""
import sys
from pathlib import Path

MARKER = '// WinDoesNot: no Btrfs root on BIOS'
OLD = '    fillConfigurationFSTypes( configurationMap );\n'
NEW = '''    // WinDoesNot: no Btrfs root on BIOS. GRUB 2.16 cannot load kernels from Btrfs; UEFI keeps them on the FAT /boot.
    if ( !PartUtils::isEfiSystem() )
    {
        QVariantMap biosMap = configurationMap;
        QStringList types = Calamares::getStringList( configurationMap, "availableFileSystemTypes" );
        types.removeAll( QStringLiteral( "btrfs" ) );
        if ( !types.contains( QStringLiteral( "ext4" ) ) )
        {
            types.prepend( QStringLiteral( "ext4" ) );
        }
        biosMap.insert( QStringLiteral( "availableFileSystemTypes" ), types );
        if ( Calamares::getString( configurationMap, "defaultFileSystemType" ).compare( QStringLiteral( "btrfs" ), Qt::CaseInsensitive ) == 0 )
        {
            biosMap.insert( QStringLiteral( "defaultFileSystemType" ), QStringLiteral( "ext4" ) );
        }
        fillConfigurationFSTypes( biosMap );
    }
    else
    {
        fillConfigurationFSTypes( configurationMap );
    }
'''


def main(root):
    path = Path(root) / 'src/modules/partition/Config.cpp'
    text = path.read_text()
    if MARKER in text:
        return
    if text.count(OLD) != 1:
        raise SystemExit('patch-calamares-bios-fs: expected one fillConfigurationFSTypes call in setConfigurationMap')
    path.write_text(text.replace(OLD, NEW))


if __name__ == '__main__':
    main(sys.argv[1])
