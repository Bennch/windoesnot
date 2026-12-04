#!/usr/bin/env python3
"""The Python parts of the AI chat panel live in widgets/chat_scripts/ (they used to be QML strings).

Checks: every script compiles, CopilotPanel.qml starts only existing scripts and holds no inline Python any more,
no script is orphaned, the session/config scripts do what the panel expects (in a private HOME), and the shared
curl header file is private and escapes quotes (API keys never go on a command line)."""
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIDGETS = ROOT / "desktop/config/quickshell/default/widgets"
SCRIPTS = WIDGETS / "chat_scripts"
PANEL = (WIDGETS / "CopilotPanel.qml").read_text()


def run(name, *args, stdin="", home=None, env=None):
    environ = dict(os.environ, HOME=str(home or tempfile.gettempdir()), **(env or {}))
    done = subprocess.run([sys.executable, "-I", str(SCRIPTS / name), *args], input=stdin, capture_output=True, text=True, env=environ, timeout=30)
    return done.returncode, done.stdout, done.stderr


class Layout(unittest.TestCase):
    def test_every_script_compiles(self):
        for path in sorted(SCRIPTS.glob("*.py")):
            compile(path.read_text(), str(path), "exec")

    def test_panel_has_no_inline_python(self):
        self.assertNotRegex(PANEL, r'"python3",\s*"-c"')
        self.assertNotIn("_curlCfgPy", PANEL)

    def test_panel_starts_existing_scripts_and_none_is_orphaned(self):
        used = set(re.findall(r'_scripts \+ "([\w.]+\.py)"', PANEL))
        present = {p.name for p in SCRIPTS.glob("*.py")}
        self.assertEqual(used - present, set(), "the panel starts a script that does not exist")
        self.assertEqual(present - used - {"curl_cfg.py"}, set(), "script that no Process starts")

    def test_scripts_using_curl_cfg_import_it(self):
        for path in SCRIPTS.glob("*.py"):
            text = path.read_text()
            if "curl_cfg(" in text and path.name != "curl_cfg.py":
                self.assertIn("from curl_cfg import curl_cfg", text, path.name)


class CurlConfig(unittest.TestCase):
    def test_private_file_with_escaped_header(self):
        code = ("import sys, os, stat; sys.path.insert(0, %r); from curl_cfg import curl_cfg\n"
                "n = curl_cfg(['x-api-key: a\"b\\\\c', 'Content-Type: application/json'])\n"
                "print(n); print(oct(stat.S_IMODE(os.stat(n).st_mode))); print(open(n).read()); os.remove(n)") % str(SCRIPTS)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual(out[1], "0o600")
        self.assertEqual(out[2], 'header = "x-api-key: a\\"b\\\\c"')
        self.assertEqual(out[3], 'header = "Content-Type: application/json"')


class Sessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_load_rename_list_delete(self):
        chat = {"id": "s1", "title": "Hello", "provider": "ollama", "model": "m", "messages": [{"role": "user", "content": "hi ö"}]}
        self.assertEqual(run("save_session.py", stdin=json.dumps(chat), home=self.home)[0], 0)
        self.assertEqual(json.loads(run("load_session.py", "s1", home=self.home)[1]), chat)
        self.assertEqual(run("rename_session.py", stdin=json.dumps({"id": "s1", "title": "Renamed"}), home=self.home)[0], 0)
        listed = json.loads(run("list_sessions.py", home=self.home)[1])
        self.assertEqual([(s["id"], s["title"]) for s in listed], [("s1", "Renamed")])
        run("delete_session.py", "s1", home=self.home)
        self.assertEqual(json.loads(run("list_sessions.py", home=self.home)[1]), [])
        self.assertIn("error", json.loads(run("load_session.py", "s1", home=self.home)[1]))

    def test_session_ids_cannot_leave_the_chat_folder(self):
        victim = self.home / ".config/quickshell/copilot/secret.json"
        victim.parent.mkdir(parents=True)
        victim.write_text('{"messages": ["private"]}')
        self.assertIn("error", json.loads(run("load_session.py", "../secret", home=self.home)[1]))
        run("delete_session.py", "../secret", home=self.home)
        self.assertTrue(victim.exists())

    def test_big_history_through_stdin(self):
        chat = {"id": "big", "title": "t", "messages": [{"role": "user", "content": "x" * 400_000}]}
        self.assertEqual(run("save_session.py", stdin=json.dumps(chat), home=self.home)[0], 0)
        self.assertEqual(len(json.loads(run("load_session.py", "big", home=self.home)[1])["messages"][0]["content"]), 400_000)

    def test_config_round_trip_and_defaults(self):
        self.assertEqual(json.loads(run("load_config.py", home=self.home)[1])["ollamaUrls"], ["http://localhost:11434"])
        cfg = {"ollamaUrls": ["http://a:1"], "openclawUrls": [], "systemPrompt": "be brief"}
        self.assertEqual(run("save_config.py", json.dumps(cfg), home=self.home)[1].strip(), "ok")
        self.assertEqual(json.loads(run("load_config.py", home=self.home)[1]), cfg)

    def test_models_script_reports_unreachable_servers(self):
        code, out, _ = run("load_models.py", json.dumps(["127.0.0.1:9"]), home=self.home)
        data = json.loads(out)
        self.assertEqual(data["models"], [])
        self.assertEqual(data["results"][0]["status"], "error")
        self.assertEqual(data["results"][0]["url"], "http://127.0.0.1:9")


if __name__ == "__main__":
    unittest.main(verbosity=1)
