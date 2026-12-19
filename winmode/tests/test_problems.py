"""Recent problem history and its JSON command contract."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from winmode import backend, config, problems


class Problems(unittest.TestCase):
    def test_private_bounded_history_masks_and_truncates(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(config, "user_data_dir", return_value=temp):
            for n in range(25):
                problems.add("app", "App failed", "Paint", f"password=secret account=benni /home/benni/private/file {n} " + "x" * 2200)
            rows = problems.read()
            self.assertEqual(len(rows), 20)
            self.assertIn("24", rows[0]["details"])
            self.assertEqual(rows[-1]["kind"], "app")
            self.assertLessEqual(len(rows[0]["details"]), 2000)
            self.assertNotIn("secret", rows[0]["details"])
            self.assertNotIn("benni", rows[0]["details"])
            self.assertNotIn("/home/", rows[0]["details"])
            self.assertNotIn("Alice", problems.mask('{"account": "Alice", "password": "hidden"}'))
            self.assertNotIn("Alice", problems.mask(r'C:\Users\Alice\Desktop\file.txt'))
            self.assertNotIn("hidden", problems.mask('/p:hidden'))
            self.assertEqual(os.stat(Path(temp) / "problems.json").st_mode & 0o777, 0o600)
            problems.clear()
            self.assertEqual(problems.read(), [])

    def test_backend_commands(self):
        versions = []
        with mock.patch.object(backend, "_json", return_value=[{"kind": "app"}]) as call:
            result = backend.run(["problems"], versions, lambda: True, lambda: {})
        self.assertEqual(result, {"problems": [{"kind": "app"}]})
        call.assert_called_once_with("agent", "Problems")
        with mock.patch.object(backend, "_call", return_value="") as call:
            result = backend.run(["problems-clear"], versions, lambda: True, lambda: {})
        self.assertEqual(result, {"ok": True})
        self.assertEqual(call.call_args.args[:2], ("agent", "ClearProblems"))

    def test_demo_examples(self):
        wrapper = Path(__file__).resolve().parents[2] / "desktop/bin/windoesnot-winmode"
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, XDG_STATE_HOME=temp, WINDOESNOT_WINMODE_DEMO="1")
            def invoke(command):
                return json.loads(subprocess.check_output([sys.executable, str(wrapper), command], env=env, text=True))
            self.assertEqual(len(invoke("problems")["problems"]), 2)
            self.assertEqual(invoke("problems-clear"), {"ok": True})
