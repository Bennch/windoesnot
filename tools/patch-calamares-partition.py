#!/usr/bin/env python3
"""Make the "install alongside" choice obvious and working in a disposable Calamares source copy.

Upstream leaves "Next" disabled until the user clicks the partition to shrink in the bar at the top of
the page, with only a small hint. Three changes (ChoicePage.cpp):
  * when exactly one partition can be shrunk there is nothing to choose, so it is selected right away;
  * the hint above the bars is shown large and in the accent colour;
  * when the shrunk partition is a logical one (MBR disk, extended partition), the new partition starts
    further behind it. Upstream starts it 2 sectors after the shrunk partition; sfdisk then refuses
    ("Startsektor ... ist ausserhalb des Bereichs") because the next logical partition needs room for its
    extended boot record, and the install aborts after the resize (seen on a 2010 laptop, 2026-11-14).
A second patch (ChoicePage.cpp, BOOT_MARKER) makes "install alongside" possible next to a small existing EFI
system partition. Our images keep kernels and initramfs on FAT (GRUB cannot read them reliably from Btrfs) and
upstream therefore demands an ESP of 1 GiB at /boot. Windows creates 100 to 260 MiB, so no ordinary Windows PC
qualified (found in the 07.12.2026 move test). With GRUB, UEFI, a GPT disk and a small (>= 64 MiB) existing ESP the
install now creates its own 1 GiB FAT32 /boot partition in front of the new root partition and mounts the existing
ESP at /boot/efi (GRUB EFI binary there, kernels on /boot). Every other case keeps the old layout.
The patch is idempotent and fails loudly when upstream changes the code it hooks into.
"""
import argparse
import hashlib
from pathlib import Path

MARKER = 'WinDoesNot: preselect the only shrinkable partition'
BOOT_MARKER = 'WinDoesNot: boot partition beside a small EFI system partition'

# PartitionCoreModule.cpp from the pinned CachyOS Calamares commit
# 5f098957d35f5272c2519ab496f237be1de7118b. An updated upstream must be
# re-reviewed, not silently matched by a short textual anchor.
CORE_SHA256 = 'b3c9c78baab417cbdfd6e431219e06bbe9f5496864b5c4eda611a3bedfbe59c0'
CORE_PATCHED_SHA256 = 'da9639b97f455c2c12f92b09626c4d3c289d8efdd3024c6ce50db8ebdd61e93b'
CORE_INCLUDE_OLD = '#include "core/PartitionCoreModule.h"\n'
CORE_INCLUDE_NEW = '#include "core/PartitionCoreModule.h"\n#include "GlobalStorage.h"\n#include "JobQueue.h"\n'
CORE_ANCHOR = '''    for ( const auto* info : m_deviceInfos )
    {
#ifdef DEBUG_PARTITION_SKIP
        cWarning() << Logger::SubEntry << "Skipping jobs for" << info->device.data()->deviceNode();
'''
CORE_INSERT = '''    // WinDoesNot: publish disk writes, mounts and bootloader targets when
    // this job list is queued, before any partition job runs.
    QVariantList windoesnotDevices;
    QStringList windoesnotTargets;
    for ( const auto* info : m_deviceInfos )
    {
        QVariantMap entry;
        entry.insert( QStringLiteral( "device" ), info->device.data()->deviceNode() );
        entry.insert( QStringLiteral( "dirty" ), info->isDirty() );
        entry.insert( QStringLiteral( "jobCount" ), info->jobs().size() );
        windoesnotDevices.append( entry );
        if ( info->isDirty() || !info->jobs().isEmpty() )
            windoesnotTargets << info->device.data()->deviceNode();
        for ( auto it = PartitionIterator::begin( info->device.data() );
              it != PartitionIterator::end( info->device.data() ); ++it )
        {
            if ( !PartitionInfo::mountPoint( *it ).isEmpty() )
                windoesnotTargets << info->device.data()->deviceNode();
        }
    }
    QVariantMap windoesnotPlan;
    windoesnotPlan.insert( QStringLiteral( "schema" ), 1 );
    windoesnotPlan.insert( QStringLiteral( "devices" ), windoesnotDevices );
    // EFI and BIOS bootloader writes must also be on one of these disks.
    bool bootTargetKnown = m_bootLoaderInstallPath.isEmpty();
    if ( m_bootLoaderInstallPath.startsWith( QStringLiteral( "/dev/" ) ) )
    {
        windoesnotTargets << m_bootLoaderInstallPath;
        bootTargetKnown = true;
    }
    else for ( const auto* info : m_deviceInfos )
    {
        for ( auto it = PartitionIterator::begin( info->device.data() );
              it != PartitionIterator::end( info->device.data() ); ++it )
        {
            if ( PartitionInfo::mountPoint( *it ) == m_bootLoaderInstallPath )
            {
                windoesnotTargets << info->device.data()->deviceNode();
                bootTargetKnown = true;
            }
        }
    }
    windoesnotPlan.insert( QStringLiteral( "bootTargetKnown" ), bootTargetKnown );
    windoesnotPlan.insert( QStringLiteral( "writableTargets" ), windoesnotTargets );
    if ( auto* storage = Calamares::JobQueue::instanceGlobalStorage() )
        storage->insert( QStringLiteral( "windoesnotPartitionDevicePlan" ), windoesnotPlan );

'''

