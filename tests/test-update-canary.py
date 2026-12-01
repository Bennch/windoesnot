#!/usr/bin/env python3
"""Offline assessment fixtures; no VM or network required."""
import importlib.util
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'tools/update-canary.py'
spec = importlib.util.spec_from_file_location('update_canary', SOURCE)
canary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(canary)


def observation(boot):
    return {'boot_id': boot, 'packages_exit': 0, 'failed_units_exit': 0,
            'failed_units': '', 'plugins': {'exit': 0, 'output': 'Plugin hyprbars\nPlugin hyprdrag\n'},
            'configerrors': {'exit': 0, 'output': ''},
            'layers': {'exit': 0, 'output': 'namespace: quickshell'},
            'quickshell_log': {'exit': 0, 'output': 'startup ok\n'},
            'processes': '123 Hyprland\n456 quickshell'}


class CanaryAssessment(unittest.TestCase):
    def test_package_parser_and_suspects(self):
        self.assertEqual(canary.packages('qt6-base 6.10-1\nfirefox 140-1\n'),
                         {'qt6-base': '6.10-1', 'firefox': '140-1'})
        a = canary.assess(observation('a'), observation('b'), {'exit_code': 0}, '')
        self.assertEqual(a['grade'], 'grün')

    def test_red_update_or_desktop(self):
        after = observation('b')
        after['configerrors']['output'] = 'unknown keyword'
        a = canary.assess(observation('a'), after, {'exit_code': 1}, 'error: failed to commit')
        self.assertEqual(a['grade'], 'rot')
        self.assertIn('Hyprland configerrors', a['serious'])

    def test_yellow_new_log_pattern(self):
        after = observation('b')
        after['quickshell_log']['output'] = 'WARN: harmless warning\n'
        a = canary.assess(observation('a'), after, {'exit_code': 0}, '')
        self.assertEqual(a['grade'], 'gelb')
        self.assertEqual(a['quickshell_issues_after'], ['WARN: harmless warning'])

    def test_qt_mismatch_red_and_ansi_normalized(self):
        after = observation('b')
        after['quickshell_log']['output'] = '\x1b[33mWARN\x1b[0m built against Qt 6.12.0\n'
        a = canary.assess(observation('a'), after, {'exit_code': 0}, '')
        self.assertEqual(a['grade'], 'rot')
        self.assertIn('Quickshell/Qt binary mismatch after update', a['serious'])

    def test_missing_reboot_is_red(self):
        self.assertEqual(canary.assess(observation('a'), observation('a'), {'exit_code': 0}, '')['grade'], 'rot')

    def test_pacman_questions_and_conflicts(self):
        text = ':: Paket foo durch bar ersetzen? [J/n]\nFehler: Paketkonflikt\nnormal line\n'
        self.assertEqual(len(canary.pacman_events(text)), 2)

    def test_release_sort_is_numeric(self):
        older = Path('out/release-0.1.0-9/a.iso')
        newer = Path('out/release-0.1.0-33/a.iso')
        self.assertLess(canary.release_version(older), canary.release_version(newer))


if __name__ == '__main__':
    unittest.main()
