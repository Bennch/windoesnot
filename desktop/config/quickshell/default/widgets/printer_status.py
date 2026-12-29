#!/usr/bin/env python3
"""Print queue for the taskbar printer panel.

  printer_status.py watch       one JSON line whenever printers or jobs change
  printer_status.py cancel ID   cancel a print job (CUPS lets the owner do it)

Reads CUPS through pycups, which comes with system-config-printer (the
"Printer Settings" app the panel opens). Without it, or while cupsd is not
running, there is nothing to show: no job can be waiting then. cupsd is only
asked while it runs, so a socket-activated cupsd is not kept awake.
"""
import getpass
import json
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

POLL = 2.0        # seconds between looks while cupsd runs
IDLE_POLL = 4.0   # seconds between checks for cupsd (and pycups) otherwise

PRINTER_STATES = {3: "idle", 4: "printing", 5: "stopped"}
JOB_STATES = {3: "pending", 4: "held", 5: "processing", 6: "stopped",
              7: "canceled", 8: "aborted", 9: "completed"}
JOB_ATTRIBUTES = ["job-id", "job-name", "job-state", "job-printer-uri",
                  "job-originating-user-name", "job-k-octets",
                  "time-at-creation", "job-media-sheets-completed",
                  "job-printer-state-message"]
# printer-state-reasons that only say "all is well" or are noise in a list
QUIET_REASONS = {"none", "other", "cups-waiting-for-job-completed",
                 "cups-missing-filter-warning"}
STUCK_AFTER = 10.0               # seconds of "connecting" before looking elsewhere
RETRY_AFTER = (15.0, 30.0, 60.0)  # then this often, while the job still waits


def load_cups():
    try:
        import cups
        return cups
    except ImportError:
        return None


def cupsd_running():
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() == "cupsd":
                    return True
        except OSError:
            pass
    return False


def reasons(attrs):
    out = []
    for r in attrs.get("printer-state-reasons") or []:
        base = r.rsplit("-", 1)[0] if r.endswith(("-report", "-warning", "-error")) else r
        if base not in QUIET_REASONS:
            out.append(r)
    return out


def snapshot(conn):
    printers = conn.getPrinters()
    try:
        default = conn.getDefault()
    except Exception:
        default = None
    # CUPS keeps a job's title and owner private (JobPrivateValues) unless the
    # request names its user, which my_jobs does: the user's own jobs come
    # with them, everyone else's without.
    jobs = conn.getJobs(which_jobs="not-completed", requested_attributes=JOB_ATTRIBUTES)
    mine = conn.getJobs(which_jobs="not-completed", my_jobs=True, requested_attributes=JOB_ATTRIBUTES)
    me = getpass.getuser()
    by_printer = {}
    for job_id, a in jobs.items():
        own = mine.get(job_id)
        if own:
            a = dict(a, **own)
        name = (a.get("job-printer-uri") or "").rsplit("/", 1)[-1]
        by_printer.setdefault(name, []).append({
            "id": int(a.get("job-id", job_id)),
            "title": a.get("job-name") or "",
            "state": JOB_STATES.get(a.get("job-state"), "pending"),
            "user": a.get("job-originating-user-name") or "",
            "mine": own is not None or (a.get("job-originating-user-name") or "") == me,
            "kb": a.get("job-k-octets") or 0,
            "created": a.get("time-at-creation") or 0,
            "sheets": a.get("job-media-sheets-completed") or 0,
        })
    result = []
    for name in set(printers) | set(by_printer):
        a = printers.get(name, {})
        queue = sorted(by_printer.get(name, []), key=lambda j: (j["created"], j["id"]))
        result.append({
            "name": name,
            "info": a.get("printer-info") or name,
            "state": PRINTER_STATES.get(a.get("printer-state"), "idle"),
            "accepting": bool(a.get("printer-is-accepting-jobs", True)),
            "message": a.get("printer-state-message") or "",
            "reasons": reasons(a),
            "default": name == default,
            "jobs": queue,
        })
    # Printers with work first (oldest job first), then the default, then by name.
    result.sort(key=lambda p: (not p["jobs"], p["jobs"][0]["created"] if p["jobs"] else 0,
                               not p["default"], p["info"].lower()))
    return {"available": True, "printers": result,
            "jobs": sum(len(p["jobs"]) for p in result)}


