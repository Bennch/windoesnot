# Adapted from Wild OS 36397e8 (GPLv3) for WinDoesNot.
import base64
import io
import json
import os
import struct
import subprocess
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from unittest import mock
from types import SimpleNamespace

from winmode import compat, config, firewall, ovmf, guestlink, launchers, lifecycle, paths, rdp, theme

# The installed FreeRDP's options are not asked in tests.
rdp._connection_dialog_option = False

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class DomainDisplay(unittest.TestCase):
    def test_installer_has_firmware_vga_display(self):
        # Windows Setup runs before a VirtIO GPU driver can be installed.
        domain = ET.fromstring(read(os.path.join(DATA, "templates", "domain.xml.in")))
        videos = domain.findall("./devices/video/model")
        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0].get("type"), "vga")


class LiveRedirectionOptions(unittest.TestCase):
    def make_agent(self, windows):
        from winmode import agent
        svc = agent.Agent.__new__(agent.Agent)
        svc.options = {"clipboard": False, "printers": False}
        svc.options_pending = False
        svc.options_reconnecting = False
        svc.windows = windows
        svc.host = {"guest_address": "127.0.0.1", "rdp_port": 3389}
        svc.conn = SimpleNamespace(running=True, waiting=False, stop_now=mock.Mock(), start=mock.Mock())
        svc.desktop = SimpleNamespace(running=False)
        svc.queue = []
        svc.waking = False
        svc.tagger = None
        svc.starting = None
        svc.installers = {}
        svc.installed_since_refresh = False
        svc.reopen_if_needed = mock.Mock()
        svc.changed = mock.Mock()
        svc.watch_rail = mock.Mock()
        svc.record_problem = mock.Mock()
        svc.credentials = lambda done: done({"account": "user", "password": "secret"})
        svc.drive_folder = lambda: None
        svc.device_setting = lambda: "never"
        svc.app_for = lambda w: w.get("app", "")
        return svc

    def test_no_windows_reconnects_with_new_flags(self):
        from winmode import agent
        svc = self.make_agent([])
        with mock.patch.object(config, "write_json"):
            self.assertEqual(agent.Agent.m_set_option(svc, None, "clipboard", "on", None), "")
        svc.conn.stop_now.assert_called_once()
        args = svc.conn.start.call_args.args[0]
        self.assertIn("+clipboard", args)
        self.assertNotIn("/printer", args)
        self.assertFalse(svc.options_pending)
        svc.watch_rail.assert_called_once_with(None)

    def test_open_window_defers_until_it_closes(self):
        from winmode import agent
        svc = self.make_agent([{"app": "editor"}])
        with mock.patch.object(config, "write_json"):
            self.assertEqual(agent.Agent.m_set_option(svc, None, "printers", "on", None), "pending")
        self.assertTrue(svc.options_pending)
        svc.conn.start.assert_not_called()
        agent.Agent.set_windows(svc, [])
        svc.conn.stop_now.assert_called_once()
        args = svc.conn.start.call_args.args[0]
        self.assertIn("/printer", args)
        self.assertIn("-clipboard", args)
        self.assertFalse(svc.options_pending)


class AppInternet(unittest.TestCase):
    def test_firewall_script_quotes_path_and_removes_rule_when_allowed(self):
        from winmode import system
        blocked = system.app_internet_script("app", "C:\\Program Files\\O'Brien\\app.exe", False)
        self.assertIn("New-NetFirewallRule -Program 'C:\\Program Files\\O''Brien\\app.exe'", blocked)
        self.assertIn("-Direction Outbound -Action Block -DisplayName $name", blocked)
        allowed = system.app_internet_script("app", r"C:\app.exe", True)
        self.assertIn("Remove-NetFirewallRule", allowed)
        self.assertNotIn("New-NetFirewallRule", allowed)

    def test_saved_permissions_are_applied_again_after_start(self):
        from winmode import system, virsh
        svc = system.Service.__new__(system.Service)
        svc.domain = "test"
        svc.wake_lock = threading.Lock()
        svc.wakes = set()
        svc.cold_start_at = None
        svc.state = {"app_internet": {"app": {"target": r"C:\app.exe", "internet": False}}}
        svc.cfg = {"file_sharing": False}
        svc.match_cpus = lambda: None
        svc.drop_old_share = lambda: None
        svc.full_memory = lambda: None
        svc.wait_rdp = lambda seconds: True
        with mock.patch.object(virsh, "state", return_value="shut off"), \
             mock.patch.object(virsh, "start"), \
             mock.patch.object(system.firewall, "apply"), \
             mock.patch.object(system.qga, "wait", return_value=True), \
             mock.patch.object(system.qga, "set_time"), \
             mock.patch.object(system.qga, "powershell", return_value=(0, "", "")) as powershell:
            self.assertTrue(svc.wake()["ok"])
        self.assertEqual(powershell.call_count, 1)
        self.assertIn("New-NetFirewallRule", powershell.call_args.args[1])

    def test_concurrent_wakes_share_one_start(self):
        from winmode import system
        svc = system.Service.__new__(system.Service)
        svc.wake_lock = threading.Lock()
        svc.wakes = set()
        first_inside, release = threading.Event(), threading.Event()
        active, highest = 0, 0

        def start(background=False):
            nonlocal active, highest
            active += 1
            highest = max(highest, active)
            first_inside.set()
            release.wait(1)
            active -= 1

        svc._wake_locked = start
        workers = [threading.Thread(target=svc.wake) for _ in range(2)]
        workers[0].start()
        self.assertTrue(first_inside.wait(1))
        workers[1].start()
        release.set()
        for worker in workers:
            worker.join(1)
            self.assertFalse(worker.is_alive())
        self.assertEqual(highest, 1)

    def test_memory_change_keeps_paused_or_saved_windows(self):
        from winmode import system
        for vm_state in ("paused", "saved"):
            with self.subTest(vm_state=vm_state):
                svc = system.Service.__new__(system.Service)
                svc.domain, svc.state = "test", {"setup": {}}
                svc.busy_action = None
                svc.save_state, svc.changed = mock.Mock(), mock.Mock()
                svc.restart_for_memory = mock.Mock()
                with (mock.patch.object(system.virsh, "state", return_value=vm_state),
                      mock.patch.object(system.virsh, "run"),
                      mock.patch.object(system.virsh, "defined_memory", return_value=6 * 1024 ** 3)):
                    self.assertEqual(svc.set_memory("6"), "")
                self.assertTrue(svc.state["memory_pending"])
                svc.restart_for_memory.assert_not_called()

    def test_permission_is_saved_while_windows_is_off(self):
        from winmode import system, virsh
        svc = system.Service.__new__(system.Service)
        svc.domain, svc.state = "test", {}
        svc.save_state = mock.Mock()
        svc.changed = mock.Mock()
        defer = mock.Mock()
        with mock.patch.object(virsh, "state", return_value="shut off"):
            svc.m_set_option(None, "appInternet", json.dumps({
                "id": "app", "target": r"C:\app.exe", "internet": False}), defer)
        self.assertEqual(svc.state["app_internet"]["app"]["internet"], False)
        svc.save_state.assert_called_once()
        defer.done.assert_called_once_with("")


class OvmfFirmware(unittest.TestCase):
    """libvirt needs UEFI firmware with Secure Boot and the keys enrolled; Arch ships it without the keys."""

    def descriptor(self, directory, name, features, template="/usr/share/edk2/x64/OVMF_VARS.4m.fd"):
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, name), "w") as f:
            json.dump({"description": "x", "interface-types": ["uefi"],
                       "mapping": {"device": "flash", "mode": "split",
                                   "executable": {"filename": "/usr/share/edk2/x64/OVMF_CODE.secboot.4m.fd", "format": "raw"},
                                   "nvram-template": {"filename": template, "format": "raw"}},
                       "targets": [{"architecture": "x86_64", "machines": ["pc-q35-*"]}],
                       "features": features, "tags": []}, f)

    def test_makes_the_missing_firmware_once_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            packaged, etc, state = (os.path.join(tmp, n) for n in ("share", "etc", "state"))
            template = os.path.join(tmp, "OVMF_VARS.4m.fd")
            open(template, "w").write("empty")
            self.descriptor(packaged, "50-secure.json", ["requires-smm", "secure-boot"], template)
            calls = []

            def fake(cmd, **kwargs):
                calls.append(cmd)
                open(cmd[cmd.index("-o") + 1], "w").write("keys")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            self.assertEqual(ovmf.ensure(state, (etc, packaged), etc, fake), "")
            self.assertEqual(len(calls), 1)
            self.assertIn("--enroll-redhat", calls[0])
            made = json.load(open(os.path.join(etc, ovmf.DESCRIPTOR_NAME)))
            self.assertIn("enrolled-keys", made["features"])
            self.assertEqual(made["mapping"]["nvram-template"]["filename"], os.path.join(state, ovmf.VARS_NAME))
            self.assertEqual(ovmf.ensure(state, (etc, packaged), etc, fake), "")
            self.assertEqual(len(calls), 1, "nothing is made twice")

    def test_a_distribution_that_ships_it_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            packaged, etc = os.path.join(tmp, "share"), os.path.join(tmp, "etc")
            self.descriptor(packaged, "40-enrolled.json", ["requires-smm", "secure-boot", "enrolled-keys"])
            def never(*a, **k):
                raise AssertionError("must not run")
            self.assertEqual(ovmf.ensure(os.path.join(tmp, "state"), (etc, packaged), etc, never), "")
            self.assertFalse(os.path.exists(os.path.join(etc, ovmf.DESCRIPTOR_NAME)))

    def test_an_empty_file_in_etc_masks_the_packaged_descriptor(self):
        with tempfile.TemporaryDirectory() as tmp:
            packaged, etc = os.path.join(tmp, "share"), os.path.join(tmp, "etc")
            self.descriptor(packaged, "40-enrolled.json", ["requires-smm", "secure-boot", "enrolled-keys"])
            os.makedirs(etc)
            open(os.path.join(etc, "40-enrolled.json"), "w").close()
            self.assertEqual(ovmf.load((etc, packaged)), [])

    def test_says_why_when_it_cannot(self):
        with tempfile.TemporaryDirectory() as tmp:
            etc, packaged = os.path.join(tmp, "etc"), os.path.join(tmp, "share")
            self.assertIn("edk2-ovmf", ovmf.ensure(os.path.join(tmp, "state"), (etc, packaged), etc))
            template = os.path.join(tmp, "OVMF_VARS.4m.fd")
            open(template, "w").write("empty")
            self.descriptor(packaged, "50-secure.json", ["secure-boot"], template)
            def missing(*a, **k):
                raise FileNotFoundError("virt-fw-vars")
            self.assertIn("virt-firmware", ovmf.ensure(os.path.join(tmp, "state"), (etc, packaged), etc, missing))


class VirshLanguage(unittest.TestCase):
    def test_virsh_always_answers_in_english(self):
        # The code looks for "Active: yes", "running" and "shut off"; a translated answer ("Aktiv: ja") made it
        # start a network that was already running and never see the VM as running.
        from unittest import mock
        from winmode import virsh
        seen = {}

        def fake(cmd, **kwargs):
            seen.update(kwargs.get("env") or {})
            return mock.Mock(returncode=0, stdout="x", stderr="")
        with mock.patch.dict(os.environ, {"LANG": "de_DE.UTF-8", "LC_ALL": "de_DE.UTF-8", "LANGUAGE": "de"}), \
             mock.patch.object(virsh.subprocess, "run", fake):
            virsh.run("net-info", "n")
        self.assertEqual((seen["LC_ALL"], seen["LANG"], seen["LANGUAGE"]), ("C", "C", "C"))


class InterfaceNames(unittest.TestCase):
    def test_bridge_name_fits_a_linux_interface_name(self):
        # IFNAMSIZ is 16 including the terminating NUL; libvirt fails with "numerical result out of range" above 15.
        self.assertLessEqual(len(config.DEFAULTS["bridge"]), 15)
        self.assertTrue(config.DEFAULTS["bridge"].startswith("virbr"))


class Lifecycle(unittest.TestCase):
    def test_states_from_libvirt(self):
        self.assertEqual(lifecycle.state_from_vm(""), lifecycle.NOT_INSTALLED)
        self.assertEqual(lifecycle.state_from_vm("", setting_up=True), lifecycle.SETTING_UP)
        self.assertEqual(lifecycle.state_from_vm("running"), lifecycle.RUNNING)
        self.assertEqual(lifecycle.state_from_vm("paused"), lifecycle.PAUSED)
        self.assertEqual(lifecycle.state_from_vm("saved"), lifecycle.SAVED)
        self.assertEqual(lifecycle.state_from_vm("shut off"), lifecycle.STOPPED)
        self.assertEqual(lifecycle.state_from_vm("crashed"), lifecycle.ERROR)
        self.assertEqual(lifecycle.state_from_vm("running", error="boom"), lifecycle.ERROR)

    def test_idle_after_sixty_seconds_without_windows(self):
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="running", windows=2)
        self.assertIsNone(life.deadline())
        life.update(10, windows=0)
        self.assertEqual(life.deadline(), 70)
        self.assertFalse(life.due(69.9))
        self.assertTrue(life.due(70))

    def test_a_window_opening_stops_the_timer(self):
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="running", windows=0)
        life.update(30, windows=1)
        self.assertIsNone(life.deadline())
        life.update(40, windows=0)
        self.assertEqual(life.deadline(), 100)

    def test_the_connection_does_not_keep_windows_running(self):
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="running", windows=0, connection=True)
        self.assertEqual(life.deadline(), 60)

    def test_holds_keep_it_running(self):
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="running", windows=0)
        life.hold(5, "launch")
        self.assertIsNone(life.deadline())
        life.hold(8, "launch", False)
        self.assertEqual(life.deadline(), 68)

    def test_no_timer_unless_running(self):
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="paused", windows=0)
        self.assertIsNone(life.deadline())

    def test_policy(self):
        gb = 1024 ** 3
        self.assertEqual(lifecycle.idle_action("keep", True, 1, 100), lifecycle.PAUSE)
        self.assertEqual(lifecycle.idle_action("save", False, 90, 100), lifecycle.SAVE)
        self.assertEqual(lifecycle.idle_action("automatic", False, 8 * gb, 16 * gb), lifecycle.PAUSE)
        self.assertEqual(lifecycle.idle_action("automatic", True, 8 * gb, 16 * gb), lifecycle.SAVE)
        self.assertEqual(lifecycle.idle_action("automatic", False, 3 * gb, 16 * gb), lifecycle.SAVE)
        self.assertEqual(lifecycle.idle_action("automatic", False, 4 * gb, 16 * gb), lifecycle.PAUSE)
        self.assertEqual(lifecycle.idle_action("automatic", False, 8 * gb, 16 * gb, mem_pressure=True), lifecycle.SAVE)

    def test_paused_guest_is_saved_when_power_goes(self):
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="paused")
        self.assertIsNone(life.reconsider_paused("automatic", False, 8, 16))
        self.assertEqual(life.reconsider_paused("automatic", True, 8, 16), lifecycle.SAVE)
        self.assertIsNone(life.reconsider_paused("keep", True, 8, 16))

    def test_long_pause_goes_to_disk_under_automatic_only(self):
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="paused")
        long = lifecycle.SAVE_AFTER_PAUSED
        self.assertIsNone(life.reconsider_paused("automatic", False, 8, 16, paused_seconds=long - 1))
        self.assertEqual(life.reconsider_paused("automatic", False, 8, 16, paused_seconds=long), lifecycle.SAVE)
        self.assertIsNone(life.reconsider_paused("automatic", False, 8, 16, paused_seconds=None))
        self.assertIsNone(life.reconsider_paused("keep", False, 8, 16, paused_seconds=long * 10))
        life.update(1, vm_state="running")
        self.assertIsNone(life.reconsider_paused("automatic", False, 8, 16, paused_seconds=long))


