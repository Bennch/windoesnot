#!/usr/bin/env python3
"""Exercise the privileged SDDM wallpaper boundary in a disposable directory."""
import importlib.util
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('system_tools', ROOT / 'desktop/lib/windoesnot/system_tools.py')
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)


class WallpaperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.account = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid(), pw_dir=str(self.root))

    def test_rejects_bad_sources(self):
        good = self.root / 'good.png'
        good.write_bytes(b'\x89PNG\r\n\x1a\n')
        link = self.root / 'link.png'
        link.symlink_to(good)
        linked_dir = self.root / 'linked'
        linked_dir.symlink_to(self.root, target_is_directory=True)
        wrong = self.root / 'wrong.txt'
        wrong.write_bytes(b'no')
        disguised = self.root / 'disguised.png'
        disguised.write_bytes(b'not an image')
        huge = self.root / 'huge.jpg'
        with huge.open('wb') as stream:
            stream.truncate(tools.SDDM_WALLPAPER_MAX + 1)
        for path in (str(link), str(linked_dir / 'good.png'), str(wrong), str(disguised), str(huge), '/tmp/../etc/passwd', 'relative.png'):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                tools.sddm_open_image(path, self.account)

    def test_mode_validation(self):
        tools.validate('sddm-set-wallpaper', {'mode': 'desktop'})
        tools.validate('sddm-set-wallpaper', {'mode': 'custom', 'path': '/tmp/photo.jpg'})
        for payload in ({'mode': 'desktop', 'path': '/tmp/a'}, {'mode': 'custom', 'path': 'relative'}, {'mode': 'other'}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                tools.validate('sddm-set-wallpaper', payload)

    def test_encryption_badge_requires_crypt_in_root_ancestry(self):
        with patch.object(tools, 'query', side_effect=['/dev/mapper/root[/@]', 'btrfs\ncrypt\npart']):
            self.assertTrue(tools.sddm_root_encrypted())
        with patch.object(tools, 'query', side_effect=['/dev/sda2', 'btrfs\npart']):
            self.assertFalse(tools.sddm_root_encrypted())

    def test_custom_stays_selected_until_desktop_requested(self):
        image = self.root / 'wallpaper.png'
        # A tiny real PNG; conversion proves the exported current.jpg is JPEG.
        import subprocess
        subprocess.run(['/usr/bin/magick', '-size', '2x2', 'xc:#fe6f2d', str(image)], check=True)
        cache = self.root / 'cache'
        with patch.object(tools, 'shell_account', return_value=self.account), \
             patch.object(tools, 'SDDM_WALLPAPER_DIR', cache), \
             patch.object(tools, 'SDDM_WALLPAPER_STATE', cache / 'state.json'), \
             patch.object(tools, 'SDDM_THEMES_DIR', self.root / 'themes'):
            tools.sddm_set_wallpaper({'mode': 'custom', 'path': str(image)})
            self.assertEqual(tools.sddm_wallpaper_status()['wallpaperMode'], 'custom')
            self.assertEqual((cache / 'current.jpg').read_bytes()[:3], b'\xff\xd8\xff')
            with patch.object(tools, 'sddm_wallpaper_source', return_value=image):
                tools.sddm_sync_wallpaper(self.account, force=True)
            self.assertEqual(tools.sddm_wallpaper_status()['wallpaperMode'], 'custom')


if __name__ == '__main__':
    unittest.main()
