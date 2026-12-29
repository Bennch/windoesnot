import json
import os
import struct
import tempfile
import unittest
from pathlib import Path

from winmode import catalog, compat, install, paths, setup


def pe(marker=b"", section=b".text", gui=True):
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x86, 1)
    struct.pack_into("<H", data, 0x94, 224)
    struct.pack_into("<H", data, 0x98, 0x10b)
    struct.pack_into("<H", data, 0x98 + 68, 2 if gui else 3)
    data[0x178:0x178 + len(section)] = section
    data.extend(marker)
    return data


class Detection(unittest.TestCase):
    def test_signatures_and_safe_unknown(self):
        fixtures = [(b"Inno Setup", b".text", "inno"),
                    (b"Nullsoft Install System", b".text", "nsis"),
                    (b"", b".wixburn", "burn"),
                    (b"InstallShield Setup", b".text", "installshield"),
                    (b"Advanced Installer", b".text", "advanced"),
                    (b"7-Zip SFX", b".text", "7zip-sfx")]
        for marker, section, expected in fixtures:
            with self.subTest(expected):
                self.assertEqual(compat.installer_type(pe(marker, section), {}, "setup.exe"), (expected, False))
        self.assertEqual(compat.installer_type(pe(), {"ProductName": "PuTTY"}, "putty.exe"), (None, True))
        self.assertEqual(compat.installer_type(pe(), {"ProductName": "PuTTY"}, "putty-setup.exe"), (None, False))
        self.assertEqual(compat.installer_type(pe(), {}, "setup.exe"), (None, False))
        self.assertEqual(compat.installer_type(pe(b"Squirrel"), {}, "Update.exe"), ("squirrel", False))
        self.assertTrue(compat.requires_admin(pe(b'<requestedExecutionLevel level="requireAdministrator"/>')))
        self.assertFalse(compat.requires_admin(pe(b'<requestedExecutionLevel level="asInvoker"/>')))

    def test_file_identification(self):
        with tempfile.TemporaryDirectory() as root:
            f = Path(root) / "putty.exe"
            f.write_bytes(pe())
            info = compat.identify(str(f), check_signature=False)
            self.assertIn("installer", info)
            self.assertIn("portable", info)
            msi = Path(root) / "x.msi"
            msi.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
            self.assertEqual(compat.identify(str(msi), False)["installer"], "msi")


class Commands(unittest.TestCase):
    def test_switches_exit_codes_and_scripts(self):
        self.assertIn("/qn /norestart", install.machine_script(r"C:\Users\a\AppData\Local\WinDoesNot\Stage\x.msi", "msi"))
        for kind, switch in (("inno", "/VERYSILENT"), ("nsis", "/S"), ("burn", "/quiet"),
                             ("installshield", "/s"), ("squirrel", "--silent"), ("advanced", "/exenoui")):
            script = (install.user_script if kind in ("inno", "nsis", "squirrel") else install.machine_script)(r"C:\x.exe", kind)
            self.assertIn(switch, script)
        self.assertIn("Add-AppxPackage", install.user_script(r"C:\x.msix", "msix"))
        self.assertTrue(install.result(3010)["restart"])
        self.assertTrue(install.result(1641)["restart"])
        self.assertFalse(install.result(1603)["ok"])

    def test_portable_folder_and_shortcut(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root) / "home"
            downloads = home / "Downloads"
            bundle = downloads / "PuTTY"
            bundle.mkdir(parents=True)
            (bundle / "putty.exe").write_bytes(b"exe")
            (bundle / "lib.dll").write_bytes(b"dll")
            self.assertTrue(install.portable_folder(str(bundle / "putty.exe"), str(home), [str(downloads)]))
            self.assertFalse(install.portable_folder(str(downloads / "putty.exe"), str(home), [str(downloads)]))
            with tempfile.TemporaryDirectory() as stage:
                staged, folder = paths.copy_program_folder(str(bundle / "putty.exe"), stage)
                self.assertTrue(os.path.isfile(os.path.join(folder, "lib.dll")))
                self.assertIn("putty.exe", staged)
        script = install.portable_script(r"Z:\Installer\PuTTY\putty.exe", "PuTTY", True)
        self.assertIn("Start Menu", script)
        self.assertIn("CreateShortcut", script)

    def test_external_volume_is_staged_without_home_sharing(self):
        with tempfile.TemporaryDirectory() as root:
            external = Path(root) / "usb" / "Programs" / "PuTTY"
            external.mkdir(parents=True)
            (external / "putty.exe").write_bytes(b"exe")
            (external / "helper.dll").write_bytes(b"dll")
            home = Path(root) / "home"
            self.assertTrue(install.portable_folder(str(external / "putty.exe"), str(home), []))
            with tempfile.TemporaryDirectory() as stage:
                exe, folder = paths.copy_program_folder(str(external / "putty.exe"), stage)
                self.assertEqual(Path(exe).read_bytes(), b"exe")
                self.assertEqual((Path(folder) / "helper.dll").read_bytes(), b"dll")
                self.assertFalse(str(exe).startswith(str(home)))


