# Port from Wild OS 36397e8 / 2cc5da5 (GPLv3); WinDoesNot names and paths adapted.
"""The one RemoteApp connection.

Windows gives each account one remote session, and a second connection
takes it over, so all Windows apps share one FreeRDP 3 connection. It is
opened with the first app; every later app is started inside the session
by windoesnot-guest.

The client is Wild OS's own, ported to Hyprland (winmode/rdp-client):
windoesnot-rdp. Each Windows window is a native Wayland window at the
screen's scale, follows the size Hyprland gives it (tiling), and the app's
window is on screen with the loading W the moment the app is opened. It
takes FreeRDP's arguments, one per line on standard input with the
password last, and serves org.windoesnot.RemoteApp while it runs.
"""

import base64
import json
import os
import signal
import shutil
import subprocess

from gi.repository import Gio, GLib

from . import config, i18n

NATIVE_CLIENT = "/usr/libexec/windoesnot/windoesnot-rdp"
REMOTE_APP_BUS = ("org.windoesnot.RemoteApp", "/org/windoesnot/RemoteApp", "org.windoesnot.RemoteApp")
GUEST_EXE = r"C:\Program Files\WinDoesNot\windoesnot-guest.exe"
# Set by the agent while Windows holds a graphics device: Windows then sends
# app windows as full-colour video (AVC444), which took Wild OS's client from
# 2.5 cores to 1.1 drawing a moving page on a 4K laptop.
AVC444 = False
DEVICE_CHOICES = ("ask", "always", "never")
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
    """The scale of the monitor apps open on (Hyprland's focused one), so
    Windows lays its apps out at the same size as the rest of the desktop:
    the client's windows are drawn at that scale, pixel for pixel."""
    try:
        out = subprocess.run(["hyprctl", "monitors", "-j"], capture_output=True, text=True, timeout=3)
        monitors = json.loads(out.stdout) if out.returncode == 0 else []
        chosen = next((m for m in monitors if m.get("focused")), monitors[0] if monitors else {})
        return max(1.0, min(5.0, float(chosen.get("scale") or 1)))
    except (OSError, ValueError, TypeError, AttributeError, subprocess.TimeoutExpired):
        return 1.0


def scale_arguments(scale):
    """Windows' scale for the session (any whole percentage FreeRDP takes,
    100 to 500), and the nearest of the three device scales RDP has."""
    device = 180 if scale >= 1.6 else 140 if scale >= 1.2 else 100
    return [f"/scale-desktop:{round(scale * 100)}", f"/scale-device:{device}"]


def device_arguments(devices):
    """Camera and microphone for Windows: FreeRDP's client library has the
    microphone (AUDIN, through PulseAudio/PipeWire) and camera (RDPECAM,
    every camera) channels built in. "ask" is answered before connecting
    (Agent.ask_devices); unanswered it gives Windows neither."""
    if devices not in DEVICE_CHOICES:
        raise ValueError("Invalid device setting")
    if devices != "always":
        return []
    return ["/microphone:sys:pulse", "/dvc:rdpecam,device:*"]


def arguments(host, port, account, domain, name, path, args, cwd=None, drive=None,
              clipboard=False, printers=False, devices="ask"):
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
        *device_arguments(devices),
        *scale_arguments(display_scale()),
        "/log-level:WARN",
    ]
    return out


def prepare_arguments(host, port, account, domain, drive=None):
    """A connection that only signs in (windoesnot-rdp's --prepare-session): the
    session starts, then is left disconnected for the first app to take
    over. It asks Windows for no app, and never reconnects on its own, so it
    cannot take the session back from the connection that opens an app."""
    out = arguments(host, port, account, domain, "Windows mode", GUEST_EXE, [], drive=drive)
    return [a for a in out if a != "+auto-reconnect"]


def client_env(env=None):
    """The client's environment: Qt writes its messages to the log file the
    agent reads (Connection.rail), not to the journal, where Qt sends them
    by default when standard error is not a terminal."""
    env = dict(os.environ if env is None else env, QT_FORCE_STDERR_LOGGING="1")
    if AVC444:
        env["WINDOESNOT_RDP_AVC444"] = "1"
    return env


def prepare_session(args, password, log_path, done, native=NATIVE_CLIENT):
    """Runs the sign-in-only connection; done(ok) when it ends. Returns the
    process, so a launch that comes first can end it."""
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    with open(log_path, "wb") as log:
        proc = subprocess.Popen([native, "--prepare-session", "/args-from:stdin"], stdin=subprocess.PIPE, stdout=log,
                                stderr=subprocess.STDOUT, env=client_env(), start_new_session=True)
    proc.stdin.write(("\n".join(args + [f"/p:{password}"]) + "\n").encode())
    proc.stdin.close()
    GLib.child_watch_add(GLib.PRIORITY_DEFAULT, proc.pid, lambda pid, status: done(status == 0))
    return proc


