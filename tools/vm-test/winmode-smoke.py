#!/usr/bin/env python3
"""Smoke test Windows mode in an already running, installed test VM."""

import argparse
import json
import re
import shlex
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
VMCTL = ROOT / "tools/vmctl.py"
CLI = "/usr/bin/windoesnot-winmode"
STEPS = ("status", "launch", "close", "relaunch", "idle", "resources", "clipboard", "lifecycle")


class Failure(Exception):
    pass


class Smoke:
    def __init__(self, vm_name, dry_run):
        self.vm_name = vm_name
        self.dry_run = dry_run
        self.user = None
        self.signature = None
        self.rows = []
        self.windows = {}
        self.apps = {}

    def vmctl(self, action, *args, check=True):
        command = [sys.executable, str(VMCTL), "--vm-name", self.vm_name, action, *args]
        if self.dry_run:
            print("$", shlex.join(command))
            return ""
        result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=210)
        output = result.stdout.strip()
        if check and result.returncode:
            raise Failure(f"{shlex.join(command)}: exit {result.returncode}; stdout={output!r}; stderr={result.stderr.strip()!r}")
        return output if check else {"code": result.returncode, "stdout": output, "stderr": result.stderr.strip()}

    def guest(self, *args, check=True):
        return self.vmctl("exec", *args, check=check)

    def shell(self, script, check=True):
        return self.guest("/usr/bin/bash", "-lc", script, check=check)

    def session(self, *args, check=True):
        if self.dry_run:
            user, signature = "<uid-1000-user>", "<first-hypr-signature>"
        else:
            user, signature = self.user, self.signature
        env = ["XDG_RUNTIME_DIR=/run/user/1000", "WAYLAND_DISPLAY=wayland-1",
               "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus",
               f"HYPRLAND_INSTANCE_SIGNATURE={signature}"]
        return self.guest("/usr/bin/runuser", "-u", user, "--", "/usr/bin/env", *env, *args, check=check)

    def detached_cli(self, *args, timeout=210):
        token = uuid.uuid4().hex
        output_path = f"/tmp/winmode-smoke-{token}.out"
        status_path = f"/tmp/winmode-smoke-{token}.status"
        command = shlex.join([CLI, *args])
        inner = f"{command} > {shlex.quote(output_path)} 2>&1; printf '%s' \"$?\" > {shlex.quote(status_path)}"
        launcher = f"/usr/bin/setsid -f /usr/bin/bash -lc {shlex.quote(inner)} </dev/null >/dev/null 2>&1"
        self.session("/usr/bin/bash", "-lc", launcher)
        if self.dry_run:
            self.shell(f"cat {shlex.quote(status_path)} {shlex.quote(output_path)}")
            return ""
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                result = self.shell(f"cat {shlex.quote(status_path)}", check=False)
                if result["code"] == 0:
                    output = self.shell(f"cat {shlex.quote(output_path)}", check=False)
                    if result["stdout"] != "0" or output["code"]:
                        raise Failure(f"Windows mode {args} exited {result['stdout']}: {output['stdout']!r} {output['stderr']!r}")
                    return output["stdout"]
                time.sleep(2)
            raise Failure(f"Windows mode {args} did not finish within {timeout} s")
        finally:
            self.shell(f"rm -f {shlex.quote(status_path)} {shlex.quote(output_path)}", check=False)

    def cli(self, *args, detached=False):
        output = self.detached_cli(*args) if detached else self.session(CLI, *args)
        if self.dry_run:
            return {}
        try:
            value = json.loads(output)
        except ValueError as exc:
            raise Failure(f"Invalid JSON from {args}: {output!r}") from exc
        if not isinstance(value, dict) or value.get("ok") is False or value.get("error"):
            raise Failure(f"Windows mode {args}: {value!r}")
        return value

    def prepare(self):
        passwd = self.guest("/usr/bin/getent", "passwd", "1000")
        signatures = self.guest("/usr/bin/ls", "-1", "/run/user/1000/hypr")
        if self.dry_run:
            return
        fields = passwd.split(":")
        if len(fields) < 3 or fields[2] != "1000" or not fields[0]:
            raise Failure(f"Cannot identify UID 1000: {passwd!r}")
        self.user = fields[0]
        self.signature = next((line for line in signatures.splitlines() if line and not line.startswith(".")), None)
        if not self.signature:
            raise Failure("No Hyprland signature in /run/user/1000/hypr")

    def clients(self):
        output = self.session("/usr/bin/hyprctl", "clients", "-j")
        if self.dry_run:
            return []
        try:
            clients = json.loads(output)
        except ValueError as exc:
            raise Failure(f"Invalid hyprctl clients JSON: {output[:500]!r}") from exc
        if not isinstance(clients, list):
            raise Failure("hyprctl clients did not return a list")
        return clients

    @staticmethod
    def eligible(client, app):
        klass = str(client.get("class") or "")
        title = str(client.get("title") or "").strip()
        expected = str(app.get("wm_class") or "")
        return (bool(re.match(r"^windows\.", klass, re.I) or (expected and klass.lower() == expected.lower()))
                and bool(title) and not re.search(r"Connecting to|FreeRDP:", title, re.I))

    def connection(self):
        output = self.guest("/usr/bin/ss", "-tn")
        return [line for line in output.splitlines() if re.search(r"\bESTAB\b", line) and re.search(r":3389\b", line)]

    def launch(self, app_id, timeout=30):
        baseline = {str(c.get("address")) for c in self.clients()}
        reply = self.cli("launch", app_id, detached=True)
        if self.dry_run:
            self.clients()
            self.connection()
            return {"address": "<window-address>", "title": "<visible-title>"}, {"launch": reply}
        deadline = time.monotonic() + timeout
        last_clients, last_socket = [], []
        while True:
            last_clients = self.clients()
            last_socket = self.connection()
            candidates = [c for c in last_clients if str(c.get("address")) not in baseline
                          and self.eligible(c, self.apps[app_id])]
            if candidates and last_socket:
                return candidates[0], {"launch": reply, "window": candidates[0], "rdp": last_socket}
            if time.monotonic() >= deadline:
                raise Failure(f"No new visible Windows window and established RDP socket for {app_id} within {timeout} s; "
                              f"clients={last_clients!r}; ss={last_socket!r}")
            time.sleep(2)

    def close(self, window):
        address = str(window["address"])
        self.session("/usr/bin/windoesnot-hyprctl", "dispatch", "closewindow", f"address:{address}")
        if self.dry_run:
            self.clients()
            return {"address": address}
        deadline = time.monotonic() + 15
        while True:
            clients = self.clients()
            if all(str(c.get("address")) != address for c in clients):
                return {"closed_address": address, "clients": clients}
            if time.monotonic() >= deadline:
                raise Failure(f"Window {address} still present: {clients!r}")
            time.sleep(1)

    def evidence(self, label):
        if self.dry_run:
            return {}
        found = {}
        commands = {
            "connection_log": f"tail -n 40 {shlex.quote('/home/' + self.user + '/.local/share/windoesnot/winmode/connection.log')}",
            "journal": "journalctl -b --since '-2min' --no-pager | grep -i winmode | tail -n 80",
            "sockets": "ss -tn | grep 3389",
        }
        for key, command in commands.items():
            try:
                found[key] = self.shell(command, check=False)
            except Exception as exc:
                found[key] = {"error": str(exc)}
        guest_path = f"/tmp/winmode-smoke-{label}-{int(time.time())}.png"
        name = Path(guest_path).name
        try:
            self.session("/usr/bin/grim", guest_path)
            found["screenshot"] = self.vmctl("pull", guest_path, name)
        except Exception as exc:
            found["screenshot_error"] = str(exc)
        finally:
            self.shell(f"rm -f {shlex.quote(guest_path)}", check=False)
        return found

    def record(self, name, action, launch_failure=False):
        started = time.monotonic()
        try:
            details = action() or {}
            row = {"step": name, "result": "PASS", "seconds": round(time.monotonic() - started, 2), "evidence": details}
        except Exception as exc:
            row = {"step": name, "result": "FAIL", "seconds": round(time.monotonic() - started, 2),
                   "evidence": {"error": str(exc)}}
            if launch_failure:
                row["evidence"]["diagnostics"] = self.evidence(re.sub(r"[^a-zA-Z0-9_-]", "-", name))
        self.rows.append(row)
        return row["result"] == "PASS"

    def check_status(self):
        status = self.cli("status")
        if self.dry_run:
            self.cli("start", detached=True)
            return {"planned": "start if stopped or paused"}
        if status.get("state") not in ("running", "paused", "stopped", "saved"):
            raise Failure(f"Unexpected state: {status!r}")
        evidence = {"initial": status}
        if status["state"] in ("paused", "stopped", "saved"):
            evidence["start"] = self.cli("start", detached=True)
        return evidence

    def find_apps(self, requested):
        response = self.cli("apps")
        if self.dry_run:
            self.apps.update({name: {"id": name, "wm_class": f"windows.{name}"} for name in requested})
            return list(requested)
        rows = response.get("apps")
        if not isinstance(rows, list):
            raise Failure(f"Invalid apps response: {response!r}")
        selected = []
        for name in requested:
            matches = [app for app in rows if isinstance(app, dict) and
                       (str(app.get("id", "")).lower() == name.lower() or
                        str(app.get("name", "")).lower() == name.lower())]
            if not matches and name.lower() == "calculator":
                matches = [app for app in rows if isinstance(app, dict) and
                           (str(app.get("id", "")).lower() in ("calc", "calculator", "windowscalculator") or
                            str(app.get("name", "")).lower() == "rechner")]
            if len(matches) != 1:
                raise Failure(f"Expected one app named {name!r}; matches={matches!r}")
            self.apps[matches[0]["id"]] = matches[0]
            selected.append(matches[0]["id"])
        return selected

    def check_idle(self):
        if self.windows:
            raise Failure(f"Windows still tracked before idle: {self.windows!r}")
        if self.dry_run:
            print("# wait up to 120 seconds with no windows")
        else:
            remaining = [c for c in self.clients() if re.match(r"^windows\.", str(c.get("class") or ""), re.I)]
            if remaining:
                raise Failure(f"Windows windows remain before idle: {remaining!r}")
            # 60 s idle time, then the pause itself (memory trimming can take
            # 15 s in a nested VM): poll rather than guess one sleep.
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                time.sleep(5)
                if self.cli("status").get("state") in ("paused", "saved"):
                    break
        status = self.cli("status")
        if not self.dry_run and status.get("state") not in ("paused", "saved"):
            raise Failure(f"Expected paused/saved within 120 seconds: {status!r}")
        notepad = next((app_id for app_id, app in self.apps.items() if app.get("name", "").lower() == "notepad" or app_id == "notepad"), "notepad")
        window, launch = self.launch(notepad)
        closed = self.close(window)
        return {"after_idle": status, "wake": launch, "close": closed}

    def check_resources(self):
        before = self.cli("status")
        if self.dry_run:
            self.cli("set", "ram_gb", "<current+1>")
            self.cli("status")
            self.cli("set", "ram_gb", "<current>")
            return {"planned": "set, check memory_pending, restore"}
        original = before.get("ram_gb")
        if not isinstance(original, int) or isinstance(original, bool) or original < 1:
            raise Failure(f"Invalid ram_gb: {original!r}")
        try:
            changed = self.cli("set", "ram_gb", str(original + 1))
            after = self.cli("status")
            if not after.get("memory_pending"):
                raise Failure(f"memory_pending is false after RAM change: {after!r}")
            return {"before": before, "set": changed, "after": after}
        finally:
            self.cli("set", "ram_gb", str(original))

    def wait_state(self, expected, timeout=180):
        deadline = time.monotonic() + timeout
        while True:
            status = self.cli("status")
            if self.dry_run or status.get("state") == expected:
                return status
            if time.monotonic() >= deadline:
                raise Failure(f"Expected {expected} within {timeout} s; last status={status!r}")
            time.sleep(2)

    def stop_notepad(self):
        # Run in the nested Windows guest through its own QGA, via the Linux guest.
        script = ("import sys; sys.path.insert(0, '/usr/lib/windoesnot'); "
                  "from winmode import qga; "
                  "code,out,err=qga.powershell('windoesnot-windows', "
                  "'Stop-Process -Name Notepad -Force -ErrorAction SilentlyContinue', 60); "
                  "print(out); print(err, file=sys.stderr); sys.exit(code)")
        self.guest("/usr/bin/python3", "-c", script)

    def check_clipboard(self):
        app_id = next(app_id for app_id, app in self.apps.items()
                      if app_id.lower() == "notepad" or app.get("name", "").lower() == "notepad")
        window, opened = self.launch(app_id, timeout=180)
        token = f"WDNSMOKE{int(time.time())}ABCD1234"
        try:
            self.session("/usr/bin/wl-copy", "--", token)
            self.session("/usr/bin/windoesnot-hyprctl", "dispatch", "focuswindow",
                         f"address:{window['address']}")
            self.vmctl("hmp", "sendkey ctrl-v")
            if not self.dry_run:
                time.sleep(2)
            self.vmctl("hmp", "sendkey ctrl-a")
            self.vmctl("hmp", "sendkey ctrl-c")
            if not self.dry_run:
                time.sleep(2)
            copied = self.session("/usr/bin/wl-paste", "--no-newline")
            if not self.dry_run and copied != token:
                raise Failure(f"Clipboard round trip mismatch: expected {token!r}, got {copied!r}")
            return {"launch": opened, "text": token, "copied": copied}
        finally:
            self.stop_notepad()

    def check_lifecycle(self):
        app_id = next(app_id for app_id, app in self.apps.items()
                      if app_id.lower() == "notepad" or app.get("name", "").lower() == "notepad")
        events = []
        for action, expected in (("pause", "paused"), ("save", "saved"),
                                 ("shutdown", "stopped"), ("start", "running")):
            started = time.monotonic()
            reply = self.cli(action, detached=action in ("shutdown", "start"))
            status = self.wait_state(expected)
            events.append({"action": action, "state": status, "reply": reply,
                           "seconds": round(time.monotonic() - started, 2)})
            if action in ("pause", "save"):
                started = time.monotonic()
                window, opened = self.launch(app_id, timeout=180)
                events.append({"action": "launch", "after": action, "window": opened,
                               "seconds": round(time.monotonic() - started, 2)})
                self.close(window)
        started = time.monotonic()
        window, opened = self.launch(app_id, timeout=180)
        events.append({"action": "launch", "after": "start", "window": opened,
                       "seconds": round(time.monotonic() - started, 2)})
        self.close(window)
        return {"events": events}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm-name", required=True, help="Existing installed VM name")
    parser.add_argument("--only", choices=STEPS, help="Run this step and its prerequisites")
    parser.add_argument("--apps", nargs="+", default=["notepad", "calculator", "paint"], help="App IDs or names")
    parser.add_argument("--dry-run", action="store_true", help="Print guest commands without connecting to a VM")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.vm_name):
        parser.error("Invalid VM name")
    smoke = Smoke(args.vm_name, args.dry_run)
    try:
        smoke.prepare()
        dependencies = {
            "status": ("status",), "launch": ("status", "launch"),
            "close": ("status", "launch", "close"),
            "relaunch": ("status", "launch", "close", "relaunch"),
            "idle": ("status", "launch", "close", "idle"),
            "resources": ("status", "resources"),
            "clipboard": ("status", "clipboard"),
            "lifecycle": ("status", "lifecycle"),
        }
        required = dependencies[args.only] if args.only else STEPS
        if not smoke.record("status", smoke.check_status):
            raise Failure("Status precondition failed")
        if any(step in required for step in ("launch", "close", "relaunch", "idle")):
            selected = smoke.find_apps(args.apps)
            if "idle" in required and "notepad" not in smoke.apps:
                smoke.find_apps(["notepad"])
            for app_id in selected:
                if "launch" in required:
                    def first(app_id=app_id):
                        window, evidence = smoke.launch(app_id)
                        smoke.windows[app_id] = window
                        return evidence
                    if not smoke.record(f"launch:{app_id}", first, launch_failure=True):
                        continue
                if "close" in required:
                    if app_id not in smoke.windows:
                        smoke.record(f"close:{app_id}", lambda: (_ for _ in ()).throw(Failure("No launched window")))
                        continue
                    if not smoke.record(f"close:{app_id}", lambda app_id=app_id: smoke.close(smoke.windows[app_id])):
                        continue
                    del smoke.windows[app_id]
                if "relaunch" in required:
                    def second(app_id=app_id):
                        window, evidence = smoke.launch(app_id)
                        smoke.windows[app_id] = window
                        return evidence
                    if smoke.record(f"relaunch:{app_id}", second, launch_failure=True):
                        if smoke.record(f"close-again:{app_id}", lambda app_id=app_id: smoke.close(smoke.windows[app_id])):
                            del smoke.windows[app_id]
        if "idle" in required:
            smoke.record("idle", smoke.check_idle, launch_failure=True)
        if "resources" in required:
            smoke.record("resources", smoke.check_resources)
        if "clipboard" in required or "lifecycle" in required:
            smoke.find_apps(["notepad"])
        if "clipboard" in required:
            smoke.record("clipboard", smoke.check_clipboard, launch_failure=True)
        if "lifecycle" in required:
            smoke.record("lifecycle", smoke.check_lifecycle, launch_failure=True)
    except Exception as exc:
        smoke.rows.append({"step": "setup", "result": "FAIL", "seconds": 0, "evidence": {"error": str(exc)}})
    print(f"{'STEP':30} {'RESULT':6} {'SECONDS':>8}")
    for row in smoke.rows:
        print(f"{row['step'][:30]:30} {row['result']:6} {row['seconds']:8.2f}")
        if row["result"] == "FAIL":
            print("  ", row["evidence"].get("error", ""))
    if not args.dry_run:
        destination = ROOT / "vm" / args.vm_name / f"winmode-smoke-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps({"vm": args.vm_name, "steps": smoke.rows}, indent=2, ensure_ascii=False) + "\n")
        print(destination)
    return 0 if smoke.rows and all(row["result"] == "PASS" for row in smoke.rows) else 1


if __name__ == "__main__":
    sys.exit(main())