class Paths(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, ".config"))
        with open(os.path.join(self.home, ".config", "user-dirs.dirs"), "w") as f:
            f.write('XDG_DOCUMENTS_DIR="$HOME/Dokumente"\nXDG_DOWNLOAD_DIR="$HOME/Downloads"\n')
        for d in ("Dokumente/Work", "Downloads", "Elsewhere"):
            os.makedirs(os.path.join(self.home, d))

    def test_user_folders_map_to_the_drive(self):
        m = paths.folder_map(["Documents", "Downloads"], "/var/lib/windoesnot/winmode/share", self.home)
        self.assertEqual(m["Documents"], os.path.join(self.home, "Dokumente"))
        f = os.path.join(self.home, "Dokumente", "Work", "Budget 2027.xlsx")
        self.assertEqual(paths.to_guest(f, m), "Z:\\Documents\\Work\\Budget 2027.xlsx")
        self.assertIsNone(paths.to_guest(os.path.join(self.home, "Elsewhere", "a.docx"), m))
        self.assertIsNone(paths.to_guest(os.path.join(self.home, "Dokumente2", "a.docx"), m))

    def test_a_share_root_in_the_home_folder_holds_the_folders(self):
        root = os.path.join(self.home, "winmode-proof")
        m = paths.folder_map(["Documents"], root, self.home)
        self.assertEqual(m["Documents"], os.path.join(root, "Documents"))

    def test_copy_into_picks_a_free_name(self):
        src = os.path.join(self.home, "Elsewhere", "a.docx")
        with open(src, "w") as f:
            f.write("x")
        dest = os.path.join(self.home, "Dokumente")
        self.assertEqual(os.path.basename(paths.copy_into(src, dest)), "a.docx")
        self.assertEqual(os.path.basename(paths.copy_into(src, dest)), "a (2).docx")