def resume_arguments(host, port, account, domain, drive=None, devices="ask", clipboard=False, printers=False):
    """A connection that brings back the windows already open in Windows'
    session, after a save to disk or a lost connection: Remote Desktop
    shows every window of the session it reconnects to. It asks for no
    app (windoesnot-guest's --start with nothing to start ends at once), so a
    reconnect later on starts nothing again either."""
    return arguments(host, port, account, domain, "Windows mode", "", [], drive=drive, devices=devices,
                     clipboard=clipboard, printers=printers)


def drive_arguments(drive):
    """The shared folders, as the redirected drive windoesnot-guest maps to Z:."""
    return [f"/drive:windoesnot,{drive}"] if drive else []


def desktop_arguments(host, port, account, domain, drive=None, title="Windows desktop", clipboard=False, printers=False,
                      devices="ask"):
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
        f"/title:{plain(i18n.localize(title))}",
        "/dynamic-resolution",
        *drive_arguments(drive),
        *(["+clipboard"] if clipboard else ["-clipboard"]),
        *(["/printer"] if printers else []),
        *device_arguments(devices),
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


def loading_arguments(app_id, title, icon, reason="", program=""):
    """windoesnot-rdp's window for the app being opened, before the
    connection's own arguments arrive on standard input. Nothing here is
    secret: an app id, the app's name, its icon's name, why it may take a
    while and the program in Windows whose first window becomes the app's
    window. Each is one argument (no shell), kept to one line."""
    def line(text):
        return "".join(" " if ch < " " or ord(ch) == 127 else ch for ch in str(text))
    out = []
    for option, value in (("--app-id", app_id), ("--title", title), ("--icon", icon), ("--reason", reason),
                          ("--program", program)):
        if value:
            out += [option, line(value)]
    return out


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
        env = client_env(env)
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
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, env=env,
                                     start_new_session=True)
        log.close()
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, self.proc.pid, self._ended, self.proc)

    def spawn(self, app_id="", title="", icon="", reason="", program="", env=None):
        """Starts windoesnot-rdp now, the app's window up at once, the
        connection's arguments to follow. False for the desktop, or when a
        client is already running."""
        if self.running or self.desktop:
            return False
        self.waiting = True
        self._popen([self.native_client, *loading_arguments(app_id, title, icon, reason, program), "/args-from:stdin"], env)
        return True

    def abandon(self):
        """The launch that spawned the client failed before it connected:
        its input closes with nothing on it, and it closes its window and
        ends."""
        if self.waiting and self.proc is not None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass

    def start(self, args, password, env=None):
        if not (self.waiting and self.running and not self.proc.stdin.closed):
            self.waiting = False
            self._popen([self.native_client, *(["--desktop"] if self.desktop else []), "/args-from:stdin"], env)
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
        and that notice never comes. The two together say it is stuck.
        windoesnot-rdp logs each step of the conversation (client.cpp step())."""
        try:
            with open(self.log_path, "rb") as f:
                text = f.read(400000).decode("utf-8", "replace")
        except OSError:
            return False, False
        return "step app channel ready" in text, "step app asked for" in text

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
    """windoesnot-rdp's org.windoesnot.RemoteApp while a connection is open:
    the app's window for later launches, news for it, and each window's
    taskbar group. Calls never wait, and do nothing when no windoesnot-rdp
    is on the bus."""

    def __init__(self, bus, on_window=None, on_window_gone=None, on_loading=None, on_details=None, on_close_stalled=None,
                 on_retry=None, on_window_identified=None):
        self.bus = bus
        name, path, iface = REMOTE_APP_BUS
        handlers = {"WindowAdded": on_window, "WindowRemoved": on_window_gone, "WindowIdentified": on_window_identified,
                    "LoadingFinished": on_loading,
                    "DetailsRequested": on_details, "CloseStalled": on_close_stalled, "RetryRequested": on_retry}

        def signal(conn, sender, obj, interface, member, params):
            handler = handlers.get(member)
            if handler:
                handler(*params.unpack())

        self.subscription = bus.signal_subscribe(name, iface, None, path, None, Gio.DBusSignalFlags.NONE, signal)

    def call(self, method, signature, args, done=None):
        name, path, iface = REMOTE_APP_BUS

        def finished(conn, res):
            try:
                value = conn.call_finish(res).unpack()
            except GLib.Error:
                value = None
            if done:
                done(value[0] if value else None)

        self.bus.call(name, path, iface, method, GLib.Variant(signature, args) if signature else None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, None, finished)

    def prepare(self, app_id, title, icon, program="", delay_ms=0, done=None):
        self.call("Prepare", "(ssssu)", (app_id or "", title or "", icon or "", program or "", delay_ms), done)

    def update(self, token, stage="", reason="", percent=-1, progress=""):
        """Token 0 is the loading window the client was started with (spawn),
        which the agent has no token for."""
        self.call("Update", "(ussis)", (token, stage, reason, percent, progress))

    def cancel(self, token):
        if token:
            self.call("Cancel", "(u)", (token,))

    def set_window_app(self, window_id, app_id):
        self.call("SetWindowApp", "(ts)", (window_id, app_id))
