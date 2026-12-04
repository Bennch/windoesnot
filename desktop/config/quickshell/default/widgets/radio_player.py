#!/usr/bin/env python3
"""Internet radio for the media window: a small background player that shows up as an ordinary MPRIS media player
("WinDoesNot Radio"), so the top bar, the media window, the volume wheel and the media keys treat it like any other player.

  radio_player.py play     reads a station (JSON: name, url, favicon, tags, country, errorText) from stdin and plays it;
                           starts the player in the background when it is not running
  radio_player.py pause    pauses the radio (playing it again reconnects)
  radio_player.py stop     stops the radio and lets the background player end
  radio_player.py status   {"running", "playing", "station", "error"}
  radio_player.py serve    the background player itself (started by "play"; ends two minutes after the last stop)

Sound comes from GStreamer (the stream's own title, the "now playing", is shown as the track title). WDN_RADIO_SINK
replaces the audio output (tests use fakesink). Needs python-gobject and the GStreamer plugins of the system.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BUS = "org.mpris.MediaPlayer2.windoesnot_radio"
PATH = "/org/mpris/MediaPlayer2"
OWN = "org.windoesnot.Radio"
IDLE_EXIT_SECONDS = 120
RETRIES = 3

INTROSPECTION = """
<node>
  <interface name="org.mpris.MediaPlayer2">
    <method name="Raise"/><method name="Quit"/>
    <property name="CanQuit" type="b" access="read"/><property name="CanRaise" type="b" access="read"/>
    <property name="HasTrackList" type="b" access="read"/><property name="Identity" type="s" access="read"/>
    <property name="DesktopEntry" type="s" access="read"/>
    <property name="SupportedUriSchemes" type="as" access="read"/><property name="SupportedMimeTypes" type="as" access="read"/>
  </interface>
  <interface name="org.mpris.MediaPlayer2.Player">
    <method name="Next"/><method name="Previous"/><method name="Pause"/><method name="PlayPause"/><method name="Stop"/>
    <method name="Play"/>
    <method name="Seek"><arg type="x" direction="in"/></method>
    <method name="SetPosition"><arg type="o" direction="in"/><arg type="x" direction="in"/></method>
    <method name="OpenUri"><arg type="s" direction="in"/></method>
    <property name="PlaybackStatus" type="s" access="read"/><property name="Rate" type="d" access="readwrite"/>
    <property name="Metadata" type="a{sv}" access="read"/><property name="Volume" type="d" access="readwrite"/>
    <property name="Position" type="x" access="read"/><property name="MinimumRate" type="d" access="read"/>
    <property name="MaximumRate" type="d" access="read"/><property name="CanGoNext" type="b" access="read"/>
    <property name="CanGoPrevious" type="b" access="read"/><property name="CanPlay" type="b" access="read"/>
    <property name="CanPause" type="b" access="read"/><property name="CanSeek" type="b" access="read"/>
    <property name="CanControl" type="b" access="read"/>
  </interface>
  <interface name="org.windoesnot.Radio">
    <method name="PlayStation"><arg type="s" direction="in"/></method>
    <method name="Status"><arg type="s" direction="out"/></method>
  </interface>