class Catalog(unittest.TestCase):
    def test_classic_windows_10_programs_have_stable_host_ids(self):
        from winmode import launchers
        for exe, app_id in (("notepad", "notepad"), ("mspaint", "paint"),
                            ("explorer", "file-explorer"), ("SnippingTool", "snipping-tool"),
                            ("cmd", "command-prompt"), ("wt", "terminal")):
            with self.subTest(exe=exe):
                self.assertEqual(launchers.describe({"name": exe, "target": rf"C:\Windows\System32\{exe}.exe"})["id"], app_id)

    def test_entries_and_office_products(self):
        rows = catalog.load(catalog.SOURCE)
        self.assertGreater(len(rows), 0)
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        self.assertEqual(len({row["wingetId"] for row in rows if row["source"] == "winget"}),
                         sum(row["source"] == "winget" for row in rows))
        for row in rows:
            self.assertIn(row["licence"], ("free", "own", "account"))
            if row.get("icon"):
                self.assertTrue(any(any(Path(root).rglob(row["icon"] + ext))
                                    for root in ("/usr/share/icons/Win11", "/usr/share/icons/Papirus")
                                    for ext in (".png", ".svg")))
            else:
                icons = Path(catalog.SOURCE).parent / "catalog-icons"
                self.assertTrue(any((icons / (row["id"] + ext)).is_file()
                                    for ext in (".png", ".svg")), row["id"])
            if row["source"] == "odt":
                xml = catalog.office_xml(row["product"], "de-DE")
                self.assertIn(row["product"], xml)
                self.assertIn('Language ID="de-de"', xml)
                self.assertEqual("ExcludeApp" in xml,
                                 row["product"].startswith(("Home", "Professional", "ProPlus", "O365")))
        self.assertIn("<Remove>", catalog.office_xml("Word2024Retail", "de-DE", True))
        self.assertIn("--scope", catalog.winget_script("ShareX.ShareX", "install"))
        self.assertNotIn("--scope", catalog.winget_script("ShareX.ShareX", "install", False))
        for action in ("install", "uninstall"):
            script = catalog.winget_script("ShareX.ShareX", action)
            self.assertIn("'--source','winget'", script)
            self.assertIn("Repair-WinGetPackageManager -Force -Latest", script)
            self.assertLess(script.index("Test-Path (Join-Path $_.InstallLocation 'winget.exe')"),
                            script.index("Repair-WinGetPackageManager"))


if __name__ == "__main__":
    unittest.main()


class FoundInWindows(unittest.TestCase):
    """What the first real runs in Windows mode found (17.12.2026)."""

    def test_squirrel_and_velopack_setup_stubs(self):
        # GitHub Desktop's Setup.exe keeps its strings in UTF-16.
        self.assertEqual(compat.installer_type(pe("SquirrelTemp".encode("utf-16-le")), {}, "GitHubDesktopSetup-x64.exe"),
                         ("squirrel", False))
        self.assertEqual(compat.installer_type(pe(b"Velopack"), {}, "AppSetup.exe"), ("squirrel", False))
        self.assertEqual(compat.installer_type(pe("Nullsoft Install System".encode("utf-16-le")), {}, "x.exe"),
                         ("nsis", False))

    def test_msi_arguments_reach_msiexec(self):
        script = install.machine_script(r"C:\Stage\installer.msi", "msi")
        # $args is PowerShell's own variable: msiexec then got nothing.
        self.assertNotIn("$args", script)
        self.assertIn("""$msiArgs='/i "' + $file + '" /qn /norestart /L*v "' + $logfile + '"'""", script)
        self.assertIn("-ArgumentList $msiArgs", script)

    def test_redirected_drive_is_waited_for(self):
        wait = install.wait_for(r"Z:\Installer\a.exe")
        self.assertIn("-ErrorAction Stop", wait)
        self.assertIn("catch { }", wait)
        stage = install.stage_script(r"Z:\Installer\a.msi", r"C:\Users\w\AppData\Local\WinDoesNot\Stage\x\installer.msi")
        self.assertIn("Start-Sleep", stage)
        self.assertIn("Copy-Item -LiteralPath $src", stage)
        for script in (install.user_script(r"Z:\Installer\a.exe", "squirrel"),
                       install.user_script(r"Z:\Installer\a.msix", "msix"),
                       install.portable_script(r"Z:\Installer\putty.exe", "PuTTY", False)):
            self.assertIn("Test-Path -LiteralPath", script)

    def test_elevated_user_install_and_consent_restore(self):
        self.assertIn("-Verb RunAs", install.user_script(r"C:\S\installer.exe", "inno", elevate=True))
        self.assertNotIn("-Verb RunAs", install.user_script(r"Z:\a.exe", "squirrel"))
        on, off = install.quiet_elevation_script(True), install.quiet_elevation_script(False)
        self.assertIn("ConsentPromptBehaviorAdmin -Type DWord -Value 0", on)
        self.assertIn("if (-not (Test-Path", on)  # the first value is kept
        # A marker left with NUL bytes by a hard stop puts back 5.
        self.assertIn("-replace '[^0-9]',''", off)
        self.assertIn("else { $old=5 }", off)