def saved_names_path():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "windoesnot", "printer-names.json")


def saved_names():
    try:
        with open(saved_names_path()) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_name(queue, host):
    data = saved_names()
    data[queue] = host
    path = saved_names_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)


def addresses(host):
    try:
        found = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return list(dict.fromkeys(item[4][0] for item in found))


def neighbours():
    """IPv4 addresses this PC has recently talked to on its networks."""
    try:
        with open("/proc/net/arp") as f:
            rows = [line.split() for line in f.readlines()[1:]]
    except OSError:
        return []
    return [r[0] for r in rows if len(r) > 3 and r[3] != "00:00:00:00:00:00"]


def owns_name(address, host, timeout=1.0):
    """Asks the device itself, by unicast mDNS, whether host is its name."""
    try:
        name = b"".join(bytes([len(p)]) + p for p in (part.encode("idna") for part in host.split("."))) + b"\0"
        query = struct.pack(">6H", 0x5744, 0, 1, 0, 0, 0) + name + struct.pack(">2H", 1, 1)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.connect((address, 5353))
            s.send(query)
            reply = s.recv(4096)
        answers = struct.unpack(">H", reply[6:8])[0]
    except (OSError, UnicodeError, ValueError, struct.error):
        return False
    # An answer to our A query that carries the address it came from.
    return answers > 0 and host.split(".")[0].lower().encode() in reply.lower() and socket.inet_aton(address) in reply


