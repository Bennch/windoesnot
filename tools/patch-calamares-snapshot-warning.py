#!/usr/bin/env python3
"""Patch only the generated Calamares copy, never upstream: warn when the root filesystem is not Btrfs.

System states (snapper restore points, rollback from the boot menu) need a Btrfs root. Whoever leaves the
partition page with another root filesystem (manual partitioning, ext4/xfs in the erase box, BIOS machines
where Btrfs is not offered) is told once that this feature will be missing, before anything is written.
Settings then hides the System states tab on such systems.
"""
import sys
from pathlib import Path

MARKER = '// WinDoesNot: warn without Btrfs root'
INCLUDE_OLD = '#include <QFormLayout>\n'
INCLUDE_NEW = '#include <kpmcore/fs/luks.h>\n\n#include <QFormLayout>\n#include <QLocale>\n'
HELPER_ANCHOR = 'void\nPartitionViewStep::onLeave()\n{\n'
HELPER = '''// WinDoesNot: warn without Btrfs root. System states (restore points) only exist on Btrfs.
static void
windoesnotWarnWithoutBtrfs( PartitionCoreModule* core, QWidget* parent )
{
    Partition* root = core ? core->findPartitionByMountPoint( QStringLiteral( "/" ) ) : nullptr;
    if ( !root )
    {
        return;
    }
    const FileSystem* fs = &root->fileSystem();
    if ( fs->type() == FileSystem::Luks || fs->type() == FileSystem::Luks2 )
    {
        const FS::luks* luks = dynamic_cast< const FS::luks* >( fs );
        if ( luks && luks->innerFS() )
        {
            fs = luks->innerFS();
        }
    }
    const bool de = QLocale().language() == QLocale::German;
    const bool efi = PartUtils::isEfiSystem();
    if ( fs->type() == FileSystem::Btrfs )
    {
        // GRUB on BIOS cannot load kernels from Btrfs: a separate /boot with another filesystem is needed.
        Partition* boot = core->findPartitionByMountPoint( QStringLiteral( "/boot" ) );
        if ( !efi && ( !boot || boot->fileSystem().type() == FileSystem::Btrfs ) )
        {
            QMessageBox mb( QMessageBox::Critical,
                            de ? QStringLiteral( "System startet so nicht" ) : QStringLiteral( "The system will not start like this" ),
                            de ? QStringLiteral( "Dieser Computer startet im BIOS-Modus. Von einer Btrfs-Partition kann er "
                                                 "das System nicht starten.<br/><br/>Geh zurück und wähle ext4, oder lege "
                                                 "zusätzlich eine eigene <b>/boot</b>-Partition mit ext4 an." )
                               : QStringLiteral( "This computer boots in BIOS mode. It cannot start the system from a Btrfs "
                                                 "partition.<br/><br/>Go back and choose ext4, or add a separate "
                                                 "<b>/boot</b> partition with ext4." ),
                            QMessageBox::Ok, parent );
            Calamares::fixButtonLabels( &mb );
            mb.exec();
        }
        return;
    }
    const QString name = FileSystem::untranslatedNameForType( fs->type() );
    const QString title = de ? QStringLiteral( "Keine Systemstände" ) : QStringLiteral( "No system states" );
    QString text = de
        ? QStringLiteral( "Das System wird mit <b>%1</b> statt Btrfs installiert.<br/><br/>"
                          "Damit fehlen die Systemstände: kein automatischer Wiederherstellungspunkt vor Updates "
                          "und kein Zurücksetzen über das Startmenü. Die Sicherung deiner Dateien funktioniert "
                          "weiterhin." ).arg( name )
        : QStringLiteral( "The system will be installed with <b>%1</b> instead of Btrfs.<br/><br/>"
                          "System states will be missing: no automatic restore point before updates and no "
                          "rollback from the boot menu. Backing up your files still works." ).arg( name );
    text += QStringLiteral( "<br/><br/>" );
    if ( efi )
    {
        text += de ? QStringLiteral( "Wenn du Systemstände möchtest, geh zurück und wähle Btrfs." )
                   : QStringLiteral( "If you want system states, go back and choose Btrfs." );
    }
    else
    {
        text += de ? QStringLiteral( "Der Grund: Dieser Computer startet im BIOS-Modus. Unterstützt er UEFI, stell das "
                                     "in den Firmware-Einstellungen um und starte den Installer neu." )
                   : QStringLiteral( "Reason: this computer boots in BIOS mode. If it supports UEFI, switch that on in "
                                     "the firmware settings and start the installer again." );
    }
    QMessageBox mb( QMessageBox::Warning, title, text, QMessageBox::Ok, parent );
    Calamares::fixButtonLabels( &mb );
    mb.exec();
}

'''
CHOICE_OLD = '''    if ( m_widget->currentWidget() == m_choicePage )
    {
        m_choicePage->onLeave();
        return;
    }
'''
CHOICE_NEW = '''    if ( m_widget->currentWidget() == m_choicePage )
    {
        m_choicePage->onLeave();
        windoesnotWarnWithoutBtrfs( m_core, m_choicePage );  ''' + MARKER + '''
        return;
    }
'''
MANUAL_OLD = '''    if ( m_widget->currentWidget() == m_manualPartitionPage )
    {
'''
MANUAL_NEW = '''    if ( m_widget->currentWidget() == m_manualPartitionPage )
    {
        windoesnotWarnWithoutBtrfs( m_core, m_manualPartitionPage );
'''


def main(root):
    path = Path(root) / 'src/modules/partition/PartitionViewStep.cpp'
    text = path.read_text()
    if MARKER in text:
        return
    for old, new in ((INCLUDE_OLD, INCLUDE_NEW), (HELPER_ANCHOR, HELPER + HELPER_ANCHOR), (CHOICE_OLD, CHOICE_NEW), (MANUAL_OLD, MANUAL_NEW)):
        if text.count(old) != 1:
            raise SystemExit(f'patch-calamares-snapshot-warning: expected one match for {old[:50]!r}')
        text = text.replace(old, new)
    path.write_text(text)


if __name__ == '__main__':
    main(sys.argv[1])
