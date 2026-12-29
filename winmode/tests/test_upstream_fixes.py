"""Regression checks for the Wild OS Windows mode fixes adapted here."""

import json
import unittest
from types import SimpleNamespace
from unittest import mock

from winmode import agent, lifecycle, qga, setup, system


class PowerFixes(unittest.TestCase):
    def test_explicit_save_cannot_be_replaced_by_update_restart(self):
        calls, result = [], []
        svc = SimpleNamespace(domain="test", busy_action=None, error=None, state={}, update_checked=-10000,
                              power=SimpleNamespace(on_battery=False), save_ok=lambda: True,
                              changed=lambda: None, refresh=lambda: None, save_state=lambda: None,
                              settle_trim=lambda: None, do_save=lambda: calls.append("save"),
                              windows_needs_restart=lambda: calls.append("restart check") or "updates")
        with mock.patch.object(system.virsh, "state", return_value="running"), \
             mock.patch.object(system.dbusutil, "in_thread", lambda work, done: done(work())):
            system.Service.run_idle(svc, lifecycle.SAVE, done=result.append)
        self.assertEqual(calls, ["save"])
        self.assertEqual(len(result), 1)
        self.assertIsInstance(result[0], float)

    def test_manual_save_refused_during_wake(self):
        svc = SimpleNamespace(domain="test", busy_action=None, wakes={object()})
        with mock.patch.object(system.virsh, "state", return_value="running"):
            answer = json.loads(system.Service.m_idle(svc, None, lifecycle.SAVE, None))
        self.assertEqual(answer["error"], "busy")

    def test_agent_keeps_connection_during_refused_save(self):
        messages = []
        svc = SimpleNamespace(waking=True, conn=SimpleNamespace(close=mock.Mock()))
        agent.Agent.power(svc, messages.append, "save")
        self.assertEqual(messages, ["Windows mode is busy. Try again in a moment."])
        svc.conn.close.assert_not_called()

    def test_second_launch_uses_a_connecting_clients_placeholder(self):
        remote = SimpleNamespace(prepare=mock.Mock(side_effect=lambda *args: args[-1](7)))
        svc = SimpleNamespace(registry={"editor": {}}, conn=SimpleNamespace(running=True, open=False, spawn=mock.Mock()),
                              host={"state": "Running"}, remote=remote, loading={})
        window = agent.Agent.open_app_window(svc, "editor", "Editor", r"C:\Editor.exe")
        self.assertEqual(window["token"], 7)
        self.assertIn(7, svc.loading)
        svc.conn.spawn.assert_not_called()

    def test_running_guest_gets_remainder_of_cold_start(self):
        svc = SimpleNamespace(cold_start_at=100)
        with mock.patch.object(system.time, "monotonic", return_value=110):
            self.assertEqual(system.Service.rdp_patience(svc, "running"), 230)
        with mock.patch.object(system.time, "monotonic", return_value=400):
            self.assertEqual(system.Service.rdp_patience(svc, "running"), 30)

    def test_guest_agent_wait_stops_if_windows_stopped(self):
        with mock.patch.object(qga, "ping", return_value=False), \
             mock.patch.object(qga.time, "monotonic", side_effect=[0, 0, 3]), \
             mock.patch.object(qga.time, "sleep"):
            self.assertFalse(qga.wait("test", 10, stopped=lambda: True))


class SetupFixes(unittest.TestCase):
    def test_two_unexpected_boots_at_same_step_pause_setup(self):
        class Service:
            cfg = {"domain": "test"}

            def __init__(self):
                self.state = {"setup": {"running": True, "stage": "install", "stages": {}, "under_way": "boot-1"}}

            def save_state(self):
                pass

            def notify(self):
                pass

        worker = setup.Setup(Service())
        worker.launch = mock.Mock()
        with mock.patch.object(setup, "boot_id", return_value="boot-2"):
            worker.resume_after_restart()
        self.assertEqual(worker.rec["crashes"]["count"], 1)
        self.assertEqual(worker.rec["under_way"], None)  # launch is mocked here
        worker.save(under_way="boot-2")
        with mock.patch.object(setup, "boot_id", return_value="boot-3"):
            worker.resume_after_restart()
        self.assertEqual(worker.rec["crashes"]["count"], 2)
        self.assertEqual(worker.rec["failed"], setup.CRASH_TEXT)
        self.assertEqual(worker.launch.call_count, 1)

    def test_cpu_requirement_only_applies_to_recent_builds(self):
        with mock.patch.object(setup, "_read", return_value="flags : sse4_2\n"):
            self.assertFalse(setup.cpu_runs(setup.NEW_CPU_BUILD))
            self.assertTrue(setup.cpu_runs(19045))
        with mock.patch.object(setup, "_read", return_value="flags : sse4_2 popcnt\n"):
            self.assertTrue(setup.cpu_runs(setup.NEW_CPU_BUILD))


if __name__ == "__main__":
    unittest.main()
