# Port from Wild OS 36397e8 (GPLv3); WinDoesNot names and paths adapted.
"""The Windows mode agent: one per person, in their session (brief section 3).

It owns what belongs to the person rather than the PC: the one RemoteApp
connection and its password (kept in their keyring), taskbar grouping of
the windows it brings, the Start entries and file types for Windows apps,
and pushing their light or dark look to Windows. Everything that touches
the guest itself goes through the system service (system.py).

Served on the session bus as org.windoesnot.WindowsMode1, the interface
Settings already reads (windoesnot-settings, windowsmode.h): Status is one JSON
object, Changed says to read it again, and calls that can fail answer with
a sentence to show, or nothing.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid

from gi.repository import Gio, GLib

from . import compat, config, dbusutil, documents, i18n, install, launchers, msdl, paths, problems, rdp, theme
from .i18n import t

XML = """
<node>
  <interface name="org.windoesnot.WindowsMode1">
    <method name="Status"><arg type="s" direction="out"/></method>
    <method name="Problems"><arg type="s" direction="out"/></method>
    <method name="ClearProblems"><arg type="s" direction="out"/></method>
    <method name="Launch">
      <arg name="app" type="s" direction="in"/>
      <arg name="files" type="as" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="LaunchProgram">
      <arg name="path" type="s" direction="in"/>
      <arg name="args" type="as" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="UninstallApp">
      <arg name="app" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="RunInstaller">
      <arg name="path" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="RunFile">
      <arg name="path" type="s" direction="in"/>
      <arg name="mode" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="OutsideSharedFolders">
      <arg name="files" type="as" direction="in"/>
      <arg type="as" direction="out"/>
    </method>
    <method name="CopyIntoDocuments">
      <arg name="files" type="as" direction="in"/>
      <arg type="as" direction="out"/>
    </method>
    <method name="Power">
      <arg name="action" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="BeforeLeaving">
      <arg name="action" type="s" direction="in"/>
      <arg type="b" direction="out"/>
    </method>
    <method name="Documents"><arg type="s" direction="out"/></method>
    <method name="RefreshApps"><arg type="s" direction="out"/></method>
    <method name="SetOption">
      <arg name="key" type="s" direction="in"/>
      <arg name="value" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="SetProductKey">
      <arg name="key" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="CheckUpdates"><arg type="s" direction="out"/></method>
    <method name="OpenDesktop"><arg type="s" direction="out"/></method>
    <method name="ActivateWithAccount"><arg type="s" direction="out"/></method>
    <method name="EndActivation"><arg type="s" direction="out"/></method>
    <method name="ActivationPassword"><arg type="s" direction="out"/></method>
    <method name="Repair"><arg type="s" direction="out"/></method>
    <method name="Remove"><arg type="s" direction="out"/></method>
    <method name="StartSetup">
      <arg name="request" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="PauseSetup"><arg type="s" direction="out"/></method>
    <method name="ResumeSetup"><arg type="s" direction="out"/></method>
    <method name="CancelSetup"><arg type="s" direction="out"/></method>
    <method name="ChooseIso">
      <arg name="path" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="OpenDownloadPage"><arg type="s" direction="out"/></method>
    <method name="Firmware"><arg type="s" direction="out"/></method>
    <method name="ShowSetupProgress"/>
    <signal name="Changed"/>
    <signal name="FileProgress"><arg name="progress" type="s"/></signal>
  </interface>
