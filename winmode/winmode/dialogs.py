"""Session bus bridge between Windows mode and the desktop's shutdown question."""

import json
import subprocess
import uuid

from gi.repository import Gio, GLib

from . import dbusutil

BUS = "org.windoesnot.SystemDialogs"
XML = """<node><interface name="org.windoesnot.SystemDialogs">
  <method name="AskWindowsShutdown">
    <arg type="s" direction="in"/><arg type="s" direction="in"/>
    <arg type="s" direction="out"/>
  </method>
  <method name="Answer"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="ShowWindowsStarting">
    <arg type="s" direction="in"/><arg type="s" direction="in"/>
    <arg type="i" direction="in"/><arg type="b" direction="in"/>
  </method>
  <method name="HideWindowsStarting"/>
</interface></node>"""


class Dialogs:
    def __init__(self, connection, ipc=None, timeout_seconds=60):
        self.pending = {}
        self.ipc = ipc or self._ipc
        self.timeout_seconds = timeout_seconds
        self.export = dbusutil.Exported(connection, "/Dialogs", XML, BUS, {
            "AskWindowsShutdown": (self.ask, "s", False),
            "Answer": (self.answer, None, False),
            "ShowWindowsStarting": (self.show_starting, None, False),
            "HideWindowsStarting": (self.hide_starting, None, False),
        })

    @staticmethod
    def _ipc(dialog_id, action, payload):
        return subprocess.run(["qs", "ipc", "-c", "default", "call", "windoesnot-dialogs",
                               "askWindowsShutdown", dialog_id, action, json.dumps(payload)],
                              capture_output=True, timeout=5).returncode == 0

    def _finish(self, dialog_id, choice):
        pending = self.pending.pop(dialog_id, None)
        if pending is None:
            return False
        defer, timer = pending
        if timer:
            GLib.source_remove(timer)
        defer.done(choice)
        return True

    def ask(self, sender, action, payload, defer):
        dialog_id = uuid.uuid4().hex
        timer = GLib.timeout_add_seconds(self.timeout_seconds, self._timeout, dialog_id)
        self.pending[dialog_id] = (defer, timer)
        try:
            if not self.ipc(dialog_id, action, payload):
                self._finish(dialog_id, "keep")
        except (OSError, subprocess.TimeoutExpired):
            self._finish(dialog_id, "keep")
        return defer

    def _timeout(self, dialog_id):
        # The source is already firing; do not remove it in _finish.
        if dialog_id in self.pending:
            defer, _ = self.pending[dialog_id]
            self.pending[dialog_id] = (defer, 0)
            self._finish(dialog_id, "keep")
        return False

    def answer(self, sender, dialog_id, choice):
        if choice in ("keep", "discard", "back"):
            self._finish(dialog_id, choice)

    def show_starting(self, sender, name, icon, seconds, resumed):
        # The desktop intentionally shows no separate loading window.
        pass

    def hide_starting(self, sender):
        pass


def main():
    loop = GLib.MainLoop()
    Gio.bus_own_name(Gio.BusType.SESSION, BUS, Gio.BusNameOwnerFlags.NONE,
                     lambda bus, name: Dialogs(bus), None, lambda *args: loop.quit())
    loop.run()


if __name__ == "__main__":
    main()
