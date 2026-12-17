# Port from Wild OS 36397e8 (GPLv3); WinDoesNot names and paths adapted.
"""wild-run: the default handler for .exe, .msi and .msix files (brief
section 7). It decides where a Windows program runs; App Bridge's dialog
shows that decision and acts on it.

  windoesnot-run <file>           open a Windows program (the file type handler)
  windoesnot-run --json <file>    print the decision, for App Bridge and tests
  windoesnot-run --install <file> hand it straight to Windows mode
"""

import json
import os
import shutil
import sys

from . import compat

APPBRIDGE = "windoesnot-windows-program"


def host_facts():
    """What decides whether this PC can run it in Windows mode: memory,
    the edition Windows mode has, and whether it is set up. Asked of the
    Windows mode agent when it is installed; nothing is started for it."""
    facts = {"memory": 0, "edition": None, "installed": bool(shutil.which("windoesnot-winmode")), "state": "unknown"}
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    facts["memory"] = int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    if not facts["installed"]:
        return facts
    try:
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        agent = json.loads(bus.call_sync("org.windoesnot.WindowsMode1", "/org/windoesnot/WindowsMode1", "org.windoesnot.WindowsMode1",
                                         "Status", None, None, Gio.DBusCallFlags.NONE, 10000, None).unpack()[0])
        facts["state"] = agent.get("state", "")
        system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        host = json.loads(system.call_sync("org.windoesnot.WindowsMode1", "/org/windoesnot/WindowsMode1", "org.windoesnot.WindowsMode1.Host",
                                           "Status", None, None, Gio.DBusCallFlags.NONE, 10000, None).unpack()[0])
        edition = (host.get("edition") or "").lower()
        facts["edition"] = "home" if edition in ("core", "home", "corecountryspecific", "coresinglelanguage") else (edition or None)
    except Exception:
        pass
    return facts


def decision(path):
    info = compat.identify(path)
    entry = compat.lookup(info, compat.load_db())
    out = compat.decide(info, entry, host_facts())
    out["program"] = info
    out["installer"] = info["installer"]
    out["portable"] = info["portable"]
    out["silent"] = info["installer"] in ("msi", "msix", "inno", "nsis", "burn", "installshield", "squirrel", "advanced")
    return out


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    if argv[0] == "--json" and len(argv) == 2:
        try:
            result = decision(argv[1])
        except (OSError, ValueError) as error:
            print(str(error), file=sys.stderr)
            return 1
        print(json.dumps(result, indent=1))
        return 0
    if argv[0] == "--install" and len(argv) == 2:
        os.execvp("windoesnot-winmode", ["windoesnot-winmode", "open-file", argv[1]])
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    path = argv[0]
    if path.startswith("file://"):
        from urllib.parse import unquote, urlparse
        path = unquote(urlparse(path).path)
    # The dialog reads the same decision (windoesnot-run --json) and shows it.
    if shutil.which(APPBRIDGE):
        os.execvp(APPBRIDGE, [APPBRIDGE, path])
    d = decision(path)
    if d["action"] == "windows-mode":
        os.execvp("windoesnot-winmode", ["windoesnot-winmode", "open-file", path])
    print(d.get("reason") or "Windows mode isn't set up on this PC.", file=sys.stderr)
    return 1