</node>
"""


def state_file():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "windoesnot" / "radio-state.json"


def load_volume():
    try:
        return min(1.0, max(0.0, float(json.loads(state_file().read_text()).get("volume", 0.8))))
    except (OSError, ValueError, AttributeError):
        return 0.8


def save_volume(volume):
    try:
        state_file().parent.mkdir(parents=True, exist_ok=True)
        state_file().write_text(json.dumps({"volume": round(volume, 3)}))
    except OSError:
        pass


# ───────────────────────── client side ─────────────────────────

def bus_call(method, args=None, signature="()", interface=OWN, timeout=5000):
    from gi.repository import Gio, GLib
    connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    parameters = GLib.Variant(signature, args or ()) if signature != "()" else None
    result = connection.call_sync(BUS, PATH, interface, method, parameters, None, Gio.DBusCallFlags.NONE, timeout, None)
    return result.unpack()


def running():
    try:
        from gi.repository import Gio, GLib
        connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        answer = connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                                      GLib.Variant("(s)", (BUS,)), None, Gio.DBusCallFlags.NONE, 2000, None)
        return bool(answer.unpack()[0])
    except Exception:
        return False


def start_service():
    if running():
        return True
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        if running():
            return True
        time.sleep(0.15)
    return False


def client(command):
    if command == "play":
        station = sys.stdin.read()
        json.loads(station)                                  # fail early on garbage
        if not start_service():
            return {"ok": False, "error": "start-failed"}
        bus_call("PlayStation", (station,), "(s)")
        return {"ok": True}
    if command == "pause":
        if running():
            bus_call("Pause", interface="org.mpris.MediaPlayer2.Player")
        return {"ok": True}
    if command == "stop":
        if running():
            bus_call("Stop", interface="org.mpris.MediaPlayer2.Player")
        return {"ok": True}
    if command == "status":
        if not running():
            return {"ok": True, "running": False, "playing": False, "station": "", "error": ""}
        answer = json.loads(bus_call("Status")[0])
        answer.update({"ok": True, "running": True})
        return answer
    return {"ok": False, "error": "usage"}


# ───────────────────────── the background player ─────────────────────────

def serve():
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gio, GLib, Gst
    Gst.init(None)
    loop = GLib.MainLoop()
    node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)

    player = {"status": "Stopped", "station": {}, "title": "", "error": "", "volume": load_volume(), "retries": 0, "buffering": False,
              "idle": None}
    pipeline = Gst.ElementFactory.make("playbin3", "radio") or Gst.ElementFactory.make("playbin", "radio")
    sink = os.environ.get("WDN_RADIO_SINK")
    if sink:
        element = Gst.ElementFactory.make(sink, None)
        if sink == "fakesink":
            element.set_property("sync", True)       # play in real time, like a sound card would
        pipeline.set_property("audio-sink", element)
    pipeline.set_property("video-sink", Gst.ElementFactory.make("fakesink", None))
    pipeline.set_property("volume", player["volume"])
    connection = {"bus": None}

    def metadata():
        station = player["station"]
        if not station:
            return {}
        data = {"mpris:trackid": GLib.Variant("o", PATH + "/track"),
                "xesam:title": GLib.Variant("s", player["title"] or station.get("name", "")),
                "xesam:artist": GLib.Variant("as", [player["error"] or (station.get("name", "") if player["title"] else station.get("tags", ""))]),
                "xesam:album": GLib.Variant("s", station.get("name", ""))}
        if station.get("favicon"):
            data["mpris:artUrl"] = GLib.Variant("s", station["favicon"])
        return data

    def values(interface):
        if interface == "org.mpris.MediaPlayer2":
            return {"CanQuit": GLib.Variant("b", True), "CanRaise": GLib.Variant("b", False), "HasTrackList": GLib.Variant("b", False),
                    "Identity": GLib.Variant("s", "WinDoesNot Radio"), "DesktopEntry": GLib.Variant("s", ""),
                    "SupportedUriSchemes": GLib.Variant("as", ["http", "https"]), "SupportedMimeTypes": GLib.Variant("as", [])}
        if interface == "org.mpris.MediaPlayer2.Player":
            return {"PlaybackStatus": GLib.Variant("s", player["status"]), "Rate": GLib.Variant("d", 1.0),
                    "Metadata": GLib.Variant("a{sv}", metadata()), "Volume": GLib.Variant("d", player["volume"]),
                    "Position": GLib.Variant("x", 0), "MinimumRate": GLib.Variant("d", 1.0), "MaximumRate": GLib.Variant("d", 1.0),
                    "CanGoNext": GLib.Variant("b", False), "CanGoPrevious": GLib.Variant("b", False),
                    "CanPlay": GLib.Variant("b", bool(player["station"])), "CanPause": GLib.Variant("b", bool(player["station"])),
                    "CanSeek": GLib.Variant("b", False), "CanControl": GLib.Variant("b", True)}
        return {}

    def announce(names):
        """PropertiesChanged for the player interface, so the shell updates at once."""
        if not connection["bus"]:
            return
        interface = "org.mpris.MediaPlayer2.Player"
        changed = {n: v for n, v in values(interface).items() if n in names}
        connection["bus"].emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                      GLib.Variant("(sa{sv}as)", (interface, changed, [])))

    def schedule_idle_exit():
        if player["idle"]:
            GLib.source_remove(player["idle"])
            player["idle"] = None
        if player["status"] != "Playing":
            player["idle"] = GLib.timeout_add_seconds(IDLE_EXIT_SECONDS, lambda: (loop.quit(), False)[1])

    def set_status(status):
        player["status"] = status
        announce(["PlaybackStatus", "Metadata", "CanPlay", "CanPause"])
        schedule_idle_exit()

    def start(station):
        pipeline.set_state(Gst.State.NULL)
        player["station"] = station
        player["title"] = ""
        player["error"] = ""
        player["retries"] = 0
        player["buffering"] = False
        pipeline.set_property("uri", station["url"])
        pipeline.set_property("volume", player["volume"])
        pipeline.set_state(Gst.State.PLAYING)
        set_status("Playing")

    def pause():
        pipeline.set_state(Gst.State.NULL)          # a live stream cannot wait: playing again reconnects
        if player["station"]:
            set_status("Paused")

    def resume():
        if player["station"] and player["status"] != "Playing":
            player["error"] = ""
            pipeline.set_state(Gst.State.PLAYING)
            set_status("Playing")

    def stop():
        pipeline.set_state(Gst.State.NULL)
        player["title"] = ""
        set_status("Stopped")

    def fail(text):
        if player["retries"] < RETRIES and player["status"] == "Playing":
            player["retries"] += 1
            pipeline.set_state(Gst.State.NULL)
            GLib.timeout_add_seconds(2, lambda: (pipeline.set_state(Gst.State.PLAYING) if player["status"] == "Playing" else None, False)[1])
            return
        pipeline.set_state(Gst.State.NULL)
        player["error"] = player["station"].get("errorText") or text
        set_status("Stopped")

    def on_message(_bus, message):
        kind = message.type
        if kind == Gst.MessageType.TAG:
            tags = message.parse_tag()
            found, title = tags.get_string("title")
            if found and title and title.strip() and title.strip() != player["station"].get("name"):
                player["title"] = title.strip()
                announce(["Metadata"])
        elif kind == Gst.MessageType.ERROR:
            fail("stream error")
        elif kind == Gst.MessageType.EOS:
            fail("stream ended")
        elif kind == Gst.MessageType.BUFFERING and player["status"] == "Playing":
            percent = message.parse_buffering()
            if percent < 100 and not player["buffering"]:
                player["buffering"] = True
                pipeline.set_state(Gst.State.PAUSED)
            elif percent >= 100 and player["buffering"]:
                player["buffering"] = False
                pipeline.set_state(Gst.State.PLAYING)
        elif kind == Gst.MessageType.STATE_CHANGED and message.src == pipeline:
            if message.parse_state_changed()[1] == Gst.State.PLAYING:
                player["retries"] = 0

    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect("message", on_message)

    def set_volume(value):
        player["volume"] = min(1.0, max(0.0, float(value)))
        pipeline.set_property("volume", player["volume"])
        save_volume(player["volume"])
        announce(["Volume"])

    def method_call(_c, _sender, _path, interface, method, parameters, invocation):
        try:
            if interface == "org.windoesnot.Radio" and method == "PlayStation":
                station = json.loads(parameters.unpack()[0])
                if not str(station.get("url", "")).startswith(("http://", "https://")):
                    raise ValueError("bad url")
                start(station)
            elif interface == "org.windoesnot.Radio" and method == "Status":
                invocation.return_value(GLib.Variant("(s)", (json.dumps({"playing": player["status"] == "Playing",
                                                                         "station": player["station"].get("name", ""),
                                                                         "error": player["error"]}),)))
                return
            elif method in ("Play",):
                resume()
            elif method == "Pause":
                pause()
            elif method == "PlayPause":
                pause() if player["status"] == "Playing" else resume()
            elif method == "Stop":
                stop()
            elif method == "Quit":
                stop()
                GLib.idle_add(loop.quit)
            invocation.return_value(None)
        except Exception as error:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", str(error))

    def get_property(_c, _sender, _path, interface, name):
        return values(interface).get(name)

    def set_property(_c, _sender, _path, interface, name, value):
        if interface == "org.mpris.MediaPlayer2.Player" and name == "Volume":
            set_volume(value.unpack())
            return True
        return interface == "org.mpris.MediaPlayer2.Player" and name == "Rate"

    def on_bus(bus_connection, _name):
        connection["bus"] = bus_connection
        for interface in node.interfaces:
            bus_connection.register_object(PATH, interface, method_call, get_property, set_property)

    Gio.bus_own_name(Gio.BusType.SESSION, BUS, Gio.BusNameOwnerFlags.NONE, on_bus, None, lambda *_: loop.quit())
    schedule_idle_exit()
    try:
        loop.run()
    finally:
        pipeline.set_state(Gst.State.NULL)
    return {"ok": True}


def main(argv):
    command = argv[1] if len(argv) > 1 else "status"
    if command == "serve":
        serve()
        return 0
    try:
        out = client(command)
    except Exception as error:
        out = {"ok": False, "error": str(error)}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
