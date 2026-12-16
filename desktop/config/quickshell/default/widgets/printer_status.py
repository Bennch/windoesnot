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
import sys
import time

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


def emit(state, last):
    line = json.dumps(state, sort_keys=True)
    if line != last:
        print(line, flush=True)
    return line


def watch():
    cups = None
    conn = None
    last = None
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
            last = emit(snapshot(conn), last)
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
