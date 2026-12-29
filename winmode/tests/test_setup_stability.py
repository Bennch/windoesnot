"""Setup stalls and interrupted restarts, without a Windows VM."""

import base64
import io
import json
from pathlib import Path
import unittest
from unittest import mock

from winmode import qga, setup


class Service:
    def __init__(self, record=None):
        self.cfg = {"domain": "windoesnot-windows", "account": "windoesnot"}
        self.state = {"setup": record or {"running": True, "stages": {}, "done": []}}

    def save_state(self):
        pass

    def notify(self):
        pass

    def refresh(self):
        pass

    def guest_exe_digest(self):
        return None

    def save_ok(self):
        return True

    def do_save(self, timeout=300):
        self.saved_with = timeout


class Stability(unittest.TestCase):
    def test_interrupted_iso_from_other_version_is_discarded(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / "windows-iso.json").write_text(json.dumps({"version": "11", "url": "old", "fetched": 100}))
            (cache / "windows.iso.part").write_bytes(b"old partial image")
            worker = setup.Setup(Service({"running": True, "options": {"version": "10"}, "done": []}))
            worker.set_stage = mock.Mock()
            worker.download = mock.Mock(side_effect=setup.Problem("download", "stop before download"))
            with (mock.patch.object(setup, "CACHE", directory),
                  mock.patch.object(setup, "host_locale", return_value=("en-US", "", "")),
                  mock.patch.object(setup.msdl, "fetch", return_value={"url": "new", "file": "win10.iso", "fetched": 100}) as fetch):
                with self.assertRaises(setup.Problem):
                    worker.windows_iso()
            fetch.assert_called_once_with("en-US", "10")
            self.assertFalse((cache / "windows.iso.part").exists())
            self.assertEqual(json.loads((cache / "windows-iso.json").read_text())["version"], "10")

    def test_cancel_keeps_files_while_worker_is_still_alive(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            disk = Path(directory) / "windows.qcow2"
            disk.write_bytes(b"unfinished")
            worker = setup.Setup(Service())
            worker.thread = mock.Mock()
            worker.thread.is_alive.return_value = True
            with (mock.patch.object(setup, "DISK", str(disk)),
                  mock.patch.object(setup.virsh, "run") as virsh_run):
                self.assertIn("still stopping", worker.cancel())
            self.assertTrue(disk.exists())
            virsh_run.assert_not_called()

    def test_retry_uses_changed_licence_source(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            svc = Service({"running": True, "licence": {"source": "firmware"},
                           "done": ["licence", "activate"], "options": {"version": "11"}})
            worker = setup.Setup(svc)
            worker.launch = mock.Mock()
            with (mock.patch.object(setup, "SECRETS", directory), mock.patch.object(setup.tpm, "check")):
                self.assertEqual(worker.start({"licence": {"source": "none"}}, 1000), "")
            self.assertEqual(worker.rec["licence"]["source"], "none")
            self.assertNotIn("licence", worker.rec["done"])
            self.assertNotIn("activate", worker.rec["done"])

    def test_only_windows_10_setup_repairs_missing_winget(self):
        for version in ("10", "11"):
            with self.subTest(version=version):
                worker = setup.Setup(Service({"running": True, "options": {"version": version}}))
                worker.weigh = mock.Mock()
                with (mock.patch.object(setup.qga, "powershell", return_value=(0, "", "")) as powershell,
                      mock.patch.object(setup.virsh, "run"),
                      mock.patch.object(setup, "_remove")):
                    worker.finish()
                scripts = [call.args[1] for call in powershell.call_args_list]
                self.assertEqual(any("Add-AppxProvisionedPackage" in script for script in scripts), version == "10")

    def test_finished_setup_cannot_be_cancelled_but_removal_can(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            disk = Path(directory) / "windows.qcow2"
            disk.write_bytes(b"disk")
            svc = Service({"running": False, "finished": 123})
            worker = setup.Setup(svc)
            with (mock.patch.object(setup, "DISK", str(disk)),
                  mock.patch.object(setup, "CACHE", directory),
                  mock.patch.object(setup, "SECRETS", directory),
                  mock.patch.object(setup, "MARKER", str(Path(directory) / "setting-up")),
                  mock.patch.object(setup.virsh, "state", return_value="")):
                self.assertEqual(worker.cancel(),
                                 "Windows is already set up. To delete it, use “Remove Windows mode”.")
                self.assertTrue(disk.exists())
                self.assertIn("setup", svc.state)
                self.assertEqual(worker.cancel(removing=True), None)
                self.assertFalse(disk.exists())

            disk.write_bytes(b"partial disk")
            running = setup.Setup(Service({"running": True, "paused": True}))
            with (mock.patch.object(setup, "DISK", str(disk)),
                  mock.patch.object(setup, "CACHE", directory),
                  mock.patch.object(setup, "SECRETS", directory),
                  mock.patch.object(setup, "MARKER", str(Path(directory) / "setting-up")),
                  mock.patch.object(setup.virsh, "state", return_value="")):
                self.assertIsNone(running.cancel())
                self.assertFalse(disk.exists())

    def test_answer_file_uses_disc_language_for_setup_and_three_signins(self):
        path = Path(__file__).parents[1] / "data/templates/autounattend.xml.in"
        answer = path.read_text(encoding="utf-8")
        self.assertIn("<SetupUILanguage>\n        <UILanguage>@SETUP_LANG@</UILanguage>", answer)
        self.assertIn("<LogonCount>3</LogonCount>", answer)
        self.assertIn("<UserLocale>@LANG@</UserLocale>", answer)

    def test_guest_progress_read_starts_no_powershell(self):
        commands = []

        def agent(domain, command, timeout=10):
            commands.append(command["execute"])
            if command["execute"] == "guest-file-open":
                return {"return": 7}
            if command["execute"] == "guest-file-read":
                return {"return": {"buf-b64": base64.b64encode(b'{"name":"guest-tools"}').decode()}}
            return {"return": {}}

        with mock.patch.object(qga.virsh, "agent_command", side_effect=agent):
            self.assertEqual(qga.read_small_file("vm", r"C:\stage.json"), b'{"name":"guest-tools"}')
        self.assertEqual(commands, ["guest-file-open", "guest-file-read", "guest-file-close"])

    def test_no_mirror_of_our_own_means_no_request(self):
        with mock.patch.object(setup.urllib.request, "urlopen") as urlopen:
            self.assertIsNone(setup._virtio_mirror())
        urlopen.assert_not_called()

    @mock.patch.object(setup, "VIRTIO_MIRROR", "https://dl.wildos.io/winmode/virtio-win.json")
    def test_driver_mirror_requires_its_expected_host_and_checksum(self):
        good = {"url": "https://dl.wildos.io/winmode/virtio-win.iso", "sha256": "a" * 64}
        for manifest, valid in ((good, True), (dict(good, url="https://elsewhere.test/driver.iso"), False),
                                (dict(good, sha256="bad"), False)):
            response = io.BytesIO(json.dumps(manifest).encode())
            with mock.patch.object(setup.urllib.request, "urlopen", return_value=response):
                self.assertEqual(bool(setup._virtio_mirror()), valid)

    def test_loaded_installer_that_writes_nothing_stops_with_picture(self):
        svc = Service({"running": True, "stages": {}, "done": [], "install_started": 100,
                       "booted_at": 100, "boot_tries": 2, "setup_loaded": True, "setup_language": "en-US"})
        worker = setup.Setup(svc)
        worker.prepare_start = lambda domain: "running"
        worker.weigh = lambda domain, spare: None
        worker.save_screen = mock.Mock()
        with (mock.patch.object(setup.virsh, "state", return_value="running"),
              mock.patch.object(setup.virsh, "io_bytes", return_value=0),
              mock.patch.object(setup.virsh, "read_bytes", return_value=setup.BOOT_READ),
              mock.patch.object(setup.qga, "ping", return_value=False),
              mock.patch.object(setup, "disk_used", return_value=0),
              mock.patch.object(setup, "slow_disk", return_value=False),
              mock.patch.object(setup, "_virtio_mirror", return_value=None),
              mock.patch.object(setup.isocheck, "setup_languages", return_value=["en-US"]),
              mock.patch.object(setup, "host_locale", return_value=("en-US", "", "")),
              mock.patch.object(setup.time, "time", return_value=100 + 3 * setup.BOOT_WAIT + 1)):
            with self.assertRaises(setup.Problem) as caught:
                worker.step_install()
        self.assertEqual(caught.exception.text, setup.SETUP_STUCK)
        self.assertFalse(caught.exception.retry)
        worker.save_screen.assert_called_once()

    def test_quiet_installer_fails_before_two_hour_limit(self):
        clock = [10000.0]
        svc = Service({"running": True, "stages": {}, "done": [], "install_started": 10000,
                       "booted_at": 10000, "boot_tries": 1})
        worker = setup.Setup(svc)
        worker.prepare_start = lambda domain: "running"
        worker.weigh = lambda domain, spare: None
        worker.save_screen = mock.Mock()
        with (mock.patch.object(setup.virsh, "state", return_value="running"),
              mock.patch.object(setup.virsh, "io_bytes", return_value=0),
              mock.patch.object(setup.qga, "ping", return_value=False),
              mock.patch.object(setup, "disk_used", return_value=setup.BOOT_WRITTEN),
              mock.patch.object(setup, "slow_disk", return_value=False),
              mock.patch.object(setup.time, "time", side_effect=lambda: clock[0]),
              mock.patch.object(setup.time, "monotonic", side_effect=lambda: clock[0]),
              mock.patch.object(setup.time, "sleep", side_effect=lambda n: clock.__setitem__(0, clock[0] + n))):
            with self.assertRaises(setup.Problem) as caught:
                worker.step_install()
        self.assertEqual(caught.exception.text, setup.INSTALL_STALLED)
        self.assertLess(clock[0] - 10000, setup.INSTALL_LIMIT)
        worker.save_screen.assert_called_once()

    def test_shutdown_saves_running_setup_with_a_bounded_wait(self):
        svc = Service()
        worker = setup.Setup(svc)
        with (mock.patch.object(setup.virsh, "state", return_value="running"),
              mock.patch.object(setup.os, "sync")):
            worker.pc_shutting_down(50)
        self.assertTrue(worker.stop.is_set())
        self.assertTrue(worker.rec["setup_saved"])
        self.assertLessEqual(svc.saved_with, 50)
        self.assertTrue(worker.kept_through_restart("saved"))

    def test_stalled_optional_guest_step_is_skipped_and_restarted(self):
        worker = setup.Setup(Service())
        worker.guest_logs = mock.Mock()
        worker.rerun_guest_setup = mock.Mock()
        with mock.patch.object(setup.qga, "powershell", return_value=(0, "skipped", "")) as powershell:
            worker.step_stalled("windoesnot-windows", "startup-trim")
        self.assertIn("startup-trim", worker.rec["skipped_steps"])
        self.assertIn("done-startup-trim", powershell.call_args.args[1])
        worker.rerun_guest_setup.assert_called_once()
        with self.assertRaises(setup.Problem) as caught:
            worker.step_stalled("windoesnot-windows", "guest-tools")
        self.assertIn("guest-tools", caught.exception.text)


if __name__ == "__main__":
    unittest.main()
