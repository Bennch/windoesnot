# Port from Wild OS 36397e8 (GPLv3); WinDoesNot names and paths adapted.
"""FreeRDP 3 SDL connection for a single Windows RemoteApp session.

The first app opens the connection; the guest helper starts later apps in that
session. SDL has no Wild OS loading-window or per-window D-Bus API, so later
windows cannot receive individual app_ids from this adapter.
"""

import base64
import json
import os
import signal
import shutil
import subprocess

from gi.repository import Gio, GLib

from . import config

NATIVE_CLIENT = "sdl-freerdp3"
GUEST_EXE = r"C:\Program Files\WinDoesNot\windoesnot-guest.exe"
RAIL_LOG_FILTERS = "com.freerdp.channels.rail.client:DEBUG,com.freerdp.client.sdl.rail:DEBUG"
AUTH_FAILED = ("LOGON_FAILURE", "AUTHENTICATION_FAILED", "ERRCONNECT_LOGON_FAILURE", "STATUS_LOGON_FAILURE",
               "ERRCONNECT_PASSWORD")


def start_argument(path, args, cwd=None):
    msg = {"path": path, "args": list(args)}
    if cwd:
        msg["cwd"] = cwd
    if path:
        # A connection that reconnects by itself sends its first program
        # again; windoesnot-guest starts each "once" a single time, so an app
        # closed long ago doesn't open again after a pause.
        msg["once"] = os.urandom(8).hex()
    return base64.b64encode(json.dumps(msg, separators=(",", ":")).encode()).decode()


def plain(text):
    """Text that can only ever be one FreeRDP argument: one per line on
    standard input, so a line break in a file name would start a new one
    (/drive:all, say), and /app splits on commas."""
    return "".join(" " if ch < " " or ch in ",\x7f" else ch for ch in str(text))


def display_scale():
    """SDL creates native Wayland surfaces; leave compositor scaling to Hyprland."""
    return 1.0


def scale_arguments(scale):
    """Windows' scale for the session (any whole percentage FreeRDP takes,
    100 to 500), and the nearest of the three device scales RDP has."""
    device = 180 if scale >= 1.6 else 140 if scale >= 1.2 else 100
    return [f"/scale-desktop:{round(scale * 100)}", f"/scale-device:{device}"]


def arguments(host, port, account, domain, name, path, args, cwd=None, drive=None,
              app_id="windows.app", clipboard=False, printers=False):
    """FreeRDP's arguments, without the password, which goes after them on
    standard input. Every argument goes on standard input (/args-from:stdin),
    so nothing secret is on a command line. The path and arguments travel
    base64 encoded, so only the name, account and domain need cleaning."""
    app = f"program:{GUEST_EXE},name:{plain(name)},cmd:--start {start_argument(path, args, cwd)}"
    out = [f"/v:{host}:{port}", f"/u:{plain(account)}"]
    if domain:
        out.append(f"/d:{plain(domain)}")
    out += [
        # The guest's certificate is self-signed and only reached on the
        # isolated network: trust it the first time, refuse it if it changes.
        "/cert:tofu",
        "/sec:nla",
        # Kerberos cannot work without a domain controller; trying it first
        # costs time and logs errors (phase 1).
        "/auth-pkg-list:!kerberos",
        f"/app:{app}",
        *(["+clipboard"] if clipboard else ["-clipboard"]),
        "/sound:sys:pulse",
        "+auto-reconnect",
        *drive_arguments(drive),
        *(["/printer"] if printers else []),
        f"/wm-class:{safe_class(app_id)}",
        *connection_dialog_arguments(),
        *scale_arguments(display_scale()),
        "/log-level:WARN",
        # Only the RemoteApp channel talks at debug level: Connection.rail()
        # reads from it whether Windows is answering (see there).
        f"/log-filters:{RAIL_LOG_FILTERS}",
    ]
    return out


# Whether the installed client can leave out its own "Connecting to ..."
# window (+/-sdl-connection-dialog, FreeRDP 3.33): None until asked.
_connection_dialog_option = None