INCLUDE_OLD = '#include <QBoxLayout>\n'
INCLUDE_NEW = '#include <functional>\n\n#include <QBoxLayout>\n#include <QTimer>\n'

LABEL_OLD = '''        m_selectLabel->setText( tr( "<strong>Select a partition to shrink, "
                                    "then drag the bottom bar to resize</strong>" ) );
        m_selectLabel->show();
'''
LABEL_NEW = '''        m_selectLabel->setText( tr( "<strong>Select a partition to shrink, "
                                    "then drag the bottom bar to resize</strong>" ) );
        m_selectLabel->setStyleSheet( "font-size: 15px; color: #fe6f2d; padding: 6px 0;" );
        m_selectLabel->show();
'''

FILTER_OLD = '''        m_beforePartitionBarsView->setSelectionFilter( filter );
        m_beforePartitionLabelsView->setSelectionFilter( filter );

        break;
'''
FILTER_NEW = '''        m_beforePartitionBarsView->setSelectionFilter( filter );
        m_beforePartitionLabelsView->setSelectionFilter( filter );

        // WinDoesNot: preselect the only shrinkable partition. With one candidate there is nothing
        // to choose, and "Next" would otherwise stay disabled for no visible reason.
        {
            const PartitionModel* beforeModel
                = qobject_cast< const PartitionModel* >( m_beforePartitionBarsView->model() );
            if ( beforeModel && !m_beforePartitionBarsView->selectionModel()->currentIndex().isValid() )
            {
                QModelIndex onlyCandidate;
                int candidates = 0;
                std::function< void( const QModelIndex& ) > scan = [ & ]( const QModelIndex& parent )
                {
                    for ( int row = 0; row < beforeModel->rowCount( parent ); ++row )
                    {
                        const QModelIndex child = beforeModel->index( row, 0, parent );
                        Partition* candidate = beforeModel->partitionForIndex( child );
                        if ( candidate && PartUtils::canBeResized( candidate, Logger::Once() ) )
                        {
                            ++candidates;
                            onlyCandidate = child;
                        }
                        scan( child );
                    }
                };
                scan( QModelIndex() );
                if ( candidates == 1 )
                {
                    // Deferred until this function has finished: on UEFI the splitter setup touches the
                    // EFI selector widgets, which are only created further down (selecting right here
                    // crashed Calamares with a null pointer).
                    QPersistentModelIndex chosen( onlyCandidate );
                    QTimer::singleShot( 0,
                                        this,
                                        [ this, chosen ]()
                                        {
                                            if ( m_config->installChoice() != InstallChoice::Alongside
                                                 || !chosen.isValid() || !m_beforePartitionBarsView
                                                 || !m_afterPartitionSplitterWidget || ( m_isEfi && !m_efiLabel ) )
                                            {
                                                return;
                                            }
                                            if ( m_beforePartitionBarsView->selectionModel()->currentIndex().isValid() )
                                            {
                                                return;
                                            }
                                            m_beforePartitionBarsView->selectionModel()->setCurrentIndex(
                                                chosen, QItemSelectionModel::ClearAndSelect );
                                        } );
                }
            }
        }

        break;
'''


START_OLD = '''            m_core->resizePartition( dev, candidate, firstSector, newLastSector );
            m_core->layoutApply( dev,
                                 newLastSector + 2,
'''
START_NEW = '''            m_core->resizePartition( dev, candidate, firstSector, newLastSector );
            // WinDoesNot: a logical partition needs room for the next extended boot record, or sfdisk
            // rejects the start sector of the new partition (about 1.5 MiB are required). Leave 2 MiB,
            // expressed in sectors of this disk, so 512 byte and 4096 byte sector disks both work.
            const qint64 ebrGapSectors = qMax< qint64 >( 4, Calamares::MiBtoBytes( 2ULL ) / dev->logicalSize() );
            const qint64 newPartitionStart = candidate->roles().has( PartitionRole::Logical )
                ? newLastSector + ebrGapSectors
                : newLastSector + 2;
            m_core->layoutApply( dev,
                                 newPartitionStart,
'''


