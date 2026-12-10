#!/usr/bin/env python3
"""Patch only the generated Calamares bootloader module, never upstream."""
import argparse
import hashlib
from pathlib import Path

SOURCE_SHA256 = 'eef445a635c38b025e143af2fce4a5884d0d8b6c2e080ed0b2871fd8b1ff2ab6'
MARKER = '# WinDoesNot: preserve an existing EFI fallback'
ANCHOR = '''            libcalamares.utils.debug("  .. installing '{!s}' fallback firmware".format(efi_boot_file))
            efi_file_source = os.path.join(install_efi_directory_firmware,
                                           efi_bootloader_id,
                                           efi_grub_file)
            efi_file_target = os.path.join(install_efi_boot_directory, efi_boot_file)

            shutil.copy2(efi_file_source, efi_file_target)'''
REPLACEMENT = '''            # WinDoesNot: preserve an existing EFI fallback, often another OS's shim.
            efi_file_source = os.path.join(install_efi_directory_firmware,
                                           efi_bootloader_id,
                                           efi_grub_file)
            efi_file_target = os.path.join(install_efi_boot_directory, efi_boot_file)
            if os.path.lexists(efi_file_target):
                libcalamares.utils.debug("UEFI fallback already exists; preserving " + efi_file_target)
            else:
                libcalamares.utils.debug("Installing EFI fallback " + efi_file_target)
                shutil.copy2(efi_file_source, efi_file_target)'''


def patch(path):
    text = path.read_text()
    if MARKER in text:
        return False
    if hashlib.sha256(text.encode()).hexdigest() != SOURCE_SHA256 or text.count(ANCHOR) != 1:
        raise ValueError('unsupported Calamares bootloader/main.py; review the fallback patch')
    path.write_text(text.replace(ANCHOR, REPLACEMENT, 1))
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    print('patched' if patch(args.source / 'src/modules/bootloader/main.py') else 'already patched')
