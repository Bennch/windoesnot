# Port from Wild OS 36397e8 (GPLv3); WinDoesNot names and paths adapted.
"""The QEMU guest agent in Windows (channel org.qemu.guest_agent.0).

It runs as SYSTEM in session 0: right for the clock, passwords, installs
and checks. Anything that needs the person's own session goes through
windoesnot-guest instead (guestlink.py).
"""

import base64
import time

from . import virsh


def ping(domain, timeout=3):
    try:
        virsh.agent_command(domain, {"execute": "guest-ping"}, timeout=timeout)
        return True
    except (virsh.VirshError, ValueError):
        return False


def wait(domain, seconds, stopped=None):
    """Wait for the guest agent, ending early if the guest stopped again."""
    now = time.monotonic()
    deadline, next_check = now + seconds, now + 2
    while time.monotonic() < deadline:
        if ping(domain, 2):
            return True
        if stopped and time.monotonic() >= next_check:
            if stopped():
                return False
            next_check = time.monotonic() + 2
        time.sleep(0.25)
    return False


def set_time(domain):
    """A paused or restored guest's clock is behind by however long it was
    stopped (brief 5.6)."""
    virsh.agent_command(domain, {"execute": "guest-set-time", "arguments": {"time": time.time_ns()}}, timeout=10)


def set_password(domain, account, password):
    virsh.agent_command(domain, {"execute": "guest-set-user-password", "arguments": {
        "username": account, "password": base64.b64encode(password.encode()).decode(), "crypted": False}}, timeout=20)


def run(domain, path, args, timeout=60):
    """Runs a program, waits for it, returns (exit code, stdout, stderr)."""
    r = virsh.agent_command(domain, {"execute": "guest-exec", "arguments": {
        "path": path, "arg": list(args), "capture-output": True}}, timeout=30)
    pid = r["return"]["pid"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        s = virsh.agent_command(domain, {"execute": "guest-exec-status", "arguments": {"pid": pid}}, timeout=10)["return"]
        if s.get("exited"):
            out = base64.b64decode(s.get("out-data", "")).decode("utf-8", "replace")
            err = base64.b64decode(s.get("err-data", "")).decode("utf-8", "replace")
            return s.get("exitcode", 1), out, err
        time.sleep(0.25)
    raise TimeoutError(f"{path} still running after {timeout} s")


def powershell(domain, script, timeout=60):
    script = "$ProgressPreference = 'SilentlyContinue'; " + script
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    return run(domain, r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
               ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc], timeout)


class ReadFailed(RuntimeError):
    pass


def read_small_file(domain, guest_path, most=64 * 1024):
    """Read a small file through the guest agent without starting PowerShell."""
    try:
        handle = virsh.agent_command(domain, {"execute": "guest-file-open",
                                               "arguments": {"path": guest_path, "mode": "rb"}})["return"]
    except virsh.VirshError as e:
        if "failed to open file" in str(e):
            return None
        raise ReadFailed(str(e)) from None
    except (ValueError, KeyError) as e:
        raise ReadFailed(str(e)) from None
    try:
        result = virsh.agent_command(domain, {"execute": "guest-file-read",
                                               "arguments": {"handle": handle, "count": most}})["return"]
        return base64.b64decode(result.get("buf-b64", ""))
    except (virsh.VirshError, ValueError, KeyError, TypeError) as e:
        raise ReadFailed(str(e)) from None
    finally:
        try:
            virsh.agent_command(domain, {"execute": "guest-file-close", "arguments": {"handle": handle}})
        except (virsh.VirshError, ValueError):
            pass


def write_file(domain, guest_path, data, chunk=48 * 1024):
    h = virsh.agent_command(domain, {"execute": "guest-file-open", "arguments": {"path": guest_path, "mode": "wb"}})["return"]
    try:
        for i in range(0, len(data), chunk):
            virsh.agent_command(domain, {"execute": "guest-file-write", "arguments": {
                "handle": h, "buf-b64": base64.b64encode(data[i:i + chunk]).decode()}}, timeout=30)
    finally:
        virsh.agent_command(domain, {"execute": "guest-file-close", "arguments": {"handle": h}})


def read_file(domain, guest_path, limit=64 * 1024 * 1024):
    """Read an installed executable for its imports, with a firm memory cap."""
    h = virsh.agent_command(domain, {"execute": "guest-file-open", "arguments": {"path": guest_path, "mode": "rb"}})["return"]
    data = bytearray()
    try:
        while True:
            part = virsh.agent_command(domain, {"execute": "guest-file-read", "arguments": {
                "handle": h, "count": 256 * 1024}}, timeout=30)["return"]
            data.extend(base64.b64decode(part.get("buf-b64", "")))
            if len(data) > limit:
                raise ValueError("executable exceeds runtime scan limit")
            if part.get("eof"):
                return bytes(data)
    finally:
        virsh.agent_command(domain, {"execute": "guest-file-close", "arguments": {"handle": h}})
