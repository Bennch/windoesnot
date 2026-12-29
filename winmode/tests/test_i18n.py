"""Guard the Windows mode display strings and the root-service display boundary."""

import ast
import json
from pathlib import Path
import string
import tempfile
import unittest
from unittest import mock

from winmode import i18n

ROOT = Path(__file__).resolve().parents[1] / "winmode"
MODULES = ("agent.py", "dialogs.py", "usb.py", "rdp.py", "lifecycle.py", "documents.py", "setup.py")


def fields(template):
    return {field for _, field, _, _ in string.Formatter().parse(template) if field}


def protected(node):
    """A visible literal is translated before reaching its display sink."""
    if isinstance(node, ast.Call):
        name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        if name in ("t", "localize", "shown"):
            return True
    return not any(isinstance(item, (ast.Constant, ast.JoinedStr)) and
                   (isinstance(item, ast.JoinedStr) or isinstance(item.value, str) and item.value)
                   for item in ast.walk(node))


class TranslationTable(unittest.TestCase):
    def test_every_template_has_matching_fields(self):
        for source, translation in i18n.DE.items():
            with self.subTest(source=source):
                self.assertTrue(translation)
                self.assertEqual(fields(source), fields(translation))

    def test_language_setting_changes_live_and_locale_is_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.txt"
            with mock.patch.object(i18n, "SETTINGS", settings), mock.patch.dict("os.environ", {"LANGUAGE": "en:de"}):
                i18n._cache = None
                self.assertEqual(i18n.lang(), "en")
                settings.write_text("uiLanguage=de\n")
                self.assertEqual(i18n.lang(), "de")
                settings.write_text("uiLanguage=en\nnewSetting=1\n")
                self.assertEqual(i18n.lang(), "en")
                settings.unlink()
                self.assertEqual(i18n.lang(), "en")

    def test_runtime_values_and_status_fields(self):
        with mock.patch.object(i18n, "lang", return_value="de"):
            self.assertEqual(i18n.localize("Installation failed. Check your internet connection and try again."),
                             "Die Installation ist fehlgeschlagen. Prüfe die Internetverbindung und versuche es noch einmal.")
            self.assertEqual(i18n.localize("Windows is already set up. To delete it, use “Remove Windows mode”."),
                             "Windows ist bereits eingerichtet. Zum Löschen nutze „Windows-Modus entfernen“.")
            self.assertEqual(i18n.localize("About 12 minutes left"), "Noch etwa 12 Minuten")
            self.assertEqual(i18n.localize("Windows mode needs 64 GB free and this PC has 20 GB."),
                             "Der Windows-Modus braucht 64 GB freien Speicherplatz. Auf diesem PC sind 20 GB frei.")
            self.assertEqual(i18n.localize("The download stopped. (503)"), "Der Download wurde unterbrochen. (503)")
            self.assertEqual(i18n.localize("Drivers: 312 MB of 877 MB"), "Treiber: 312 MB von 877 MB")
            self.assertEqual(i18n.localize("Windows 11: 1.1 GB of 9.1 GB"), "Windows 11: 1,1 GB von 9,1 GB")
            self.assertEqual(i18n.localize_fields({"problem": {"text": "Waiting for the internet. Setup carries on by itself as soon as you're back online.",
                                                               "detail": "AUTH_FAILED"}, "state": "Running"})["problem"],
                             {"text": "Warte auf Internet. Die Einrichtung läuft automatisch weiter, sobald du wieder online bist.",
                              "detail": "AUTH_FAILED"})

    def test_agent_display_boundary_keeps_stored_values_english(self):
        from winmode.agent import Agent
        stored = {"setup": {"left": "About 9 minutes left",
                            "problem": {"text": "Waiting for the internet. Setup carries on by itself as soon as you're back online."}},
                  "state": "SettingUp"}
        with mock.patch.object(i18n, "lang", return_value="de"):
            shown = json.loads(Agent._localize_reply("Status", json.dumps(stored)))
            self.assertEqual(shown["setup"]["left"], "Noch etwa 9 Minuten")
            self.assertEqual(stored["setup"]["left"], "About 9 minutes left")
            self.assertEqual(Agent._localize_reply("Power", "Windows couldn't be paused."),
                             "Windows konnte nicht pausiert werden.")
            problem = json.loads(Agent._localize_reply("Problems", json.dumps([{"title": "Windows mode couldn't start.",
                                                                                 "details": "AUTH_FAILED"}])))
            self.assertEqual(problem[0]["title"], "Der Windows-Modus konnte nicht starten.")
            self.assertEqual(problem[0]["details"], "AUTH_FAILED")

    def test_remote_app_protocol_values_are_not_localized(self):
        from winmode import rdp
        calls = []
        remote = rdp.RemoteApp.__new__(rdp.RemoteApp)
        remote.call = lambda method, signature, args, done=None: calls.append((method, args))
        with mock.patch.object(i18n, "localize", side_effect=lambda value: "translated:" + value):
            remote.prepare("windows.notepad", "Notepad", "windows.notepad", "notepad.exe")
            remote.update(7, "almost")
            remote.set_window_app(0x102b0, "windows.notepad")
        self.assertEqual(calls, [("Prepare", ("windows.notepad", "Notepad", "windows.notepad", "notepad.exe", 0)),
                                 ("Update", (7, "almost", "", -1, "")),
                                 ("SetWindowApp", (0x102b0, "windows.notepad"))])

    def test_ast_display_sinks_are_translated(self):
        # Problem(...) in setup.py is intentionally English on disk; status/Problems
        # localize its text in the user process. No Gtk widgets live in these modules.
        exceptions = {"Windows mode couldn't keep your Windows apps": "notify() localizes its input at the sink"}
        root_templates = {
            "f\"Windows mode needs": "Windows mode needs {need} free and this PC has {free}.",
            "\"Windows mode needs: \"": "Windows mode needs: {packages}.",
            "f\"Microsoft didn't allow": "Microsoft didn't allow the download from here. ({error})",
            "f\"Microsoft's download page": "Microsoft's download page didn't answer as expected. ({error})",
            "f\"The download stopped": "The download stopped. ({error})",
        }  # root stores English; localize() matches these complete runtime shapes
        errors = []
        for filename in MODULES:
            tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if name == "Problem":
                    value = node.args[1]
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        if value.value not in i18n.DE:
                            errors.append((filename, node.lineno, "untranslated stored problem"))
                    elif isinstance(value, (ast.JoinedStr, ast.BinOp)):
                        source = ast.get_source_segment((ROOT / filename).read_text(encoding="utf-8"), value) or ""
                        matched = next((template for prefix, template in root_templates.items() if source.startswith(prefix)), None)
                        if matched not in i18n._RUNTIME_TEMPLATES:
                            errors.append((filename, node.lineno, "unlisted runtime problem"))
                    continue  # a variable carries a previous Problem's stored English text
                if name == "notify" and filename == "agent.py" and node.args and not protected(node.args[0]):
                    source = ast.get_source_segment((ROOT / filename).read_text(encoding="utf-8"), node.args[0]) or ""
                    if not any(key in source for key in exceptions):
                        errors.append((filename, node.lineno, "notification"))
                if name == "notify_actions" and filename == "agent.py":
                    for arg in node.args[:2]:
                        if not protected(arg):
                            errors.append((filename, node.lineno, "notification title/body"))
                    if len(node.args) > 2 and isinstance(node.args[2], ast.List):
                        for item in node.args[2].elts:
                            if isinstance(item, ast.Tuple) and len(item.elts) > 1 and not protected(item.elts[1]):
                                errors.append((filename, node.lineno, "notification button"))
                if name in ("Label", "Button", "set_label", "set_text") and filename in MODULES:
                    for arg in node.args:
                        if not protected(arg):
                            errors.append((filename, node.lineno, name))
        self.assertEqual(errors, [], f"Untranslated display strings; exceptions: {exceptions}")


if __name__ == "__main__":
    unittest.main()