def connection_dialog_arguments(client=NATIVE_CLIENT):
    """FreeRDP's own connection window (a "Connecting to" box before every
    app) is not shown: the agent has its own starting card. Older clients
    don't know the option and would refuse to connect with it, so their
    help is asked first, once."""
    global _connection_dialog_option
    if _connection_dialog_option is None:
        try:
            out = subprocess.run([client, "--help"], capture_output=True, text=True, timeout=10,
                                 env=dict(os.environ, WLOG_LEVEL="OFF"))
            _connection_dialog_option = "sdl-connection-dialog" in (out.stdout + out.stderr)
        except (OSError, subprocess.SubprocessError):
            _connection_dialog_option = False
    return ["-sdl-connection-dialog"] if _connection_dialog_option else []


def safe_class(value):
    """Only a stable Wayland app_id, never an extra FreeRDP option."""
    import re
    name = re.sub(r"[^a-z0-9.-]", "-", str(value).lower()).strip(".-")[:80]
    return name if name.startswith("windows.") else "windows.app"


def prepare_arguments(host, port, account, domain, drive=None):
    """A connection that only signs in (windoesnot-rdp's --prepare-session): the
    session starts, then is left disconnected for the first app to take
    over. It asks Windows for no app, and never reconnects on its own, so it
    cannot take the session back from the connection that opens an app."""
    out = arguments(host, port, account, domain, "Windows mode", GUEST_EXE, [], drive=drive)
    return [a for a in out if a != "+auto-reconnect"]


def resume_arguments(host, port, account, domain, drive=None):
    """A connection that brings back the windows already open in Windows'
    session, after a save to disk or a lost connection: Remote Desktop
    shows every window of the session it reconnects to. It asks for no
    app (windoesnot-guest's --start with nothing to start ends at once), so a
    reconnect later on starts nothing again either."""
    return arguments(host, port, account, domain, "Windows mode", "", [], drive=drive)


def drive_arguments(drive):
    """The shared folders, as the redirected drive windoesnot-guest maps to Z:."""
    return [f"/drive:windoesnot,{drive}"] if drive else []


def desktop_arguments(host, port, account, domain, drive=None, title="Windows desktop", clipboard=False, printers=False):
    """The whole Windows desktop in a window of its own, for Settings'
    Windows desktop button. It takes the one session over, so the app
    windows go into it until it closes."""
    out = [f"/v:{host}:{port}", f"/u:{plain(account)}"]
    if domain:
        out.append(f"/d:{plain(domain)}")
    return out + [
        "/cert:tofu",
        "/sec:nla",
        "/auth-pkg-list:!kerberos",
        f"/title:{plain(title)}",
        "/dynamic-resolution",
        *drive_arguments(drive),
        *(["+clipboard"] if clipboard else ["-clipboard"]),
        *(["/printer"] if printers else []),
        "/wm-class:windows.desktop",
        "/sound:sys:pulse",
        *scale_arguments(display_scale()),
        "/log-level:WARN",
    ]


def certificate_path(host, port, config_home=None):
    """Where FreeRDP keeps the certificate /cert:tofu trusted for a host."""
    base = config_home or os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "freerdp", "server", f"{str(host).lower()}_{int(port)}.pem")


def forget_certificate(host, port, config_home=None):
    """A new Windows (set up again, or removed) has a certificate of its
    own, and FreeRDP refuses a host whose certificate changed, so every
    connection to it would fail. Forgetting the old one lets the next
    connection trust the new one, as on the first."""
    try:
        os.remove(certificate_path(host, port, config_home))
        return True
    except OSError:
        return False


