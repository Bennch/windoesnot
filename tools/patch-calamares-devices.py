#!/usr/bin/env python3
"""Patch only the generated Calamares partition device model, never upstream.

Calamares sorts disks by device node and preselects the first one. On NVMe machines a USB stick is /dev/sda and
sorts before /dev/nvme0n1, so "Erase disk" would preselect the stick that holds the move package (found in a VM
test on 2026-12-22). USB disks stay selectable, but internal disks are listed (and preselected) first.
"""
import argparse
import hashlib
from pathlib import Path

SOURCE_SHA256 = '55a8759524c046742bb9da063de0bcc850f2b7ad864684a399aa8559cd42a13c'
MARKER = '// WinDoesNot: internal disks first'
INCLUDE_ANCHOR = '#include <QIcon>\n'
INCLUDE_REPLACEMENT = '#include <QFileInfo>\n#include <QIcon>\n'
SORT_ANCHOR = '''    std::sort( l.begin(),
               l.end(),
               []( const Device* dev1, const Device* dev2 ) { return dev1->deviceNode() < dev2->deviceNode(); } );'''
SORT_REPLACEMENT = '''    // WinDoesNot: internal disks first. A disk counts as USB when its sysfs path goes through a USB bus.
    auto isUsb = []( const Device* dev )
    {
        const QString name = QFileInfo( dev->deviceNode() ).fileName();
        return !name.isEmpty()
            && QFileInfo( QStringLiteral( "/sys/block/" ) + name ).canonicalFilePath().contains( QStringLiteral( "/usb" ) );
    };
    std::sort( l.begin(),
               l.end(),
               [ isUsb ]( const Device* dev1, const Device* dev2 )
               {
                   const bool usb1 = isUsb( dev1 ), usb2 = isUsb( dev2 );
                   return usb1 != usb2 ? usb2 : dev1->deviceNode() < dev2->deviceNode();
               } );'''


def patch(path):
    text = path.read_text()
    if MARKER in text:
        return False
    if hashlib.sha256(text.encode()).hexdigest() != SOURCE_SHA256:
        raise ValueError('unsupported Calamares DeviceModel.cpp; review the device order patch')
    for anchor in (INCLUDE_ANCHOR, SORT_ANCHOR):
        if text.count(anchor) != 1:
            raise ValueError('anchor not found once in DeviceModel.cpp: ' + anchor.splitlines()[0])
    text = text.replace(INCLUDE_ANCHOR, INCLUDE_REPLACEMENT, 1).replace(SORT_ANCHOR, SORT_REPLACEMENT, 1)
    path.write_text(text)
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path, help='generated Calamares source tree')
    args = parser.parse_args()
    patch(args.source / 'src/modules/partition/core/DeviceModel.cpp')
