#!/usr/bin/env python3
"""A job stuck "connecting" gets a working address, and only then."""
import importlib.util
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("printer_status", ROOT / "desktop/config/quickshell/default/widgets/printer_status.py")
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)

os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp()
URI = "ipp://EPSON1.local:631/ipp/print"


class Conn:
    uri, reasons, sheets = URI, ["connecting-to-device"], 0

    def getPrinterAttributes(self, queue):
        return {"device-uri": self.uri, "printer-state-reasons": self.reasons}

    def getJobs(self, **kw):
        return {1: {"job-state": 5, "job-printer-uri": "ipp://localhost/printers/p", "job-media-sheets-completed": self.sheets}}


class Cups:
    conn = Conn()

    def Connection(self):
        return self.conn


calls = []


class Done:
    returncode, stderr = 0, ""


ps.subprocess.run = lambda args, **kw: (calls.append(args), Done())[1]
ps.find_printer = lambda host: ("192.0.2.7", "EPSON1.lan")
ps.device_is_free = lambda uri: True

assert ps.recover(Cups(), "p", URI)
assert calls == [["lpadmin", "-p", "p", "-v", "ipp://EPSON1.lan:631/ipp/print"]], calls
assert ps.saved_names() == {"p": "epson1.local"}, ps.saved_names()
assert ps.printer_name("p", "ipp://EPSON1.lan/ipp/print") == "epson1.local"
# A queue moved to another device is never sent back to the old printer.
assert ps.printer_name("p", "ipp://192.0.2.7/ipp/print") is None
assert ps.printer_name("p", "ipp://office-laser.lan/ipp/print") is None
assert ps.printer_name("q", "ipp://192.0.2.7/ipp/print") is None
assert ps.printer_name("p", "usb://EPSON/XP") is None

# Nothing changes once a page is out, the job has moved on, or the printer is busy.
for attr, value in (("sheets", 1), ("reasons", ["none"]), ("uri", "ipp://other.local/ipp/print")):
    calls.clear()
    cups = Cups()
    cups.conn = Conn()
    setattr(cups.conn, attr, value)
    assert not ps.recover(cups, "p", URI) and not calls, attr
ps.device_is_free = lambda uri: False
assert not ps.recover(Cups(), "p", URI) and not calls
ps.device_is_free = lambda uri: True
ps.find_printer = lambda host: None
assert not ps.recover(Cups(), "p", URI) and not calls

# Only after a while, then with growing pauses, and never for someone else's job.
now, tried = [0.0], []
rec = ps.Recovery(None, attempt=lambda c, q, u: tried.append(now[0]), clock=lambda: now[0])


class Printers:
    def getPrinters(self):
        return {"p": {"device-uri": URI}}


def state(mine=True):
    return {"printers": [{"name": "p", "reasons": ["connecting-to-device"],
                          "jobs": [{"mine": mine, "state": "processing", "sheets": 0}]}]}


for t in range(0, 200, 2):
    now[0] = float(t)
    rec.look(Printers(), state())
    if rec.thread:
        rec.thread.join()
assert tried == [10.0, 26.0, 56.0, 116.0, 176.0], tried
tried.clear()
rec.look(Printers(), state(mine=False))
now[0] += 100
rec.look(Printers(), state(mine=False))
assert not tried
print("PASS printer recovery")