def patch_choicepage(path: Path) -> bool:
    text = path.read_text()
    if MARKER in text:
        return False
    for old in (INCLUDE_OLD, LABEL_OLD, FILTER_OLD, START_OLD):
        if text.count(old) != 1:
            raise SystemExit(f'patch-calamares-partition: upstream ChoicePage.cpp changed, cannot find:\n{old}')
    text = text.replace(INCLUDE_OLD, INCLUDE_NEW, 1).replace(LABEL_OLD, LABEL_NEW, 1).replace(FILTER_OLD, FILTER_NEW, 1).replace(START_OLD, START_NEW, 1)
    path.write_text(text)
    return True

BOOT_HELPERS_ANCHOR = 'using SwapChoice = Config::SwapChoice;\n'
BOOT_HELPERS = BOOT_HELPERS_ANCHOR + r"""
// WinDoesNot: boot partition beside a small EFI system partition.
// Kernels stay on FAT (GRUB cannot read the identical kernels reliably from Btrfs), so /boot normally is the ESP and
// must be 1 GiB. Next to Windows the existing ESP is 100 to 260 MiB. With GRUB on UEFI and a GPT disk, "install
// alongside" then creates an own 1 GiB FAT32 /boot partition and mounts the existing ESP at /boot/efi.
namespace
{
const char* const WdnEspMountDefault = "windoesnotEfiMountDefault";

bool
wdnGrubOnEfi()
{
    auto* gs = Calamares::JobQueue::instance()->globalStorage();
    return gs->value( "firmwareType" ).toString() == QStringLiteral( "efi" )
        && gs->value( "packagechooser_bootloader" ).toString() == QStringLiteral( "grub" )
        // Reusing an existing Linux boot menu shares that ESP at /boot (windoesnotbootreuse): keep its layout.
        && gs->value( "windoesnotBootReuse" ).toString().isEmpty();
}

// An existing ESP is usable when it can hold the kernels, or (GRUB, alongside) the boot loader only.
bool
wdnEspUsable( const Partition* esp, bool alongside )
{
    if ( PartUtils::isEfiFilesystemRecommendedSize( esp ) )
    {
        return true;
    }
    return alongside && wdnGrubOnEfi() && esp->capacity() >= static_cast< qint64 >( Calamares::MiBtoBytes( 64ULL ) );
}

// Back to the configured ESP mount point (the legacy layout) whenever the choice changes.
void
wdnRestoreEspMount()
{
    auto* gs = Calamares::JobQueue::instance()->globalStorage();
    if ( gs->contains( WdnEspMountDefault ) )
    {
        gs->insert( QStringLiteral( "efiSystemPartition" ), gs->value( WdnEspMountDefault ) );
    }
}

// Returns the first sector for the root layout. Creates the /boot partition first when needed.
qint64
wdnCreateBootPartition( PartitionCoreModule* core, Device* dev, qint64 firstSector, qint64 lastSector, const Partition* shrunk )
{
    auto* gs = Calamares::JobQueue::instance()->globalStorage();
    if ( !gs->contains( WdnEspMountDefault ) )
    {
        gs->insert( WdnEspMountDefault, gs->value( "efiSystemPartition" ) );
    }
    wdnRestoreEspMount();
    if ( !wdnGrubOnEfi() || !dev->partitionTable() || dev->partitionTable()->type() != PartitionTable::gpt
         || shrunk->roles().has( PartitionRole::Logical ) )
    {
        return firstSector;
    }
    Partition* esp = nullptr;
    for ( Partition* candidate : core->efiSystemPartitions() )
    {
        if ( candidate->devicePath() == dev->deviceNode() )
        {
            esp = candidate;
            break;
        }
    }
    if ( !esp || PartUtils::isEfiFilesystemRecommendedSize( esp )
         || esp->capacity() < static_cast< qint64 >( Calamares::MiBtoBytes( 64ULL ) ) )
    {
        return firstSector;
    }
    const qint64 bootSectors = Calamares::bytesToSectors( Calamares::MiBtoBytes( 1024ULL ), dev->logicalSize() );
    if ( lastSector - firstSector < bootSectors * 2 )
    {
        cWarning() << "WinDoesNot: not enough room for a separate /boot partition";
        return firstSector;
    }
    const qint64 bootLast = firstSector + bootSectors - 1;
    Partition* boot = KPMHelpers::createNewPartition( dev->partitionTable(),
                                                      *dev,
                                                      PartitionRole( PartitionRole::Primary ),
                                                      FileSystem::Fat32,
                                                      QStringLiteral( "boot" ),
                                                      firstSector,
                                                      bootLast,
                                                      KPM_PARTITION_FLAG( None ) );
    PartitionInfo::setFormat( boot, true );
    PartitionInfo::setMountPoint( boot, QStringLiteral( "/boot" ) );
    core->createPartition( dev, boot );
    gs->insert( QStringLiteral( "efiSystemPartition" ), QStringLiteral( "/boot/efi" ) );
    cDebug() << "WinDoesNot: small ESP" << esp->partitionPath() << "stays at /boot/efi, new FAT /boot partition";
    return bootLast + 1;
}
}  // namespace
"""

