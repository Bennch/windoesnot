"""CLI contract for the Wild OS decision port."""
import io
import json
import unittest
from unittest import mock
from contextlib import redirect_stdout

from winmode import run


class RunTest(unittest.TestCase):
    def test_json_decision(self):
        with mock.patch.object(run, 'decision', return_value={'action': 'setup'}):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(run.main(['--json', '/tmp/app.exe']), 0)
        self.assertEqual(json.loads(output.getvalue())['action'], 'setup')

    def test_install_uses_winmode_open_file(self):
        with mock.patch.object(run.os, 'execvp') as execvp:
            run.main(['--install', '/tmp/app.exe'])
        execvp.assert_called_once_with('windoesnot-winmode',
                                       ['windoesnot-winmode', 'open-file', '/tmp/app.exe'])

    def test_open_uses_app_bridge(self):
        with mock.patch.object(run.shutil, 'which', return_value='/usr/bin/windoesnot-windows-program'), \
                mock.patch.object(run, 'decision', return_value={'action': 'setup'}), \
                mock.patch.object(run.os, 'execvp') as execvp:
            run.main(['/tmp/app.exe'])
        execvp.assert_called_once_with('windoesnot-windows-program',
                                       ['windoesnot-windows-program', '/tmp/app.exe'])


if __name__ == '__main__':
    unittest.main()
