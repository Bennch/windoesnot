#!/usr/bin/env python3
"""Sound effects (the WinDoesNot audio app, an Easy Effects fork) for the volume panel and the media bar.

Prints one JSON object. Subcommands:
  status                 installed / running / presets of both pipelines / loaded presets / whether effects start at login
  enable                 starts the service without a window and remembers it (the shell starts it again at the next login)
  disable                quits the service and forgets it
  autostart              starts the service only if the user turned the effects on (called by the shell at startup)
  load <name> [output|input]   loads a preset the service knows (the name must exist as a preset file)

The service is Easy Effects' own: its command line only works while it runs (a client without a service waits forever),
so every call to it has a timeout and is only made when the process exists. Standard library only.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

APP = "easyeffects"
PIPELINES = ("output", "input")


def config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def data_dirs():
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    system = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [home] + [Path(p) for p in system if p]


def marker():
    return config_home() / "windoesnot" / "audio-effects-enabled"


def presets(pipeline):
    """Names of the preset files of one pipeline (user folder and system folders), sorted, without duplicates."""
    names = set()
    for base in data_dirs():
        folder = base / APP / pipeline
        try:
            names.update(p.stem for p in folder.glob("*.json") if p.is_file())
        except OSError:
            pass
    return sorted(names, key=str.casefold)


def running():
    """True when this user has a process whose name is exactly easyeffects (no command-line matching)."""
    uid = os.getuid()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() == APP and entry.stat().st_uid == uid:
                return True
        except OSError:
            continue
    return False


def pids():
    """Process ids of this user's easyeffects processes."""
    uid = os.getuid()
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() == APP and entry.stat().st_uid == uid:
                found.append(int(entry.name))
        except OSError:
            continue
    return found


def ready():
    """True when the service answers on its socket. The app's command line must only be used then: started without a
    service, "easyeffects -a ..." becomes a whole new instance and pops up its window (once per call)."""
    path = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "EasyEffectsServer"
    if not path.exists():
        return False
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(0.5)
    try:
        probe.connect(str(path))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def call(*args, timeout=4):
    """Runs the app's command line against a running service; (exit code, stdout). Never raises, never blocks longer than timeout."""
    exe = shutil.which(APP)
    if not exe or not ready():
        return 1, ""
    try:
        done = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout.strip()
    except (subprocess.TimeoutExpired, OSError):
        return 1, ""


def start_service():
    exe = shutil.which(APP)
    if not exe:
        return False
    if running():
        return True
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    subprocess.Popen([exe, "--service-mode", "--hide-window"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=env)
    for _ in range(40):          # up to 8 s until the process exists
        if running():
            break
        time.sleep(0.2)
    else:
        return False
    for _ in range(40):          # up to 8 s until it listens on its socket, so what follows can talk to it
        if ready():
            break
        time.sleep(0.2)
    return True


def status():
    exe = bool(shutil.which(APP))
    is_running = exe and running()
    result = {"installed": exe, "running": is_running, "enabled": marker().is_file(),
              "presets": {p: presets(p) for p in PIPELINES}, "current": {"output": "", "input": ""}}
    if is_running:
        for pipeline in PIPELINES:
            code, out = call("-a", pipeline, timeout=2)
            name = out.splitlines()[0].strip() if code == 0 and out else ""
            result["current"][pipeline] = name if name in result["presets"][pipeline] else ""
    return result


def enable():
    if not shutil.which(APP):
        return {"ok": False, "error": "not-installed"}
    if not start_service():
        return {"ok": False, "error": "start-failed"}
    marker().parent.mkdir(parents=True, exist_ok=True)
    marker().write_text("1\n")
    return {"ok": True}


def disable():
    try:
        marker().unlink()
    except FileNotFoundError:
        pass
    if running():
        call("--quit", timeout=6)
        for _ in range(25):      # up to 5 s until it is really gone: a status read right after must not still say "running"
            if not running():
                break
            time.sleep(0.2)
        for pid in pids():       # still there (hung on exit): end it
            try:
                os.kill(pid, 15)
            except OSError:
                pass
        for _ in range(15):
            if not running():
                break
            time.sleep(0.2)
    return {"ok": not running()}


def autostart():
    if marker().is_file() and shutil.which(APP) and not running():
        return {"ok": start_service(), "started": True}
    return {"ok": True, "started": False}


def load(name, pipeline="output"):
    if pipeline not in PIPELINES or name not in presets(pipeline):
        return {"ok": False, "error": "unknown-preset"}
    if not running():
        return {"ok": False, "error": "not-running"}
    code, _ = call("-l", name, timeout=8)
    return {"ok": code == 0}


def main(argv):
    command = argv[1] if len(argv) > 1 else "status"
    if command == "status":
        out = status()
    elif command == "enable":
        out = enable()
    elif command == "disable":
        out = disable()
    elif command == "autostart":
        out = autostart()
    elif command == "load" and len(argv) >= 3:
        out = load(argv[2], argv[3] if len(argv) > 3 else "output")
    else:
        out = {"ok": False, "error": "usage"}
    print(json.dumps(out))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