class Launchers(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ["XDG_DATA_HOME"] = os.path.join(self.dir, "data")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.dir, "config")

    def test_office_apps_get_their_ids_and_types(self):
        a = launchers.describe({"name": "Word", "target": r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"})
        self.assertEqual(a["id"], "word")
        self.assertIn("application/vnd.openxmlformats-officedocument.wordprocessingml.document", a["mime"])
        b = launchers.describe({"name": "Invoice Maker 2", "target": r"C:\Program Files\IM\im.exe"})
        self.assertEqual(b["id"], "invoice-maker-2")
        self.assertEqual(b["mime"], [])

    def test_entry(self):
        a = launchers.describe({"name": "Excel", "target": r"C:\X\EXCEL.EXE"})
        text = launchers.entry_text(a, "windows.excel")
        self.assertIn("Exec=windoesnot-winmode launch excel %F\n", text)
        self.assertIn("StartupWMClass=windows.excel\n", text)
        self.assertIn("X-WinDoesNot-Engine=windows-mode\n", text)
        self.assertNotIn("X-WinDoesNot-WindowsMode", text)

    def test_mime_entries_use_unquoted_file_list_with_spaced_name(self):
        for stem in launchers.KNOWN:
            app = launchers.describe({"name": "Microsoft " + stem.title(), "target": "C:\\Office\\" + stem + ".exe"})
            text = launchers.entry_text(app, "windows." + app["id"])
            if app["mime"]:
                self.assertIn("MimeType=" + ";".join(app["mime"]) + ";\n", text)
                self.assertIn("Exec=windoesnot-winmode launch " + app["id"] + " %F\n", text)
                self.assertNotIn('"%F"', text)
                self.assertIn("Name=Microsoft " + stem.title() + "\n", text)

    def test_windows_map_to_apps_by_program(self):
        reg = {"word": {"target": r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"},
               "invoice": {"target": r"C:\Program Files\IM\im.exe"}}
        self.assertEqual(launchers.app_id_for_image(r"c:\program files\microsoft office\root\office16\winword.exe", reg), "word")
        self.assertEqual(launchers.app_id_for_image(r"D:\Other\IM.EXE", reg), "invoice")
        self.assertEqual(launchers.app_id_for_image(r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE", reg), "excel")
        self.assertEqual(launchers.app_id_for_image(r"C:\Tools\New Thing.exe", reg), "new-thing")
        self.assertTrue(launchers.is_shell(r"C:\Windows\System32\rdpinit.exe"))
        self.assertFalse(launchers.is_shell(r"C:\X\WINWORD.EXE"))

    def test_open_windows_for_the_taskbar_panel(self):
        reg = {"word": {"name": "Word", "target": r"C:\O\WINWORD.EXE"}}
        ws = [{"image": r"C:\O\WINWORD.EXE", "title": "Quarterly report.docx - Word", "owner": 0},
              {"image": r"C:\O\WINWORD.EXE", "title": "Save As", "owner": 4242},
              {"image": r"C:\Windows\System32\rdpinit.exe", "title": "", "owner": 0},
              {"image": r"C:\Tools\notepad.exe", "title": "Notepad", "owner": 0}]
        self.assertEqual(launchers.open_windows(ws, reg), [
            {"id": "word", "name": "Word", "icon": "windows.word", "title": "Quarterly report.docx", "installed": True},
            {"id": "notepad", "name": "Notepad", "icon": "windoesnot-windows-app", "title": "", "installed": False}])
        self.assertEqual(launchers.document_title("Budget 2027.xlsx - Excel", "Excel"), "Budget 2027.xlsx")
        self.assertEqual(launchers.document_title("Report - Draft - Word", "Microsoft Word"), "Report - Draft")
        self.assertEqual(launchers.document_title("Pay - Slip", "Invoices"), "Pay - Slip")

    def test_last_app(self):
        reg = {"word": {}, "excel": {}}
        self.assertEqual(launchers.last_app(reg, "excel", {"word": 9}), "excel")
        self.assertEqual(launchers.last_app(reg, "gone", {"word": 9, "excel": 2, "gone": 50}), "word")
        self.assertIsNone(launchers.last_app(reg, None, {}))

    def test_write_all_makes_and_removes_entries(self):
        reg = launchers.write_all([{"name": "Word", "target": r"C:\O\WINWORD.EXE"}, {"name": "Old", "target": r"C:\O\old.exe"}])
        apps = os.path.join(self.dir, "data", "applications")
        self.assertTrue(os.path.exists(os.path.join(apps, "windows.old.desktop")))
        reg = launchers.write_all([{"name": "Word", "target": r"C:\O\WINWORD.EXE"}])
        self.assertEqual(sorted(reg), ["word"])
        self.assertFalse(os.path.exists(os.path.join(apps, "windows.old.desktop")))
        self.assertTrue(os.path.exists(os.path.join(apps, "windows.word.desktop")))

    def test_uwp_apps_are_known(self):
        self.assertTrue(launchers.is_uwp({"aumid": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"}))
        self.assertFalse(launchers.is_uwp({"aumid": "Microsoft.Paint_8wekyb3d8bbwe!App"}))
        self.assertFalse(launchers.is_uwp({"aumid": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App", "uwp": False}))
        self.assertTrue(launchers.is_uwp({"aumid": "Vendor.Thing_abc!App", "uwp": True}))
        self.assertFalse(launchers.is_uwp({"target": r"C:\\W\\x.exe"}))

    def test_icon_from_ico(self):
        from PIL import Image
        img = Image.new("RGBA", (48, 48), (200, 30, 30, 255))
        buf = io.BytesIO()
        img.save(buf, "ICO", sizes=[(16, 16), (48, 48)])
        png = launchers.icon_png(base64.b64encode(buf.getvalue()).decode())
        self.assertEqual(Image.open(io.BytesIO(png)).size, (256, 256))
        self.assertIsNone(launchers.icon_png("not base64 at all"))

    def test_store_apps_get_entries_and_icons(self):
        # wild-guest sends a Store app's logo as a one-image .ico holding
        # the PNG (Icons.FromPng), 0 in the entry meaning 256.
        from PIL import Image

        def ico_of_png(size):
            buf = io.BytesIO()
            Image.new("RGBA", (size, size), (0, 120, 212, 255)).save(buf, "PNG")
            png = buf.getvalue()
            side = 0 if size >= 256 else size
            return base64.b64encode(struct.pack("<HHHBBBBHHII", 0, 1, 1, side, side, 0, 0, 1, 32, len(png), 22) + png).decode()

        for size in (256, 176, 44):
            self.assertEqual(Image.open(io.BytesIO(launchers.icon_png(ico_of_png(size)))).size, (256, 256))
        outlook = {"name": "Outlook (new)", "aumid": "Microsoft.OutlookForWindows_8wekyb3d8bbwe!Microsoft.OutlookforWindows",
                   "target": r"C:\Program Files\WindowsApps\Microsoft.OutlookForWindows_1.2025.1.0_x64__8wekyb3d8bbwe\olk.exe",
                   "arguments": "", "icon": ico_of_png(256)}
        shared = {"name": "Teams Classroom", "aumid": "Contoso.Teams_abcdefghjkmnp!Classroom",
                  "target": r"shell:AppsFolder\Contoso.Teams_abcdefghjkmnp!Classroom", "arguments": ""}
        reg = launchers.write_all([{"name": "Word", "target": r"C:\O\WINWORD.EXE"}, outlook, shared])
        self.assertEqual(sorted(reg), ["outlook-new", "teams-classroom", "word"])
        self.assertEqual(reg["outlook-new"]["aumid"], outlook["aumid"])
        apps = os.path.join(self.dir, "data", "applications")
        with open(os.path.join(apps, "windows.outlook-new.desktop")) as f:
            text = f.read()
        self.assertIn("Exec=windoesnot-winmode launch outlook-new %F\n", text)
        self.assertIn("Icon=windows.outlook-new\n", text)
        self.assertNotIn("MimeType", text)
        # The Store updates an app into a folder of a new version; its
        # windows still belong to the app.
        newer = r"C:\Program Files\WindowsApps\Microsoft.OutlookForWindows_1.2026.3.0_x64__8wekyb3d8bbwe\olk.exe"
        self.assertEqual(launchers.app_id_for_image(newer, reg), "outlook-new")
        # A frame-hosted app's window belongs to ApplicationFrameHost;
        # wild-guest reports the app inside it by AUMID.
        self.assertEqual(launchers.app_id_for_aumid("contoso.teams_abcdefghjkmnp!classroom", reg), "teams-classroom")
        self.assertIsNone(launchers.app_id_for_aumid("Other.App_abcdefghjkmnp!App", reg))
        self.assertIsNone(launchers.app_id_for_aumid(None, reg))

    def test_mime_defaults_merge(self):
        path = os.path.join(self.dir, "mimeapps.list")
        with open(path, "w") as f:
            f.write("[Added Associations]\ntext/plain=kate.desktop;\n\n[Default Applications]\ntext/plain=kate.desktop;\n"
                    "application/msword=libreoffice-writer.desktop;\n")
        shipped = launchers.shipped_defaults(os.path.join(DATA, "mimeapps.list"))
        self.assertEqual(shipped["application/msword"], "windows.word.desktop")
        reg = {"word": {}}
        launchers.set_defaults(reg, True, shipped, path)
        text = read(path)
        self.assertIn("application/msword=windows.word.desktop;", text)
        self.assertNotIn("libreoffice-writer", text)
        self.assertIn("text/plain=kate.desktop;", text)
        self.assertNotIn("excel", text)
        launchers.set_defaults(reg, False, shipped, path)
        text = read(path)
        self.assertNotIn("windoesnot-winmode", text)
        self.assertIn("[Added Associations]\ntext/plain=kate.desktop;", text)

    def test_mime_defaults_without_a_file(self):
        path = os.path.join(self.dir, "new", "mimeapps.list")
        launchers.set_defaults({"word": {}}, True, {"application/msword": "windows.word.desktop"}, path)
        self.assertEqual(read(path), "[Default Applications]\napplication/msword=windows.word.desktop;\n")


class Guest(unittest.TestCase):
    def test_lines(self):
        self.assertEqual(guestlink.parse_line(b'{"type":"hello","version":"1"}')["version"], "1")
        self.assertIsNone(guestlink.parse_line(b"[1,2]"))
        self.assertIsNone(guestlink.parse_line(b'{"no":"type"}'))
        self.assertIsNone(guestlink.parse_line(b"\xff\xfe"))
        self.assertIsNone(guestlink.parse_line(b"x" * (guestlink.MAX_LINE + 1)))

    def test_a_hello_in_any_reply_connects(self):
        # After a reconnect the first hello can be lost; the ping's reply is
        # a hello too, and must count.
        states = []
        link = guestlink.GuestLink(lambda msg: None, states.append)
        link.sock = object()
        link._dispatch(b'{"type":"hello","version":"2","id":7}')
        self.assertTrue(link.connected)
        self.assertEqual(states, [True])
        link.sock = None

    def test_requested_hello_notifies_only_once(self):
        states = []
        link = guestlink.GuestLink(lambda msg: None, states.append)
        link.sock = object()
        link.pending[7] = (link._hello, 1)
        with mock.patch.object(guestlink.GLib, "source_remove"):
            link._dispatch(b'{"type":"hello","version":"1","id":7}')
        self.assertEqual(states, [True])
        self.assertEqual(link.pending, {})
        link.sock = None



class RemoteApp(unittest.TestCase):
    def test_device_arguments_only_when_allowed(self):
        self.assertEqual(rdp.device_arguments("ask"), [])
        self.assertEqual(rdp.device_arguments("never"), [])
        self.assertEqual(rdp.device_arguments("always"), ["/microphone:sys:pulse", "/dvc:rdpecam,device:*"])
        args = rdp.resume_arguments("h", 3389, "user", "", devices="always")
        self.assertIn("/microphone:sys:pulse", args)
        self.assertNotIn("/microphone:sys:pulse", rdp.resume_arguments("h", 3389, "user", "", devices="never"))

    def test_device_question_only_while_ask_is_unanswered(self):
        from winmode import agent as agent_mod
        a = agent_mod.Agent.__new__(agent_mod.Agent)
        ran = []
        for setting, answer, expected in (("always", None, "always"), ("never", "always", "never"),
                                          ("ask", None, "never"), ("ask", "always", "always")):
            a.options = {"devices": setting}
            a.device_answer = answer
            self.assertEqual(a.device_setting(), expected)
            if setting != "ask" or answer:
                a.ask_devices(lambda: ran.append(setting))
        self.assertEqual(ran, ["always", "never", "ask"])
        with self.assertRaises(ValueError):
            rdp.device_arguments("invalid")

    def test_arguments_carry_no_secret_and_any_file_name(self):
        args = rdp.arguments("192.168.207.10", 3389, "windoesnot", "PC-W", "Word", r"C:\O\WINWORD.EXE", [r"Z:\Documents\a, b.docx"])
        self.assertNotIn("/p:", " ".join(args))
        app = [a for a in args if a.startswith("/app:")][0]
        self.assertEqual(app.count(","), 2)
        encoded = app.split("cmd:--start ", 1)[1]
        start = json.loads(base64.b64decode(encoded))
        self.assertEqual(len(start.pop("once")), 16)
        self.assertEqual(start, {"path": r"C:\O\WINWORD.EXE", "args": [r"Z:\Documents\a, b.docx"]})
        self.assertIn("/d:PC-W", args)
        self.assertFalse(any(a.startswith("/wm-class:") for a in args))

    def test_a_file_name_cannot_add_arguments(self):
        # Arguments go one per line on standard input.
        name = "x\n/drive:all,/\r\n.exe"
        args = rdp.arguments("192.168.207.10", 3389, "wild\n/drive:x,/", "PC\n/v:evil", name, r"C:\a.exe", [])
        self.assertTrue(all("\n" not in a and "\r" not in a for a in args))
        self.assertFalse(any(a.startswith("/drive") for a in args))
        app = [a for a in args if a.startswith("/app:")][0]
        self.assertEqual(app.count(","), 2)


NL = chr(10)


class NativeClient(unittest.TestCase):
    """windoesnot-rdp: the app's window first, credentials on stdin after."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.client = os.path.join(self.dir, "windoesnot-rdp")
        with open(self.client, "w") as f:
            f.write('#!/bin/sh\nprintf "%s\\n" "$@" > "$0.argv"\necho "logging=$QT_FORCE_STDERR_LOGGING" >&2\ncat > "$0.stdin"\n')
        os.chmod(self.client, 0o755)

    def test_client_messages_go_to_the_log_file(self):
        log = os.path.join(self.dir, "log", "q.log")
        conn = rdp.Connection(lambda o: None, lambda: None, log)
        conn.native_client = self.client
        conn.start(["/v:h:3389"], "secret")
        conn.proc.wait(5)
        self.assertIn("logging=1", read(log))

    def test_connection_uses_args_from_stdin(self):
        conn = rdp.Connection(lambda o: None, lambda: None, os.path.join(self.dir, "log", "c.log"))
        conn.native_client = self.client
        self.assertTrue(conn.spawn("windows.word", "Word", "windows.word", program=r"C:\O\WINWORD.EXE"))
        self.assertTrue(conn.running)
        self.assertFalse(conn.open)
        self.assertFalse(conn.spawn("windows.word", "Word", "windows.word"))
        args = rdp.arguments("192.168.207.10", 3389, "user", "PC", "Word", r"C:\O\WINWORD.EXE", [],
                             clipboard=True, printers=True, drive="/tmp/share")
        conn.start(args, "secret")
        self.assertTrue(conn.open)
        conn.proc.wait(5)
        argv = read(self.client + ".argv").splitlines()
        self.assertEqual(argv, ["--app-id", "windows.word", "--title", "Word", "--icon", "windows.word",
                                "--program", r"C:\O\WINWORD.EXE", "/args-from:stdin"])
        self.assertNotIn("secret", read(self.client + ".argv"))
        lines = read(self.client + ".stdin").splitlines()
        self.assertIn("/printer", lines)
        self.assertIn("+clipboard", lines)
        self.assertIn("/drive:windoesnot,/tmp/share", lines)
        self.assertEqual(lines[-1], "/p:secret")

    def test_abandoned_spawn_never_counts_as_an_open_connection(self):
        conn = rdp.Connection(lambda o: None, lambda: None, os.path.join(self.dir, "log", "abandoned.log"))
        conn.native_client = self.client
        self.assertTrue(conn.spawn("windows.word", "Word"))
        conn.abandon()
        self.assertFalse(conn.open)
        # A new launch may arrive before the old client exits. It needs a
        # fresh stdin pipe, not the one abandon() closed.
        conn.start(["/v:h:3389"], "secret")
        conn.proc.wait(5)
        self.assertIn("/v:h:3389", read(self.client + ".stdin"))

    def test_desktop_connection_asks_for_the_desktop(self):
        conn = rdp.Connection(lambda o: None, lambda: None, os.path.join(self.dir, "log", "d.log"), desktop=True)
        conn.native_client = self.client
        self.assertFalse(conn.spawn("windows.word", "Word", "windows.word"))
        conn.start(["/v:h:3389"], "secret")
        conn.proc.wait(5)
        self.assertEqual(read(self.client + ".argv").splitlines(), ["--desktop", "/args-from:stdin"])

    def test_rail_progress_is_read_from_the_client_log(self):
        log = os.path.join(self.dir, "r.log")
        conn = rdp.Connection(lambda o: None, lambda: None, log)
        self.assertEqual(conn.rail(), (False, False))
        with open(log, "w") as f:
            f.write("windoesnot-rdp: step app channel ready at 900 ms\n")
        self.assertEqual(conn.rail(), (True, False))
        with open(log, "a") as f:
            f.write("windoesnot-rdp: step app asked for at 1917 ms\n")
        self.assertEqual(conn.rail(), (True, True))

    def test_sharing_is_off_by_default(self):
        args = rdp.arguments("h", 3389, "user", "", "App", r"C:\a.exe", [])
        self.assertIn("-clipboard", args)
        self.assertFalse(any(a.startswith("/drive:") for a in args))
        self.assertNotIn("/printer", args)


class Reliability(unittest.TestCase):
    """Opening and closing that must never hang."""

    def test_ending_a_stuck_program_names_only_that_process(self):
        from winmode import system
        script = system.end_program_script(4242, r"C:\Windows\System32\notepad.exe")
        self.assertIn("Get-Process -Id 4242", script)
        self.assertIn("SessionId -ne 0", script)
        self.assertIn(r"-ieq 'C:\Windows\System32\notepad.exe'", script)
        # A quote in the path cannot end the string early, curly ones too.
        script = system.end_program_script(4242, "C:\\a'b\u2019c.exe")
        self.assertIn("'C:\\a''b\u2019\u2019c.exe'", script)
        for pid, image in ((0, "x.exe"), (4, "x.exe"), ("x", "x.exe"), (100, ""), (100, "a\nb.exe")):
            self.assertIsNone(system.end_program_script(pid, image))

    def test_refreshing_the_menus_never_holds_the_agent(self):
        # kbuildsycoca6 can take seconds; the agent's main loop must go on
        # answering meanwhile.
        from unittest import mock
        from winmode import launchers
        slow = lambda *a, **k: time.sleep(2)
        with mock.patch.object(launchers.subprocess, "run", slow):
            t = time.monotonic()
            launchers.refresh_menus()
            self.assertLess(time.monotonic() - t, 0.5)

    def test_a_program_that_ends_before_its_window_ends_the_wait(self):
        from unittest import mock
        from winmode import agent
        a = self.bare_agent()
        a.watched, a.ended_launches, a.windows = [], [], []
        updates = []
        a.remote = type("Remote", (), {"update": lambda self, token, stage="": updates.append((token, stage))})()
        answers = []
        a.call_json = lambda method, args=None, signature=None, done=None, timeout=600: done(answers.pop(0))
        polls = []
        with mock.patch.object(agent.GLib, "timeout_add", lambda ms, fn: polls.append(fn)):
            a.watch_launch({"token": 7, "closed": False}, r"C:\Games\Voxel.exe", [], "MagicaVoxel", "voxel")
        poll = polls[0]
        # Not yet started: not running is no news.
        answers.append({"type": "running", "running": False})
        poll()
        answers.append({"type": "running", "running": True})
        poll()
        for _ in range(agent.LAUNCH_GONE_POLLS):
            answers.append({"type": "running", "running": False})
            poll()
        self.assertEqual(updates, [(7, "ended")])
        self.assertEqual(a.ended_launches[0]["name"], "MagicaVoxel")

    def test_try_again_opens_the_same_program_again(self):
        a = self.bare_agent()
        cancelled, launched = [], []
        a.remote = type("Remote", (), {"cancel": lambda self, token: cancelled.append(token)})()
        a.launch = lambda path, args, name, app_id, done: launched.append((path, args, name, app_id))
        # The client's own loading window (token 0 here, 1 to the client).
        a.ended_launches = [{"window": {"token": 0}, "path": "C:/Games/Voxel.exe", "args": ["-x"], "name": "MagicaVoxel",
                             "app_id": "voxel"}]
        a.remote_retry(1)
        self.assertEqual(cancelled, [1])
        self.assertEqual(launched, [("C:/Games/Voxel.exe", ["-x"], "MagicaVoxel", "voxel")])
        self.assertEqual(a.ended_launches, [])

    def test_a_new_window_anywhere_stops_the_watch(self):
        from unittest import mock
        from winmode import agent
        a = self.bare_agent()
        a.watched, a.ended_launches, a.windows = [], [], [{"hwnd": 1}]
        a.remote = type("Remote", (), {"update": lambda self, token, stage="": self.fail("no update")})()
        polls = []
        with mock.patch.object(agent.GLib, "timeout_add", lambda ms, fn: polls.append(fn)):
            a.watch_launch({"token": 7, "closed": False}, r"C:\Windows\notepad.exe", [], "Notepad", "notepad")
        # A launcher handed over to a program of another name, whose window
        # came: no longer watched.
        a.windows.append({"hwnd": 2})
        a.remote_windows = {2: (time.monotonic(), "New window")}
        self.assertFalse(polls[0]())
        self.assertEqual(a.watched, [])

    def test_guest_only_window_does_not_leave_loader_open_forever(self):
        from unittest import mock
        from winmode import agent
        a = self.bare_agent()
        a.watched, a.ended_launches, a.windows, a.remote_windows = [], [], [], {}
        updates, polls = [], []
        a.remote = type("Remote", (), {"update": lambda self, token, stage: updates.append((token, stage))})()
        a.call_json = lambda *args, **kwargs: None
        with mock.patch.object(agent.GLib, "timeout_add", lambda ms, fn: polls.append(fn)):
            a.watch_launch({"token": 7, "closed": False}, "C:/nowindow.exe", [], "NoWindow", "nowindow")
        a.windows.append({"hwnd": 2})
        for _ in range(agent.LAUNCH_WATCH_POLLS + 1):
            polls[0]()
        self.assertEqual(updates, [(7, "ended")])
        self.assertEqual(a.watched, [])

    def test_only_mapped_visible_app_windows_count(self):
        from winmode import agent
        a = self.bare_agent()
        a.windows = [{"hwnd": 1}, {"hwnd": 2}, {"hwnd": 3, "visible": False},
                     {"hwnd": 4, "tool": True}, {"hwnd": 5, "owner": 1}]
        a.remote_windows = {2: (1, "App"), 3: (1, "Hidden"), 4: (1, "Tool"), 5: (1, "Dialog")}
        self.assertEqual(agent.Agent.shown_windows(a), [{"hwnd": 2}])

    def bare_agent(self):
        from winmode import agent
        a = agent.Agent.__new__(agent.Agent)
        a.queue, a.waking, a.launches, a.windows, a.loading = [], False, {}, [], {}
        a.removing, a.preparing = False, None
        a.power_preparing = False
        a.options, a.registry = {"devices": "ask"}, {}
        a.calls = []
        a.call_json = lambda method, args=None, signature=None, done=None, timeout=600: a.calls.append((method, done))
        a.app_window_stage = lambda app_id, stage: None
        return a

    def test_editor_waits_for_credentials_and_opens_only_one_connection(self):
        from winmode import agent
        a = self.bare_agent()
        a.host = {"guest_address": "127.0.0.1", "computer_name": "PC"}
        a.conn = Client()
        a.conn.open = False
        a.connection_devices, a.connection_app = "never", None
        a.refreshed = True
        a.drive_folder = lambda: None
        a.start_timing = lambda *args: None
        a.mark = lambda *args: None
        a.watch_rail = lambda *args: None
        a.launch_in_session = lambda *args, **kwargs: None
        credentials = []
        a.credentials = credentials.append
        done = []
        a.queue.append((r"C:\Windows\notepad.exe", [], "Editor", "notepad", 0, done.append))
        a.wake_then_launch()
        self.assertEqual(len(a.calls), 1)
        a.calls[0][1]({"ok": True, "from": "running"})
        self.assertEqual(len(credentials), 1)  # No camera question for Editor.
        self.assertTrue(a.waking)
        a.queue.append((r"C:\Windows\calc.exe", [], "Calculator", "calculator", 0, done.append))
        a.wake_then_launch()
        self.assertEqual(len(a.calls), 1)  # No second Wake while sign-in is pending.
        credentials[0]({"account": "user", "password": "secret"})
        self.assertEqual(len(a.conn.started), 1)
        self.assertNotIn("/microphone:sys:pulse", a.conn.started[0])
        self.assertEqual(a.connection_app, "notepad")
        self.assertEqual(done, [""])

    def test_spawned_client_gets_connection_arguments_before_session_launch(self):
        a = self.bare_agent()
        a.host = {"guest_address": "127.0.0.1"}
        a.options = {"devices": "never"}
        a.conn = type("Conn", (), {"running": True, "open": False,
                                    "start": lambda self, args, password: setattr(self, "sent", (args, password))})()
        a.refreshed = True
        a.drive_folder = lambda: None
        a.device_setting = lambda: "never"
        a.start_timing = lambda *args: None
        a.mark = lambda *args: None
        a.watch_rail = lambda *args: None
        a.wait_for_visible = lambda *args, **kwargs: None
        a.launch_in_session = lambda *args, **kwargs: self.fail("client still waits for stdin")
        a.queue = [(r"C:\Windows\notepad.exe", [], "Editor", "notepad", 0, lambda _: None)]
        a.open_connection({"account": "user", "password": "secret"}, {"from": "running"})
        self.assertEqual(a.conn.sent[1], "secret")
        self.assertTrue(any(arg.startswith("/app:") for arg in a.conn.sent[0]))

    def test_device_app_recognition_and_open_window_stays_open(self):
        a = self.bare_agent()
        a.connection_devices, a.connection_app = "never", None
        a.device_answer = "always"
        a.conn = Client(running=True)
        a.conn.open = True
        a.windows = [{"hwnd": 1, "image": r"C:\Windows\notepad.exe"}]
        a.app_for = lambda w: "notepad"
        a.start_timing = lambda *args: None
        notices = []
        a.notify = notices.append
        a.registry = {}
        self.assertFalse(a.needs_devices(r"C:\Windows\notepad.exe", "Editor", "notepad"))
        for path, name, app_id in ((r"C:\Program Files\Zoom\Zoom.exe", "Zoom", "zoom"),
                                   (r"C:\Windows\Camera.exe", "Camera", "camera"),
                                   (r"C:\Program Files\OBS\obs64.exe", "OBS Studio", "obs")):
            self.assertTrue(a.needs_devices(path, name, app_id))
        a.launch_in_session(r"C:\Program Files\Zoom\Zoom.exe", [], "Zoom", "zoom", 0,
                            lambda _: None, {"from": "running"})
        self.assertEqual(a.conn.stopped, 0)
        self.assertEqual(len(notices), 1)

    def test_device_question_is_deferred_until_a_calling_app(self):
        from winmode import agent
        a = self.bare_agent()
        a.device_answer, a.device_waiting = None, []
        events = []
        child = type("Child", (), {"pid": 42, "stdout": io.BytesIO(b"always")})()
        watches = []
        with mock.patch.object(agent.subprocess, "Popen", return_value=child) as started, \
             mock.patch.object(agent.GLib, "child_watch_add", lambda *args: watches.append(args)), \
             mock.patch.object(agent.GLib, "spawn_close_pid"):
            a.ask_devices(lambda: events.append("editor"),
                          (r"C:\Windows\notepad.exe", [], "Editor", "notepad"))
            self.assertEqual(events, ["editor"])
            started.assert_not_called()
            a.ask_devices(lambda: events.append("zoom"),
                          (r"C:\Program Files\Zoom\Zoom.exe", [], "Zoom", "zoom"))
            self.assertEqual(events, ["editor"])
            self.assertEqual(started.call_count, 1)
            watches[0][2](42, 0, child.stdout)
        self.assertEqual(events, ["editor", "zoom"])
        self.assertEqual(a.device_setting(), "always")

    def test_allowed_devices_reconnect_only_without_other_windows(self):
        a = self.bare_agent()
        a.device_answer = "always"
        a.connection_devices, a.connection_app, a.connection_app_seen = "never", None, False
        a.conn = Client(running=True)
        a.windows = []
        wakes = []
        a.wake_then_launch = lambda: wakes.append(True)
        a.launch_in_session(r"C:\Program Files\Zoom\Zoom.exe", [], "Zoom", "zoom", 0,
                            lambda _: None, {"from": "running"})
        self.assertEqual(a.conn.stopped, 1)
        self.assertEqual(len(a.queue), 1)
        self.assertEqual(wakes, [True])

    def test_recovery_does_not_sign_out_after_editor_window_was_seen(self):
        from winmode import agent
        a = self.bare_agent()
        a.connection_app, a.connection_app_seen = "notepad", False
        a.launches = {"notepad": {"known": set(), "info": {}, "t0": 0}}
        a.record_launch = lambda *args: None
        a.window_appeared("notepad", 1, 1, "window on screen")
        a.app_for = lambda _: None
        a.fresh_session = lambda *args: self.fail("Editor session was signed out")
        timers = []
        with mock.patch.object(agent.GLib, "timeout_add", lambda delay, fn: timers.append(fn)):
            a.recover_rail((r"C:\Windows\notepad.exe", [], "Editor", "notepad"),
                           {"tries": 1, "hello": 0})
        self.assertTrue(a.connection_app_seen)
        self.assertEqual(len(timers), 1)

    def test_a_launch_waiting_for_a_session_that_ended_reconnects(self):
        # The last app closed just as this one opened: Windows signed the
        # session out and the connection ended. The launch must open a new
        # connection, not wait 90 s for a session nothing will bring.
        a = self.bare_agent()
        a.conn = type("Conn", (), {"running": False, "open": False})()
        done = []
        a.launch_in_session(r"C:\Windows\notepad.exe", [], "Notepad", "notepad", 0.0, done.append, {"from": "running"})
        self.assertEqual([c[0] for c in a.calls], ["Wake"])
        self.assertEqual(len(a.queue), 1)
        self.assertEqual(a.queue[0][2], "Notepad")
        self.assertEqual(done, [])

    def test_a_launch_in_a_live_session_goes_to_wild_guest(self):
        a = self.bare_agent()
        a.conn = type("Conn", (), {"running": True, "open": True})()
        a.launch_in_session(r"C:\Windows\notepad.exe", [], "Notepad", "notepad", 0.0, lambda m: None, {"from": "running"})
        self.assertEqual([c[0] for c in a.calls], ["Launch"])

    def test_idle_then_guest_launch_waits_for_a_host_window_and_reconnects(self):
        from unittest import mock
        from winmode import agent, lifecycle
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="running", windows=0)
        self.assertTrue(life.due(60))
        life.hold(60, "launch", True)  # Wake arrived as the idle timer fired.
        self.assertFalse(life.due(60))

        a = self.bare_agent()
        a.registry = {"notepad": {}}
        a.host = {"guest_address": "127.0.0.1", "rdp_port": 3389}
        a.conn = Client(running=True)
        a.conn.open = True
        a.drive_folder = lambda: None
        a.device_setting = lambda: "never"
        a.credentials = lambda done: done({"account": "user", "password": "secret"})
        a.watch_rail = lambda *args: None
        a.record_problem = lambda *args: None
        a.record_launch = lambda *args: None
        a.app_for = lambda w: "notepad"
        a.tagger = None
        a.starting = None
        a.installers = {}
        a.installed_since_refresh = False
        a.reopen_if_needed = lambda: None
        a.connection_app = None
        timers, result = [], []
        with mock.patch.object(agent.GLib, "timeout_add_seconds", lambda seconds, fn: timers.append(fn)):
            a.launch_in_session(r"C:\Windows\notepad.exe", [], "Editor", "notepad", 0,
                                result.append, {"from": "running", "seconds": 0})
            a.calls[-1][1]({"type": "launched"})
            a.set_windows([{"hwnd": 12, "image": "notepad.exe"}])
            self.assertEqual(result, [])  # Windows listed it; RAIL has not shown it.
            timers[0]()
            self.assertEqual(a.conn.stopped, 1)
            self.assertEqual(len(a.conn.started), 1)
            self.assertEqual(result, [])
            a.window_appeared("notepad", 12, 17, "window on screen")
            self.assertEqual(result, [""])
            self.assertFalse(timers[-1]())
            # A second launch in the recovered session also needs a host window.
            a.launch_in_session(r"C:\Windows\notepad.exe", [], "Editor", "notepad", 20,
                                result.append, {"from": "running", "seconds": 0})
            a.calls[-1][1]({"type": "launched"})
            a.window_appeared("notepad", 13, 21, "window on screen")
            self.assertEqual(result, ["", ""])

    def test_second_launch_while_first_is_invisible_finishes_both(self):
        from unittest import mock
        from winmode import agent
        a = self.bare_agent()
        a.registry = {"notepad": {}}
        a.record_launch = lambda *args: None
        a.connection_app = None
        result, timers = [], []
        with mock.patch.object(agent.GLib, "timeout_add_seconds", lambda seconds, fn: timers.append(fn)):
            a.start_timing("notepad", 0, {})
            a.wait_for_visible("notepad", lambda message: result.append((1, message)))
            a.start_timing("notepad", 20, {})
            a.wait_for_visible("notepad", lambda message: result.append((2, message)))
            self.assertFalse(timers[0]())
            a.window_appeared("notepad", 12, 21, "window on screen")
        self.assertEqual(result, [(1, ""), (2, "")])

    def test_launch_without_a_host_window_reports_failure_after_retries(self):
        from unittest import mock
        from winmode import agent
        a = self.bare_agent()
        a.registry = {"notepad": {}}
        a.conn = Client(running=True)
        a.host = {"guest_address": "127.0.0.1", "rdp_port": 3389}
        a.drive_folder = lambda: None
        a.device_setting = lambda: "never"
        a.credentials = lambda done: done({"account": "user", "password": "secret"})
        a.watch_rail = lambda *args: None
        a.record_problem = lambda *args: None
        result, timers = [], []
        with mock.patch.object(agent.GLib, "timeout_add_seconds", lambda seconds, fn: timers.append(fn)):
            a.start_timing("notepad", 0, {"via": "session"})
            a.wait_for_visible("notepad", result.append)
            timers[0]()
            timers[1]()
            timers[2]()
        self.assertEqual(a.conn.stopped, 2)
        self.assertEqual(len(result), 1)
        self.assertIn("didn't appear", result[0])

    def test_restored_single_instance_window_confirms_launch(self):
        a = self.bare_agent()
        a.registry = {"notepad": {"name": "Notepad"}}
        a.windows = [{"hwnd": 12, "image": r"C:\Windows\notepad.exe"}]
        a.remote_windows = {12: (10, "Notes - Notepad")}
        a.remote = SimpleNamespace(set_window_app=mock.Mock())
        a.record_launch = mock.Mock()
        a.connection_app = None
        a.start_timing("notepad", 20, {})
        a.mark("notepad", "process_started", now=21)
        a.check_visible_launches()
        result = []
        a.wait_for_visible("notepad", result.append)
        self.assertEqual(result, [""])
        a.remote.set_window_app.assert_called_once_with(12, "windows.notepad")

    def test_restored_window_without_process_uses_pending_app_title(self):
        a = self.bare_agent()
        a.registry = {"notepad": {"name": "Notepad"}}
        a.windows = [{"hwnd": 12, "image": None}]
        a.remote_windows = {12: (21, "Untitled - Notepad")}
        a.remote = SimpleNamespace(set_window_app=mock.Mock())
        a.record_launch = mock.Mock()
        a.connection_app = None
        a.start_timing("notepad", 20, {})
        a.mark("notepad", "process_started", now=21)
        a.check_visible_launches()
        self.assertNotIn("notepad", a.launches)
        a.remote.set_window_app.assert_called_once_with(12, "windows.notepad")

    def test_late_rail_process_confirms_untitled_visible_window(self):
        a = self.bare_agent()
        a.registry = {"notepad": {"name": "Notepad", "target": r"C:\Windows\notepad.exe"}}
        a.remote_windows, a.remote_processes = {}, {}
        a.remote = SimpleNamespace(set_window_app=mock.Mock())
        a.record_launch = mock.Mock()
        a.connection_app = None
        a.connection_seen = lambda _: None
        a.start_timing("notepad", 20, {})
        result = []
        a.remote_window(12, "")  # WindowAdded precedes process and guest status.
        a.remote_window_identified(12, r"C:\Windows\notepad.exe", "")
        a.wait_for_visible("notepad", result.append)
        self.assertEqual(result, [])  # The guest has not confirmed the launch yet.
        a.mark("notepad", "process_started", now=21)
        self.assertEqual(result, [""])
        a.remote.set_window_app.assert_called_once_with(12, "windows.notepad")

    def test_rail_process_before_window_added_is_used(self):
        a = self.bare_agent()
        a.registry = {"notepad": {"name": "Notepad"}}
        a.remote_windows, a.remote_processes = {}, {}
        a.remote = SimpleNamespace(set_window_app=mock.Mock())
        a.record_launch = mock.Mock()
        a.connection_app = None
        a.connection_seen = lambda _: None
        a.start_timing("notepad", 20, {})
        a.mark("notepad", "process_started", now=21)
        a.remote_window_identified(12, r"C:\Windows\notepad.exe", "")
        a.remote_window(12, "")
        self.assertNotIn("notepad", a.launches)
        a.remote_window_gone(12)
        self.assertNotIn(12, a.remote_processes)

    def test_installer_helper_does_not_wait_for_a_window(self):
        a = self.bare_agent()
        a.start_timing("installer", 0, {})
        result = []
        a.wait_for_visible("installer", result.append)
        self.assertEqual(result, [""])


class Defer:
    def __init__(self):
        self.out = []

    def done(self, value):
        self.out.append(value)


class Client:
    def __init__(self, running=False):
        self.running, self.started, self.stopped, self.closed = running, [], 0, 0

    def start(self, args, password):
        self.started.append(args)
        self.running = True

    def stop_now(self):
        self.stopped += 1
        self.running = False

    def close(self):
        self.closed += 1
        self.running = False


class Desktop(unittest.TestCase):
    """Settings' Windows desktop, and removing Windows mode (issue 12)."""

    def agent(self, desktop_running=False):
        from winmode import agent
        a = agent.Agent.__new__(agent.Agent)
        a.removing, a.preparing, a.queue, a.activation = False, None, [], None
        a.power_preparing = False
        a.options = {"devices": "never"}
        a.host = {"guest_address": "192.168.207.10", "rdp_port": 3389, "account": "windoesnot"}
        a.conn, a.desktop = Client(), Client(desktop_running)
        a.call_json = lambda method, args=None, signature=None, done=None, timeout=600: done({"ok": True})
        a.credentials = lambda done: done({"account": "windoesnot", "password": "pw", "domain": ""})
        a.drive_folder = lambda: None
        a.changed = lambda: None
        a.hide_starting = lambda: None
        return a

    def test_the_desktop_opens(self):
        a, d = self.agent(), Defer()
        a.m_open_desktop(None, d)
        self.assertEqual(d.out, [""])
        self.assertEqual(len(a.desktop.started), 1)

    def test_a_desktop_left_running_after_its_window_closed_opens_again(self):
        # FreeRDP was seen to stay running after its window closed, and the
        # button then did nothing until the PC restarted.
        a, d = self.agent(desktop_running=True), Defer()
        a.m_open_desktop(None, d)
        self.assertEqual(d.out, [""])
        self.assertEqual(a.desktop.stopped, 1)
        self.assertEqual(len(a.desktop.started), 1)

    def test_restarting_windows_mode_ends_the_desktop_too(self):
        a = self.agent(desktop_running=True)
        a.refresh_host = lambda then=None: None
        a.reopen_windows = lambda within=90: None
        a.prepare_session = lambda then=None: then and then(True)
        a.power(lambda message: None, "restart")
        self.assertEqual(a.desktop.closed, 1)
        self.assertEqual(a.conn.closed, 1)

    def test_apps_are_listed_after_the_first_sign_in_when_setup_ends(self):
        # Windows lists its Store apps (Notepad, Paint ...) only from inside
        # the account's session; listed before anyone signed in, Start got
        # Edge alone (hidden) until the first app opened (17.12.2026).
        from unittest import mock
        from winmode import agent
        a, order, timers = self.agent(), [], []
        a.host = {"setup": {"options": {"openFiles": True}}}
        a.prepare_session = lambda then=None: (order.append("sign in"), then(True))
        a.m_refresh = lambda sender, defer=None: (order.append("list apps"), defer.done(""))
        a.notify_ready = lambda office: order.append("notify")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}), \
                mock.patch.object(agent.GLib, "timeout_add_seconds", lambda s, fn: timers.append(fn)), \
                mock.patch.object(agent.GLib, "idle_add", lambda fn: fn()):
            a.setup_finished()
            self.assertEqual(order, ["sign in"])
            timers.pop()()
        self.assertEqual(order, ["sign in", "list apps", "notify"])

    def test_removing_forgets_the_apps_password_and_certificate(self):
        from unittest import mock
        from winmode import agent
        a, d = self.agent(), Defer()
        forgotten, calls = [], []
        a.keyring = type("K", (), {"forget": lambda self, account: forgotten.append(account)})()
        a.call = lambda method, args=None, signature=None, done=None, timeout=600: (calls.append(method), done(""))
        a.refresh_host = lambda then=None: then and then()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp, "XDG_CONFIG_HOME": tmp}), \
                mock.patch.object(agent.launchers, "remove_all") as remove_all, \
                mock.patch.object(agent.dbusutil, "in_thread", lambda fn, *args, done=None: fn(*args)):
            cert = rdp.certificate_path("192.168.207.10", 3389)
            os.makedirs(os.path.dirname(cert))
            open(cert, "w").close()
            a.m_remove(None, d)
            self.assertFalse(os.path.exists(cert))
        self.assertEqual(calls, ["Remove"])
        self.assertEqual(d.out, [""])
        remove_all.assert_called_once()
        self.assertEqual(forgotten, ["windoesnot"])
        self.assertEqual(a.desktop.closed, 1)
        self.assertFalse(a.removing)

    def test_a_refused_removal_changes_nothing_here(self):
        from unittest import mock
        from winmode import agent
        a, d = self.agent(), Defer()
        a.call = lambda method, args=None, signature=None, done=None, timeout=600: done("It needs an administrator's password.")
        a.refresh_host = lambda then=None: None
        with mock.patch.object(agent.launchers, "remove_all") as remove_all:
            a.m_remove(None, d)
        remove_all.assert_not_called()
        self.assertEqual(d.out, ["It needs an administrator's password."])
        self.assertEqual(a.desktop.closed, 0)
        self.assertFalse(a.removing)

    def test_removal_waits_for_a_setup_worker_to_stop(self):
        from winmode import system
        svc = system.Service.__new__(system.Service)
        svc.domain = "test"
        svc.busy_action = svc.saving = svc.upkeep_running = False
        svc.setup = SimpleNamespace(cancel=lambda removing=False: "The last setup is still stopping.")
        with (mock.patch.object(system.virsh, "disk_files", return_value=[]),
              mock.patch.object(system.virsh, "run") as run):
            self.assertEqual(svc.remove_windows(), "The last setup is still stopping.")
        run.assert_not_called()

    def test_nothing_opens_while_windows_is_being_removed(self):
        from winmode import agent
        a = self.agent()
        a.removing = True
        out = []
        a.launch(r"C:\Windows\notepad.exe", [], "Notepad", "notepad", out.append)
        self.assertEqual(out, [agent.REMOVING])
        self.assertEqual(a.m_open_desktop(None, Defer()), agent.REMOVING)

    def test_a_new_windows_certificate_is_trusted_once_per_setup(self):
        from unittest import mock
        a = self.agent()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp, "XDG_CONFIG_HOME": tmp}):
            cert = rdp.certificate_path("192.168.207.10", 3389)
            os.makedirs(os.path.dirname(cert))
            a.host["setup"] = {"finished": 1000}
            open(cert, "w").close()
            a.trust_current_windows()
            self.assertFalse(os.path.exists(cert))
            # The certificate the next connection trusts stays trusted.
            open(cert, "w").close()
            a.trust_current_windows()
            self.assertTrue(os.path.exists(cert))
            # Set up again: the old one goes.
            a.host["setup"] = {"finished": 2000}
            a.trust_current_windows()
            self.assertFalse(os.path.exists(cert))

    def test_the_service_deletes_windows_but_keeps_this_pcs_choices(self):
        from unittest import mock
        from winmode import config, setup, system, virsh
        with tempfile.TemporaryDirectory() as tmp:
            disk = os.path.join(tmp, "windows.qcow2")
            other = os.path.join(os.path.dirname(tmp), os.path.basename(tmp) + "-elsewhere.qcow2")
            for f in (disk, other, os.path.join(tmp, "domain.xml")):
                open(f, "w").close()
            for folder in ("cache", "secrets"):
                os.makedirs(os.path.join(tmp, folder))
                open(os.path.join(tmp, folder, "x"), "w").close()
            svc = system.Service.__new__(system.Service)
            svc.domain, svc.cfg = "windoesnot-windows", {"when_idle": "automatic"}
            svc.busy_action, svc.saving, svc.upkeep_running = None, False, False
            svc.state = {"owner_uid": 1000, "tune": "1", "kept": {"at": 1}, "file_sharing": True, "when_idle": "save",
                         "notepad_session": "restore", "notepad_session_applied": "restore"}
            svc.save_state = lambda: None
            cancelled = []
            svc.setup = type("S", (), {"cancel": lambda self, removing=False: cancelled.append(removing)})()
            svc.usb = type("U", (), {"remembered": {"a": 1}, "save": lambda self: None})()
            try:
                with mock.patch.object(config, "STATE_DIR", tmp), mock.patch.object(setup, "CACHE", os.path.join(tmp, "cache")), \
                        mock.patch.object(setup, "SECRETS", os.path.join(tmp, "secrets")), \
                        mock.patch.object(virsh, "disk_files", lambda d: [disk, other]), \
                        mock.patch.object(virsh, "state", lambda d: ""):
                    self.assertEqual(svc.remove_windows(), "")
                # Only files in Windows mode's own folder are ever deleted.
                self.assertTrue(os.path.exists(other))
            finally:
                os.remove(other)
            self.assertEqual(cancelled, [True])
            self.assertFalse(os.path.exists(disk))
            self.assertFalse(os.path.exists(os.path.join(tmp, "domain.xml")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "cache")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "secrets")))
            # The Notepad choice is kept; the new Windows still has to get it.
            self.assertEqual(svc.state, {"file_sharing": True, "when_idle": "automatic", "notepad_session": "restore"})

    def test_removing_asks_for_an_administrator_every_time(self):
        policy = read(os.path.join(DATA, "org.windoesnot.winmode.policy"))
        block = policy.split('id="org.windoesnot.winmode.remove"', 1)[1].split("</action>", 1)[0]
        self.assertIn("<allow_active>auth_admin</allow_active>", block)

    def test_windows_keeps_its_own_account_for_windows_mode(self):
        tune = read(os.path.join(DATA, "..", "guest", "tune.ps1"))
        self.assertIn("'NoConnectedUser' 1", tune)
        self.assertIn("'DevicePasswordLessBuildVersion' 0", tune)


class DevicePreferences(unittest.TestCase):
    def test_agent_saves_only_valid_device_choices(self):
        from winmode import agent
        a = agent.Agent.__new__(agent.Agent)
        a.options = {}
        changed = []
        a.changed = lambda: changed.append(True)
        with tempfile.TemporaryDirectory() as home, \
             mock.patch.object(config, "user_config_file", return_value=os.path.join(home, "options.json")):
            self.assertNotEqual(a.m_set_option(None, "devices", "invalid", None), "")
            self.assertFalse(changed)
            self.assertEqual(a.m_set_option(None, "devices", "always", None), "")
            self.assertEqual(a.options["devices"], "always")
            self.assertEqual(json.loads(read(config.user_config_file()))["devices"], "always")
            self.assertEqual(changed, [True])


class SharedFolders(unittest.TestCase):
    """Settings' folders Windows apps can see (issue 93): the choice was
    refused, so the dialog came back empty and nothing changed."""

    def agent(self, home):
        from winmode import agent, config
        a = agent.Agent.__new__(agent.Agent)
        a.host, a.options = {"folders": ["Documents", "Downloads", "Pictures", "Desktop"]}, {}
        a.changed = lambda: None
        data = os.path.join(home, "data")
        a.drive_folder = lambda: paths.drive_folder(a.shared_folders(), data, home, os.path.join(home, ".config"))
        self.cfg = os.path.join(home, "winmode.json")
        self._old = config.user_config_file
        config.user_config_file = lambda: self.cfg
        self.addCleanup(setattr, config, "user_config_file", self._old)
        return a, os.path.join(data, "drive")

    def test_settings_shows_what_setup_shared(self):
        with tempfile.TemporaryDirectory() as home:
            a, _ = self.agent(home)
            self.assertEqual(a.shared_folders(), ["Documents", "Downloads", "Pictures", "Desktop"])

    def test_a_new_choice_is_kept_and_reaches_the_drive(self):
        with tempfile.TemporaryDirectory() as home:
            for name in ("Documents", "Downloads", "Pictures", "Desktop", "Music", "Videos"):
                os.makedirs(os.path.join(home, name))
            a, drive = self.agent(home)
            self.assertEqual(a.m_set_option(None, "folders", "Videos,Documents,Music", None), "")
            self.assertEqual(a.shared_folders(), ["Documents", "Music", "Videos"])
            self.assertEqual(sorted(os.listdir(drive)), ["Documents", "Installer", "Music", "Videos"])
            self.assertEqual(json.loads(read(self.cfg))["folders"], ["Documents", "Music", "Videos"])

    def test_sharing_nothing_is_a_choice(self):
        with tempfile.TemporaryDirectory() as home:
            a, drive = self.agent(home)
            self.assertEqual(a.m_set_option(None, "folders", "", None), "")
            self.assertEqual(a.shared_folders(), [])
            self.assertEqual(os.listdir(drive), ["Installer"])

    def test_only_the_offered_folders(self):
        with tempfile.TemporaryDirectory() as home:
            a, _ = self.agent(home)
            self.assertNotEqual(a.m_set_option(None, "folders", "Documents,../..", None), "")
            self.assertNotIn("folders", a.options)


class InstallerShare(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = self.tmp.name
        self.home = os.path.join(self.data, "home")
        os.makedirs(self.home)
        self.source = os.path.join(self.home, "Werkzeug.msi")
        with open(self.source, "wb") as f:
            f.write(b"installer fixture")
        from winmode import agent, config
        self.a = agent.Agent.__new__(agent.Agent)
        self.a.host = {"share_root": "/var/lib/windoesnot/winmode/share", "drive": "Z", "folders": []}
        self.a.options = {"folders": []}
        self.a.installers = {}
        self.a.installer_copies = {}
        self.a.installed_since_refresh = False
        self.a.launched = []
        self.a.launch = lambda path, args, name, app, done: (self.a.launched.append((path, args)), done(""))
        self.patch_data = mock.patch.object(config, "user_data_dir", return_value=self.data)
        self.patch_data.start()
        self.addCleanup(self.patch_data.stop)

    def test_installer_reaches_windows_without_shared_downloads(self):
        d = Defer()
        self.assertIs(self.a.m_run_installer(None, self.source, d), d)
        self.assertEqual(d.out, [""])
        self.assertEqual(self.a.launched, [(r"C:\Windows\System32\msiexec.exe", ["/i", r"Z:\Installer\Werkzeug.msi"])])
        with open(os.path.join(self.data, "drive", "Installer", "Werkzeug.msi"), "rb") as f:
            self.assertEqual(f.read(), b"installer fixture")
        self.assertEqual(paths.drive_folder([], self.data), os.path.join(self.data, "drive"))
        self.assertEqual(os.listdir(os.path.join(self.data, "drive")), ["Installer"])

    def test_copy_is_removed_after_installer_window_closes(self):
        from winmode import agent
        self.a.m_run_installer(None, self.source, Defer())
        copy = self.a.installer_copies["msiexec"][0]
        self.a.tagger = None
        self.a.starting = None
        self.a.app_for = lambda w: "installer"
        self.a.window_appeared = lambda *args: None
        self.a.reopen_if_needed = lambda: None
        self.a.m_refresh = lambda sender: None
        with mock.patch.object(agent.GLib, "timeout_add_seconds"):
            self.a.set_windows([{"image": "msiexec.exe", "hwnd": 1}])
            self.a.set_windows([])
        self.assertFalse(os.path.exists(copy))
        self.assertEqual(self.a.installer_copies, {})

    def test_stale_copy_is_removed_after_stopped_windows(self):
        folder = paths.installer_folder(self.data)
        stale = os.path.join(folder, "old.exe")
        with open(stale, "wb") as f:
            f.write(b"old")
        self.a.installer_cleanup_pending = True
        self.a.call_json = lambda method, done=None, **kw: done({"state": "Stopped", "vm": "shut off"})
        self.a.set_windows = lambda ws: None
        self.a.end_connection_if_gone = lambda st: None
        self.a.changed = lambda: None
        self.a.refresh_host()
        self.assertFalse(os.path.exists(stale))

    def test_visible_installer_stays_in_shared_folder(self):
        shared = os.path.join(self.home, "Downloads")
        os.makedirs(shared)
        source = os.path.join(shared, "Setup.exe")
        with open(source, "wb") as f:
            f.write(b"fixture")
        self.a.options["folders"] = ["Downloads"]
        with mock.patch.object(paths, "user_dirs", return_value={"Downloads": shared}):
            self.a.m_run_installer(None, source, Defer())
        self.assertEqual(self.a.launched[0][0], r"Z:\Downloads\Setup.exe")
        self.assertEqual(self.a.installer_copies, {})

    def test_msix_uses_staged_path_in_powershell(self):
        source = os.path.join(self.home, "App.msix")
        with open(source, "wb") as f:
            f.write(b"fixture")
        self.a.m_run_installer(None, source, Defer())
        path, args = self.a.launched[0]
        self.assertTrue(path.endswith(r"\powershell.exe"))
        self.assertIn(r"Z:\Installer\App.msix", args[-1])

    def test_failed_launch_removes_its_copy(self):
        self.a.launch = lambda path, args, name, app, done: done("failed")
        d = Defer()
        self.a.m_run_installer(None, self.source, d)
        self.assertEqual(d.out, ["failed"])
        self.assertEqual(os.listdir(paths.installer_folder(self.data)), [])

    def test_silent_file_from_external_path_is_staged_and_cleaned(self):
        from winmode import compat, launchers
        external = os.path.join(self.data, "usb", "tool.msi")
        os.makedirs(os.path.dirname(external))
        with open(external, "wb") as f:
            f.write(b"installer fixture")
        self.a.registry = {}
        self.a.changed = lambda: None
        seen = []
        def call_json(method, args=None, signature=None, done=None, timeout=None):
            seen.append((method, args))
            done({"apps": []} if method == "Apps" else {"ok": True, "code": 0})
        self.a.call_json = call_json
        d = Defer()
        with mock.patch.object(compat, "identify", return_value={"installer": "msi", "portable": False}), \
                mock.patch.object(launchers, "write_all", return_value={}), \
                mock.patch.object(launchers, "set_defaults"):
            self.a.m_run_file(None, external, "silent", d)
        self.assertTrue(json.loads(d.out[0])["ok"])
        self.assertEqual([x[0] for x in seen], ["Operation", "InstallMachine", "Operation", "Apps"])
        self.assertEqual(os.listdir(paths.installer_folder(self.data)), [])

class WindowsAppProblems(unittest.TestCase):
    """Windows' records of hung and crashed apps reach the log (issue 93)."""

    def test_hangs_and_crashes_are_described(self):
        from winmode import system
        latest, lines = system.app_problem_lines(
            "1795458000000|1002|EXCEL.EXE|\r\n1795458060000|1000|POWERPNT.EXE|mso20win32client.dll\r\njunk\r\n")
        self.assertEqual(latest, 1795458060000)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("Windows: EXCEL.EXE stopped responding at "))
        self.assertTrue(lines[1].endswith(" in mso20win32client.dll"))

    def test_nothing_new(self):
        from winmode import system
        self.assertEqual(system.app_problem_lines(""), (0, []))

    def test_the_script_takes_only_a_number(self):
        from winmode import system
        self.assertIn("FromUnixTimeMilliseconds(1795458000000)", system.app_problems_script("1795458000000"))
        with self.assertRaises(ValueError):
            system.app_problems_script("1; Remove-Item C:\\")


class PcShutdown(unittest.TestCase):
    def svc(self, windows=(), restart=False):
        from types import SimpleNamespace
        from winmode import system
        calls = []
        s = SimpleNamespace(setup=SimpleNamespace(thread=None), busy_action=None, saving=False, domain="w", state={},
                            all_windows=lambda: list(windows), save_ok=lambda: True, restart_wanted=lambda: restart,
                            do_save=lambda: calls.append("save"), save_state=lambda: None,
                            stop_windows=lambda wait: calls.append("shutdown"))
        return system, s, calls

    def run_with(self, state, **kw):
        from unittest import mock
        system, s, calls = self.svc(**kw)
        with mock.patch.object(system.virsh, "state", lambda d: state):
            system.Service.shut_down_windows(s)
        return calls, s

    def test_nothing_open_is_saved_so_the_next_start_is_quick(self):
        for state in ("running", "paused"):
            calls, s = self.run_with(state)
            self.assertEqual(calls, ["save"])
            self.assertNotIn("kept", s.state)

    def test_apps_open_are_kept(self):
        calls, s = self.run_with("running", windows=[{"hwnd": 1}])
        self.assertEqual(calls, ["save"])
        self.assertIn("kept", s.state)

    def test_a_new_memory_limit_still_shuts_down(self):
        self.assertEqual(self.run_with("paused", restart=True)[0], ["shutdown"])

    def test_needs_restart(self):
        from types import SimpleNamespace
        from unittest import mock
        from winmode import system
        s = SimpleNamespace(domain="w")
        for out, want in (("True 0\r\n", "an update"), ("False 8", "8 days"), ("False 2", None), ("", None)):
            with mock.patch.object(system.qga, "powershell", lambda d, script, t, out=out: (0, out, "")):
                got = system.Service.windows_needs_restart(s)
            if want is None:
                self.assertIsNone(got)
            else:
                self.assertIn(want, got)


class GuestUpdate(unittest.TestCase):
    def test_outdated_until_this_packages_copy_is_recorded(self):
        import hashlib
        from types import SimpleNamespace
        from winmode import system
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"wild-guest")
        try:
            s = SimpleNamespace(cfg={"guest_exe": f.name}, state={})
            s.guest_exe_digest = lambda: system.Service.guest_exe_digest(s)
            self.assertTrue(system.Service.guest_outdated(s))
            s.state["guest_exe"] = hashlib.sha256(b"wild-guest").hexdigest()[:16]
            self.assertFalse(system.Service.guest_outdated(s))
            # A rebuilt guest executable in a newer package must trigger
            # upkeep for an installation that already recorded the old one.
            with open(f.name, "ab") as rebuilt:
                rebuilt.write(b"-fixed")
            self.assertTrue(system.Service.guest_outdated(s))
            s.cfg["guest_exe"] = f.name + ".missing"
            self.assertFalse(system.Service.guest_outdated(s))
        finally:
            os.unlink(f.name)

    def test_notepad_choice_written_when_idle_before_pausing(self):
        from types import SimpleNamespace
        from unittest import mock
        from winmode import system
        calls = []
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="running", windows=0)
        s = SimpleNamespace(life=life, busy_action=None, upkeep_running=False, guest_update_tried=100.0, domain="w",
                            cfg={"idle_seconds": 60}, state={"when_idle": "automatic", "notepad_session": "new"}, idle_timer=1,
                            restart_wanted=lambda: False, guest_outdated=lambda: False, notepad_running=False,
                            link=SimpleNamespace(connected=True), run_idle=lambda a: calls.append(a),
                            power=SimpleNamespace(on_battery=False))
        s.notepad_session_pending = lambda: system.Service.notepad_session_pending(s)

        def apply(then=None):
            calls.append("notepad")
            s.state["notepad_session_applied"] = s.state["notepad_session"]
            then()
        s.apply_notepad_session = apply
        s.idle_fired = lambda: system.Service.idle_fired(s)
        with mock.patch.object(system.time, "monotonic", lambda: 100.0), \
                mock.patch.object(system.virsh, "state", lambda d: "running"), \
                mock.patch.object(system.hostinfo, "meminfo", lambda: (8, 16)), \
                mock.patch.object(system.hostinfo, "under_pressure", lambda: False):
            system.Service.idle_fired(s)
        self.assertEqual(calls, ["notepad", "pause"])

    def test_updated_when_idle_before_pausing(self):
        from types import SimpleNamespace
        from unittest import mock
        from winmode import system
        calls = []
        life = lifecycle.Lifecycle(60)
        life.update(0, vm_state="running", windows=0)
        s = SimpleNamespace(life=life, busy_action=None, upkeep_running=False, guest_update_tried=-3600.0, domain="w",
                            cfg={"idle_seconds": 60}, state={"when_idle": "automatic"}, idle_timer=1,
                            restart_wanted=lambda: False, guest_outdated=lambda: True,
                            update_guest=lambda: calls.append("update"), run_idle=lambda a: calls.append(a),
                            power=SimpleNamespace(on_battery=False), notepad_session_pending=lambda: False)
        with mock.patch.object(system.time, "monotonic", lambda: 100.0), \
                mock.patch.object(system.virsh, "state", lambda d: "running"):
            system.Service.idle_fired(s)
            self.assertEqual(calls, ["update"])
            # Tried a minute ago and failed: the idle policy goes ahead.
            s.guest_update_tried = 40.0
            with mock.patch.object(system.hostinfo, "meminfo", lambda: (8, 16)), \
                    mock.patch.object(system.hostinfo, "under_pressure", lambda: False):
                system.Service.idle_fired(s)
        self.assertEqual(calls, ["update", "pause"])


class Upkeep(unittest.TestCase):
    def run_upkeep_with(self, state):
        from types import SimpleNamespace
        from unittest import mock
        from winmode import system
        ran = []
        svc = SimpleNamespace(state=state, upkeep_running=False,
                              run_upkeep=lambda name, script, version: ran.append((name, version)))
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "guest"))
            for name, version in (("prompts", "1"), ("opengl", "3"), ("tune", "2")):
                with open(os.path.join(d, "guest", name + ".ps1"), "w", encoding="utf-8") as f:
                    f.write(f"param()\n$version = '{version}'\n")
            with mock.patch.object(system.config, "DATA", d):
                system.Service.guest_upkeep(svc)
        return ran

    def test_a_windows_set_up_before_tune_is_left_alone(self):
        self.assertEqual(self.run_upkeep_with({"prompts": "1", "opengl": "3"}), [])

    def test_a_windows_set_up_with_tune_gets_newer_versions(self):
        self.assertEqual(self.run_upkeep_with({"prompts": "1", "opengl": "3", "tune": "1"}), [("tune", "2")])
        self.assertEqual(self.run_upkeep_with({"prompts": "1", "opengl": "3", "tune": "2"}), [])

    def test_every_windows_gets_prompts_beside_the_app(self):
        self.assertEqual(self.run_upkeep_with({"opengl": "3"}), [("prompts", "1")])
        self.assertEqual(self.run_upkeep_with({}), [("prompts", "1")])


