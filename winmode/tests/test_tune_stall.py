import time
import unittest
from unittest import mock

from winmode import setup


class TuneStall(unittest.TestCase):
    def make(self):
        s = setup.Setup.__new__(setup.Setup)
        s.cfg = {"domain": "w"}
        return s

    def test_recent_stage_is_not_a_stall(self):
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        with mock.patch.object(setup.qga, "powershell") as ps:
            self.assertFalse(self.make().guest_setup_ended({"time": now}))
            ps.assert_not_called()

    def test_old_stage_with_closed_transcript_is_a_stall(self):
        old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 3600))
        with mock.patch.object(setup.qga, "powershell", return_value=(0, "**********************\r\nEnde der Windows PowerShell-Aufzeichnung\r\nEndzeit: 20261219183758", "")):
            self.assertTrue(self.make().guest_setup_ended({"time": old}))

    def test_old_stage_still_running(self):
        old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 3600))
        with mock.patch.object(setup.qga, "powershell", return_value=(0, "[18:37:07] runtimes running", "")):
            self.assertFalse(self.make().guest_setup_ended({"time": old}))


if __name__ == "__main__":
    unittest.main()
