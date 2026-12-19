"""Offline contract checks; D-Bus calls are replaced with a tiny fake."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from winmode import backend, launchers, rdp

# The installed FreeRDP's options are not asked in tests.
rdp._connection_dialog_option = False

VERSIONS = [{"id": "11", "label": "Windows 11 Pro"}, {"id": "10", "label": "Windows 10 Pro"}]


class Contract(unittest.TestCase):
    def run_backend(self, *args):
        return backend.run(list(args), VERSIONS, lambda: True, lambda: {"host_ram_gb": 8, "host_cpus": 4,
                                                                       "free_disk_gb": 100, "kvm": False})

    def test_versions_keep_contract_and_mark_supported_variant(self):
        out = self.run_backend("versions")
        self.assertFalse(out["demo"])
        self.assertEqual([x["available"] for x in out["versions"]], [True, True])

    def test_status_has_old_fields_and_new_sharing_switches(self):
        def answer(which, method):
            if which == "agent":
                return {"state": "ready", "windows": 2, "options_pending": True, "options": {"folders": ["Documents"],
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
        self.assertTrue(out["options_pending"])
        self.assertEqual(out["devices"], "ask")
        self.assertIsNone(out["error"])

    def test_status_while_setting_up_shows_current_step(self):
        # The agent sends the stages as a list (setup.py snapshot); a dict-only reader crashed status during setup.
        def answer(which, method):
            if which == "agent":
                return {"state": "setup", "stage": "tune", "percent": 96, "stages": [
                    {"id": "media", "detail": "Your own copy", "state": "done", "percent": 100},
                    {"id": "tune", "detail": "Installing runtimes", "state": "active", "percent": 40}]}
            return {"state": "Off", "setup": {"stage": "tune", "stages": [
                {"id": "tune", "detail": "Installing runtimes", "state": "active", "percent": 40}]}}
        with mock.patch.object(backend, "_json", side_effect=answer):
            out = self.run_backend("status")
        self.assertEqual(out["state"], "setting_up")
        self.assertEqual(out["setup"]["phase"], "tune")
        self.assertEqual(out["setup"]["detail"], "Installing runtimes")

    def test_setup_percent_uses_host_snapshot_even_when_zero(self):
        def answer(which, method):
            if which == "agent":
                return {"state": "setup", "percent": 53}
            return {"state": "SettingUp", "setup": {"stage": "install", "percent": 0}}
        with mock.patch.object(backend, "_json", side_effect=answer):
            self.assertEqual(self.run_backend("status")["setup"]["percent"], 0)

    def test_setup_needs_explicit_terms_and_supported_version(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(backend.BackendError, "licence_terms_required"):
                self.run_backend("setup", "11")
        with self.assertRaisesRegex(backend.BackendError, "version_not_supported"):
            self.run_backend("setup", "11e")

    def test_printer_and_folder_settings_reach_agent(self):
        calls = []
        with mock.patch.object(backend, "_call", side_effect=lambda *a, **k: calls.append((a, k)) or ""):
            self.run_backend("set", "printers", "on")
            self.run_backend("set", "folders", "Documents,Downloads")
        self.assertEqual(calls[0][0][:3], ("agent", "SetOption", ("printers", "on")))
        self.assertEqual(calls[1][0][:3], ("agent", "SetOption", ("folders", "Documents,Downloads")))
        with self.assertRaisesRegex(backend.BackendError, "bad_folder"):
            self.run_backend("set", "folders", "Home")

    def test_redirection_setting_reports_pending(self):
        with mock.patch.object(backend, "_call", return_value="pending"):
            self.assertEqual(self.run_backend("set", "clipboard", "on"), {"ok": True, "pending": True})

    def test_device_setting_reaches_agent_and_rejects_bad_values(self):
        with mock.patch.object(backend, "_call", return_value="") as call:
            self.assertEqual(self.run_backend("set", "devices", "always"), {"ok": True})
        self.assertEqual(call.call_args.args[:3], ("agent", "SetOption", ("devices", "always")))
        with self.assertRaisesRegex(backend.BackendError, "unsupported_setting"):
            self.run_backend("set", "devices", "sometimes")

    def test_demo_device_setting_persists(self):
        wrapper = Path(__file__).resolve().parents[2] / "desktop/bin/windoesnot-winmode"
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, XDG_STATE_HOME=temp, WINDOESNOT_WINMODE_DEMO="1")
            def invoke(*args):
                result = subprocess.run([sys.executable, str(wrapper), *args], env=env,
                                        capture_output=True, text=True, check=True)
                return json.loads(result.stdout)
            self.assertEqual(invoke("status")["devices"], "ask")
            self.assertEqual(invoke("set", "devices", "never"), {"ok": True})
            self.assertEqual(invoke("status")["devices"], "never")
            rejected = subprocess.run([sys.executable, str(wrapper), "set", "devices", "invalid"], env=env,
                                      capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertEqual(json.loads(rejected.stderr or rejected.stdout), {"ok": False, "error": "bad_key"})

    def test_app_internet_permissions_default_and_setting(self):
        registry = {"word": {"target": r"C:\Program Files\Word\word.exe"}, "paint": {"target": r"C:\Windows\paint.exe"}}
        with mock.patch.object(launchers, "load_registry", return_value=registry), \
             mock.patch.object(backend, "_json", return_value={"app_internet": {"word": {"internet": False}}}):
            self.assertEqual(self.run_backend("permissions"), {"paint": {"internet": True}, "word": {"internet": False}})
            self.assertEqual(self.run_backend("permissions", "word"), {"word": {"internet": False}})
            with mock.patch.object(backend, "_call", return_value="") as call:
                self.assertEqual(self.run_backend("set-permission", "word", "internet", "on"), {"ok": True})
            self.assertEqual(call.call_args.args[:2], ("agent", "SetOption"))
            self.assertEqual(call.call_args.args[2][0], "appInternet")
            self.assertEqual(json.loads(call.call_args.args[2][1]), {"id": "word", "internet": True})
            with self.assertRaisesRegex(backend.BackendError, "unknown_app"):
                self.run_backend("permissions", "missing")
            with self.assertRaisesRegex(backend.BackendError, "bad_permission_or_value"):
                self.run_backend("set-permission", "word", "internet", "maybe")

    def test_demo_permission_persists(self):
        wrapper = Path(__file__).resolve().parents[2] / "desktop/bin/windoesnot-winmode"
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, XDG_STATE_HOME=temp, WINDOESNOT_WINMODE_DEMO="1")
            def invoke(*args):
                result = subprocess.run([sys.executable, str(wrapper), *args], env=env,
                                        capture_output=True, text=True, check=True)
                return json.loads(result.stdout)
            self.assertEqual(invoke("permissions", "paint"), {"paint": {"internet": True}})
            self.assertEqual(invoke("set-permission", "paint", "internet", "off"), {"ok": True})
            self.assertEqual(invoke("permissions", "paint"), {"paint": {"internet": False}})

    def test_windows_package_types_reach_installer(self):
        with tempfile.TemporaryDirectory() as temp:
            for suffix in (".exe", ".msi", ".appx", ".msix", ".appxbundle", ".msixbundle"):
                path = Path(temp) / ("setup" + suffix)
                path.write_bytes(b"fixture")
                with mock.patch.object(backend, "_call", return_value="") as call:
                    self.assertTrue(self.run_backend("open-file", str(path))["ok"])
                self.assertEqual(call.call_args.args[:3], ("agent", "RunInstaller", (str(path),)))

    def test_explicit_silent_and_portable_modes_use_json_result(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "thing.exe"
            path.write_bytes(b"MZ")
            for mode in ("--silent", "--portable"):
                with self.subTest(mode), mock.patch.object(backend, "_call", return_value='{"ok":true,"app":"x"}') as call:
                    result = self.run_backend("open-file", mode, str(path))
                self.assertEqual(result["app"], "x")
                self.assertEqual(call.call_args.args[:3], ("agent", "RunFile", (str(path), mode[2:])))

    def test_catalog_lists_guest_install_state(self):
        with mock.patch.object(backend, "_call", side_effect=['{"ok":true}', '{"ok":true,"installed":["word-2024"]}']):
            result = self.run_backend("catalog")
        self.assertTrue(result["status_available"])
        self.assertTrue(next(x for x in result["apps"] if x["id"] == "word-2024")["installed"])
        self.assertFalse(next(x for x in result["apps"] if x["id"] == "excel-2024")["installed"])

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

    def test_apps_include_icon_launches_and_pin_order(self):
        registry = {"word": {"name": "Word"}, "paint": {"name": "Paint"}, "calc": {"name": "Calculator"}}
        with tempfile.TemporaryDirectory() as temp, \
             mock.patch.object(launchers, "load_registry", return_value=registry), \
             mock.patch.object(backend.config, "icons_dir", return_value=temp), \
             mock.patch.object(backend.config, "user_data_dir", return_value=temp), \
             mock.patch.object(backend, "_settings", return_value={"hidden_apps": ["calc"], "pinned_apps": ["paint", "word"]}):
            (Path(temp) / "windows.word.png").write_bytes(b"png")
            (Path(temp) / "history.json").write_text(json.dumps({"word": 3, "paint": 8, "calc": "bad"}))
            rows = {app["id"]: app for app in self.run_backend("apps")["apps"]}
        self.assertEqual(rows["word"]["icon"], str(Path(temp) / "windows.word.png"))
        self.assertEqual(rows["paint"]["icon"], "")
        self.assertEqual([rows[app]["pin_order"] for app in ("paint", "word", "calc")], [0, 1, -1])
        self.assertEqual([rows[app]["pinned"] for app in ("paint", "word", "calc")], [True, True, False])
        self.assertEqual([rows[app]["launches"] for app in ("paint", "word", "calc")], [8, 3, 0])
        self.assertFalse(rows["calc"]["visible"])

    def test_app_pinned_persists_order_and_validates_registry(self):
        with tempfile.TemporaryDirectory() as temp, \
             mock.patch.object(backend.config, "user_data_dir", return_value=temp), \
             mock.patch.object(launchers, "load_registry", return_value={"word": {}, "paint": {}}):
            self.run_backend("app-pinned", "word", "on")
            self.run_backend("app-pinned", "paint", "on")
            self.run_backend("app-pinned", "word", "on")
            self.assertEqual(backend._settings()["pinned_apps"], ["word", "paint"])
            self.run_backend("app-pinned", "paint", "off")
            self.assertEqual(backend._settings()["pinned_apps"], ["word"])
            for app_id, value in (("missing", "on"), ("word", "maybe")):
                with self.assertRaisesRegex(backend.BackendError, "bad_app_or_value"):
                    self.run_backend("app-pinned", app_id, value)

    def test_rdp_loading_window_text_stays_one_argument(self):
        out = rdp.loading_arguments("windows.app\n/printer", "App\r\n/drive:all,/", "icon")
        self.assertEqual(out[:2], ["--app-id", "windows.app /printer"])
        self.assertTrue(all("\n" not in a and "\r" not in a for a in out))


class OpenFiles(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.shared = self.home / "Dokumente"
        self.shared.mkdir()
        (self.home / ".config").mkdir()
        (self.home / ".config" / "user-dirs.dirs").write_text('XDG_DOCUMENTS_DIR="$HOME/Dokumente"\n')
        self.outside = self.home / "outside.txt"
        self.outside.write_text("outside")
        self.calls = []

    def run_backend(self, *files):
        def answer(which, method):
            if which == "agent":
                return {"options": {"folders": ["Documents"]}}
            return {"share_root": "/var/lib/windoesnot/winmode/share", "drive": "Z"}
        with mock.patch.object(launchers, "load_registry", return_value={"word": {}}), \
             mock.patch.object(backend, "_json", side_effect=answer), \
             mock.patch.object(backend.paths, "user_dirs", return_value={"Documents": str(self.shared)}), \
             mock.patch.object(backend, "_call", side_effect=lambda *a, **k: self.calls.append((a, k)) or ""):
            return backend.run(["launch", "word", *map(str, files)], VERSIONS, lambda: True, lambda: {})

    def test_multiple_files_and_special_names(self):
        first = self.shared / "-Änderung mit Leerzeichen.docx"
        second = self.shared / "second.docx"
        first.write_text("one")
        second.write_text("two")
        self.assertEqual(self.run_backend(first, second)["launched"], "word")
        self.assertEqual(self.calls[0][0][:3], ("agent", "Launch", ("word", [str(first), str(second)])))
        self.assertEqual(self.calls[0][0][3], "(sas)")
        self.assertEqual(backend.paths.to_guest(first, {"Documents": str(self.shared)}),
                         "Z:\\Documents\\-Änderung mit Leerzeichen.docx")

    def test_unshared_and_symlink_escape_never_launch(self):
        link = self.shared / "looks-shared.txt"
        link.symlink_to(self.outside)
        for file in (self.outside, link):
            with self.subTest(file=file), self.assertRaisesRegex(backend.BackendError, "file_not_shared"):
                self.run_backend(file)
        self.assertEqual(self.calls, [])

    def test_missing_and_directory_never_launch(self):
        for file in (self.shared / "missing.txt", self.shared):
            with self.subTest(file=file), self.assertRaisesRegex(backend.BackendError, "file_not_found"):
                self.run_backend(file)
        self.assertEqual(self.calls, [])

    def test_launch_without_file(self):
        self.assertEqual(self.run_backend()["launched"], "word")
        self.assertEqual(self.calls[0][0][2], ("word", []))

    def test_agent_converts_the_host_files_to_guest_arguments(self):
        from winmode import agent
        file = self.shared / "Änderung mit Leerzeichen.docx"
        file.write_text("ok")
        instance = agent.Agent.__new__(agent.Agent)
        instance.options = {"folders": ["Documents"]}
        instance.host = {"share_root": "/var/lib/windoesnot/winmode/share", "drive": "Z"}
        instance.registry = {"word": {"target": r"C:\Office\WINWORD.EXE", "name": "Word", "arguments": ""}}
        instance.count_launch = lambda app_id: None
        launched = []
        instance.launch = lambda *args: launched.append(args)
        # The runtime check before a launch needs a running Windows; skip it here.
        instance.launch_installed = lambda target, args, name, app_id, done: instance.launch(target, args, name, app_id, done)
        class Defer:
            done = lambda self, result: None
        with mock.patch.object(agent.paths, "user_dirs", return_value={"Documents": str(self.shared)}):
            instance.m_launch(None, "word", [str(file)], Defer())
        self.assertEqual(launched[0][1], ["Z:\\Documents\\Änderung mit Leerzeichen.docx"])

    def test_demo_launch_validates_before_updating_state(self):
        state = self.home / "state" / "windoesnot" / "winmode-demo.json"
        state.parent.mkdir(parents=True)
        initial = {"state": "running", "folders": [{"id": "documents", "label": "Dokumente",
                   "path": str(self.shared), "enabled": True}], "open_windows": 0}
        state.write_text(json.dumps(initial))
        script = Path(__file__).resolve().parents[2] / "desktop" / "bin" / "windoesnot-winmode"
        env = dict(os.environ, XDG_STATE_HOME=str(self.home / "state"))
        good = self.shared / "-Änderung mit Leerzeichen.txt"
        good.write_text("ok")
        escaping_link = self.shared / "link.txt"
        escaping_link.symlink_to(self.outside)
        def call(*files):
            return subprocess.run([sys.executable, str(script), "--demo", "launch", "notepad", *map(str, files)],
                                  env=env, text=True, capture_output=True)
        self.assertEqual(json.loads(call(good, good).stdout)["launched"], "notepad")
        before = json.loads(state.read_text())
        for file in (self.outside, escaping_link, self.shared / "missing", self.shared):
            result = call(file)
            self.assertEqual(json.loads(result.stderr)["error"],
                             "file_not_found" if file in (self.shared / "missing", self.shared) else "file_not_shared")
            self.assertEqual(json.loads(state.read_text()), before)


if __name__ == "__main__":
    unittest.main()


class TinyLevels(unittest.TestCase):
    def test_tiny_versions_can_be_set_up(self):
        from winmode import backend
        self.assertEqual(backend.SETUP_VERSIONS, ("11", "11t", "11c", "10", "11l"))

    def test_tune_knows_the_levels(self):
        text = (Path(__file__).resolve().parents[1] / "guest" / "tune.ps1").read_text()
        self.assertIn("[ValidateSet('', 'normal', 'tiny', 'core')]", text)
        self.assertIn("level.txt", text)
        self.assertIn("if ($Level -eq 'core')", text)

    def test_setup_passes_the_level_to_tune(self):
        text = (Path(__file__).resolve().parents[1] / "guest" / "setup.ps1").read_text()
        self.assertIn('-Install -Level $level', text)


class KeepRunning(unittest.TestCase):
    def test_run_policy_never_pauses_unless_memory_is_short(self):
        from winmode import lifecycle
        self.assertIsNone(lifecycle.idle_action("run", True, 1, 100))
        self.assertEqual(lifecycle.idle_action("run", False, 50, 100, True), lifecycle.SAVE)


class OtherEditions(unittest.TestCase):
    def test_edition_per_version(self):
        from winmode import isocheck
        base = {"major": 10, "arch": isocheck.AMD64, "product": "WinNT", "type": "Client"}
        images = [dict(base, build=19045, edition="Professional", name="Windows 10 Pro", index=6),
                  dict(base, build=26100, edition="EnterpriseSEval", name="Windows 11 Enterprise LTSC Evaluation", index=1)]
        self.assertEqual(isocheck.edition_image(images, "10")["index"], 6)
        self.assertEqual(isocheck.edition_image(images, "11l")["index"], 1)
        with self.assertRaises(isocheck.Unusable):
            isocheck.edition_image(images[:1], "11l")

    def test_ltsc_setup_drops_the_product_key_and_names_the_image(self):
        import xml.dom.minidom
        from winmode import setup
        template = (Path(__file__).resolve().parents[1] / "data" / "templates" / "autounattend.xml.in").read_text()
        text = setup.unattend_without_key(template, 2)
        self.assertNotIn("<ProductKey>", text)
        self.assertIn("<Key>/IMAGE/INDEX</Key><Value>2</Value>", text)
        self.assertLess(text.index("<InstallFrom>"), text.index("<InstallTo>"))
        xml.dom.minidom.parseString(text.replace("@", "x"))
