#!/usr/bin/env python3
"""Patch only the generated Calamares copy, never upstream: kpmcore 26.12 filesystem names.

kpmcore 26.12 deprecated FileSystem::nameForType(t, {"C"}) / typeForName(s, {"C"}); they now return the
display names ("Btrfs", "XFS", "FAT32"). Calamares looked up "btrfs" with them, got Unknown, and a bug in
its case-insensitive fallback (the scoped assignment writes Unknown back) made the partition module warn
"defaultFileSystemType is bad (btrfs) using ext4 instead". Erase disk then installed ext4 while the box
showed btrfs: no snapshots, no rollback (found in the 0.2.1 VM test, 2026-12-24). The untranslated API
returns the lowercase names Calamares and its mount/fstab jobs expect.
"""
import sys
from pathlib import Path

MARKER = '// WinDoesNot: kpmcore 26.12 untranslated names'
EDITS = {
    'src/libcalamares/partition/FileSystem.cpp': [
        ('return FileSystem::nameForType( t, { QStringLiteral( "C" ) } );',
         'return FileSystem::untranslatedNameForType( t );  ' + MARKER),
    ],
    'src/modules/partition/core/PartUtils.cpp': [
        ('if ( ( type = FileSystem::typeForName( fsName, fsLanguage ) ) != FileSystem::Unknown )',
         'if ( ( type = FileSystem::typeForUntranslatedName( fsName ) ) != FileSystem::Unknown )  ' + MARKER),
        ('if ( 0 == QString::compare( fsName, FileSystem::nameForType( t, fsLanguage ), Qt::CaseInsensitive ) )',
         'if ( 0 == QString::compare( fsName, FileSystem::untranslatedNameForType( t ), Qt::CaseInsensitive ) )'),
        ('QString fsRealName = FileSystem::nameForType( t, fsLanguage );\n            if ( fsType )\n            {\n                *fsType = t;\n            }',
         'QString fsRealName = FileSystem::untranslatedNameForType( t );\n            type = t;  // the scoped assignment would overwrite *fsType'),
        ('d << TR( static_cast< int >( t ), FileSystem::nameForType( t, fsLanguage ) );',
         'd << TR( static_cast< int >( t ), FileSystem::untranslatedNameForType( t ) );'),
    ],
    'src/modules/partition/gui/ChoicePage.cpp': [
        ('FileSystem::typeForName( m_eraseFsTypesChoiceComboBox->currentText() )',
         'FileSystem::typeForUntranslatedName( m_eraseFsTypesChoiceComboBox->currentText() )'),
        ('FileSystem::typeForName( m_replaceFsTypesChoiceComboBox->currentText() )',
         'FileSystem::typeForUntranslatedName( m_replaceFsTypesChoiceComboBox->currentText() )'),
    ],
}


def main(root):
    root = Path(root)
    for rel, edits in EDITS.items():
        path = root / rel
        text = path.read_text()
        if MARKER in text or (rel.endswith('ChoicePage.cpp') and 'typeForUntranslatedName' in text):
            continue
        for old, new in edits:
            if text.count(old) != 1:
                raise SystemExit(f'patch-calamares-kpmcore: {rel}: expected one match for {old[:60]!r}')
            text = text.replace(old, new)
        path.write_text(text)


if __name__ == '__main__':
    main(sys.argv[1])
