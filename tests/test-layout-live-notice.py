#!/usr/bin/env python3
"""The monitor setup notice opens Settings only outside the archiso live system."""
import importlib.machinery
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/config/hypr/lua/bin'))
loader = importlib.machinery.SourceFileLoader('windoesnot_layout', str(ROOT / 'desktop/bin/windoesnot-layout'))
spec = importlib.util.spec_from_loader('windoesnot_layout', loader)
layout = importlib.util.module_from_spec(spec)
loader.exec_module(layout)


class LiveMonitorNotice(unittest.TestCase):
    def test_new_setup_opens_only_on_installed_system(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'archiso'
            with patch.object(layout, 'Path', return_value=marker) as path, \
                    patch.object(layout.display_profiles, 'reconcile', return_value='new') as reconcile, \
                    patch.object(layout.display_profiles, 'open_settings_when_ready') as open_settings:
                self.assertEqual(layout.profile_step(startup=True), 'new')
                reconcile.assert_called_with(startup=True)
                path.assert_called_with('/run/archiso')
                open_settings.assert_called_once_with()

                open_settings.reset_mock()
                marker.mkdir()
                self.assertEqual(layout.profile_step(startup=True), 'new')
                open_settings.assert_not_called()

                marker.rmdir()
                reconcile.return_value = 'switch'
                self.assertEqual(layout.profile_step(), 'switch')
                open_settings.assert_not_called()


if __name__ == '__main__':
    unittest.main()