def device_is_free(uri):
    """The printer answers and holds no job, so nothing of ours is in it."""
    try:
        result = subprocess.run(["ipptool", "-tv", "-T", "5", uri, "get-printer-attributes.test"],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return re.search(r"queued-job-count \(integer\) = 0\s*$", result.stdout, re.M) is not None


def find_printer(host):
    """(address, name to use) of the printer called host.local, or None."""
    short = host[:-len(".local")]
    names = (host, short + ".lan", short)
    resolved = {n: addresses(n) for n in names}
    candidates = dict.fromkeys([a for n in names for a in resolved[n]] + neighbours())
    for address in candidates:
        if owns_name(address, host):
            # A name outlives a new DHCP lease, an address does not.
            return address, next((n for n in names if resolved[n] == [address]), address)
    return None


def still_waiting(conn, queue, uri):
    """Re-read just before the change: connecting, same address, no page out."""
    attrs = conn.getPrinterAttributes(queue)
    if attrs.get("device-uri") != uri:
        return False
    if not any(r.startswith("connecting-to-device") for r in attrs.get("printer-state-reasons") or []):
        return False
    jobs = conn.getJobs(which_jobs="not-completed", requested_attributes=["job-id", "job-state", "job-printer-uri",
                                                                         "job-media-sheets-completed"])
    active = [a for a in jobs.values() if a.get("job-state") == 5
              and (a.get("job-printer-uri") or "").rsplit("/", 1)[-1] == queue]
    return bool(active) and not any(a.get("job-media-sheets-completed") for a in active)


def printer_name(queue, uri):
    """The .local name behind a queue's address, or None if it is not ours to fix."""
    parts = urlsplit(uri)
    if parts.scheme not in ("ipp", "ipps") or not parts.hostname:
        return None
    if parts.hostname.endswith(".local"):
        return parts.hostname
    # Only if the queue still points at that printer (its name under another domain);
    # a queue moved to another device must never be sent back.
    saved = saved_names().get(queue)
    if saved and saved.split(".")[0].lower() == parts.hostname.split(".")[0].lower():
        return saved
    return None


def recover(cups, queue, uri):
    host = printer_name(queue, uri)
    if not host:
        return False
    found = find_printer(host)
    if not found:
        return False
    address, name = found
    parts = urlsplit(uri)
    port = ":%d" % parts.port if parts.port else ""
    new = parts._replace(netloc=name + port).geturl()
    if new.lower() == uri.lower():
        return False  # the name resolves again: CUPS finds it by itself
    if not device_is_free(parts._replace(netloc=address + port).geturl()):
        return False
    if not still_waiting(cups.Connection(), queue, uri):
        return False
    save_name(queue, host)
    # Changing the address makes CUPS stop the waiting connection and start the
    # same job again; there is still exactly one copy of it.
    result = subprocess.run(["lpadmin", "-p", queue, "-v", new], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=20)
    print(f"printer status: {queue} now at {new} ({result.returncode}) {result.stderr.strip()}", file=sys.stderr, flush=True)
    return result.returncode == 0


class Recovery:
    """Watches the snapshots for a job stuck connecting; looks in a thread."""

    def __init__(self, cups, attempt=recover, clock=time.monotonic):
        self.cups = cups
        self.attempt = attempt
        self.clock = clock
        self.stuck = {}   # queue -> [next attempt, attempts so far]
        self.thread = None

    def look(self, conn, state):
        now = self.clock()
        waiting = {p["name"] for p in state["printers"]
                   if any(r.startswith("connecting-to-device") for r in p["reasons"])
                   and any(j["mine"] and j["state"] == "processing" and not j["sheets"] for j in p["jobs"])}
        self.stuck = {q: v for q, v in self.stuck.items() if q in waiting}
        for queue in waiting:
            entry = self.stuck.setdefault(queue, [now + STUCK_AFTER, 0])
            if now < entry[0] or (self.thread and self.thread.is_alive()):
                continue
            entry[0] = now + RETRY_AFTER[min(entry[1], len(RETRY_AFTER) - 1)]
            entry[1] += 1
            uri = conn.getPrinters().get(queue, {}).get("device-uri") or ""
            self.thread = threading.Thread(target=self.run, args=(queue, uri), daemon=True)
            self.thread.start()

    def run(self, queue, uri):
        try:
            self.attempt(self.cups, queue, uri)
        except Exception as error:
            print(f"printer status: {queue}: {error}", file=sys.stderr, flush=True)


def emit(state, last):
    line = json.dumps(state, sort_keys=True)
    if line != last:
        print(line, flush=True)
    return line


def watch():
    cups = None
    conn = None
    last = None
    recovery = None
    while True:
        if cups is None:
            cups = load_cups()
        if cups is None or not cupsd_running():
            conn = None
            last = emit({"available": cups is not None, "printers": [], "jobs": 0}, last)
            time.sleep(IDLE_POLL)
            continue
        try:
            if conn is None:
                conn = cups.Connection()
            state = snapshot(conn)
            last = emit(state, last)
            recovery = recovery or Recovery(cups)
            recovery.look(conn, state)
        except (RuntimeError, cups.IPPError, cups.HTTPError) as error:
            print(f"printer status: {error}", file=sys.stderr, flush=True)
            conn = None
            time.sleep(IDLE_POLL)
            continue
        time.sleep(POLL)


def cancel(job_id):
    cups = load_cups()
    if cups is None:
        print("pycups is not installed", file=sys.stderr)
        return 1
    try:
        cups.Connection().cancelJob(int(job_id))
    except (RuntimeError, cups.IPPError, cups.HTTPError) as error:
        print(f"cancel {job_id}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "cancel":
        sys.exit(cancel(sys.argv[2]))
    if len(sys.argv) == 2 and sys.argv[1] == "watch":
        try:
            watch()
        except (KeyboardInterrupt, BrokenPipeError):
            pass
        sys.exit(0)
    print(__doc__, file=sys.stderr)
    sys.exit(2)
