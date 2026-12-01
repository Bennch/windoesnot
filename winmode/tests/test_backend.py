"""Offline contract checks; D-Bus calls are replaced with a tiny fake."""
import json
import os
import tempfile
import unittest
from unittest import mock

from winmode import backend, launchers, rdp

VERSIONS = [{"id": "11", "label": "Windows 11 Pro"}, {"id": "10", "label": "Windows 10 Pro"}]


class Contract(unittest.TestCase):
    def run_backend(self, *args):
        return backend.run(list(args), VERSIONS, lambda: True, lambda: {"host_ram_gb": 8, "host_cpus": 4,
                                                                       "free_disk_gb": 100, "kvm": False})

    def test_versions_keep_contract_and_mark_supported_variant(self):
        out = self.run_backend("versions")
        self.assertFalse(out["demo"])
        self.assertEqual([x["available"] for x in out["versions"]], [True, False])

    def test_status_has_old_fields_and_new_sharing_switches(self):
        def answer(which, method):
            if which == "agent":
                return {"state": "ready", "windows": 2, "options": {"folders": ["Documents"],
                          "printers": True, "clipboard": False}}
            return {"state": "Running", "memory_bytes": 4 * 1024**3, "disk_bytes": 2 * 1024**3,
                    "setup": {}, "when_idle": "automatic"}
        with mock.patch.object(backend, "_json", side_effect=answer):
            out = self.run_backend("status")
        self.assertEqual(out["state"], "running")
        self.assertEqual(out["open_windows"], 2)
        self.assertEqual([x["id"] for x in out["folders"] if x["enabled"]], ["documents"])
        self.assertTrue(out["printers"])
        self.assertFalse(out["clipboard"])
        self.assertIsNone(out["error"])

    def test_setup_needs_explicit_terms_and_supported_version(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(backend.BackendError, "licence_terms_required"):
                self.run_backend("setup", "11")
        with self.assertRaisesRegex(backend.BackendError, "version_not_supported"):
            self.run_backend("setup", "10")

    def test_printer_and_folder_settings_reach_agent(self):
        calls = []
        with mock.patch.object(backend, "_call", side_effect=lambda *a, **k: calls.append((a, k)) or ""):
            self.run_backend("set", "printers", "on")
            self.run_backend("set", "folders", "Documents,Downloads")
        self.assertEqual(calls[0][0][:3], ("agent", "SetOption", ("printers", "on")))
        self.assertEqual(calls[1][0][:3], ("agent", "SetOption", ("folders", "Documents,Downloads")))
        with self.assertRaisesRegex(backend.BackendError, "bad_folder"):
            self.run_backend("set", "folders", "Home")

    def test_hidden_launcher_survives_refresh(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ, {"XDG_DATA_HOME": temp, "XDG_CONFIG_HOME": temp}):
            app = {"name": "Word", "target": r"C:\\WINWORD.EXE"}
            with mock.patch.object(launchers, "refresh_menus"):
                launchers.write_all([app])
                self.run_backend("app-visible", "word", "off")
                launchers.write_all([app])
            path = os.path.join(temp, "applications", "windows.word.desktop")
            self.assertIn("NoDisplay=true", open(path).read())
            self.assertFalse(self.run_backend("apps")["apps"][0]["visible"])

    def test_rdp_app_id_cannot_become_an_option(self):
        args = rdp.arguments("h", 3389, "user", "", "App", r"C:\\a.exe", [], app_id="windows.app\n/printer")
        self.assertNotIn("/printer", args)
        self.assertEqual(len([a for a in args if a.startswith("/wm-class:")]), 1)


if __name__ == "__main__":
    unittest.main()