BOOT_CHECK_OLD = '!PartUtils::isEfiFilesystemRecommendedSize( efiPartition )'
BOOT_CHECK_NEW = '!wdnEspUsable( efiPartition, m_config->installChoice() == InstallChoice::Alongside )'
BOOT_APPLY_OLD = 'cDebug() << "InstallChoice" << choice << Config::installChoiceNames().find( choice );\n'
BOOT_APPLY_NEW = BOOT_APPLY_OLD + '    wdnRestoreEspMount();  // ' + BOOT_MARKER + '\n'
BOOT_LAYOUT_OLD = """            m_core->layoutApply( dev,
                                 newPartitionStart,
"""
BOOT_LAYOUT_NEW = """            const qint64 layoutStart
                = wdnCreateBootPartition( m_core, dev, newPartitionStart, oldLastSector, candidate );
            m_core->layoutApply( dev,
                                 layoutStart,
"""


def patch_choicepage_boot(path: Path) -> bool:
    text = path.read_text()
    if BOOT_MARKER in text:
        return False
    if MARKER not in text:
        raise SystemExit('patch-calamares-partition: apply the alongside patch before the boot partition patch')
    for old, count in ((BOOT_HELPERS_ANCHOR, 1), (BOOT_CHECK_OLD, 3), (BOOT_APPLY_OLD, 1), (BOOT_LAYOUT_OLD, 1)):
        if text.count(old) != count:
            raise SystemExit(f'patch-calamares-partition: upstream ChoicePage.cpp changed, cannot find {count}x:\n{old}')
    text = (text.replace(BOOT_HELPERS_ANCHOR, BOOT_HELPERS, 1).replace(BOOT_CHECK_OLD, BOOT_CHECK_NEW)
            .replace(BOOT_APPLY_OLD, BOOT_APPLY_NEW, 1).replace(BOOT_LAYOUT_OLD, BOOT_LAYOUT_NEW, 1))
    path.write_text(text)
    return True


def patch_partition_core(path: Path) -> bool:
    text = path.read_text()
    digest = hashlib.sha256(text.encode()).hexdigest()
    # Verify the entire result as well as the original; a stray marker must not
    # suppress a necessary patch or turn an unknown upstream into a valid plan.
    if digest == CORE_PATCHED_SHA256:
        return False
    if digest != CORE_SHA256:
        raise SystemExit('patch-calamares-partition: unsupported PartitionCoreModule.cpp version')
    if text.count(CORE_INCLUDE_OLD) != 1 or text.count(CORE_ANCHOR) != 1:
        raise SystemExit('patch-calamares-partition: ambiguous PartitionCoreModule.cpp anchors')
    patched = text.replace(CORE_INCLUDE_OLD, CORE_INCLUDE_NEW, 1).replace(CORE_ANCHOR, CORE_INSERT + CORE_ANCHOR, 1)
    if hashlib.sha256(patched.encode()).hexdigest() != CORE_PATCHED_SHA256:
        raise SystemExit('patch-calamares-partition: unexpected patched source')
    path.write_text(patched)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path, help='Disposable Calamares source copy')
    args = parser.parse_args()
    target = args.source / 'src/modules/partition/gui/ChoicePage.cpp'
    if not target.is_file():
        raise SystemExit(f'patch-calamares-partition: missing {target}')
    print('patched' if patch_choicepage(target) else 'already patched', target)
    print('patched' if patch_choicepage_boot(target) else 'already patched', target)
    target = args.source / 'src/modules/partition/core/PartitionCoreModule.cpp'
    if not target.is_file():
        raise SystemExit(f'patch-calamares-partition: missing {target}')
    print('patched' if patch_partition_core(target) else 'already patched', target)


if __name__ == '__main__':
    main()
