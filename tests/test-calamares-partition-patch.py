#!/usr/bin/env python3
"""The Calamares partition patch must apply once, be idempotent and keep the C++ balanced."""
from pathlib import Path
import importlib.util
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'upstream/cachyos-calamares/src/modules/partition/gui/ChoicePage.cpp'
CORE = ROOT / 'upstream/cachyos-calamares/src/modules/partition/core/PartitionCoreModule.cpp'
if not SOURCE.is_file():
    print('SKIP: upstream Calamares checkout missing')
    sys.exit(0)
spec = importlib.util.spec_from_file_location('patch_partition', ROOT / 'tools/patch-calamares-partition.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

with tempfile.TemporaryDirectory() as directory:
    target = Path(directory) / 'ChoicePage.cpp'
    shutil.copy(SOURCE, target)
    assert module.patch_choicepage(target) is True
    patched = target.read_text()
    assert not module.patch_choicepage(target), 'second run must change nothing'
    assert target.read_text() == patched
    assert module.MARKER in patched and '#include <functional>' in patched
    assert 'canBeResized( candidate, Logger::Once() )' in patched and 'candidates == 1' in patched
    assert 'QTimer::singleShot( 0,' in patched and '#include <QTimer>' in patched and 'm_isEfi && !m_efiLabel' in patched, 'the preselect must be deferred'
    assert 'ebrGapSectors' in patched and 'MiBtoBytes( 2ULL ) / dev->logicalSize()' in patched and 'roles().has( PartitionRole::Logical )' in patched, 'logical partitions need an EBR gap'
    assert 'newPartitionStart,' in patched and 'newLastSector + 2,\n' not in patched
    original = SOURCE.read_text()
    for opening, closing in ('{}', '()', '[]'):
        # Upstream strings and comments may contain stray brackets: compare the balance, not zero.
        assert (patched.count(opening) - patched.count(closing)) == (original.count(opening) - original.count(closing)), f'{opening}{closing} unbalanced by the patch'
    # The hint stays under its original source string so the translation catalogs still match.
    assert '"<strong>Select a partition to shrink, "' in patched
    # Boot partition beside a small ESP (second patch, needs the first one).
    unpatched = Path(directory) / 'Unpatched.cpp'
    shutil.copy(SOURCE, unpatched)
    try:
        module.patch_choicepage_boot(unpatched)
    except SystemExit:
        pass
    else:
        raise AssertionError('the boot partition patch must require the alongside patch')
    assert module.patch_choicepage_boot(target) is True
    boot = target.read_text()
    assert not module.patch_choicepage_boot(target) and target.read_text() == boot, 'second run must change nothing'
    assert module.BOOT_MARKER in boot
    assert boot.count('wdnEspUsable(') == 4, 'definition plus the three upstream size checks'
    assert '!PartUtils::isEfiFilesystemRecommendedSize( efiPartition )' not in boot
    assert 'wdnCreateBootPartition( m_core, dev, newPartitionStart, oldLastSector, candidate )' in boot
    assert 'layoutStart,' in boot and 'newPartitionStart,\n' not in boot.split('layoutApply( dev,')[-1][:80]
    assert 'FileSystem::Fat32' in boot and 'QStringLiteral( "/boot/efi" )' in boot and 'QStringLiteral( "/boot" )' in boot
    assert 'PartitionTable::gpt' in boot and 'PartitionRole::Logical' in boot, 'GPT only, never inside an extended partition'
    assert 'packagechooser_bootloader' in boot and 'QStringLiteral( "grub" )' in boot, 'only for GRUB'
    assert 'wdnRestoreEspMount();  //' in boot, 'every choice change must restore the legacy mount point'
    for opening, closing in ('{}', '()', '[]'):
        assert (boot.count(opening) - boot.count(closing)) == (original.count(opening) - original.count(closing)), f'{opening}{closing} unbalanced by the boot patch'
    core = Path(directory) / 'PartitionCoreModule.cpp'
    shutil.copy(CORE, core)
    assert module.patch_partition_core(core)
    patched_core = core.read_text()
    assert not module.patch_partition_core(core)
    assert 'windoesnotPartitionDevicePlan' in patched_core
    assert 'info->isDirty()' in patched_core and 'info->jobs().size()' in patched_core
    assert patched_core.index('windoesnotPartitionDevicePlan') < patched_core.index('lst << info->jobs();')
    core.write_text(patched_core + '\n// unexpected change\n')
    try:
        module.patch_partition_core(core)
    except SystemExit:
        pass
    else:
        raise AssertionError('modified patched source accepted')
    core.write_text(CORE.read_text() + '\n// upstream changed\n')
    try:
        module.patch_partition_core(core)
    except SystemExit:
        pass
    else:
        raise AssertionError('unknown upstream source accepted')
print('PASS: Calamares alongside and boot partition patches apply once, are idempotent and balanced')
