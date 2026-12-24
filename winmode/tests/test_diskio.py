import unittest
from unittest import mock

from winmode import diskio

XML = "<driver name='qemu' type='qcow2' cache='none' io='native' discard='unmap'/>"


class SafeXml(unittest.TestCase):
    def test_copy_on_write_btrfs_uses_page_cache(self):
        with mock.patch.object(diskio, "cow_on_btrfs", return_value=True):
            self.assertIn("cache='writeback' io='threads'", diskio.safe_xml(XML, "/d"))

    def test_other_disks_keep_direct_io(self):
        with mock.patch.object(diskio, "cow_on_btrfs", return_value=False):
            self.assertEqual(diskio.safe_xml(XML, "/d"), XML)


if __name__ == "__main__":
    unittest.main()
