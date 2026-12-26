#!/usr/bin/env python3
"""windoesnot-leave asks Windows mode first and ends the session cleanly
(Hyprland exit for sign-out, so SDDM shows its login screen). Everything that
would end the session is replaced here."""
import importlib.machinery
import importlib.util
import pathlib
import subprocess
import sys
from unittest import mock

path = pathlib.Path(__file__).resolve().parents[1] / "desktop/bin/windoesnot-leave"
loader = importlib.machinery.SourceFileLoader("windoesnot_leave", str(path))
spec = importlib.util.spec_from_loader(loader.name, loader)
leave = importlib.util.module_from_spec(spec)
loader.exec_module(leave)


def run_with(cancel, action, exit_code=0):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, exit_code)
    with mock.patch.object(leave, "cancelled", lambda a: cancel), mock.patch.object(leave.subprocess, "run", fake_run):
        leave.main([action])
    return calls


assert run_with(True, "shutdown") == [], "Go back must end nothing"
assert run_with(False, "shutdown") == [["systemctl", "poweroff"]]
assert run_with(False, "restart") == [["systemctl", "reboot"]]
assert run_with(False, "signout") == [["windoesnot-hyprctl", "dispatch", "exit"]]
calls = run_with(False, "signout", exit_code=1)
assert calls[0] == ["windoesnot-hyprctl", "dispatch", "exit"] and calls[1][:2] == ["loginctl", "terminate-user"], calls
try:
    leave.main(["poweroff-now"])
    raise AssertionError("unknown action accepted")
except SystemExit:
    pass
# A missing or old Windows mode agent (no BeforeLeaving) never blocks the session.
with mock.patch.dict(sys.modules, {"gi": None, "gi.repository": None}):
    assert leave.cancelled("shutdown") is False
# The power menus go through it.
root = pathlib.Path(__file__).resolve().parents[1] / "desktop/config/quickshell/default"
shell = (root / "shell.qml").read_text()
assert shell.count('"windoesnot-leave", "shutdown"') == 2 and shell.count('"windoesnot-leave", "signout"') == 1, "power menus"
# The start menu's padlock locks; it used to sign out and close every program.
assert 'hyprlock/lock.sh' in shell.split("id: lockProc", 1)[1].split("running:", 1)[0], "lock button"
assert "loginctl terminate-user" not in shell and '"systemctl", "poweroff"' not in shell
print("PASS: windoesnot-leave asks first, signs out through Hyprland, power menus use it")
