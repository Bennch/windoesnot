"""How QEMU may reach the Windows disk.

On Btrfs, direct I/O (cache='none') on a copy-on-write file with checksums
corrupts them: Windows changes buffers while they are being written, later
reads fail and Windows blue-screens (IN_PAGE_ERROR, seen 2026-12-24). New
disks are made without copy-on-write (qemu-img nocow=on); a disk that already
is copy-on-write goes through the host's page cache instead.
"""
import fcntl
import os
import struct
import subprocess

FS_IOC_GETFLAGS = 0x80086601
FS_NOCOW_FL = 0x00800000

DIRECT = "type='qcow2' cache='none' io='native'"
BUFFERED = "type='qcow2' cache='writeback' io='threads'"


def cow_on_btrfs(path):
    """Whether `path` is a copy-on-write file on Btrfs."""
    try:
        fs = subprocess.run(["stat", "-f", "-c", "%T", path], capture_output=True, text=True, timeout=10)
        if fs.stdout.strip() != "btrfs":
            return False
        fd = os.open(path, os.O_RDONLY)
        try:
            flags = struct.unpack("i", fcntl.ioctl(fd, FS_IOC_GETFLAGS, struct.pack("i", 0)))[0]
        finally:
            os.close(fd)
    except (OSError, subprocess.SubprocessError):
        return False
    return not flags & FS_NOCOW_FL


def safe_xml(xml, disk):
    """The domain definition with the disk's caching fit for where it lies."""
    if DIRECT in xml and cow_on_btrfs(disk):
        return xml.replace(DIRECT, BUFFERED)
    return xml