class Theme(unittest.TestCase):
    def test_dark_and_accent(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "settings.txt")
        with open(p, "w") as f:
            f.write("darkMode=true\naccentColor=#3daee9\n")
        self.assertEqual(theme.read(p), {"dark": True, "accent": "#3daee9"})
        with open(p, "w") as f:
            f.write("darkMode=false\naccentColor=invalid\n")
        self.assertEqual(theme.read(p), {"dark": False, "accent": ""})


class Firewall(unittest.TestCase):
    def test_file_sharing_opening_is_only_for_the_guest(self):
        plain = firewall.rules("virbr-windoesnot", "192.168.207.1", "192.168.207.10")
        self.assertNotIn("445", plain)
        smb = firewall.rules("virbr-windoesnot", "192.168.207.1", "192.168.207.10", True)
        self.assertIn('iifname "virbr-windoesnot" ip saddr 192.168.207.10 ip daddr 192.168.207.1 tcp dport 445 accept', smb)
        self.assertLess(smb.index("dport 445"), smb.index('iifname "virbr-windoesnot" counter drop'))


def pe_with_version(product, company):
    """A minimal PE file with just a version resource."""
    import struct
    strings = "".join(f"{k}\0{v}\0" for k, v in (("CompanyName", company), ("ProductName", product))).encode("utf-16-le")
    block = b"\0" * 8 + "VS_VERSION_INFO\0".encode("utf-16-le") + strings
    res = bytearray(0x200)
    def directory(off, entries):
        struct.pack_into("<IIHHHH", res, off, 0, 0, 0, 0, 0, len(entries))
        for i, (name, target) in enumerate(entries):
            struct.pack_into("<II", res, off + 16 + i * 8, name, target)
    directory(0, [(16, 0x80000000 | 0x20)])
    directory(0x20, [(1, 0x80000000 | 0x40)])
    directory(0x40, [(0x409, 0x60)])
    struct.pack_into("<IIII", res, 0x60, 0x1000 + 0x80, len(block), 0, 0)
    res[0x80:0x80 + len(block)] = block
    hdr = bytearray(0x200)
    hdr[0:2] = b"MZ"
    struct.pack_into("<I", hdr, 0x3C, 0x40)
    hdr[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<HH", hdr, 0x44, 0x8664, 1)
    struct.pack_into("<H", hdr, 0x54, 240)
    opt = 0x58
    struct.pack_into("<H", hdr, opt, 0x20B)
    struct.pack_into("<II", hdr, opt + 112 + 16, 0x1000, len(res))
    sec = opt + 240
    hdr[sec:sec + 5] = b".rsrc"
    struct.pack_into("<IIII", hdr, sec + 8, len(res), 0x1000, len(res), 0x200)
    return bytes(hdr) + bytes(res)


class Router(unittest.TestCase):
    def setUp(self):
        self.entries = compat.load_db(os.path.join(DATA, "compat"))
        self.dir = tempfile.mkdtemp()

    def program(self, name, product, company):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(pe_with_version(product, company))
        return p

    def test_version_information(self):
        info = compat.identify(self.program("x.exe", "Invoice Maker", "Acme Ltd"), check_signature=False)
        self.assertEqual(info["kind"], "exe")
        self.assertEqual(info["product"], "Invoice Maker")
        self.assertEqual(info["company"], "Acme Ltd")

    def test_calling_apps_and_steam_are_native(self):
        for name in ("Microsoft Teams", "Zoom", "Slack", "Discord", "WhatsApp", "Steam"):
            e = [x for x in self.entries if x["name"] == name]
            self.assertEqual(len(e), 1, name)
            self.assertEqual(e[0]["engine"], "native", name)
        for name in ("Microsoft Teams", "Zoom", "Slack", "Discord", "WhatsApp"):
            self.assertTrue([x for x in self.entries if x["name"] == name][0].get("calls"), name)

    def test_anti_cheat_is_unsupported_with_a_reason(self):
        info = compat.identify(self.program("RiotClientInstaller.exe", "Riot Client", "Riot Games, Inc."), check_signature=False)
        e = compat.lookup(info, self.entries)
        self.assertEqual(e["engine"], "unsupported")
        d = compat.decide(info, e, {"memory": 16 * 1024 ** 3, "installed": True, "state": "ready"})
        self.assertEqual(d["action"], "unsupported")
        self.assertTrue(d["reason"])

    def test_unknown_programs_run_in_windows_mode(self):
        info = compat.identify(self.program("InvoiceMaker-Setup.exe", "Invoice Maker", "Acme Ltd"), check_signature=False)
        self.assertIsNone(compat.lookup(info, self.entries))
        host = {"memory": 16 * 1024 ** 3, "installed": True, "state": "ready"}
        self.assertEqual(compat.decide(info, None, host)["action"], "windows-mode")
        self.assertEqual(compat.decide(info, None, dict(host, edition="home"))["action"], "home")
        self.assertEqual(compat.decide(info, None, dict(host, memory=4 * 1024 ** 3))["action"], "cannot")
        self.assertEqual(compat.decide(info, None, dict(host, state="none"))["action"], "setup")
        self.assertEqual(compat.decide(info, None, dict(host, state="failed"))["action"], "setup")
        # Windows mode too busy to answer is not Windows mode not set up.
        self.assertEqual(compat.decide(info, None, dict(host, state="unknown"))["action"], "windows-mode")
        self.assertEqual(compat.decide(info, None, dict(host, state=""))["action"], "windows-mode")
        self.assertEqual(compat.decide(info, None, dict(host, installed=False, state="unknown"))["action"], "setup")

    def test_empty_files_are_identified(self):
        path = os.path.join(self.dir, "empty.exe")
        open(path, "wb").close()
        self.assertEqual(compat.identify(path, check_signature=False)["kind"], "not-windows")

    def test_native_programs_still_say_whether_windows_mode_can_take_them(self):
        info = compat.identify(self.program("WhatsApp Installer.exe", "WhatsApp", "WhatsApp LLC"), check_signature=False)
        e = compat.lookup(info, self.entries)
        self.assertEqual(e["engine"], "native")
        host = {"memory": 16 * 1024 ** 3, "installed": True, "state": "ready"}
        d = compat.decide(info, e, host)
        self.assertEqual(d["action"], "native")
        self.assertEqual(d["windows"], "windows-mode")
        self.assertEqual(compat.decide(info, e, dict(host, state="none"))["windows"], "setup")
        self.assertEqual(compat.decide(info, e, dict(host, edition="home"))["windows"], "home")

    def test_not_a_program(self):
        p = os.path.join(self.dir, "notes.exe")
        with open(p, "wb") as f:
            f.write(b"hello")
        info = compat.identify(p, check_signature=False)
        self.assertEqual(compat.decide(info, None, {})["action"], "not-windows")

    def test_most_specific_match_wins(self):
        entries = [{"id": "a", "engine": "native", "match": {"words": ["acme"]}},
                   {"id": "b", "engine": "unsupported", "match": {"product": ["Invoice Maker"]}},
                   {"id": "c", "engine": "windows-mode", "match": {"sha256": ["ABC"]}}]
        info = {"file": "x.exe", "product": "Invoice Maker", "company": "Acme", "sha256": "abc"}
        self.assertEqual(compat.lookup(info, entries)["id"], "c")
        self.assertEqual(compat.lookup(dict(info, sha256="zzz"), entries)["id"], "b")
        self.assertEqual(compat.lookup(dict(info, sha256="zzz", product="Other"), entries)["id"], "a")


if __name__ == "__main__":
    unittest.main()


class Setup(unittest.TestCase):
    @staticmethod
    def msdm(key):
        body = bytearray(b"MSDM" + b"\0" * 32)
        body += (1).to_bytes(4, "little") + bytes(4) + (1).to_bytes(4, "little") + bytes(4) + (29).to_bytes(4, "little")
        body += key.encode()
        body[4:8] = len(body).to_bytes(4, "little")
        body[9] = (256 - sum(body) % 256) % 256
        return bytes(body)

    def test_missing_runtime_only_checks_dependencies(self):
        from unittest import mock
        from winmode import setup
        with mock.patch.object(setup.shutil, "which", side_effect=lambda n: None if n == "virsh" else "/usr/bin/" + n), \
             mock.patch.object(setup.os.path, "isfile", return_value=False):
            self.assertEqual(setup.missing_runtime("guest.exe"), ["virsh", "windoesnot-guest.exe"])

    def test_firmware_key(self):
        from winmode import setup
        key = "VK7JG-NPHTM-C97JM-9MPGT-3V66T"
        self.assertEqual(setup.parse_msdm(self.msdm(key)), key)
        broken = bytearray(self.msdm(key))
        broken[60] ^= 1
        self.assertIsNone(setup.parse_msdm(bytes(broken)))
        self.assertIsNone(setup.parse_msdm(b"SLIC" + bytes(81)))

    def test_key_shape(self):
        from winmode import setup
        self.assertTrue(setup.key_shape_ok("VK7JG-NPHTM-C97JM-9MPGT-3V66T"))
        self.assertFalse(setup.key_shape_ok("VK7JG-NPHTM-C97JM-9MPGT-3V66"))
        self.assertFalse(setup.key_shape_ok("AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"))
        self.assertFalse(setup.key_shape_ok("NNBCD-FGHJK-MPQRT-VWXY2-34678"))

    def test_office_plan(self):
        from winmode import setup
        self.assertIn('Product ID="O365BusinessRetail"', setup.office_config("business", "en-GB"))
        self.assertIn('Product ID="O365HomePremRetail"', setup.office_config("anything", "en-GB"))
        self.assertNotIn('ExcludeApp ID="Excel"', setup.office_config("personal", "en-GB"))

    def test_office_by_product_key(self):
        from winmode import setup
        self.assertIn('Product ID="HomeBusiness2024Retail"', setup.office_config("key", "en-GB"))

    def started(self, request, tpm_error=None):
        """The record a first setup leaves from this request, with nothing
        installed: no virtual PC, no download, no worker."""
        from winmode import setup

        class Svc:
            cfg = {"domain": "windoesnot-windows"}

            def __init__(self):
                self.state = {}

            def save_state(self):
                pass

            def notify(self):
                pass

        tmp = tempfile.mkdtemp()
        saved = (setup.virsh.state, setup.SECRETS, setup.MARKER, setup.forget_windows_iso, setup.tpm.check)
        setup.virsh.state = lambda domain: ""
        setup.SECRETS, setup.MARKER = os.path.join(tmp, "secrets"), os.path.join(tmp, "setting-up")
        setup.forget_windows_iso = lambda own=False: None
        def check_tpm():
            if tpm_error:
                raise tpm_error
        setup.tpm.check = check_tpm
        try:
            s = setup.Setup(Svc())
            s.launch = lambda: None
            return s.start(request, 1000), s
        finally:
            setup.virsh.state, setup.SECRETS, setup.MARKER, setup.forget_windows_iso, setup.tpm.check = saved

    def test_tpm_failure_stops_setup_before_state_changes(self):
        from winmode import tpm
        message = "The software TPM cannot start (swtpm): libssl.so missing. Windows mode needs it. Update the system in Settings > Updates, then try again."
        why, s = self.started({"licence": {"source": "none"}, "terms": {"windows": True}}, tpm.TpmError(message))
        self.assertEqual(why, message)
        self.assertEqual(s.rec, {})

    def test_licence_terms_must_be_accepted(self):
        base = {"licence": {"source": "firmware"}, "options": {"office": True}}
        why, s = self.started(dict(base))
        self.assertEqual(why, "Accept Microsoft's licence terms first.")
        self.assertEqual(s.rec, {})
        # Office chosen: its terms too.
        why, _ = self.started(dict(base, terms={"windows": True}))
        self.assertEqual(why, "Accept Microsoft's licence terms first.")
        why, _ = self.started(dict(base, options={"office": False}, terms={"windows": True}))
        self.assertEqual(why, "")

    def test_accepted_terms_are_kept_with_the_setup(self):
        why, s = self.started({"licence": {"source": "firmware"}, "options": {"office": True, "officePlan": "key"},
                               "terms": {"windows": True, "office": True}, "background": True})
        self.assertEqual(why, "")
        self.assertEqual({k: v for k, v in s.rec["terms"].items() if k != "at"}, {"windows": True, "office": True})
        self.assertGreater(s.rec["terms"]["at"], 0)
        self.assertEqual(s.rec["options"]["officePlan"], "key")
        st = s.status()
        self.assertTrue(st["background"])
        self.assertEqual(st["terms"]["windows"], True)

    @unittest.skipUnless(hasattr(os, "setpriority") and os.path.exists("/proc/self/task"), "Linux only")
    def test_setup_runs_on_spare_capacity(self):
        import ctypes
        import threading
        from winmode import setup
        seen = {}

        def work():
            setup.spare_capacity()
            tid = threading.get_native_id()
            seen["nice"] = os.getpriority(os.PRIO_PROCESS, tid)
            seen["io"] = ctypes.CDLL(None, use_errno=True).syscall(252, 1, tid) >> 13
        t = threading.Thread(target=work)
        t.start()
        t.join()
        self.assertEqual(seen["nice"], 19)
        self.assertEqual(seen["io"], 3)
        # Only that thread: the service's own stays as it was.
        self.assertNotEqual(os.getpriority(os.PRIO_PROCESS, threading.get_native_id()), 19)

    def test_office_follows_host_language(self):
        from winmode import setup
        uk = setup.office_config("personal", "en-GB")
        self.assertIn('<Language ID="en-gb"/>', uk)
        self.assertIn('<Product ID="ProofingTools">', uk)
        self.assertIn('<Language ID="MatchOS"/>', uk)
        # A language the Office Deployment Tool doesn't know would stop the
        # install, so it falls back to Windows' own.
        odd = setup.office_config("personal", "cy-GB")
        self.assertNotIn("cy-gb", odd)
        self.assertNotIn("ProofingTools", odd)
        self.assertIn('<Language ID="MatchOS"/>', odd)

    def test_templates_fill_every_field(self):
        from winmode import setup
        here = os.path.join(os.path.dirname(__file__), "..", "data", "templates")
        orig = setup.TEMPLATES
        setup.TEMPLATES = here
        try:
            with self.assertRaises(RuntimeError):
                setup.render("network.xml.in", {"NAME": "n"})
            text = setup.render("network.xml.in", {"NAME": "n", "BRIDGE": "b", "GW": "1.2.3.1", "GUEST_IP": "1.2.3.4",
                                                   "GUEST_MAC": "52:54:00:00:00:01"})
            self.assertIn("<name>n</name>", text)
        finally:
            setup.TEMPLATES = orig

    def test_progress(self):
        from winmode import setup

        class Svc:
            cfg = {}
            state = {"setup": {"running": True, "stage": "install", "options": {"office": False},
                               "licence": {"source": "none"},
                               "stages": {"media": {"state": "done"}, "install": {"state": "active", "percent": 50}}}}
            def save_state(self):
                pass

        s = setup.Setup(Svc())
        st = s.status()
        self.assertEqual([x["id"] for x in st["stages"]], ["media", "install", "activate", "tune"])
        # media 25 of 85 done, install half of 45: 47.5 of 85
        self.assertEqual(st["percent"], 56)
        self.assertEqual(st["stages"][2]["title"], "Activation")
        self.assertTrue(st["left"].startswith("About "))

        # A retry can reset the current stage, but the overall percentage
        # remains at its last reported value, including after service reload.
        Svc.state["setup"]["stages"]["install"]["percent"] = 20
        self.assertEqual(s.status()["percent"], 56)
        self.assertEqual(setup.Setup(Svc()).status()["percent"], 56)
        Svc.state["setup"] = {"running": True, "options": {"office": False},
                              "licence": {"source": "none"}, "stages": {}}
        self.assertEqual(s.status()["percent"], 0)


class UninstallApp(unittest.TestCase):
    """Settings' Uninstall for a Windows app (wild-guest's Uninstall.cs)."""

    def agent(self, answers):
        from winmode import agent
        a = agent.Agent.__new__(agent.Agent)
        a.removing = False
        a.registry = {"steam": {"name": "Steam", "target": r"C:\Program Files (x86)\Steam\steam.exe"}}
        a.installers, a.installed_since_refresh = {}, False
        a.asked, a.launched, a.refreshed = [], [], 0

        def call_json(method, args=None, signature=None, done=None, timeout=600):
            a.asked.append((method, args))
            done(answers[method])
        a.call_json = call_json
        a.m_refresh = lambda sender, defer=None: setattr(a, "refreshed", a.refreshed + 1)

        def launch(path, args, name, app_id, done):
            a.launched.append((path, args, name, app_id))
            done("")
        a.launch = launch
        return a

    def answer(self, d):
        import json
        return json.loads(d.out[0])

    def test_a_program_opens_its_own_uninstaller_unsplit(self):
        a, d = self.agent({"Wake": {"ok": True},
                           "Uninstall": {"type": "uninstaller", "name": "Steam",
                                         "program": r"C:\Program Files (x86)\Steam\uninstall.exe", "arguments": ""}}), Defer()
        a.m_uninstall_app(None, "steam", d)
        self.assertEqual(a.asked[1], ("Uninstall", (r"C:\Program Files (x86)\Steam\steam.exe",)))
        self.assertEqual(a.launched, [(r"C:\Program Files (x86)\Steam\uninstall.exe", [], "Steam", "installer")])
        self.assertIn("uninstall", a.installers)
        self.assertTrue(a.installed_since_refresh)
        self.assertEqual(self.answer(d)["state"], "opened")

    def test_msi_arguments_are_split_windows_style(self):
        a, d = self.agent({"Wake": {"ok": True},
                           "Uninstall": {"type": "uninstaller", "name": "X", "program": "MsiExec.exe",
                                         "arguments": '/X{23C28AD0-2B29-414F-89FA-C8CB0BE36CFD} NAME="a b"'}}), Defer()
        a.m_uninstall_app(None, "steam", d)
        self.assertEqual(a.launched[0][1], ["/X{23C28AD0-2B29-414F-89FA-C8CB0BE36CFD}", "NAME=a b"])

    def test_a_store_app_is_removed_and_start_refreshed(self):
        a, d = self.agent({"Wake": {"ok": True}, "Uninstall": {"type": "uninstalled"}}), Defer()
        a.m_uninstall_app(None, "steam", d)
        self.assertEqual(self.answer(d)["state"], "removed")
        self.assertEqual(a.refreshed, 1)
        self.assertEqual(a.launched, [])

    def test_no_uninstaller_says_where_to_go(self):
        a, d = self.agent({"Wake": {"ok": True}, "Uninstall": {"type": "error", "error": "no-uninstaller"}}), Defer()
        a.m_uninstall_app(None, "steam", d)
        out = self.answer(d)
        self.assertEqual(out["state"], "failed")
        self.assertIn("Windows' own Settings", out["message"])

    def test_windows_that_will_not_start_is_said(self):
        a, d = self.agent({"Wake": {"ok": False, "message": "No room."}}), Defer()
        a.m_uninstall_app(None, "steam", d)
        self.assertEqual(self.answer(d), {"state": "failed", "message": "No room."})
        self.assertEqual([m for m, _ in a.asked], ["Wake"])

    def test_an_app_already_gone_counts_as_removed(self):
        import json
        a = self.agent({})
        self.assertEqual(json.loads(a.m_uninstall_app(None, "nothing", Defer()))["state"], "removed")


class MicrosoftAccountActivation(unittest.TestCase):
    """Settings' Use a licence on my Microsoft account (issue 56): a second
    account just for it, the policy lifted meanwhile, everything put back
    afterwards, even after an interruption."""

    def service(self, licence_status="0", fail_create=False, cleanup="done", ping=True):
        from types import SimpleNamespace
        from unittest import mock
        from winmode import activation
        saved, ran, passwords, setup_saves = [], [], [], []
        svc = SimpleNamespace(domain="w", cfg={"account": "windoesnot"}, state={})
        svc.save_state = lambda: saved.append(json.loads(json.dumps(svc.state)))
        svc.setup = SimpleNamespace(rec={"licence": {"source": "none", "activated": False}},
                                    save=lambda **kw: setup_saves.append(kw))

        def powershell(domain, script, timeout=60):
            if "SoftwareLicensingProduct" in script:
                ran.append("status")
                return 0, licence_status + "\r\n", ""
            if "New-LocalUser" in script:
                ran.append("create")
                # The record is on disk before Windows changes.
                self.assertEqual(saved[-1]["activation"]["stage"], "creating")
                return (1, "", "boom") if fail_create else (0, "sid S-1-5-21-1-2-3-1002\r\n", "")
            if "Remove-LocalUser" in script:
                ran.append("cleanup")
                return 0, cleanup + "\r\n", ""
            raise AssertionError(script)

        for p in (mock.patch.object(activation.qga, "powershell", powershell),
                  mock.patch.object(activation.qga, "set_password", lambda d, account, pw: passwords.append((account, pw))),
                  mock.patch.object(activation.qga, "ping", lambda d, t=3: ping)):
            p.start()
            self.addCleanup(p.stop)
        act = activation.Activation(svc, lambda: "Secret123a7Q")
        return act, svc, ran, passwords, saved, setup_saves

    def test_the_account_is_made_and_its_password_set_off_the_command_line(self):
        from winmode import activation
        act, svc, ran, passwords, saved, _ = self.service()
        out = act.start()
        self.assertEqual(out, {"account": "activate", "password": "Secret123a7Q"})
        self.assertEqual(ran, ["status", "create"])
        self.assertEqual(passwords, [("activate", "Secret123a7Q")])
        self.assertEqual(svc.state["activation"]["stage"], "open")
        self.assertEqual(svc.state["activation"]["sid"], "S-1-5-21-1-2-3-1002")
        self.assertNotIn("Secret123a7Q", activation.create_script("activate", "windoesnot"))
        self.assertNotIn("Secret123a7Q", json.dumps(saved))
        self.assertFalse(act.needs_cleanup())

    def test_an_activated_windows_needs_no_account(self):
        act, svc, ran, passwords, _, setup_saves = self.service(licence_status="1")
        out = act.start()
        self.assertTrue(out["activated"])
        self.assertEqual(ran, ["status"])
        self.assertEqual(passwords, [])
        self.assertNotIn("activation", svc.state)
        # Activated before this started: the licence's source stays as it was.
        self.assertEqual(setup_saves, [{"licence": {"source": "none", "activated": True}}])

    def test_activated_during_it_is_recorded_as_the_accounts(self):
        act, svc, ran, _, _, setup_saves = self.service()
        act.start()
        ran.clear()
        self.assertFalse(act.check())
        self.assertEqual(setup_saves, [])
        act.license_status = lambda: 1
        self.assertTrue(act.check())
        self.assertEqual(setup_saves, [{"licence": {"source": "account", "activated": True}}])

    def test_ending_removes_the_record_only_once_windows_is_put_back(self):
        act, svc, ran, _, _, _ = self.service()
        act.start()
        self.assertEqual(act.end(), "")
        self.assertNotIn("activation", svc.state)
        self.assertEqual(ran[-1], "cleanup")
        self.assertFalse(act.needs_cleanup())

    def test_a_clean_up_that_did_not_finish_is_tried_again(self):
        act, svc, ran, _, _, _ = self.service(cleanup="left profile")
        act.start()
        self.assertIn("tries again", act.end())
        self.assertIn("activation", svc.state)
        self.assertTrue(act.needs_cleanup())

    def test_windows_not_running_keeps_the_record_for_later(self):
        act, svc, ran, _, _, _ = self.service(ping=False)
        svc.state["activation"] = {"stage": "open", "account": "activate", "sid": "S-1-5-21-9", "started": time.time()}
        self.assertIn("next time it starts", act.end())
        self.assertIn("activation", svc.state)
        self.assertNotIn("cleanup", ran)
        self.assertTrue(act.needs_cleanup())

    def test_a_failed_start_cleans_up_what_it_made(self):
        act, svc, ran, passwords, _, _ = self.service(fail_create=True)
        out = act.start()
        self.assertIn("couldn't add the account", out["message"])
        self.assertEqual(ran, ["status", "create", "cleanup"])
        self.assertEqual(passwords, [])
        self.assertNotIn("activation", svc.state)

    def test_a_record_from_an_earlier_run_is_cleaned_up(self):
        act, svc, _, _, _, _ = self.service()
        svc.state["activation"] = {"stage": "open", "account": "activate", "sid": "S-1-5-21-9", "started": time.time()}
        # Found at start-up: this run of the service didn't start it.
        self.assertTrue(act.needs_cleanup())
        act.owned = True
        self.assertFalse(act.needs_cleanup())
        # Past its hour, even this run's own is ended.
        svc.state["activation"]["started"] = time.time() - 3700
        self.assertTrue(act.needs_cleanup())

    def test_a_new_start_clears_a_leftover_first(self):
        act, svc, ran, _, _, _ = self.service()
        svc.state["activation"] = {"stage": "ending", "account": "activate", "sid": "S-1-5-21-9", "started": time.time()}
        act.start()
        self.assertEqual(ran, ["cleanup", "status", "create"])
        self.assertEqual(svc.state["activation"]["stage"], "open")
        self.assertTrue(act.owned)

    def test_windows_modes_own_account_is_never_used(self):
        from winmode import activation
        self.assertFalse(activation.safe_name("windoesnot", "windoesnot"))
        self.assertFalse(activation.safe_name("WINDOESNOT", "windoesnot"))
        self.assertFalse(activation.safe_name("a'b", "windoesnot"))
        self.assertTrue(activation.safe_name("activate", "windoesnot"))
        script = activation.cleanup_script("activate", "S-1-5-21-9", "windoesnot")
        self.assertIn("$keep = 'windoesnot'", script)
        self.assertIn("'refused'; exit 1", script)
        self.assertIn("throw 'refusing the Windows mode account'", activation.create_script("activate", "windoesnot"))

    def test_the_policy_goes_back_before_anything_else(self):
        from winmode import activation
        script = activation.cleanup_script("activate", "S-1-5-21-9", "windoesnot")
        restore = script.index("-Name 'NoConnectedUser' -Value 1")
        self.assertLess(restore, script.index("logoff.exe"))
        self.assertLess(restore, script.index("Remove-LocalUser"))
        self.assertLess(script.index("Remove-Item -Force 'C:\\ProgramData\\WinDoesNot\\activation.json'"), script.index("logoff.exe"))
        create = activation.create_script("activate", "windoesnot")
        self.assertIn("-Name 'NoConnectedUser' -Value 0", create)
        # The marker tune.ps1 honours is written before the policy is lifted.
        self.assertLess(create.index("activation.json"), create.index("'NoConnectedUser' -Value 0"))
        self.assertIn("S-1-5-32-544", create)

    def test_remote_desktop_network_detection_is_off_in_setup_and_upkeep(self):
        # Windows 11 24H2 otherwise hangs a reconnection at its Welcome screen.
        for name in ("setup.ps1", "tune.ps1"):
            script = read(os.path.join(DATA, "..", "guest", name))
            self.assertRegex(script, r"'SelectNetworkDetect' 3")

    def test_tune_leaves_the_policy_alone_while_activating(self):
        tune = read(os.path.join(DATA, "..", "guest", "tune.ps1"))
        gate = tune.index('$activation = Get-Item "$stateDir\\activation.json"')
        policy = tune.index("'NoConnectedUser' 1")
        self.assertLess(gate, policy)
        self.assertIn("if (-not $activation -or $activation.LastWriteTime -lt (Get-Date).AddDays(-1)) {", tune[gate:policy])
        # The new version reaches Windows through upkeep, but the long
        # capabilities check stays keyed to its own version.
        self.assertIn("$version = '6'", tune)
        self.assertIn("$featuresVersion = '2'", tune)
        self.assertIn('$state.features -ne "$featuresVersion/$buildId"', tune)


class AccountActivationAgent(unittest.TestCase):
    def agent(self, start_reply=None):
        from winmode import agent
        a = agent.Agent.__new__(agent.Agent)
        a.removing, a.preparing, a.queue, a.windows = False, None, [], []
        a.host = {"guest_address": "192.168.207.10", "rdp_port": 3389, "account": "windoesnot"}
        a.conn, a.desktop, a.activation_desktop = Client(True), Client(True), Client()
        a.activation = a.activation_account = a.activation_result = a.activation_timer = None
        a.activation_tidied = False
        a.asked, a.forgotten, a.reopened = [], [], []
        a.keyring = type("K", (), {"memory": {}, "put": lambda self, k, v: None,
                                   "forget": lambda self, k: a.forgotten.append(k)})()
        a.replies = {"ActivationStart": start_reply or {"account": "activate", "password": "pw2", "domain": "WILDPC"},
                     "ActivationCheck": {"activated": False, "active": True}}

        def call_json(method, args=None, signature=None, done=None, timeout=600):
            a.asked.append(method)
            done(a.replies[method])
        a.call_json = call_json
        a.call = lambda method, args=None, signature=None, done=None, timeout=600: (a.asked.append(method), done(""))
        a.end_preparing = lambda: None
        a.changed = lambda: None
        a.refresh_host = lambda then=None: None
        a.reopen_windows = lambda within=90: a.reopened.append(within)
        return a

    def run_in(self, fn):
        from unittest import mock
        from winmode import agent
        with mock.patch.object(agent.dbusutil, "in_thread", lambda fn, *args, done=None: fn(*args)), \
                mock.patch.object(agent.GLib, "timeout_add_seconds", lambda s, fn: 7), \
                mock.patch.object(agent.GLib, "source_remove", lambda t: None):
            return fn()

    def start(self, a):
        d = Defer()
        self.run_in(lambda: a.m_activate_with_account(None, d))
        return d

    def test_the_desktop_opens_signed_in_to_the_account_for_activating(self):
        a = self.agent()
        d = self.start(a)
        self.assertEqual(d.out, [""])
        self.assertEqual(a.activation, "open")
        self.assertEqual(a.conn.stopped, 1)
        self.assertEqual(a.desktop.stopped, 1)
        args = a.activation_desktop.started[0]
        self.assertIn("/u:activate", args)
        self.assertIn("/d:WILDPC", args)
        from winmode import i18n
        self.assertIn("/title:" + i18n.localize("Activate Windows"), args)
        # Not the person's shared folders.
        self.assertFalse(any(x.startswith("/drive:") for x in args))
        self.assertEqual(a.m_activation_password(None), "pw2")

    def test_nothing_else_takes_the_session_meanwhile(self):
        from winmode import agent
        a = self.agent()
        self.start(a)
        out = []
        a.launch(r"C:\Windows\notepad.exe", [], "Notepad", "notepad", out.append)
        self.assertEqual(out, [agent.ACTIVATING])
        self.assertEqual(a.m_open_desktop(None, Defer()), agent.ACTIVATING)

    def test_closing_the_window_ends_it_and_forgets_the_password(self):
        a = self.agent()
        self.start(a)
        self.run_in(lambda: a.activation_desktop_changed(False))
        self.assertEqual(a.asked[-2:], ["ActivationCheck", "ActivationEnd"])
        self.assertIsNone(a.activation)
        self.assertEqual(a.forgotten, ["activate"])
        self.assertEqual(a.activation_result, {"activated": False, "message": ""})
        self.assertEqual(a.m_activation_password(None), "")
        self.assertEqual(a.reopened, [60])

    def test_done_counts_an_activation_windows_reports_late(self):
        a = self.agent()
        self.start(a)
        a.replies["ActivationCheck"] = {"activated": True, "active": True}
        d = Defer()
        self.run_in(lambda: a.m_end_activation(None, d))
        self.assertEqual(d.out, [""])
        self.assertTrue(a.activation_result["activated"])

    def test_activated_ends_it_by_itself(self):
        a = self.agent()
        self.start(a)
        a.replies["ActivationCheck"] = {"activated": True, "active": True}
        self.run_in(a.check_activation)
        self.assertEqual(a.asked[-1], "ActivationEnd")
        self.assertTrue(a.activation_result["activated"])

    def test_already_activated_opens_nothing(self):
        a = self.agent({"activated": True, "message": "Windows is already activated."})
        d = self.start(a)
        self.assertEqual(d.out, [""])
        self.assertIsNone(a.activation)
        self.assertTrue(a.activation_result["already"])
        self.assertEqual(a.activation_desktop.started, [])
        self.assertEqual(a.conn.stopped, 0)

    def test_a_service_refusal_is_said(self):
        a = self.agent({"message": "No room."})
        d = self.start(a)
        self.assertEqual(d.out, ["No room."])
        self.assertIsNone(a.activation)

    def test_an_activation_from_before_the_agent_restarted_is_ended_once(self):
        from winmode import agent
        a = self.agent()
        st = {"state": "Running", "activation": {"stage": "open"}}
        a.call_json = lambda method, args=None, signature=None, done=None, timeout=600: (a.asked.append(method), done(st))
        a.set_windows = lambda ws: None
        a.end_connection_if_gone = lambda s: None
        for _ in range(2):
            self.run_in(lambda: agent.Agent.refresh_host(a))
            a.activation = None
        self.assertEqual(a.asked.count("ActivationEnd"), 1)


class AccountActivationService(unittest.TestCase):
    def test_cleanup_resumes_once_windows_runs(self):
        from types import SimpleNamespace
        from winmode import system
        ended = []
        s = SimpleNamespace(busy_action=None, activation=SimpleNamespace(needs_cleanup=lambda: True),
                            end_activation=lambda done=None: ended.append(True))
        system.Service.resume_activation_cleanup(s)
        self.assertEqual(ended, [True])
        s.busy_action = "save"
        system.Service.resume_activation_cleanup(s)
        self.assertEqual(ended, [True])

    def test_the_title_stays_one_argument(self):
        args = rdp.desktop_arguments("h", 3389, "activate", "", title="Activate, Windows")
        self.assertIn("/title:Activate  Windows", args)
