#!/usr/bin/env python3
"""A window already on special:minimized cannot be minimized again: the bridge hides the overlay instead."""
import importlib.util
import json
import pathlib
import unittest
from unittest import mock

root = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('hypr_bridge', root / 'desktop/config/hypr/lua/bin/hypr_bridge.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class Result:
    def __init__(self, out):
        self.stdout = out


def fake_run(window):
    def run(cmd, **kwargs):
        return Result(json.dumps(window if cmd[2] == 'activewindow' else [window]))
    return run


class MinimizeRedirect(unittest.TestCase):
    def check(self, workspace, args):
        window = {'address': '0x1', 'workspace': {'name': workspace}}
        with mock.patch.object(bridge.subprocess, 'run', fake_run(window)):
            return bridge.redirect_minimize(args)

    def test_window_on_special_workspace_hides_overlay(self):
        self.assertEqual(self.check('special:minimized', ['dispatch', 'movetoworkspacesilent', 'special:minimized']),
                         ['dispatch', 'togglespecialworkspace', 'minimized'])
        self.assertEqual(self.check('special:minimized', ['dispatch', 'movetoworkspacesilent', 'special:minimized,address:0x1']),
                         ['dispatch', 'togglespecialworkspace', 'minimized'])

    def test_normal_window_is_minimized_as_before(self):
        args = ['dispatch', 'movetoworkspacesilent', 'special:minimized']
        self.assertEqual(self.check('1', args), args)

    def test_other_dispatches_untouched(self):
        args = ['dispatch', 'movetoworkspace', '2']
        self.assertEqual(self.check('special:minimized', args), args)


if __name__ == '__main__':
    unittest.main()