</node>
"""

NOT_YET = "This isn't available yet."
REMOVING = "Windows mode is being removed."
ACTIVATING = ("Windows is open for activation. Finish in the Windows desktop, or press Cancel in Settings, "
              "then try again.")
# How often Windows is asked whether it is activated while the person works
# through Microsoft's troubleshooter.
ACTIVATION_CHECK_SECONDS = 10
# How long a launch waits for a new connection's session to be up.
SESSION_WAIT = 90
# Seconds after sign-in before Windows is started ahead of time.
PRESTART_DELAY = 45
# Agent.watch_rail: a working connection asks for its program about a second
# after Windows' hello (0.5 to 0.9 s measured); three seconds without it means
# it is stuck. The next connection waits RAIL_AGAIN_MS: Windows is still
# letting go of the stuck one, and with one second instead the next three
# connections got stuck too. A stuck connection shows nothing, so a few more
# tries are worth it.
RAIL_HELLO_WAIT = 3
RAIL_AGAIN_MS = 2500
RAIL_TRIES = 6
VISIBLE_WAIT = 15

# Seconds after the agent starts before Windows apps kept as WinDoesNot shut
# down are brought back.
KEPT_DELAY = 5
# The question before Windows (or WinDoesNot) shuts down waits for the person;
# the system dialog takes the safe choice itself after 60 seconds.
ASK_TIMEOUT = 600
# Windows' own restart and shutdown can take minutes with updates.
POWER_TIMEOUT = 900
# A cold start answers once Windows has shown its desktop, or after this long.
POWER_PREPARE_LIMIT = 90
# After a cold start the new session takes a few more seconds before it can start apps.
COLD_START_SETTLE = 8
# Keeping Windows apps' work as the session ends: a save that takes longer
# carries on, but the session's end no longer waits for it.
LEAVE_SAVE_TIMEOUT = 75
# A launch is watched every 1.5 s for up to two minutes; its program gone
# on three polls in a row (4.5 s, longer than any launcher takes to hand
# over) with no new window means it ended before it opened.
LAUNCH_WATCH_MS = 1500
LAUNCH_WATCH_POLLS = 80
LAUNCH_GONE_POLLS = 3
SECRET_ATTRS = ["service", "org.windoesnot.WindowsMode1", "account"]
# The Office apps a setup with Office brings, as boards 9.13 and 9.14 name
# them, by their Start entries' ids.
OFFICE_APPS = [("word", "Word"), ("excel", "Excel"), ("powerpoint", "PowerPoint"), ("outlook", "Outlook")]


class Answer:
    """Stands in for a D-Bus caller's Deferred when the agent asks itself:
    then(value) gets the answer, on the main loop."""

    def __init__(self, then):
        self.then = then

    def done(self, value):
        GLib.idle_add(lambda: (self.then(value), False)[1])

    def error(self, message):
        self.done(message)


def log(*parts):
    print(*parts, file=sys.stderr, flush=True)


def split_arguments(text):
    """A Start menu shortcut's arguments as a list, Windows-style: quotes
    group, backslashes stay."""
    out, cur, quoted, any_char = [], [], False, False
    for ch in text or "":
        if ch == '"':
            quoted, any_char = not quoted, True
        elif ch.isspace() and not quoted:
            if cur or any_char:
                out.append("".join(cur))
            cur, any_char = [], False
        else:
            cur.append(ch)
    if cur or any_char:
        out.append("".join(cur))
    return out


def wake_key(came_from, via):
    return f"{came_from}/{via}"


# Until this PC has timed each path itself: a cold start of Windows and its
# sign-in, restoring from disk, and opening the connection to a Windows that
# is already awake.
DEFAULT_WAKE = {
    # Measured on an XPS 13 9310: 82 s to Remote Desktop, 108 s to Word.
    "stopped/new connection": 90,
    "saved/new connection": 15,
    "paused/new connection": 8,
    "running/new connection": 8,
}


def slow_reason(lifecycle, name):
    """Why opening an app is taking longer (board 9.13), from what the agent
    knows: how Windows was when the app was opened. Empty when nothing is
    known, and windoesnot-rdp says it plainly in its own words."""
    if lifecycle in ("Stopped", "NotInstalled", None):
        return t("Windows is starting up from off, which takes a minute or two and only happens now and then. "
                 "{name} will open as soon as it's ready.", name=name)
    if lifecycle == "Saved":
        return t("Windows mode is being brought back from where it was saved. {name} will open as soon as it's ready.", name=name)
    return ""


def launch_state(rec):
    """The target a launch is held to (brief 5.5a): warm or cold when Windows
    was paused or running, saved or stopped otherwise."""
    came_from = rec.get("from")
    if came_from in ("saved", "stopped"):
        return came_from
    return ("warm" if rec.get("warm") else "cold") + "-" + (came_from or "running")


class Keyring:
    """The Windows account's password in the person's keyring (KWallet
    serves the Secret Service on WinDoesNot), through libsecret's secret-tool.
    Without a keyring it is only kept in memory, and a new one is set the
    next time the agent starts."""

    def __init__(self):
        self.memory = {}
        self.tool = shutil.which("secret-tool")

    def usable(self):
        """Only a keyring that already exists. Asking KWallet for one that
        doesn't makes it ask the person to create one (the Blowfish or GPG
        dialog), which happens after an automatic first sign-in, when
        pam_kwallet had no password to make it with. Without one the
        password stays in memory and a new one is set next time."""
        if not self.tool:
            return False
        data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        return os.path.exists(os.path.join(data, "kwalletd", "kdewallet.kwl"))

    def get(self, account):
        if account in self.memory:
            return self.memory[account]
        if self.usable():
            try:
                p = subprocess.run([self.tool, "lookup", *SECRET_ATTRS, account], capture_output=True, text=True, timeout=10)
                if p.returncode == 0 and p.stdout:
                    self.memory[account] = p.stdout.rstrip("\n")
                    return self.memory[account]
            except (OSError, subprocess.TimeoutExpired):
                pass
        return None

    def put(self, account, password):
        self.memory[account] = password
        if self.usable():
            try:
                subprocess.run([self.tool, "store", "--label", "Windows mode", *SECRET_ATTRS, account],
                               input=password, text=True, capture_output=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def forget(self, account):
        self.memory.pop(account, None)
        if self.usable():
            try:
                subprocess.run([self.tool, "clear", *SECRET_ATTRS, account], capture_output=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass


class Agent:
    # Camera and microphone on "ask": this session's answer (ask_devices).
    device_answer = None
    def __init__(self, session, system):
        self.session = session
        self.system_bus = system
        self.options = config.read_json(config.user_config_file(), {}) or {}
        self.options.setdefault("open_files", True)
        # Copy and paste between Linux and Windows apps just works; it can be switched off in Settings.
        self.options.setdefault("clipboard", True)
        if self.options.get("devices") not in rdp.DEVICE_CHOICES:
            self.options["devices"] = "ask"
        self.registry = launchers.load_registry()
        self.keyring = Keyring()
        self.host = {}
        self.windows = []
        self.options_pending = False
        self.options_reconnecting = False
        self.queue = []
        # The sign-in-only connection after Windows starts ahead of time.
        self.preparing = None
        # A Power start/restart owns the preparation until Windows' desktop
        # has synced. Launches arriving meanwhile must not interrupt it.
        self.power_preparing = False
        self.device_answer = None
        self.device_waiting = []
        self.connection_devices = "never"
        self.connection_app = None
        self.connection_app_seen = False
        self.waking = False
        self.removing = False
        self.launches = {}
        self.remote_windows = {}
        self.remote_processes = {}
        self.last_launch = None
        self.last_app = None
        self.refreshed = False
        self.last_setup_problem = None
        # Installers handed over by RunInstaller, by program name: once their
        # windows have all closed, Windows' Start menu is read again so the
        # new app gets its Start entry.
        self.installers = {}
        self.installer_copies = {}
        self.installer_cleanup_pending = True
        # An installer was run since the Start menu was last read. Some hand
        # over to a second program and close, so their own windows never
        # show; the menu is then read once every Windows app has closed.
        self.installed_since_refresh = False
        self.history = config.read_json(os.path.join(config.user_data_dir(), "history.json"), {}) or {}
        self.wake_times = config.read_json(os.path.join(config.user_data_dir(), "wake-times.json"), {}) or {}
        # Times "Show progress" was asked for (the setup notification, or
        # Start's "Setting up" button): the taskbar's Windows mode item opens
        # its panel each time this goes up.
        self.progress_requests = 0
        # Notifications with buttons, by id: what each button does.
        self.notification_actions = {}
        session.signal_subscribe("org.freedesktop.Notifications", "org.freedesktop.Notifications", None,
                                 "/org/freedesktop/Notifications", None, Gio.DBusSignalFlags.NONE, self.notification_signal)
        # The windows already open when the "Starting Windows" card went up.
        self.starting = None
        self.starting_timer = None
        self.conn = rdp.Connection(self.connection_changed, self.auth_failed,
                                   os.path.join(config.user_data_dir(), "connection.log"))
        # Anything installed from the whole Windows desktop gets its Start
        # entry once the desktop closes.
        self.desktop = rdp.Connection(self.desktop_changed, self.auth_failed,
                                      os.path.join(config.user_data_dir(), "desktop.log"), desktop=True)
        # Activating with a Microsoft account (issue 56): the desktop signed
        # in to the account made for it, what stage it is at (starting, open
        # or ending) and how the last one went.
        self.activation_desktop = rdp.Connection(self.activation_desktop_changed, lambda: None,
                                                 os.path.join(config.user_data_dir(), "activation.log"), desktop=True)
        self.activation = None
        self.activation_account = None
        self.activation_result = None
        self.activation_timer = None
        self.activation_tidied = False
        # windoesnot-rdp's windows for apps being opened, by token, and its
        # interface on the session bus.
        self.loading = {}
        self.remote = rdp.RemoteApp(session, on_window=self.remote_window, on_window_gone=self.remote_window_gone,
                                    on_window_identified=self.remote_window_identified,
                                    on_loading=self.remote_loading,
                                    on_details=self.remote_details, on_close_stalled=self.remote_close_stalled,
                                    on_retry=self.remote_retry)
        # Launches still waiting for their first window, watched for a
        # program that ends before it shows one.
        self.watched = []
        # Those whose program ended, for Try again.
        self.ended_launches = []
        self.export = dbusutil.Exported(session, config.OBJECT_PATH, XML, config.AGENT_INTERFACE, {
            "Status": (self.m_status, "s", False),
            "Problems": (self.m_problems, "s", False),
            "ClearProblems": (self.m_clear_problems, "s", False),
            "Launch": (self.m_launch, "s", False),
            "LaunchProgram": (self.m_launch_program, "s", False),
            "RunInstaller": (self.m_run_installer, "s", False),
            "RunFile": (self.m_run_file, "s", False),
            "UninstallApp": (self.m_uninstall_app, "s", False),
            "OutsideSharedFolders": (self.m_outside, "as", False),
            "CopyIntoDocuments": (self.m_copy, "as", False),
            "RefreshApps": (self.m_refresh, "s", False),
            "Power": (self.m_power, "s", False),
            "BeforeLeaving": (self.m_before_leaving, "b", False),
            "Documents": (self.m_documents, "s", False),
            "SetOption": (self.m_set_option, "s", False),
            "SetProductKey": (self.m_set_product_key, "s", False),
            "CheckUpdates": (lambda sender: NOT_YET, "s", False),
            "OpenDesktop": (self.m_open_desktop, "s", False),
            "ActivateWithAccount": (self.m_activate_with_account, "s", False),
            "EndActivation": (self.m_end_activation, "s", False),
            "ActivationPassword": (self.m_activation_password, "s", False),
            "Repair": (lambda sender: NOT_YET, "s", False),
            "Remove": (self.m_remove, "s", False),
            "StartSetup": (self.m_start_setup, "s", False),
            "PauseSetup": (lambda sender, defer: self.setup_control("pause", "", defer), "s", False),
            "ResumeSetup": (lambda sender, defer: self.setup_control("resume", "", defer), "s", False),
            "CancelSetup": (lambda sender, defer: self.setup_control("cancel", "", defer), "s", False),
            "ChooseIso": (lambda sender, path, defer: self.setup_control("iso", path, defer), "s", False),
            "OpenDownloadPage": (self.m_open_download_page, "s", False),
            "Firmware": (self.m_firmware, "s", False),
            "ShowSetupProgress": (self.m_show_setup_progress, None, False),
        }, transform=self._localize_reply)
        system.signal_subscribe(config.BUS_NAME, config.HOST_INTERFACE, None, config.OBJECT_PATH, None,
                                Gio.DBusSignalFlags.NONE, self.host_signal)
        self.tagger = None  # windoesnot-rdp is native Wayland and names its windows itself (RemoteApp bus).
        self.leaving = type("SessionAction", (), {"current": lambda self: "shutdown"})()
        # Asked before the first call is answered (none is until this
        # returns), so a just-started agent never reports "not set up" on a PC
        # that is.
        self.refresh_host_now()
        self.watch_theme()
        GLib.timeout_add_seconds(5, lambda: (self.push_warm(), False)[1])
        # Shortly after sign-in, once the desktop and its startup apps have
        # settled, Windows is started ahead of time (with a small share of the
        # processor) and signed in to, so the first Windows app opens from
        # memory into a session that is ready. The service declines on battery,
        # without enough free memory, or when Windows is already up.
        GLib.timeout_add_seconds(PRESTART_DELAY, lambda: (self.request_prestart(), False)[1])
        # Work kept as WinDoesNot last shut down (board 9.9) comes back a moment
        # after sign-in, once the desktop is up.
        GLib.timeout_add_seconds(KEPT_DELAY, lambda: (self.reopen_kept(), False)[1])
        # Asked as the session ends, like an app with unsaved work.

    def request_prestart(self):
        def done(reply):
            if isinstance(reply, dict) and reply.get("ok"):
                log("Windows started ahead of time")
                self.refresh_host(self.prepare_session)
            elif isinstance(reply, dict) and reply.get("skipped"):
                log("Windows not started ahead of time:", reply["skipped"])
        self.call_json("Prestart", done=done, timeout=300)

    def prestart(self):
        self.request_prestart()

    def prepare_session(self, then=None):
        """Windows was started ahead of time: it is signed in to as well, and
        the session left disconnected, so the first app takes it over in a
        couple of seconds instead of waiting for Windows to sign in and start
        its shell (about three seconds more, measured by Wild OS). Only while
        no connection is open or opening, except a loading client waiting for
        Power's cold start. then(ok), if given, runs once the
        sign-in has ended or could not start."""
        finish = then or (lambda ok: None)
        # A launch may already have spawned its loading window, but that
        # client is still waiting for connection arguments (not signed in).
        if self.conn.open or (self.conn.running and not self.power_preparing) or self.preparing is not None or self.activation:
            finish(False)
            return

        def go(creds):
            if (not creds.get("password") or self.conn.open
                    or (self.conn.running and not self.power_preparing) or self.preparing is not None):
                finish(False)
                return
            args = rdp.prepare_arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389), creds["account"],
                                         creds.get("domain", ""), drive=self.drive_folder())

            def ended(ok):
                self.preparing = None
                log("session prepared" if ok else "preparing the session didn't finish")
                finish(ok)
            try:
                self.preparing = rdp.prepare_session(args, creds["password"], os.path.join(config.user_data_dir(), "prepare.log"),
                                                     ended, native=self.conn.native_client)
            except OSError as e:
                log("couldn't prepare the session:", e)
                finish(False)
        if self.host.get("guest_address"):
            self.credentials(go)
        else:
            finish(False)

    def end_preparing(self):
        """A launch needs the session now: the sign-in-only connection ends
        (the session stays, disconnected) so it cannot hold it."""
        if self.preparing is not None and self.preparing.poll() is None:
            try:
                os.killpg(self.preparing.pid, signal.SIGTERM)
            except OSError:
                pass

    # The system service.
    def call(self, method, args=None, signature=None, done=None, timeout=600):
        params = GLib.Variant(signature, args) if signature else None

        def finished(conn, res):
            try:
                value = conn.call_finish(res).unpack()
                value = value[0] if value else None
            except GLib.Error as e:
                value = GLib.Error(e.message)
            if done:
                done(value)

        self.system_bus.call(config.BUS_NAME, config.OBJECT_PATH, config.HOST_INTERFACE, method, params, None,
                             Gio.DBusCallFlags.NONE, timeout * 1000, None, finished)

    def call_json(self, method, args=None, signature=None, done=None, timeout=600):
        def parsed(value):
            if isinstance(value, GLib.Error):
                # The service didn't answer at all (not there, crashed or
                # too slow), as against answering with an error.
                done({"ok": False, "error": value.message, "unanswered": True})
                return
            try:
                done(json.loads(value) if isinstance(value, str) else {})
            except ValueError:
                done({"ok": False, "error": "unreadable answer"})
        self.call(method, args, signature, parsed if done else None, timeout)

    def host_signal(self, conn, sender, path, iface, signal, params):
        if signal == "WindowsChanged":
            try:
                self.set_windows(json.loads(params.unpack()[0]))
            except ValueError:
                pass
        self.refresh_host()

    def refresh_host_now(self):
        try:
            value = self.system_bus.call_sync(config.BUS_NAME, config.OBJECT_PATH, config.HOST_INTERFACE, "Status", None,
                                              GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 10000, None).unpack()[0]
            st = json.loads(value)
        except (GLib.Error, ValueError) as e:
            log("Windows mode's service didn't answer:", e)
            self.refresh_host()
            return
        if isinstance(st, dict) and "state" in st:
            self.host = st
            if isinstance(st.get("windows"), list):
                self.windows = st["windows"]

    def refresh_host(self, then=None):
        def got(st):
            if isinstance(st, dict) and "state" in st:
                # After a stopped Windows, no installer can still need its
                # staged file. This also clears leftovers from an agent crash.
                vm = st.get("vm")
                old_vm = self.host.get("vm")
                if vm in ("shut off", "") and not self.installer_copies and (self.installer_cleanup_pending or old_vm != vm):
                    try:
                        paths.clear_installer_folder(config.user_data_dir())
                        self.installer_cleanup_pending = False
                    except OSError as e:
                        log("installer cleanup:", e)
                was = (self.host.get("setup") or {}).get("running")
                self.host = st
                problem = (st.get("setup") or {}).get("problem")
                fingerprint = json.dumps(problem, sort_keys=True) if problem else None
                if fingerprint and fingerprint != self.last_setup_problem:
                    title = problem.get("text") if isinstance(problem, dict) else str(problem)
                    detail = problem.get("detail", "") if isinstance(problem, dict) else ""
                    self.record_problem("setup", title or "Windows setup had a problem.", details=detail)
                self.last_setup_problem = fingerprint
                if was and not (st.get("setup") or {}).get("running") and st.get("state") != "NotInstalled":
                    self.setup_finished()
                if isinstance(st.get("windows"), list):
                    self.set_windows(st["windows"])
                self.end_connection_if_gone(st)
                if st.get("activation") and not self.activation and not self.activation_tidied:
                    self.activation_tidied = True
                    # Started before this agent did (it restarted part way):
                    # nothing here can finish it, so it is tidied up.
                    log("an activation from before this agent started is being ended")
                    self.finish_activation("restarted")
            self.changed()
            if then:
                then()
        self.call_json("Status", done=got, timeout=10)

    def end_connection_if_gone(self, st):
        """A connection to a Windows that is being saved to disk, or is off,
        ends here. Left to itself it reconnects once Windows is back, and
        Remote Desktop then starts the connection's first app again: a
        second copy of whatever was opened first. Windows' own windows come
        back through a new connection (reopen_windows)."""
        if st.get("action") in ("save", "keep", "shutdown", "restart") or st.get("vm") == "saved":
            if self.conn.open and not self.waking:
                log("Windows is going to disk or off: ending the connection")
                self.conn.close()

    def changed(self):
        self.export.emit("Changed")

    # Windows and the connection.
    def reconnect_options_if_idle(self):
        """Apply RDP redirection choices once no app can lose its window."""
        if not getattr(self, "options_pending", False) or self.options_reconnecting:
            return
        if (any(self.app_for(w) != "" for w in self.windows) or self.conn.waiting
                or self.waking or self.queue or self.desktop.running):
            return
        if not self.conn.running:
            self.options_pending = False  # The next connection reads the saved options.
            self.changed()
            return
        self.options_reconnecting = True

        def go(creds):
            self.options_reconnecting = False
            if (any(self.app_for(w) != "" for w in self.windows) or self.conn.waiting
                    or self.waking or self.queue or self.desktop.running):
                self.changed()
                return
            if not self.conn.running:
                self.options_pending = False
                self.changed()
                return
            if not creds.get("password"):
                self.record_problem("connection", "Windows mode couldn't sign in to Windows.",
                                    details="No stored sign-in password for options reconnect")
                self.changed()
                return
            args = rdp.resume_arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389),
                                        creds["account"], creds.get("domain", ""), drive=self.drive_folder(),
                                        devices=self.device_setting(), clipboard=bool(self.options.get("clipboard")),
                                        printers=bool(self.options.get("printers")))
            self.conn.stop_now()
            try:
                self.conn.start(args, creds["password"])
                self.connection_devices = self.device_setting()
                self.connection_app = None
                self.connection_app_seen = False
                self.options_pending = False
                self.watch_rail(None)
            except OSError as e:
                self.record_problem("connection", "Windows mode couldn't reconnect to Windows.", details=str(e))
            self.changed()

        self.credentials(go)

    def set_windows(self, ws):
        self.windows = ws
        self.reconnect_options_if_idle()
        if self.tagger:
            self.tagger.scan()
        now = time.monotonic()
        # Any new window but the RemoteApp shell's own means Windows is up and
        # the app (or the installer, which has no app of its own) is showing.
        if self.starting is not None and any(w.get("hwnd") not in self.starting and self.app_for(w) != "" for w in ws):
            self.hide_starting()
        stems = {launchers.exe_stem(w.get("image")) for w in ws}
        for stem, seen in list(self.installers.items()):
            if stem in stems:
                self.installers[stem] = True
            elif seen:
                del self.installers[stem]
                for copy in self.installer_copies.pop(stem, []):
                    try:
                        os.unlink(copy)
                    except OSError as e:
                        log("installer copy:", e)
                GLib.timeout_add_seconds(5, lambda: (self.m_refresh(None), False)[1])
        if self.installed_since_refresh and not any(self.app_for(w) != "" for w in ws):
            self.installed_since_refresh = False
            GLib.timeout_add_seconds(5, lambda: (self.m_refresh(None), False)[1])
        # The guest lists windows once a second, so a window it lists may
        # well be on screen already: the screen's own time is used when the
        # window has been seen there.
        for w in ws:
            seen = getattr(self, "remote_windows", {}).get(w.get("hwnd"), (None, None))[0]
            if not seen and self.tagger:
                seen = self.tagger.seen_at_handle(w.get("hwnd"))
            if seen:
                self.window_appeared(self.app_for(w), w.get("hwnd"), seen, "window on screen")
        self.check_visible_launches()
        self.reopen_if_needed()

    # Per-launch timing (brief 5.5a). Each launch records, in seconds from
    # the click: connection_ready (Windows awake and the session able to
    # take it), process_started (windoesnot-guest started or showed the app) and
    # first_window (its first new window on screen), with the state Windows
    # was in and whether the app was warm. One JSON object per line in
    # launches.jsonl; "windoesnot-winmode launch-stats" reads the percentiles.
    def start_timing(self, app_id, started, info):
        known = {w.get("hwnd") for w in self.windows if self.app_for(w) == app_id}
        previous = self.launches.get(app_id, {})
        self.launches[app_id] = {"t0": started, "known": known, "info": dict(info),
                                 "visible_done": previous.get("visible_done", [])}

    def mark(self, app_id, name, value=None, now=None):
        rec = self.launches.get(app_id)
        if rec and name not in rec["info"]:
            rec["info"][name] = value if value is not None else round((now or time.monotonic()) - rec["t0"], 3)
            if name == "process_started":
                self.check_visible_launches()

    def window_appeared(self, app_id, handle, now, how):
        if how != "window on screen":
            return
        if app_id == getattr(self, "connection_app", None):
            self.connection_app_seen = True
        rec = self.launches.get(app_id)
        if rec and (handle not in rec["known"] or rec["info"].get("process_started") is not None):
            del self.launches[app_id]
            self.record_launch(app_id, rec, now, how)
            for done in rec.get("visible_done", []):
                done("")

    def wait_for_visible(self, app_id, done, delay=VISIBLE_WAIT):
        """A guest window list is not proof that RAIL mapped a Wayland window."""
        # Installers and one-shot helpers have no registered app window: a
        # runtime probe even starts cmd.exe only to exit immediately.
        if app_id not in self.registry:
            done("")
            return
        rec = self.launches.get(app_id)
        if rec is None:
            done("")
            return
        rec.setdefault("visible_done", []).append(done)
        if rec.get("visible_watch"):
            return
        rec["visible_watch"] = True
        rec["visible_tries"] = 0

        def check():
            if self.launches.get(app_id) is not rec:
                return False
            if rec["visible_tries"] >= 2:
                del self.launches[app_id]
                message = "That Windows app didn't appear on the desktop. Try again."
                self.record_problem("connection", message, app_id, "Windows listed the app but RAIL showed no window")
                for callback in rec["visible_done"]:
                    callback(message)
                return False
            rec["visible_tries"] += 1
            log(app_id, "has no desktop window; reconnecting RDP (try", rec["visible_tries"], ")")
            self.conn.stop_now()

            def go(creds):
                if self.launches.get(app_id) is not rec or not creds.get("password") or self.conn.running:
                    return
                args = rdp.resume_arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389),
                                            creds["account"], creds.get("domain", ""),
                                            drive=self.drive_folder(), devices=self.device_setting())
                try:
                    self.conn.start(args, creds["password"])
                    self.watch_rail(None)
                except OSError as e:
                    log("couldn't reconnect to Windows:", e)
            self.credentials(go)
            GLib.timeout_add_seconds(VISIBLE_WAIT, check)
            return False

        GLib.timeout_add_seconds(delay, check)

    def connection_seen(self, now):
        """The first window of a new connection (RemoteApp's own) means the
        session is up."""
        for app_id, rec in self.launches.items():
            if rec["info"].get("via") == "new connection":
                self.mark(app_id, "connection_ready", now=now)

    def count_launch(self, app_id):
        if app_id and app_id in self.registry:
            self.last_app = app_id
            self.history[app_id] = self.history.get(app_id, 0) + 1
            try:
                config.write_json(os.path.join(config.user_data_dir(), "history.json"), self.history)
            except OSError:
                pass
            self.push_warm()

    def push_warm(self):
        """The apps to keep warm: Office's first when installed, then the
        most launched, as many as Windows mode's memory allows (about one
        for each 2 GB, at most four)."""
        office = ["word", "excel", "powerpoint", "outlook"]
        ids = sorted(self.registry, key=lambda i: (i not in office, -self.history.get(i, 0), office.index(i) if i in office else 0))
        memory = self.host.get("memory_bytes") or 4 * 1024 ** 3
        limit = max(1, min(4, int(memory // (2 * 1024 ** 3))))
        apps = [{"id": i, "path": self.registry[i]["target"]} for i in ids[:limit]]
        self.call("SetWarm", (json.dumps({"apps": apps, "limit": limit}),), "(s)")
        return False

    def record_launch(self, app_id, rec, now, how):
        info = rec["info"]
        info.setdefault("connection_ready", info.get("wake_seconds"))
        out = dict(info, app=app_id, first_window=round(now - rec["t0"], 3), seen_by=how,
                   at=time.strftime("%Y-%m-%dT%H:%M:%S"))
        out["state"] = launch_state(out)
        self.last_launch = out
        self.hide_starting()
        self.wake_times[wake_key(info.get("from") or "running", info.get("via"))] = out["first_window"]
        try:
            config.write_json(os.path.join(config.user_data_dir(), "wake-times.json"), self.wake_times)
        except OSError:
            pass
        log("launch:", json.dumps(out))
        try:
            os.makedirs(config.user_data_dir(), exist_ok=True)
            with open(os.path.join(config.user_data_dir(), "launches.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(out) + "\n")
        except OSError:
            pass
        self.changed()

    def app_for(self, window):
        if not isinstance(window, dict):
            return None
        by_aumid = launchers.app_id_for_aumid(window.get("aumid"), self.registry)
        if by_aumid:
            return by_aumid
        image = window.get("image")
        if not image:
            return None
        return "" if launchers.is_shell(image) else launchers.app_id_for_image(image, self.registry)

    def title_matches_app(self, title, app_id):
        name = self.registry.get(app_id, {}).get("name") or app_id
        return bool(title and name and re.search(r"(?:^|\s[-–—]\s)" + re.escape(name) + r"$", title, re.I))

    def check_visible_launches(self):
        """Use only RAIL windows actually shown on the host, including an
        existing single-instance window reused by a successful guest launch."""
        for handle, (seen, title) in list(getattr(self, "remote_windows", {}).items()):
            window = next((w for w in self.windows if w.get("hwnd") == handle), None)
            app_id = self.app_for(window) or self.app_for(getattr(self, "remote_processes", {}).get(handle))
            if not app_id:
                matches = [key for key, rec in self.launches.items()
                           if rec["info"].get("process_started") is not None
                           and self.title_matches_app(title, key)]
                app_id = matches[0] if len(matches) == 1 else None
            if app_id and app_id in self.launches and self.launches[app_id]["info"].get("process_started") is not None:
                self.remote.set_window_app(handle, launchers.PREFIX + app_id)
                self.window_appeared(app_id, handle, max(seen, self.launches[app_id]["t0"]), "window on screen")

    def lookup_window(self, handle, done):
        for w in self.windows:
            if w.get("hwnd") == handle:
                done(self.app_for(w))
                return

        def got(reply):
            done(self.app_for(reply.get("window") if isinstance(reply, dict) else None))

        self.call_json("Window", (handle,), "(t)", got, timeout=10)

    def rail_seen(self, seen_at):
        self.connection_seen(seen_at)

    def window_tagged(self, xid, handle, app_id, seen_at):
        self.window_appeared(app_id, handle, seen_at or time.monotonic(), "window on screen")

    def desktop_changed(self, is_open):
        if not is_open:
            self.reconnect_options_if_idle()
            GLib.timeout_add_seconds(5, lambda: (self.m_refresh(None), False)[1])

    def connection_changed(self, is_open):
        log("connection", "open" if is_open else "closed")
        if not is_open:
            self.remote_windows.clear()
            self.remote_processes.clear()
        if not is_open and any(self.app_for(w) for w in self.windows):
            def disconnected():
                if (not self.conn.running and self.host.get("state") == "Running"
                        and any(self.app_for(w) for w in self.windows)):
                    self.record_problem("connection", "Windows mode lost its connection to Windows.",
                                        details="Remote Desktop connection closed without reconnecting")
                return False
            GLib.timeout_add_seconds(10, disconnected)
        self.call("ConnectionChanged", (is_open,), "(b)")
        self.changed()

    def auth_failed(self):
        log("Windows refused the stored password; a new one is set next time")
        self.record_problem("connection", "Windows mode couldn't sign in to Windows.", details="AUTH_FAILED")
        dbusutil.in_thread(self.keyring.forget, self.host.get("account", "windoesnot"))

    def record_problem(self, kind, title, app="", details=""):
        try:
            problems.add(kind, title, app, details)
        except OSError as exc:
            log("couldn't save Windows mode problem:", exc)

    def shared_folders(self):
        """The person's own choice from Settings, else setup's defaults."""
        chosen = self.options.get("folders")
        if isinstance(chosen, list):
            return [f for f in config.FOLDER_CHOICES if f in chosen]
        return self.host.get("folders") or config.load()["folders"]

    def guest_paths(self, files):
        mapping = paths.folder_map(self.shared_folders(), self.host.get("share_root", ""))
        drive = self.host.get("drive", "Z")
        return [paths.to_guest(f, mapping, drive) for f in files], mapping

    def launch(self, path, args, name, app_id, done):
        """Starts a Windows program. Windows is woken first (resumed,
        restored or started; immediate when it is running). With the
        connection open the program starts inside the session through
        windoesnot-guest; otherwise the connection opens with it.

        With windoesnot-rdp the app's window is on screen at once, with the
        loading W, and becomes the app when Windows shows it (boards 9.11 to
        9.13); the "Starting Windows" card is then not needed."""
        if self.removing:
            done(REMOVING)
            return
        if self.activation:
            done(ACTIVATING)
            return
        started = time.monotonic()
        if not self.power_preparing:
            self.end_preparing()
        window = self.open_app_window(app_id, name, path)
        if not window:
            self.show_starting(name, app_id)
        finish = done

        def done(message):
            if message:
                self.hide_starting()
                self.close_app_window(window)
            finish(message)

        self.queue.append((path, args, name, app_id, started, done))
        self.wake_then_launch()
        if window:
            self.watch_launch(window, path, args, name, app_id)

    def watch_launch(self, window, path, args, name, app_id):
        """A program that ends before it shows a window (it crashed, or gave
        up) would leave its loading window saying it is still opening. Once
        the program has been seen running in Windows (or windoesnot-guest says it
        started it), its being gone for a few seconds with no new window
        anywhere ends the wait: the loading window says it closed before it
        opened, and offers Try again."""
        w = {"window": window, "path": path, "args": args, "name": name, "app_id": app_id,
             "since_ms": int(time.time() * 1000), "seen": False, "gone": 0, "polls": 0,
             "windows": {x.get("hwnd") for x in self.windows}}
        self.watched.append(w)

        def poll():
            if w not in self.watched:
                return False
            w["polls"] += 1
            new_window = any(x.get("hwnd") not in w["windows"] and
                             x.get("hwnd") in getattr(self, "remote_windows", {}) for x in self.windows)
            if window["closed"] or new_window:
                self.watched.remove(w)
                return False
            if w["polls"] > LAUNCH_WATCH_POLLS:
                self.watched.remove(w)
                self.ended_launches = self.ended_launches[-4:] + [w]
                self.remote.update(window["token"], "ended")
                return False

            def answered(reply):
                if w not in self.watched or not isinstance(reply, dict) or reply.get("type") != "running":
                    return
                if reply.get("running"):
                    w["seen"], w["gone"] = True, 0
                    return
                # Started and already gone before it was ever seen running
                # (windoesnot-guest notes every start).
                if reply.get("started"):
                    w["seen"] = True
                if w["seen"]:
                    w["gone"] += 1
                if w["gone"] >= LAUNCH_GONE_POLLS:
                    self.watched.remove(w)
                    self.ended_launches = self.ended_launches[-4:] + [w]
                    log(name, "ended before it showed a window")
                    self.remote.update(window["token"], "ended")
            self.call_json("GuestRequest", (json.dumps({"type": "running", "path": path, "since": w["since_ms"]}),), "(s)",
                           answered, timeout=10)
            return True
        GLib.timeout_add(LAUNCH_WATCH_MS, poll)

    def remote_retry(self, token):
        """Try again on a loading window whose program ended: the same launch,
        in a new loading window."""
        for w in list(self.ended_launches):
            if w["window"]["token"] == token or (token and not w["window"]["token"]):
                self.ended_launches.remove(w)
                self.remote.cancel(token)
                self.launch(w["path"], w["args"], w["name"], w["app_id"], lambda message: None)
                return

    def wake_then_launch(self):
        """Wakes Windows, then starts every queued launch: inside the
        session when the connection is open, or with a new connection."""
        if self.waking or self.power_preparing:
            return
        self.waking = True

        def woke(reply):
            if not reply.get("ok"):
                self.waking = False
                pending, self.queue = self.queue, []
                self.record_problem("start", "Windows mode couldn't start.",
                                    details=reply.get("error") or reply.get("message"))
                for item in pending:
                    item[5](reply.get("message") or "Windows mode couldn't start. Try again, or restart the PC.")
                log("wake failed:", reply.get("error"))
                return
            if self.conn.open:
                self.waking = False
                pending, self.queue = self.queue, []
                for item in pending:
                    self.launch_in_session(*item, wake=reply)
                return
            # Where Windows is comes from the service; an agent that started
            # before it could answer asks again first, rather than connect
            # to nowhere.
            def connect():
                self.ask_devices(lambda: self.credentials(lambda creds: self.open_connection(creds, reply)),
                                 self.queue[0][:4] if self.queue else None)

            if self.host.get("guest_address"):
                connect()
            else:
                self.refresh_host(connect)

        self.call_json("Wake", done=woke)

    def open_app_window(self, app_id, name, program=""):
        """windoesnot-rdp's window for an app being opened: through the running
        client when the connection is open, or by starting the client now
        when it is not, so the window is there while Windows wakes. Returns
        what close_app_window() needs."""
        known = app_id in self.registry
        desktop_id = launchers.PREFIX + app_id if known else ""
        icon = launchers.PREFIX + app_id if known else ""
        window = {"token": 0, "spawned": False, "closed": False, "app": app_id}
        if self.conn.running:
            # Board 9.12: an app that opens within half a second of the click
            # (Windows awake, the app warm) opens without the loader.
            warm = self.conn.open and self.host.get("state") == "Running"

            def got(token):
                window["token"] = token or 0
                if window["closed"]:
                    self.remote.cancel(window["token"])
                elif window["token"]:
                    self.loading[window["token"]] = window
            self.remote.prepare(desktop_id, name, icon, program, 500 if warm else 0, got)
        else:
            reason = slow_reason(self.host.get("state"), name)
            window["spawned"] = self.conn.spawn(desktop_id, name, icon, reason, program)
        return window

    def close_app_window(self, window):
        if not window or window["closed"]:
            return
        window["closed"] = True
        if window["spawned"]:
            self.conn.abandon()
        self.remote.cancel(window["token"])

    def app_window_stage(self, app_id, stage):
        """News for the app's window: "almost" once its process is up."""
        for token, window in list(self.loading.items()):
            if window["app"] == app_id and not window["closed"]:
                self.remote.update(token, stage)

    def remote_window(self, window_id, title):
        """A window from windoesnot-rdp: which app it is decides its taskbar
        group, and its arrival is the launch's time to window."""
        now = time.monotonic()
        self.remote_windows[window_id] = (now, title)
        self.connection_seen(now)

        def found(app_id):
            app_id = app_id or self.app_for(getattr(self, "remote_processes", {}).get(window_id))
            if not app_id:
                # After a managed save, the Windows guest may not yet know the
                # process of a RAIL window. A title can identify a pending app
                # only after the guest has confirmed that launch.
                matches = [key for key, rec in self.launches.items()
                           if rec["info"].get("process_started") is not None
                           and self.title_matches_app(title, key)]
                app_id = matches[0] if len(matches) == 1 else None
            if app_id:
                self.remote.set_window_app(window_id, launchers.PREFIX + app_id)
                self.window_appeared(app_id, window_id, now, "window on screen")
        self.lookup_window(window_id, found)
        self.check_visible_launches()

    def remote_window_identified(self, window_id, image, aumid):
        self.remote_processes[window_id] = {"image": image, "aumid": aumid}
        if window_id in self.remote_windows:
            self.check_visible_launches()

    def remote_window_gone(self, window_id):
        self.remote_windows.pop(window_id, None)
        self.remote_processes.pop(window_id, None)

    def remote_loading(self, token, reason, window_id):
        window = self.loading.pop(token, None)
        if window and reason == "cancelled":
            # Cancel on board 9.13: the person stopped waiting. Windows keeps
            # going; the app simply opens without its loader if it still comes.
            window["closed"] = True
            log("launch cancelled from its window:", window["app"])

    def remote_close_stalled(self, window_id, pid, program):
        """A window closed on the desktop that Windows did not close, with
        nothing unsaved in it (windoesnot-rdp only asks then): its program is
        ended in the background, so nothing frozen is left behind."""
        log("window", hex(window_id), "did not close; ending", program, pid)
        self.call("EndProgram", (pid, program), "(us)", lambda r: log("end program:", r), timeout=60)

    def remote_details(self, token):
        try:
            subprocess.Popen(["windoesnot-settings", "--page", "windowsmode"], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            log("Settings couldn't open:", e)

    def show_starting(self, name, app_id):
        """The card that says Windows is starting (windoesnot-system-dialogs),
        whenever the app will wait more than a moment for Windows. The
        estimate is the last time the same path took on this PC."""
        lifecycle = self.host.get("state")
        if lifecycle == "Running" and self.conn.open:
            return
        came_from = {"Running": "running", "Paused": "paused", "Saved": "saved"}.get(lifecycle, "stopped")
        key = wake_key(came_from, "session" if self.conn.open else "new connection")
        seconds = self.wake_times.get(key) or DEFAULT_WAKE.get(key, 1)
        if seconds < 3 or self.starting is not None:
            return
        self.starting = {w.get("hwnd") for w in self.windows}
        icon = launchers.PREFIX + app_id if app_id in self.registry else ""
        self.dialogs("ShowWindowsStarting", GLib.Variant("(ssib)", (name, icon, int(round(seconds)), came_from == "stopped")))
        # Never left up by a launch that opens no window of its own.
        self.starting_timer = GLib.timeout_add_seconds(int(seconds * 3) + 60, lambda: (self.hide_starting(), False)[1])

    def hide_starting(self):
        if self.starting is None:
            return
        self.starting = None
        if self.starting_timer:
            GLib.source_remove(self.starting_timer)
            self.starting_timer = None
        self.dialogs("HideWindowsStarting", None)

    def dialogs(self, method, args):
        self.session.call("org.windoesnot.SystemDialogs", "/Dialogs", "org.windoesnot.SystemDialogs", method, args, None,
                          Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None, None)

    def watch_rail(self, program, tries=0):
        """A connection to a session Windows still had open gets, about
        every second time, the server's hello and then nothing: the client
        waits for a notice that never comes, asks for no program and
        shows no window, so the person sees an empty Windows desktop and
        the app never opens. Measured in the test VM: asking Windows to
        show its windows again, or disconnecting the session first, does
        not help, but the next connection usually works and then shows
        everything that is open. So RAIL_HELLO_WAIT seconds after the hello without
        the client's request for its program, the program is started
        through windoesnot-guest (it opens in the session whatever the
        client does) and the connection is made again, up to RAIL_TRIES times.
        Nothing is signed out while apps are open; with none open the
        session is signed out and started afresh instead (fresh_session)."""
        proc = self.conn.proc
        state = {"hello": None, "tries": tries}

        def check():
            if self.conn.proc is not proc or not self.conn.running:
                return False
            hello, asked = self.conn.rail()
            if asked:
                return False
            now = time.monotonic()
            if hello and state["hello"] is None:
                state["hello"] = now
            if state["hello"] is None:
                # No hello at all: the sign-in is stuck (about the same cure, a new connection). A slow sign-in
                # is normal for a while, so this waits longer than for the hello that comes without the rest.
                if now - started < 45:
                    return True
                self.recover_rail(program, state)
                return False
            if now - state["hello"] < RAIL_HELLO_WAIT:
                return True
            self.recover_rail(program, state)
            return False

        started = time.monotonic()
        GLib.timeout_add(1000, check)

    def recover_rail(self, program, state):
        state["tries"] += 1
        if state["tries"] > RAIL_TRIES:
            log("the connection to Windows still shows no windows after", state["tries"] - 1, "new tries")
            self.record_problem("connection", "Windows mode lost its connection to Windows.",
                                details=f"No windows after {state['tries'] - 1} reconnection attempts")
            return
        log("the connection got Windows' hello and no more; connecting again (try", state["tries"], ")")
        # The service checks again that no app is open before signing out.
        if (program and not any(self.app_for(w) for w in self.windows)
                and not self.connection_app_seen):
            self.fresh_session(program, state)
            return
        if program and state["tries"] == 1:
            path, args, name = program[:3]

            def launched(reply):
                if reply.get("type") != "launched":
                    log("the program couldn't be started:", name, reply)
            self.call_json("Launch", (path, args, ""), "(sass)", launched, timeout=110)

        def again():
            self.conn.stop_now()

            def go(creds):
                if not creds.get("password") or self.conn.running:
                    return
                args = rdp.resume_arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389), creds["account"],
                                            creds.get("domain", ""), drive=self.drive_folder(), devices=self.device_setting(),
                                            clipboard=bool(self.options.get("clipboard")), printers=bool(self.options.get("printers")))
                try:
                    self.conn.start(args, creds["password"])
                    self.watch_rail(None, state["tries"])
                except OSError as e:
                    log("couldn't connect to Windows again:", e)
                    self.record_problem("connection", "Windows mode couldn't reconnect to Windows.", details=str(e))
            self.ask_devices(lambda: self.credentials(go))
            return False
        GLib.timeout_add(RAIL_AGAIN_MS, again)

    def fresh_session(self, program, state):
        """A stuck connection with no Windows app open: nothing is lost by
        signing the session out (Host.EndIdleSession), and a fresh sign-in
        then starts the app. A stuck session can stay stuck through any
        number of new connections (six measured), a fresh one has not been."""
        path, args, name, app_id = program
        self.conn.stop_now()

        def signed_out(result):
            log("the stuck session:", result)
            GLib.timeout_add(RAIL_AGAIN_MS, lambda: (self.ask_devices(lambda: self.credentials(go)), False)[1])

        def go(creds):
            if not creds.get("password") or self.conn.running:
                return
            rdp_args = rdp.arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389), creds["account"],
                                     creds.get("domain", ""), name, path, args, drive=self.drive_folder(),
                                     clipboard=bool(self.options.get("clipboard")),
                                     printers=bool(self.options.get("printers")), devices=self.device_setting())
            try:
                self.conn.start(rdp_args, creds["password"])
                self.connection_devices = self.device_setting()
                self.connection_app = app_id
                self.connection_app_seen = False
                self.watch_rail(program, state["tries"])
            except OSError as e:
                log("couldn't connect to Windows again:", e)
                self.record_problem("connection", "Windows mode couldn't reconnect to Windows.", details=str(e))

        # The service signs nothing out while it counts a connection open.
        self.call("ConnectionChanged", (False,), "(b)",
                  done=lambda _: self.call("EndIdleSession", done=signed_out, timeout=60))

    def launch_in_session(self, path, args, name, app_id, started, done, wake):
        if self.options.get("devices", "ask") == "ask" and self.needs_devices(path, name, app_id):
            if self.device_answer is None:
                self.ask_devices(lambda: self.launch_in_session(path, args, name, app_id, started, done, wake),
                                 (path, args, name, app_id))
                return
            if self.device_answer == "always" and self.connection_devices != "always":
                if (not any(self.app_for(w) != "" for w in self.windows)
                        and (self.connection_app in (None, app_id)
                             or self.connection_app_seen)):
                    self.conn.stop_now()
                    self.queue.append((path, args, name, app_id, started, done))
                    self.wake_then_launch()
                    return
                self.notify(t("Camera and microphone will be available the next time Windows mode starts."))
        self.start_timing(app_id, started, {"from": wake.get("from"), "wake_seconds": wake.get("seconds"), "via": "session"})

        # A connection that has only just opened is still signing in, and the
        # session helper starts after that: a cold sign-in can take a good
        # while, so the launch waits for the session up to a time limit.
        deadline = time.monotonic() + SESSION_WAIT

        def attempt():
            if not self.conn.running:
                # The connection ended while this launch waited for its session
                # (the last app was closed just as this one was opened, and
                # Windows signed the session out): it opens again, with this
                # app, rather than wait for a session nothing will bring.
                log("the connection ended before", name, "could open; opening it again")
                self.queue.append((path, args, name, app_id, started, done))
                self.wake_then_launch()
                return

            def got(reply):
                if reply.get("type") == "launched":
                    self.mark(app_id, "process_started")
                    self.app_window_stage(app_id, "almost")
                    self.mark(app_id, "warm", bool(reply.get("warm")))
                    self.check_visible_launches()
                    self.wait_for_visible(app_id, done)
                elif reply.get("error") in ("no-session", "not-connected", "timeout") and time.monotonic() < deadline:
                    # The guest session helper can appear between polls after
                    # sign-in; retry promptly so the first app need not wait
                    # another quarter second before Windows starts it.
                    GLib.timeout_add(100, lambda: (attempt(), False)[1])
                else:
                    log("launch failed:", reply)
                    self.record_problem("app", "That Windows app didn't open.", name, json.dumps(reply))
                    done("That Windows app didn't open. Try again.")
            self.call_json("Launch", (path, args, ""), "(sass)", got, timeout=110)
        attempt()

    def drive_folder(self):
        try:
            return paths.drive_folder(self.shared_folders(), config.user_data_dir())
        except OSError as e:
            log("shared folders:", e)
            return None

    def m_set_product_key(self, sender, key, defer):
        def done(reply):
            self.refresh_host()
            defer.done(reply if isinstance(reply, str) else "Windows mode's background service didn't answer.")
        # Windows may have to start from off before the key can go in.
        self.call("SetProductKey", (key,), "(s)", done, timeout=840)
        return defer

    def m_open_desktop(self, sender, defer):
        """The whole Windows desktop, for things only it can do (Windows'
        own settings, an installer that needs it). The app connection
        closes first: the desktop takes the one session over."""
        def woke(reply):
            if not reply.get("ok"):
                defer.done(reply.get("message") or "Windows mode couldn't start. Try again, or restart the PC.")
                return

            def signed(creds):
                if not creds.get("password"):
                    defer.done("Windows mode couldn't sign in to Windows. Restart the PC, then try again.")
                    return
                self.conn.stop_now()
                self.end_preparing()
                # Asked again while one is still running: either its window
                # closed and FreeRDP never exited (seen after Windows showed
                # an error), which used to leave the button doing nothing
                # until the PC restarted, or it is open behind other windows.
                # Either way a new one takes the session over in front.
                if self.desktop.running:
                    log("the Windows desktop's last connection was still running; starting a new one")
                    self.desktop.stop_now()
                args = rdp.desktop_arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389),
                                             creds["account"], creds.get("domain", ""), drive=self.drive_folder(),
                                             clipboard=bool(self.options.get("clipboard")),
                                             printers=bool(self.options.get("printers")), devices=self.device_setting())
                try:
                    self.desktop.start(args, creds["password"])
                except OSError as e:
                    defer.done(f"The Windows desktop couldn't open. ({e.strerror})")
                    return
                defer.done("")
            self.ask_devices(lambda: self.credentials(signed))

        if self.removing:
            return REMOVING
        if self.activation:
            return ACTIVATING
        self.call_json("Wake", done=woke)
        return defer

    def m_activate_with_account(self, sender, defer):
        """Settings' Use a licence on my Microsoft account: the service makes
        a second Windows account just for this (activation.py), and the whole
        desktop opens signed in to it for Microsoft's troubleshooter. The
        app connection and any Windows desktop close first, since Windows
        shows one session at a time; their apps keep running and come back
        afterwards."""
        if self.removing:
            return REMOVING
        if self.activation:
            return ""
        self.activation = "starting"
        self.activation_result = None
        self.changed()

        def started(reply):
            if not reply.get("password"):
                self.activation = None
                if reply.get("activated"):
                    self.activation_result = {"activated": True, "already": True, "message": ""}
                    self.refresh_host()
                    defer.done("")
                    return
                self.changed()
                defer.done(reply.get("message") or "Windows mode's background service didn't answer. Restart the PC, then try again.")
                return
            account = reply["account"]
            self.activation_account = account
            self.keyring.memory[account] = reply["password"]
            dbusutil.in_thread(self.keyring.put, account, reply["password"])
            self.conn.stop_now()
            self.end_preparing()
            self.desktop.stop_now()
            if self.activation_desktop.running:
                self.activation_desktop.stop_now()
            args = rdp.desktop_arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389), account,
                                         reply.get("domain", ""), title="Activate Windows")
            self.activation = "open"
            try:
                self.activation_desktop.start(args, reply["password"])
            except OSError as e:
                self.finish_activation("failed")
                defer.done(f"The Windows desktop couldn't open. ({e.strerror})")
                return
            self.activation_timer = GLib.timeout_add_seconds(ACTIVATION_CHECK_SECONDS, self.check_activation)
            self.refresh_host()
            defer.done("")

        # Windows may have to start from off, then the account is made.
        self.call_json("ActivationStart", done=started, timeout=840)
        return defer

    def check_activation(self):
        if self.activation != "open":
            self.activation_timer = None
            return False

        def got(reply):
            if self.activation != "open":
                return
            if reply.get("activated"):
                log("Windows says it is activated")
                self.finish_activation("activated")
            elif reply.get("active") is False:
                # The service ended it itself: its hour was up.
                self.finish_activation("expired")
        self.call_json("ActivationCheck", done=got, timeout=90)
        return True

    def activation_desktop_changed(self, is_open):
        if not is_open and self.activation == "open":
            self.finish_activation("closed")

    def m_end_activation(self, sender, defer):
        """Done or Cancel in Settings."""
        if self.activation in (None, "starting"):
            return ""
        self.finish_activation("done", defer.done)
        return defer

    def m_activation_password(self, sender):
        """For the one time Windows asks for the account's current password
        (turning it into a Microsoft account), and only while it exists."""
        if self.activation != "open" or not self.activation_account:
            return ""
        return self.keyring.memory.get(self.activation_account, "")

    def finish_activation(self, why, done=None):
        """The desktop closes and the service signs the account out, deletes
        it and its profile and protects Windows mode's own account again.
        Windows is asked once more first, so Done pressed straight after
        the troubleshooter still counts."""
        if self.activation == "ending":
            if done:
                done("")
            return
        self.activation = "ending"
        if self.activation_timer:
            GLib.source_remove(self.activation_timer)
            self.activation_timer = None
        self.activation_desktop.close()
        self.changed()
        account = self.activation_account

        def ended(reply, activated):
            message = reply if isinstance(reply, str) else \
                "Windows mode's background service didn't answer. It removes the extra account by itself when it next starts."
            self.activation = None
            self.activation_account = None
            if account:
                dbusutil.in_thread(self.keyring.forget, account)
            self.activation_result = {"activated": activated, "message": message}
            log("activation ended:", why, "activated" if activated else "not activated", message)
            self.refresh_host()
            self.reopen_windows(within=60)
            if done:
                done("")

        def checked(reply):
            activated = bool(reply.get("activated")) or why == "activated"
            self.call("ActivationEnd", done=lambda r: ended(r, activated), timeout=420)

        if why in ("activated", "restarted", "failed"):
            checked({"activated": why == "activated"})
        else:
            self.call_json("ActivationCheck", done=checked, timeout=90)

    def device_setting(self):
        """Camera and microphone for the next connection: the setting, or,
        while it is "ask", this session's answer (none yet: neither)."""
        devices = self.options.get("devices", "ask")
        if devices in ("always", "never"):
            return devices
        return self.device_answer or "never"

    def needs_devices(self, path, name, app_id):
        """Recognise calling and recording apps by Start ID, executable or name."""
        entry = getattr(self, "registry", {}).get(app_id, {})
        candidates = {str(app_id).lower(), str(name).lower(), str(entry.get("name", "")).lower(),
                      launchers.exe_stem(path), launchers.exe_stem(entry.get("target", ""))}
        known = ("teams", "msteams", "zoom", "zoomus", "skype", "webex", "discord", "slack",
                 "whatsapp", "signal", "obs", "obs64", "obs32", "audacity", "windowscamera",
                 "microsoft.windowscamera", "camera", "soundrecorder", "voicerecorder",
                 "microsoft.windows.soundrecorder", "microsoft teams", "obs studio", "windows camera",
                 "voice recorder", "sound recorder", "signal desktop", "skype for business", "lync",
                 "kamera", "windows-kamera", "sprachrekorder")
        if any(value == key or value.startswith(key + ".") or value.startswith(key + "-")
               for value in candidates for key in known):
            return True
        # A compatibility entry can override the built-in list for new apps.
        info = {"file": os.path.basename(path.replace("\\", "/")), "product": name}
        match = compat.lookup(info, compat.load_db())
        return bool(match and match.get("devices"))

    def ask_devices(self, then, program=None):
        """Ask only for a program that needs camera or microphone."""
        if (self.options.get("devices", "ask") != "ask" or self.device_answer
                or not program or not self.needs_devices(program[0], program[2], program[3])):
            then()
            return
        if not getattr(self, "device_waiting", None):
            self.device_waiting = []
        self.device_waiting.append(then)
        if len(self.device_waiting) > 1:
            return

        def answered(pid, status, out):
            GLib.spawn_close_pid(pid)
            reply = b""
            try:
                reply = out.read()
                out.close()
            except OSError as e:
                log("camera and microphone question:", e)
            words = reply.decode(errors="replace").split()
            self.device_answer = "always" if words[:1] == ["always"] else "never"
            log("camera and microphone:", self.device_answer, "(remembered)" if "remember" in words else "")
            if "remember" in words:
                self.options["devices"] = self.device_answer
                config.write_json(config.user_config_file(), self.options)
                self.changed()
            waiting, self.device_waiting = self.device_waiting, []
            for callback in waiting:
                callback()

        try:
            child = subprocess.Popen(["windoesnot-windows-program", "--ask-devices"], stdout=subprocess.PIPE,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            log("camera and microphone question:", e)
            self.device_answer = "never"
            waiting, self.device_waiting = self.device_waiting, []
            for callback in waiting:
                callback()
            return
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, child.pid, answered, child.stdout)

    def credentials(self, done):
        """The account and its password: from the keyring (secret-tool, which
        KWallet can keep waiting for seconds, so off the main loop) or else
        from the service."""
        account = self.host.get("account", "windoesnot")
        self.trust_current_windows()

        def looked_up(pw):
            if isinstance(pw, str) and pw:
                done({"account": account, "password": pw, "domain": self.host.get("computer_name", "")})
                return

            def got(reply):
                if reply.get("password"):
                    dbusutil.in_thread(self.keyring.put, reply["account"], reply["password"])
                done(reply)
            self.call_json("Credentials", done=got, timeout=120)
        if account in self.keyring.memory:
            looked_up(self.keyring.memory[account])
        else:
            dbusutil.in_thread(self.keyring.get, account, done=looked_up)

    def trust_current_windows(self):
        """Each setup makes a new Windows with a certificate of its own, which
        FreeRDP would refuse as changed. The certificate trusted for the
        last Windows is forgotten once per setup, by the time it finished,
        before the first connection to the new one."""
        finished = (self.host.get("setup") or {}).get("finished")
        if not finished or not self.host.get("guest_address"):
            return
        marker = os.path.join(config.user_data_dir(), "certificate-for.json")
        if (config.read_json(marker, {}) or {}).get("finished") == finished:
            return
        if rdp.forget_certificate(self.host["guest_address"], self.host.get("rdp_port", 3389)):
            log("forgot the certificate of the Windows set up before this one")
        try:
            config.write_json(marker, {"finished": finished})
        except OSError as e:
            log("certificate:", e)

    def m_remove(self, sender, defer):
        """Settings' Remove Windows mode: Windows and everything in it go,
        with its Start entries, file types and saved sign-in, and Windows
        mode is back to not set up, ready to set up again. The service asks
        for an administrator's password and does the deleting; documents
        are in the person's own folders, which Windows only borrowed."""
        if self.removing:
            return REMOVING
        self.removing = True
        self.changed()

        def removed(reply):
            if reply is None or isinstance(reply, GLib.Error):
                self.removing = False
                self.refresh_host()
                defer.done("Windows mode's background service didn't answer. Restart the PC, then try again.")
                return
            if reply:
                self.removing = False
                self.refresh_host()
                defer.done(reply)
                return
            self.queue = []
            self.conn.close()
            self.desktop.close()
            self.end_preparing()
            self.hide_starting()
            self.forget_windows()
            self.removing = False
            self.refresh_host(lambda: defer.done(""))
        # The administrator's password is asked for first, and may take a while.
        self.call("Remove", None, None, removed, timeout=1800)
        return defer

    def forget_windows(self):
        """What this person's side kept about the Windows that was removed."""
        account = self.host.get("account", "windoesnot")
        try:
            launchers.remove_all()
        except OSError as e:
            log("Start entries:", e)
        self.registry = {}
        self.windows = []
        self.launches = {}
        self.last_launch = None
        self.last_app = None
        self.history = {}
        self.wake_times = {}
        self.installers = {}
        self.installed_since_refresh = False
        self.refreshed = False
        for name in ("history.json", "wake-times.json", "launches.jsonl", "certificate-for.json"):
            try:
                os.remove(os.path.join(config.user_data_dir(), name))
            except OSError:
                pass
        if self.host.get("guest_address"):
            rdp.forget_certificate(self.host["guest_address"], self.host.get("rdp_port", 3389))
        dbusutil.in_thread(self.keyring.forget, account)
        log("Windows was removed; Windows mode is ready to set up again")

    def open_connection(self, creds, wake):
        pending, self.queue = self.queue, []
        self.waking = False
        if not pending:
            return
        if not creds.get("password"):
            self.record_problem("connection", "Windows mode couldn't sign in to Windows.",
                                details="No stored sign-in password")
            for item in pending:
                item[5]("Windows mode couldn't sign in to Windows. Restart the PC, then try again.")
            return
        if self.conn.open:
            for item in pending:
                self.launch_in_session(*item, wake=wake)
            return
        path, args, name, app_id, started, done = pending[0]
        info = {"from": wake.get("from"), "wake_seconds": wake.get("seconds"), "via": "new connection"}
        if isinstance(wake.get("stages"), dict):
            info["wake_stages"] = wake["stages"]
        self.start_timing(app_id, started, info)
        self.mark(app_id, "connection_started")
        rdp_args = rdp.arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389), creds["account"], creds.get("domain", ""),
                                 name, path, args, drive=self.drive_folder(),
                                 clipboard=bool(self.options.get("clipboard")),
                                 printers=bool(self.options.get("printers")), devices=self.device_setting())
        try:
            self.conn.start(rdp_args, creds["password"])
            self.connection_devices = self.device_setting()
            self.connection_app = app_id
            self.connection_app_seen = False
        except OSError as e:
            self.record_problem("app", "That Windows app didn't open.", name, str(e))
            done(f"Windows mode couldn't open {name}. ({e.strerror})")
            return
        self.watch_rail((path, args, name, app_id))
        self.wait_for_visible(app_id, done, delay=45)
        for item in pending[1:]:
            self.launch_in_session(*item, wake=wake)
        if not self.refreshed:
            self.refreshed = True
            GLib.timeout_add_seconds(30, lambda: (self.m_refresh(None), False)[1])

    # D-Bus methods.
    def shown_windows(self):
        """Guest windows that RAIL actually mapped to the desktop."""
        return [w for w in self.windows if isinstance(w, dict) and w.get("hwnd") in self.remote_windows
                and w.get("visible", True) and not w.get("tool") and not w.get("owner")]

    def status(self):
        h = self.host
        setup = h.get("setup") or {}
        state = {"NotInstalled": "none", "SettingUp": "setup", "Error": "failed"}.get(h.get("state"), "ready" if h else "")
        if setup.get("running"):
            state = "failed" if setup.get("failed") else "setup"
        elif setup and setup.get("stage") != "done" and state == "ready":
            # A virtual PC is there but setup never finished with it (setup
            # was stopped part way): not ready, and the wizard offers to
            # start over.
            state = "failed"
        shown_windows = self.shown_windows()
        open_ids = {self.app_for(w) for w in shown_windows}
        options = dict(setup.get("options") or {})
        # In Settings' words (board 9.8).
        options["whenIdle"] = {"keep": "memory", "save": "disk"}.get(h.get("when_idle"), h.get("when_idle"))
        options["folders"] = self.shared_folders()
        options["printers"] = bool(self.options.get("printers"))
        options["clipboard"] = bool(self.options.get("clipboard"))
        options["devices"] = self.options.get("devices", "ask")
        return {
            "state": state,
            # Board 9.5's progress while setting up (setup.py).
            "stages": setup.get("stages") or [],
            "percent": setup.get("percent", 0),
            "left": setup.get("left", ""),
            "paused": bool(setup.get("paused")),
            "problem": setup.get("problem"),
            "notice": setup.get("notice"),
            "licence": setup.get("licence") or {},
            "options": options,
            "apps": [{"id": i, "name": a["name"], "icon": launchers.PREFIX + i, "open": i in open_ids}
                        for i, a in sorted(self.registry.items(), key=lambda kv: kv[1]["name"].lower())],
            "lifecycle": h.get("state"),
            "diskBytes": h.get("disk_bytes") or 0,
            "memoryPending": bool(h.get("memory_pending")),
            "options_pending": self.options_pending,
            "vm": h.get("vm"),
            "connection": self.conn.open,
            # Windows of apps only: Windows' own shell and helper windows are not something the person has open.
            "windows": sum(1 for w in shown_windows if self.app_for(w) != ""),
            "openFiles": bool(self.options.get("open_files")),
            "idleIn": h.get("idle_in"),
            "lastLaunch": self.last_launch,
            "lastHostAction": h.get("last"),
            # For the taskbar's Windows mode panel.
            "starting": self.waking or self.starting is not None,
            "openApps": launchers.open_windows(shown_windows, self.registry),
            "lastApp": self.app_summary(launchers.last_app(self.registry, self.last_app, self.history)),
            "progressRequests": self.progress_requests,
            "removing": self.removing,
            # Settings' Microsoft account activation: starting, open, ending
            # or "", and how the last one went ({activated, message}).
            "activation": {"state": self.activation or "", "result": self.activation_result},
        }

    def app_summary(self, app_id):
        app = self.registry.get(app_id)
        return {"id": app_id, "name": app["name"]} if app else None

    def m_status(self, sender):
        return json.dumps(self.status())

    @staticmethod
    def _localize_reply(method, value):
        if not isinstance(value, str) or not value:
            return value
        if method in ("Status", "Problems", "RunFile", "UninstallApp"):
            try:
                return json.dumps(i18n.localize_fields(json.loads(value)))
            except ValueError:
                pass
        return i18n.localize(value)

    def m_problems(self, sender):
        return json.dumps(problems.read())

    def m_clear_problems(self, sender):
        problems.clear()
        return ""

    def m_launch(self, sender, app_id, files, defer):
        app = self.registry.get(app_id)
        if not app:
            return "That Windows app isn't installed any more."
        self.count_launch(app_id)
        guest, _ = self.guest_paths(files)
        if any(g is None for g in guest):
            return "Windows apps can only open files in your shared folders. Move it to Documents, then try again."
        args = split_arguments(app.get("arguments", "")) + guest
        self.launch_installed(app["target"], args, app["name"], app_id, defer.done)
        return defer

    def m_launch_program(self, sender, path, args, defer):
        app_id = launchers.app_id_for_image(path, self.registry)
        name = self.registry[app_id]["name"] if app_id in self.registry else launchers.exe_stem(path) or "Windows app"
        self.launch_installed(path, list(args), name, app_id, defer.done)
        return defer

    def launch_installed(self, path, args, name, app_id, done):
        """Check a Start-menu program's PE once, installing missing runtimes first."""
        if not app_id or not path.lower().endswith(".exe"):
            self.launch(path, args, name, app_id, done)
            return
        checked = self.options.get("runtime_checked") or {}
        if not isinstance(checked, dict):
            checked = {}
        if checked.get(app_id) == path:
            self.launch(path, args, name, app_id, done)
            return
        preparing = {"process": None}

        def finish(remember):
            process = preparing["process"]
            if process and process.poll() is None:
                process.terminate()
            if remember:
                checked[app_id] = path
                self.options["runtime_checked"] = checked
                config.write_json(config.user_config_file(), self.options)
            self.launch(path, args, name, app_id, done)

        def needs_ready(reply):
            if not reply.get("ok"):
                log("runtime scan:", reply.get("error"))
                finish(False)
                return
            names = [name for name in reply.get("needs", []) if isinstance(name, str)]
            if not names:
                finish(True)
                return
            try:
                preparing["process"] = subprocess.Popen(
                    ["windoesnot-windows-program", "--preparing", name],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as exc:
                log("preparing dialog:", exc)
            def installed(answer):
                if not answer.get("ok"):
                    log("runtimes:", answer.get("error"))
                finish(bool(answer.get("ok")))
            self.call_json("Runtimes", (",".join(names),), "(s)", installed, timeout=1900)

        def woke(reply):
            if not reply.get("ok"):
                finish(False)
                return
            self.call_json("RuntimeNeeds", (path,), "(s)", needs_ready, timeout=180)
        self.call_json("Wake", done=woke, timeout=180)

    def m_uninstall_app(self, sender, app_id, defer):
        """Settings' Uninstall for a Windows app. A Store app is removed
        inside Windows at once; any other program's own uninstaller opens
        in a window like an installer, and its Start entry goes once that
        window closes. The answer is JSON: "removed" (gone already),
        "opened" (its uninstaller is on screen) or a message."""
        def answer(state, message=""):
            defer.done(json.dumps({"state": state, "message": message}))

        if self.removing:
            return json.dumps({"state": "failed", "message": REMOVING})
        app = self.registry.get(app_id)
        if not app:
            return json.dumps({"state": "removed", "message": ""})
        name = app.get("name") or "That app"
        deadline = time.monotonic() + SESSION_WAIT

        def found(reply):
            kind = reply.get("type")
            if kind == "uninstalled" or reply.get("error") == "not-installed":
                self.m_refresh(None)
                answer("removed")
            elif kind == "uninstaller" and reply.get("program"):
                program = reply["program"]
                self.installers[launchers.exe_stem(program)] = False
                self.installed_since_refresh = True
                self.launch(program, split_arguments(reply.get("arguments", "")), name, "installer",
                            lambda message: answer("failed", message) if message else answer("opened"))
            elif reply.get("error") in ("not-connected", "timeout") and time.monotonic() < deadline:
                # Windows has only just started: windoesnot-guest connects soon.
                GLib.timeout_add_seconds(2, lambda: (ask(), False)[1])
            elif reply.get("error") == "no-uninstaller":
                answer("failed", f"Windows doesn't list an uninstaller for {name}. Open the Windows desktop from Windows mode "
                       "in Settings and remove it in Windows' own Settings.")
            else:
                log("uninstall failed:", reply)
                answer("failed", f"{name} couldn't be uninstalled. Try again.")

        def ask():
            self.call_json("Uninstall", (app["target"],), "(s)", found, timeout=210)

        def woke(reply):
            if not reply.get("ok"):
                answer("failed", reply.get("message") or "Windows mode couldn't start. Try again, or restart the PC.")
                return
            ask()

        self.call_json("Wake", done=woke)
        return defer

    def m_run_installer(self, sender, host_path, defer):
        """App Bridge and wild-run hand Windows installers here: the file is
        staged in the internal RDP drive unless Windows can already see it."""
        if not os.path.isfile(host_path):
            return "That file isn't there any more."
        guest, _ = self.guest_paths([host_path])
        copy = None
        if guest[0] is None:
            try:
                copy = paths.copy_into(host_path, paths.installer_folder(config.user_data_dir()))
            except OSError:
                return "The installer couldn't be copied. Check there's space on this PC."
            guest = [f"{self.host.get('drive', 'Z')}:\\Installer\\{os.path.basename(copy)}"]
        name = os.path.basename(host_path)
        is_appx = name.lower().endswith((".msix", ".appx", ".msixbundle", ".appxbundle"))
        stem = "msiexec" if name.lower().endswith(".msi") else "powershell" if is_appx else launchers.exe_stem(name)
        self.installers[stem] = False
        if copy:
            self.installer_copies.setdefault(stem, []).append(copy)
        self.installed_since_refresh = True
        def launched(message):
            if message and copy:
                self.installer_copies[stem].remove(copy)
                try:
                    os.unlink(copy)
                except OSError as e:
                    log("installer copy:", e)
            defer.done(message)
        if name.lower().endswith(".msi"):
            self.launch(r"C:\Windows\System32\msiexec.exe", ["/i", guest[0]], name, "installer", launched)
        elif is_appx:
            # PowerShell installs AppX/MSIX packages; quote apostrophes for its
            # single-quoted string syntax. The path was mapped into the guest.
            quoted = guest[0].replace("'", "''")
            self.launch(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                        ["-NoProfile", "-Command", f"Add-AppxPackage -Path '{quoted}'"],
                        name, "installer", launched)
        else:
            self.launch(guest[0], [], name, "installer", launched)
        return defer

    def m_run_file(self, sender, host_path, mode, defer):
        """Complete a quiet install or portable import before answering JSON."""
        def progress(phase):
            if hasattr(self, "export"):
                self.export.emit("FileProgress", "(s)", json.dumps({"file": host_path, "phase": phase}))

        if mode not in ("silent", "portable") or not os.path.isfile(host_path):
            return json.dumps({"ok": False, "error": "invalid file or mode"})
        info = compat.identify(host_path, check_signature=False)
        kind = info.get("installer")
        if mode == "silent" and kind not in install.SILENT_TYPES:
            return json.dumps({"ok": False, "error": "unknown installer", "interactive": True})
        if mode == "portable" and not info.get("portable"):
            return json.dumps({"ok": False, "error": "not a portable program"})
        folder = paths.installer_folder(config.user_data_dir())
        progress("staging")
        whole = mode == "portable" and install.portable_folder(
            host_path, os.path.expanduser("~"), list(paths.user_dirs().values()))
        try:
            if whole:
                copy, cleanup = paths.copy_program_folder(host_path, folder)
                guest = f"{self.host.get('drive', 'Z')}:\\Installer\\{os.path.basename(cleanup)}\\{os.path.basename(copy)}"
            else:
                copy = cleanup = paths.copy_into(host_path, folder)
                guest = f"{self.host.get('drive', 'Z')}:\\Installer\\{os.path.basename(copy)}"
        except OSError:
            return json.dumps({"ok": False, "error": "The installer couldn't be copied. Check there's space on this PC."})
        before_apps = set(self.registry)

        def finish(reply):
            try:
                if reply.get("error") != "timeout":
                    if os.path.isdir(cleanup):
                        shutil.rmtree(cleanup)
                    else:
                        os.unlink(cleanup)
            except OSError as e:
                log("installer cleanup:", e)
            if reply.get("ok"):
                progress("refreshing")
                def got(apps_reply):
                    apps = apps_reply.get("apps")
                    if isinstance(apps, list):
                        self.registry = launchers.write_all(apps)
                        launchers.set_defaults(self.registry, bool(self.options.get("open_files")))
                        new_apps = [x for x in self.registry if x not in before_apps]
                        if new_apps:
                            reply["app"] = new_apps[0]
                        else:
                            label = install.portable_name(info).casefold()
                            matching = [x for x, app in self.registry.items()
                                        if app.get("name", "").casefold() == label]
                            if matching:
                                reply["app"] = matching[0]
                        self.changed()
                    progress("done")
                    defer.done(json.dumps(reply))
                self.call_json("Apps", (True,), "(b)", got, timeout=180)
                return
            else:
                reply.setdefault("interactive", mode == "silent")
                progress("failed")
            defer.done(json.dumps(reply))

        def operation(script, callback):
            deadline = time.monotonic() + 90
            def attempt():
                def answered(reply):
                    if reply.get("error") in ("no-session", "not-connected") and time.monotonic() < deadline:
                        GLib.timeout_add_seconds(2, lambda: (attempt(), False)[1])
                    else:
                        callback(reply)
                self.call_json("Operation", (json.dumps({"type": "operation", "script": script}),),
                               "(s)", answered, timeout=960)
            attempt()

        # What the program needs that Windows doesn't bring (Visual C++,
        # .NET): installed first, so it starts (compat.runtime_needs).
        needs = compat.runtime_needs(host_path)

        def ready(message):
            if message:
                finish({"ok": False, "error": message})
                return
            if not needs:
                go()
                return
            progress("runtimes")
            def prepared(reply):
                # Carried on either way: the program may still run, and
                # the installer may bring what it needs itself.
                if not reply.get("ok"):
                    log("runtimes:", reply.get("error"))
                go()
            self.call_json("Runtimes", (",".join(needs),), "(s)", prepared, timeout=1900)

        def go():
            if mode == "portable":
                progress("installing")
                operation(install.portable_script(guest, install.portable_name(info), whole), finish)
            elif kind in ("msix", "squirrel"):
                progress("installing")
                operation(install.user_script(guest, kind), finish)
            elif kind in ("inno", "nsis"):
                # Elevated in the person's session, without a question
                # while it runs (install.quiet_elevation_script).
                progress("installing")
                def raised(reply):
                    if not reply.get("ok"):
                        finish({"ok": False, "error": reply.get("error") or "Windows didn't allow the installation.",
                                "interactive": True})
                        return
                    # An elevated process doesn't see the session's
                    # redirected drive, so the installer is copied to local
                    # storage first, as for SYSTEM installs below.
                    target = (f"C:\\Users\\{self.host.get('account', 'windoesnot')}\\AppData\\Local\\WinDoesNot\\Stage\\"
                              f"{uuid.uuid4().hex}\\installer{os.path.splitext(copy)[1].lower()}")
                    stage = install.stage_script(guest, target)
                    def installed(result):
                        def lowered(_):
                            operation(f"Remove-Item -LiteralPath (Split-Path {install.ps_quote(target)}) -Recurse -Force -ErrorAction SilentlyContinue; exit 0",
                                      lambda _: finish(result))
                        self.call_json("QuietElevation", (False,), "(b)", lowered, timeout=90)
                    def staged(copied):
                        if not copied.get("ok"):
                            installed(copied)
                            return
                        operation(install.user_script(target, kind, elevate=True), installed)
                    operation(stage, staged)
                self.call_json("QuietElevation", (True,), "(b)", raised, timeout=90)
            else:
                target = (f"C:\\Users\\{self.host.get('account', 'windoesnot')}\\AppData\\Local\\WinDoesNot\\Stage\\"
                          f"{uuid.uuid4().hex}\\installer{os.path.splitext(copy)[1].lower()}")
                stage = install.stage_script(guest, target)
                def staged(reply):
                    if not reply.get("ok"):
                        finish(reply)
                        return
                    def installed(result):
                        operation(f"Remove-Item -LiteralPath (Split-Path {install.ps_quote(target)}) -Recurse -Force -ErrorAction SilentlyContinue; exit 0",
                                  lambda _: finish(result))
                    self.call_json("InstallMachine", (target, kind), "(ss)", installed, timeout=960)
                    progress("installing")
                operation(stage, staged)

        # Establish the RemoteApp session and its redirected Installer drive.
        # The short lived command has no visible installer window.
        progress("starting")
        self.launch(r"C:\Windows\System32\cmd.exe", ["/c", "exit"], "Windows", "installer", ready)
        return defer

    def m_outside(self, sender, files):
        guest, _ = self.guest_paths(files)
        return [f for f, g in zip(files, guest) if g is None]

    def m_copy(self, sender, files):
        _, mapping = self.guest_paths(files)
        docs = mapping.get("Documents")
        out = []
        for f in files:
            try:
                out.append(paths.copy_into(f, docs) if docs else "")
            except OSError:
                out.append("")
        return out

    def m_refresh(self, sender, defer=None):
        def got(reply):
            apps = reply.get("apps")
            if not isinstance(apps, list):
                msg = "Windows mode couldn't list its apps. Try again when Windows mode is running."
            else:
                self.registry = launchers.write_all(apps)
                launchers.set_defaults(self.registry, bool(self.options.get("open_files")))
                self.push_warm()
                msg = ""
                self.changed()
            if defer:
                defer.done(msg)
        self.call_json("Apps", (True,), "(b)", got, timeout=180)
        return defer

    # Setting up (boards 9.1 to 9.7). The wizard asks here; the system
    # service does the work and owns Windows mode afterwards.
    def m_start_setup(self, sender, request, defer):
        try:
            req = json.loads(request)
        except ValueError:
            return "That request couldn't be read."
        self.setup_open_files = bool((req.get("options") or {}).get("openFiles", True))

        def started(reply):
            # From first run, which goes straight to the desktop (board 9.11):
            # the notification says what is happening and where to follow it.
            if reply == "" and req.get("background"):
                office = bool((req.get("options") or {}).get("office"))
                self.refresh_host(lambda: self.notify_setting_up(office))
            else:
                self.refresh_host()
            defer.done(reply if isinstance(reply, str) else "Windows mode's background service didn't answer.")
        self.call("SetupStart", (json.dumps(req),), "(s)", started, timeout=120)
        return defer

    def setup_control(self, action, argument, defer):
        def done(reply):
            # Read again before answering, so whatever asks next (the wizard
            # after Start over) sees the state the action left. Asked without
            # waiting, like every call to the service: the agent never stops
            # answering while the service is busy.
            self.refresh_host(lambda: defer.done(reply if isinstance(reply, str)
                                                 else "Windows mode's background service didn't answer."))
        self.call("SetupControl", (action, argument), "(ss)", done, timeout=900)
        return defer

    def m_open_download_page(self, sender):
        try:
            subprocess.Popen(["xdg-open", msdl.PAGE], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return "A web browser couldn't be opened."
        return ""

    def m_firmware(self, sender, defer):
        self.call("Firmware", None, None, lambda r: defer.done(r if isinstance(r, str) else "{}"), timeout=120)
        return defer

    # Pause, Save to disk, Resume, Start, Restart and Shut down (the taskbar's
    # Windows mode panel), and the question before Windows or WinDoesNot shuts
    # down with work open (board 9.9).
    def m_power(self, sender, action, defer):
        """"" when done, or a sentence to show. Restart and Shut down ask
        first when an app has unsaved changes, or might (an app whose state
        Windows can't tell): Go back leaves everything as it is; for Shut
        down, Save to disk instead keeps the work and frees the memory."""
        if action not in ("pause", "save", "resume", "start", "restart", "shutdown"):
            return "That isn't something Windows mode can do."

        def answered(choice):
            if choice == "back":
                defer.done("")
            elif choice == "error":
                # Nobody can be asked (no dialog service in this session): never close apps that may hold unsaved work.
                # Saving Windows to disk keeps every window as it is and frees the memory; the next start brings it back.
                log("the question could not be asked; saving Windows to disk instead of", action)
                self.power(lambda message: defer.done(message or "Windows mode couldn't ask about unsaved work, so Windows was saved to disk "
                                                      "with everything still open. Start Windows mode to continue."), "save")
            else:
                self.power(lambda message: defer.done(message), "save" if choice == "keep" else action)

        def checked(docs):
            if not documents.needs_asking(docs):
                self.power(defer.done, action)
            else:
                self.ask("windows-" + action, docs, answered)

        if action in ("restart", "shutdown"):
            self.documents_now(checked)
        else:
            self.power(defer.done, action)
        return defer

    def power(self, done, action):
        failed = {"pause": "Windows couldn't be paused.", "save": "Windows couldn't be saved to disk.",
                  "resume": "Windows couldn't be resumed.", "start": "Windows couldn't start.",
                  "restart": "Windows couldn't restart.", "shutdown": "Windows couldn't shut down."}

        def finished(reply):
            self.refresh_host()
            if not reply.get("ok"):
                self.power_preparing = False
                if self.queue:
                    self.wake_then_launch()
                log(action, "failed:", reply.get("error"))
                done(reply.get("message") or failed.get(action, "That didn't work.") + " Try again, or restart the PC.")
                return
            # Wake only proves that RDP accepts connections. A cold boot may
            # still be signing in; prepare_session proves the shell has sent
            # its desktop before an app connection takes over the session.
            if action == "restart" or (action == "start" and reply.get("from") == "stopped"):
                def settled():
                    self.power_preparing = False
                    self.reopen_windows()
                    done("Windows didn't finish shutting down, so Windows mode switched it off." if reply.get("forced") else "")
                    if self.queue:
                        self.wake_then_launch()
                    return False

                def prepared(ok):
                    # The desktop arrives a few seconds before Windows can
                    # start apps in the new session: an app asked for at once
                    # gets a process but never a window, and stays so (VM,
                    # 21.12.: 0 of 5 at once, 3 of 3 after 6 s). Launches stay
                    # queued meanwhile.
                    GLib.timeout_add_seconds(COLD_START_SETTLE, settled)
                self.prepare_session(then=prepared)
                # Windows may never report its desktop (a stuck sign-in): the
                # answer must not wait for ever. Ending the sign-in-only
                # connection runs prepared(False), and the start goes on.
                GLib.timeout_add_seconds(POWER_PREPARE_LIMIT, lambda: (self.power_preparing and self.end_preparing(), False)[1])
                return
            if action in ("resume", "start"):
                self.reopen_windows()
            self.power_preparing = False
            if self.queue:
                self.wake_then_launch()
            if reply.get("forced"):
                done("Windows didn't finish shutting down, so Windows mode switched it off.")
                return
            done("")

        # A save during a wake would discard the app waiting for that wake.
        if action == "save" and self.waking:
            done("Windows mode is busy. Try again in a moment.")
            return
        # The connection ends first: it would otherwise reconnect to the
        # restored or restarted Windows by itself (end_connection_if_gone).
        # So does the whole desktop's, and one stuck after its window closed
        # goes with it, so a restart of Windows mode clears it.
        if action in ("save", "restart", "shutdown"):
            self.conn.close()
            self.desktop.close()
            self.end_preparing()
        if action in ("start", "restart"):
            self.power_preparing = True
        self.call_json("Power", (action,), "(s)", finished, timeout=POWER_TIMEOUT)

    def reopen_windows(self, within=90):
        """Windows' own windows back on the desktop after a resume: through
        the open connection if it lived through the pause, or through a new
        one that asks for no app. Waits for windoesnot-guest's window list, which
        follows a restore by a few seconds."""
        self.reopen_until = time.monotonic() + within
        self.reopen_if_needed()

    def reopen_if_needed(self):
        if time.monotonic() > getattr(self, "reopen_until", 0) or self.conn.running or self.waking:
            return
        if not any(self.app_for(w) != "" for w in self.windows):
            return
        self.reopen_until = 0

        def go(creds):
            if not creds.get("password") or self.conn.running:
                return
            args = rdp.resume_arguments(self.host.get("guest_address"), self.host.get("rdp_port", 3389), creds["account"],
                                        creds.get("domain", ""), drive=self.drive_folder(), devices=self.device_setting(),
                                        clipboard=bool(self.options.get("clipboard")), printers=bool(self.options.get("printers")))
            try:
                self.conn.start(args, creds["password"])
                self.watch_rail(None)
                log("Windows apps open in Windows are back on the desktop")
            except OSError as e:
                log("couldn't bring Windows apps back:", e)
        self.ask_devices(lambda: self.credentials(go))

    def reopen_kept(self):
        """Windows apps kept as WinDoesNot last shut down, signed out or
        restarted: Windows is restored and its windows come back."""
        if not self.host.get("kept") or self.waking:
            return
        log("bringing back the Windows apps kept when WinDoesNot last shut down")
        self.power(lambda message: message and log("reopening kept work:", message), "resume")

    def windows_open(self):
        """Whether the session's end should ask (board 9.9): any Windows app
        open that could hold work."""
        return bool(documents.documents(self.windows, None, self.app_name))

    def app_name(self, image):
        app = self.registry.get(launchers.app_id_for_image(image, self.registry) or "")
        return app["name"] if app else None

    def documents_now(self, done, timeout=20, unanswered=None):
        """What is open in Windows, with what is unsaved (documents.py).
        unanswered(), when given, runs instead when the service doesn't
        answer in time."""
        def got(reply):
            if unanswered and reply.get("unanswered"):
                unanswered()
                return
            windows = reply.get("windows") if isinstance(reply.get("windows"), list) else self.windows
            done(documents.documents(windows, reply.get("office"), self.app_name))
        self.call_json("Documents", done=got, timeout=timeout)

    def m_documents(self, sender, defer):
        self.documents_now(lambda docs: defer.done(json.dumps(docs)))
        return defer

    def ask(self, action, docs, answered):
        """Board 9.9 through windoesnot-dialogs; answered(keep, discard, back,
        or error when it couldn't be asked)."""
        payload = json.dumps([{"app": d["app"], "document": d["document"], "unsaved": d["unsaved"]} for d in docs])

        def finished(conn, res):
            try:
                choice = conn.call_finish(res).unpack()[0]
            except GLib.Error as e:
                log("the question about open Windows apps couldn't be asked:", e.message)
                choice = "error"
            answered(choice)

        self.session.call("org.windoesnot.SystemDialogs", "/Dialogs", "org.windoesnot.SystemDialogs", "AskWindowsShutdown",
                          GLib.Variant("(ss)", (action, payload)), GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE,
                          ASK_TIMEOUT * 1000, None, finished)

    def m_before_leaving(self, sender, action, defer):
        if action not in ("signout", "restart", "shutdown"):
            raise ValueError("unsupported session action")
        self.ask_before_leaving(lambda cancel: defer.done(bool(cancel)), action)
        return defer

    def ask_before_leaving(self, finish, action=None):
        """WinDoesNot is shutting down, restarting or signing out with Windows
        apps open: board 9.9. Keep my work saves Windows to disk as it is
        (the next sign-in brings it back), Close without saving shuts it
        down, Go back calls the session's end off. finish(cancel)."""
        action = action or self.leaving.current()
        words = {"restart": "restart", "signout": "sign out"}.get(action, "shut down")

        def kept(reply):
            if reply.get("ok"):
                finish(False)
                return
            if reply.get("unanswered"):
                # Never hold a sign-out for a service that doesn't answer;
                # one still saving carries on, and the PC's own shutdown
                # waits for it.
                log("Windows mode's service didn't answer in time; letting the session end:", reply.get("error"))
                finish(False)
                return
            log("keeping Windows apps' work failed:", reply.get("error"))
            self.notify(f"Windows mode couldn't keep your Windows apps, so WinDoesNot didn't {words}. "
                        "Save your work in them, then try again.")
            finish(True)
            self.power(lambda message: None, "resume")

        def answered(choice):
            if choice == "back":
                finish(True)
            elif choice == "discard":
                self.conn.close()
                self.call_json("Power", ("shutdown",), "(s)", lambda reply: None, timeout=POWER_TIMEOUT)
                finish(False)
            else:
                # Keep, the default after 60 seconds, and the safe choice
                # when the question couldn't be asked at all.
                self.conn.close()
                self.call_json("Power", ("keep",), "(s)", kept, timeout=LEAVE_SAVE_TIMEOUT)

        def checked(docs):
            if docs:
                self.ask(action, docs, answered)
            else:
                finish(False)

        def no_service():
            # Nothing can be kept without it, so nothing is promised.
            log("Windows mode's service didn't answer; not asking about Windows apps")
            finish(False)
        self.documents_now(checked, timeout=8, unanswered=no_service)

    def m_show_setup_progress(self, sender):
        self.progress_requests += 1
        self.changed()

    def notify_actions(self, title, body, actions, icon="windoesnot-windows-app"):
        """A notification with buttons: actions is [(key, words, then)], the
        first button left of the second, as Plasma lays them out."""
        flat = [part for key, words, _ in actions for part in (key, words)]

        def sent(conn, res):
            try:
                nid = conn.call_finish(res).unpack()[0]
            except GLib.Error as e:
                log("notification:", e.message)
                return
            self.notification_actions[nid] = {key: then for key, _, then in actions}
            log("told:", title)

        self.session.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                          GLib.Variant("(susssasa{sv}i)", (t("Windows mode"), 0, icon, i18n.localize(title), i18n.localize(body),
                                                          [i18n.localize(part) if i % 2 else part for i, part in enumerate(flat)],
                                                          {"desktop-entry": GLib.Variant("s", "org.windoesnot.winmode")}, -1)),
                          GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 5000, None, sent)

    def notification_signal(self, conn, sender, path, iface, signal, params):
        if signal == "ActionInvoked":
            nid, key = params.unpack()
            then = self.notification_actions.pop(nid, {}).get(key)
            if then:
                then()
        elif signal == "NotificationClosed":
            self.notification_actions.pop(params.unpack()[0], None)

    def notify_setting_up(self, office):
        """Board 9.11. The time is the service's own estimate, which is
        longer than the boards' 25 minutes until setups have been timed."""
        left = str((self.host.get("setup") or {}).get("left") or "")
        if left == "About a minute left":
            when = t("in about a minute")
        elif left.startswith("About ") and left.endswith(" minutes left"):
            when = t("in about {minutes} minutes", minutes=left[6:-13])
        else:
            when = t("soon")
        what = "Word, Excel, PowerPoint and Outlook" if office else "Windows apps"
        self.notify_actions(t("Setting up Windows mode"),
                            t("Carry on using WinDoesNot. {what} will be ready {when}. Follow along from Windows mode on the taskbar.",
                              what=t(what), when=when),
                            [("show-progress", t("Show progress"), lambda: self.m_show_setup_progress(None)),
                             ("ok", t("OK"), lambda: None)])

    def notify_ready(self, office):
        """Board 9.14: once, when everything is installed."""
        def show_start():
            self.m_show_setup_progress(None)

        def open_word():
            self.m_launch(None, "word", [], Answer(lambda message: message and self.notify(message)))

        apps = [(i, n) for i, n in OFFICE_APPS if i in self.registry] if office else []
        if apps:
            # The board's row of app icons waits on the notification popup,
            # which shows no pictures in the text.
            names = [n for _, n in apps]
            listed = names[0] if len(names) == 1 else t("{apps} and {last}", apps=", ".join(names[:-1]), last=names[-1])
            body = (t("{apps} is in Start. Open it and sign in once with your Microsoft account.", apps=listed)
                    if len(names) == 1 else
                    t("{apps} are in Start. Open one and sign in once with your Microsoft account.", apps=listed))
        else:
            body = t("Windows apps you install appear in Start.")
        actions = [("show-start", t("Show in Start"), show_start)]
        if any(i == "word" for i, _ in apps):
            actions.append(("open-word", t("Open Word"), open_word))
        self.notify_actions(t("Windows mode is ready"), body, actions)

    def notify(self, text):
        self.session.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                          GLib.Variant("(susssasa{sv}i)", (t("Windows mode"), 0, "windoesnot-windows-app", t("Windows mode"), i18n.localize(text), [], {}, -1)),
                          None, Gio.DBusCallFlags.NONE, 5000, None, None)

    def setup_finished(self):
        """Windows is ready: its apps get Start entries, files open in them
        if the person chose that in setup, and one notification says so. The
        choice is read back from the setup record, so it holds when the
        agent was started again (a restart) part way through setup."""
        options = (self.host.get("setup") or {}).get("options") or {}
        self.options["open_files"] = bool(options.get("openFiles", getattr(self, "setup_open_files", self.options.get("open_files", True))))
        try:
            config.write_json(config.user_config_file(), self.options)
        except OSError:
            pass

        def refreshed(message):
            self.notify_ready(bool(options.get("office")))

        # Windows lists its Store apps (Notepad, Paint, Calculator, Terminal
        # ...) only from inside the account's session, and setup ends before
        # anyone has signed in: listed now, Start would get Edge alone, which
        # is hidden, until the first app opened. So the account is signed in
        # to first (the session left ready for the first app), then listed.
        def signed_in(ok):
            GLib.timeout_add_seconds(5, lambda: (self.m_refresh(None, Answer(refreshed)), False)[1])
        self.prepare_session(then=signed_in)

    def m_set_option(self, sender, key, value, defer):
        if key == "appInternet":
            try:
                setting = json.loads(value)
                app_id = setting["id"]
                internet = setting["internet"]
                target = self.registry[app_id]["target"]
                if type(internet) is not bool or not isinstance(target, str):
                    raise ValueError()
            except (ValueError, KeyError, TypeError):
                return "Unknown app or invalid internet setting."
            payload = json.dumps({"id": app_id, "target": target, "internet": internet})
            self.call("SetOption", ("appInternet", payload), "(ss)",
                      lambda r: defer.done(r if isinstance(r, str) else "That setting couldn't be changed."))
            return defer
        if key in ("printers", "clipboard"):
            enabled = value in ("true", "1", "yes", "on")
            if self.options.get(key) == enabled:
                return "pending" if self.options_pending else ""
            self.options[key] = enabled
            config.write_json(config.user_config_file(), self.options)
            self.options_pending = self.conn.running or self.desktop.running or self.options_reconnecting
            self.reconnect_options_if_idle()
            self.changed()
            return "pending" if self.options_pending and not self.options_reconnecting else ""
        if key == "devices":
            if value not in rdp.DEVICE_CHOICES:
                return "Choose ask, always, or never for camera and microphone."
            self.options["devices"] = value
            self.device_answer = None
            config.write_json(config.user_config_file(), self.options)
            self.changed()
            return ""
        if key == "openFiles":
            self.options["open_files"] = value in ("true", "1", "yes")
            config.write_json(config.user_config_file(), self.options)
            launchers.set_defaults(self.registry, self.options["open_files"])
            self.changed()
            return ""
        if key == "whenIdle":
            mapped = {"memory": "keep", "disk": "save"}.get(value, value)
            self.call("SetOption", ("when_idle", mapped), "(ss)",
                      lambda r: defer.done(r if isinstance(r, str) else "That setting couldn't be changed."))
            return defer
        if key == "notepadSession":
            self.call("SetOption", ("notepad_session", value), "(ss)",
                      lambda r: defer.done(r if isinstance(r, str) else "That setting couldn't be changed."))
            return defer
        if key == "folders":
            chosen = [f for f in value.split(",") if f]
            if any(f not in config.FOLDER_CHOICES for f in chosen):
                return "That folder can't be shared with Windows."
            self.options["folders"] = [f for f in config.FOLDER_CHOICES if f in chosen]
            try:
                config.write_json(config.user_config_file(), self.options)
            except OSError:
                return "Windows mode couldn't save that. Try again."
            # The drive Windows sees is a folder of links, so a change
            # reaches an open connection straight away.
            self.drive_folder()
            self.changed()
            return ""
        if key == "memoryGb":
            # The system service changes the virtual PC itself.
            self.call("SetOption", ("memoryGb", value), "(ss)",
                      lambda r: defer.done(r if isinstance(r, str) else "That setting couldn't be changed."))
            return defer
        return "That setting isn't available."

    # Theme.
    def watch_theme(self):
        self.theme_timer = None
        f = Gio.File.new_for_path(theme.theme_path())
        try:
            self.theme_monitor = f.monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.theme_monitor.connect("changed", lambda *a: self.theme_soon())
        except GLib.Error:
            self.theme_monitor = None
        self.push_theme()

    def theme_soon(self):
        if self.theme_timer:
            GLib.source_remove(self.theme_timer)
        self.theme_timer = GLib.timeout_add(800, self.push_theme)

    def push_theme(self):
        self.theme_timer = None
        self.call("SetTheme", (json.dumps(theme.read()),), "(s)")
        return False


def main():
    loop = GLib.MainLoop()
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    # The object exists before the name does: D-Bus delivers the call that
    # started the agent as soon as the name is taken, and it must find it.
    agent = Agent(session, system)
    Gio.bus_own_name_on_connection(session, config.BUS_NAME, Gio.BusNameOwnerFlags.NONE,
                                   lambda conn, name: log(f"windoesnot-winmode agent: serving {name}"),
                                   lambda conn, name: loop.quit())
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, 15, loop.quit)
    loop.run()
    # FreeRDP runs in a process group of its own; left behind, it would keep
    # its windows on screen and hold up systemd stopping the agent.
    agent.conn.stop_now()
    agent.desktop.stop_now()
    agent.activation_desktop.stop_now()
    # Held until here, so it lives as long as the loop.
    del agent
    return 0