class Connection:
    """One windoesnot-rdp process: the RemoteApp connection, or with desktop
    the whole Windows desktop in one window. on_change(open) runs when it
    opens or ends; on_auth_failed runs when Windows refused the password.

    For apps, windoesnot-rdp can start before Windows is awake (spawn()), with
    the app's window already on screen, and take the connection's arguments
    when they are known (start()). Until then the connection does not count
    as open."""

    # Where windoesnot-rdp is; tests point it elsewhere.
    native_client = NATIVE_CLIENT

    def __init__(self, on_change, on_auth_failed, log_path, desktop=False):
        self.proc = None
        self.on_change = on_change
        self.on_auth_failed = on_auth_failed
        self.log_path = log_path
        self.started = None
        self.desktop = desktop
        self.waiting = False

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    @property
    def open(self):
        return self.running and not self.waiting

    def _popen(self, cmd, env):
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        # The connection before this one is kept beside it: when a launch
        # fails, the client that ended is usually the one that says why.
        if os.path.exists(self.log_path):
            os.replace(self.log_path, self.log_path + ".1")
        log = open(self.log_path, "wb")
        # The client's log, written to a file, reaches it in 4 KiB blocks:
        # Agent.watch_rail then saw Windows' hello 15 to 45 s late. Line by
        # line instead (stdbuf execs the client, the pid stays the same).
        if shutil.which("stdbuf"):
            cmd = ["stdbuf", "-oL", "-eL"] + list(cmd)
        # SDL ends the client when its last window is closed (the close
        # button of Hyprland's bar, the taskbar, a shortcut), before Windows
        # has acted on the close the client sends: the app stayed open in
        # Windows, out of sight, and the next connection to that session
        # showed nothing. Without that, Windows closes the app and ends the
        # connection itself once no app is left.
        env = dict(os.environ if env is None else env, SDL_QUIT_ON_LAST_WINDOW_CLOSE="0")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, env=env,
                                     start_new_session=True)
        log.close()
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, self.proc.pid, self._ended, self.proc)

    def spawn(self, app_id="", title="", icon="", reason="", program="", env=None):
        """SDL cannot show a loading window before credentials are known."""
        # SDL FreeRDP has no loading-window protocol. The real connection
        # starts after Wake supplies credentials and a program.
        return False

    def abandon(self):
        """The launch that spawned the client failed before it connected:
        its input closes with nothing on it, and it closes its window and
        ends."""
        if self.waiting and self.proc is not None:
            self.waiting = False
            try:
                self.proc.stdin.close()
            except OSError:
                pass

    def start(self, args, password, env=None):
        if not (self.waiting and self.running):
            self.waiting = False
            self._popen([self.native_client, "/args-from:stdin"], env)
        self.waiting = False
        self.proc.stdin.write(("\n".join(args + [f"/p:{password}"]) + "\n").encode())
        self.proc.stdin.close()
        self.started = GLib.get_monotonic_time()
        self.on_change(True)

    def rail(self):
        """How far the RemoteApp conversation has got, from the client's log:
        (the server said hello, the client has asked for its program). A
        connection to a session Windows has just taken over sometimes gets
        the hello and then nothing: the client waits for the server's
        desktop notice before it asks for the program or shows a window,
        and that notice never comes. The two together say it is stuck."""
        try:
            with open(self.log_path, "rb") as f:
                text = f.read(400000).decode("utf-8", "replace")
        except OSError:
            return False, False
        return "Received TS_RAIL_ORDER_HANDSHAKE_EX" in text, "Sending TS_RAIL_ORDER_EXEC" in text

    def _ended(self, pid, status, proc):
        if proc is not self.proc:
            return
        was_open = not self.waiting
        self.proc = None
        self.waiting = False
        if not was_open:
            return
        failed = False
        try:
            with open(self.log_path, "rb") as f:
                f.seek(max(0, os.path.getsize(self.log_path) - 8192))
                tail = f.read().decode("utf-8", "replace")
            failed = any(word in tail for word in AUTH_FAILED)
        except OSError:
            pass
        self.on_change(False)
        if failed:
            self.on_auth_failed()

    def stop_now(self):
        """For the agent's own exit, when no main loop is left to finish
        close()'s work."""
        if self.running:
            proc = self.proc
            for sig, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 2)):
                try:
                    os.killpg(proc.pid, sig)
                    proc.wait(wait)
                    return
                except subprocess.TimeoutExpired:
                    continue
                except OSError:
                    return

    def close(self):
        if self.running:
            proc = self.proc
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                return
            # FreeRDP has been seen to catch SIGTERM and never exit, leaving
            # its windows frozen on screen; three seconds is plenty to say
            # goodbye to Windows.
            def kill():
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except OSError:
                        pass
                return False
            GLib.timeout_add_seconds(3, kill)


class RemoteApp:
    """SDL FreeRDP has no per-window control bus; retain agent call shape."""

    def __init__(self, bus, **handlers):
        self.handlers = handlers

    def prepare(self, app_id, title, icon, program="", delay_ms=0, done=None):
        if done:
            done(0)

    def update(self, token, stage="", reason="", percent=-1, progress=""):
        pass

    def cancel(self, token):
        pass

    def set_window_app(self, window_id, app_id):
        pass
