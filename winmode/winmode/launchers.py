# Port from Wild OS 36397e8 (GPLv3); WinDoesNot names and paths adapted.
"""Start entries for Windows apps, their icons, and the file types they
open (brief 5.5 and 5.7).

Every app gets one name, windoesnot-winmode-<id>, for its desktop file, its
icon and its window class: the agent gives each RemoteApp window that
class and the same desktop file name (windows.py), which is how Plasma
puts it under the right Start entry on the taskbar.
"""

import base64
import io
import os
import re
import subprocess
import threading

from . import config

PREFIX = "windows."

# Hidden from Start until someone shows them in Settings: Edge and the Store
# are what almost nobody wants a second copy of next to their own browser.
# Kept out of Start until the person chooses otherwise: Windows' own tools
# that WinDoesNot does better (Snipping Tool only sees Windows windows) or that
# make no sense in Windows mode (Xbox without a real GPU, Windows backup, tips).
# Ids come from the app's name in Windows, so German and English names.
DEFAULT_HIDDEN = ("microsoft-edge", "microsoft-store",
                  "snipping-tool", "xbox", "game-bar", "xbox-game-bar",
                  "feedback-hub", "tips", "tipps", "get-help", "hilfe-anfordern",
                  "get-started", "erste-schritte", "phone-link", "smartphone-link",
                  "windows-backup", "windows-sicherung", "quick-assist", "remotehilfe",
                  "camera", "kamera", "windows-camera", "windows-kamera")


def hidden_apps(settings):
    """The ids kept out of Start: the person's own choice once they made one."""
    chosen = settings.get("hidden_apps")
    return set(chosen) if isinstance(chosen, list) else set(DEFAULT_HIDDEN)

# What WinDoesNot knows about well-known programs that Windows' Start menu
# does not say. The file types are the old builder's.
WORD = ["application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/msword",
        "application/vnd.ms-word.document.macroEnabled.12", "application/vnd.openxmlformats-officedocument.wordprocessingml.template",
        "application/rtf", "application/vnd.oasis.opendocument.text"]
EXCEL = ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.ms-excel",
         "application/vnd.ms-excel.sheet.macroEnabled.12", "application/vnd.openxmlformats-officedocument.spreadsheetml.template",
         "text/csv", "application/vnd.oasis.opendocument.spreadsheet"]
POWERPOINT = ["application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/vnd.ms-powerpoint",
              "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
              "application/vnd.ms-powerpoint.presentation.macroEnabled.12", "application/vnd.oasis.opendocument.presentation"]
KNOWN = {
    "notepad": ("notepad", ["text/plain"], "Utility;TextEditor;"),
    "mspaint": ("paint", [], "Graphics;"),
    "explorer": ("file-explorer", [], "FileManager;"),
    "snippingtool": ("snipping-tool", [], "Graphics;"),
    "cmd": ("command-prompt", [], "System;TerminalEmulator;"),
    "wt": ("terminal", [], "System;TerminalEmulator;"),
    "winword": ("word", WORD, "Office;WordProcessor;"),
    "excel": ("excel", EXCEL, "Office;Spreadsheet;"),
    "powerpnt": ("powerpoint", POWERPOINT, "Office;Presentation;"),
    "outlook": ("outlook", ["application/vnd.ms-outlook"], "Office;Email;"),
    "onenote": ("onenote", ["application/onenote"], "Office;"),
    "msaccess": ("access", ["application/vnd.ms-access", "application/x-msaccess"], "Office;Database;"),
    "mspub": ("publisher", ["application/x-mspublisher"], "Office;Publishing;"),
    "visio": ("visio", ["application/vnd.visio", "application/vnd.ms-visio.drawing"], "Office;"),
}


def make_id(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:40] or "app"


def exe_stem(windows_path):
    base = (windows_path or "").replace("/", "\\").rsplit("\\", 1)[-1]
    return base[:-4].lower() if base.lower().endswith(".exe") else base.lower()


# Store (UWP) apps. Windows opens their windows hidden ("cloaked") and shows
# them later. An app's "uwp" from windoesnot-guest wins; these families are
# known without it.
UWP_FAMILIES = {
    "microsoft.windowscalculator_8wekyb3d8bbwe", "microsoft.windowscamera_8wekyb3d8bbwe",
    "microsoft.windowsstore_8wekyb3d8bbwe", "microsoft.sechealthui_8wekyb3d8bbwe",
    "microsoft.windows.photos_8wekyb3d8bbwe", "microsoft.windowsalarms_8wekyb3d8bbwe",
    "microsoft.windowsmaps_8wekyb3d8bbwe", "microsoft.bingweather_8wekyb3d8bbwe",
    "microsoft.bingnews_8wekyb3d8bbwe", "microsoft.zunemusic_8wekyb3d8bbwe",
    "microsoft.zunevideo_8wekyb3d8bbwe", "microsoft.getstarted_8wekyb3d8bbwe",
    "microsoft.gethelp_8wekyb3d8bbwe", "microsoft.people_8wekyb3d8bbwe",
    "microsoft.windowssoundrecorder_8wekyb3d8bbwe", "microsoft.xboxapp_8wekyb3d8bbwe",
    "microsoft.gamingapp_8wekyb3d8bbwe", "microsoft.windowsfeedbackhub_8wekyb3d8bbwe",
    "microsoft.microsoftsolitairecollection_8wekyb3d8bbwe", "microsoft.todos_8wekyb3d8bbwe",
}


def is_uwp(raw):
    """Whether an app from windoesnot-guest is a Store (UWP) app."""
    if isinstance(raw.get("uwp"), bool):
        return raw["uwp"]
    aumid = raw.get("aumid")
    return isinstance(aumid, str) and aumid.split("!")[0].lower() in UWP_FAMILIES


def describe(app):
    """An app from windoesnot-guest's Start menu list with WinDoesNot's id, file
    types and category."""
    stem = exe_stem(app.get("target", ""))
    known = KNOWN.get(stem)
    out = {"name": app.get("name", stem).strip()[:80], "target": app.get("target", ""), "arguments": app.get("arguments", "")}
    # A Microsoft Store app: windoesnot-guest starts it by this id whether the
    # launch names its program or its shell:AppsFolder address.
    if isinstance(app.get("aumid"), str):
        out["aumid"] = app["aumid"][:200]
    if isinstance(app.get("uwp"), bool):
        out["uwp"] = app["uwp"]
    if known:
        out["id"], out["mime"], out["categories"] = known
    else:
        out["id"], out["mime"], out["categories"] = make_id(out["name"]), [], "Utility;"
    return out


# Windows' own RemoteApp plumbing, which owns hidden windows in every session
# and is never an app someone opened. windoesnot-guest leaves the same out.
SHELL = {"rdpshell", "rdpinit", "rdpclip", "windoesnot-guest", "textinputhost", "ctfmon", "dwm", "explorer",
         "shellexperiencehost", "startmenuexperiencehost", "searchhost", "lockapp", "applicationframehost",
         "shellappruntime"}


def is_shell(image):
    return exe_stem(image) in SHELL


def app_id_for_image(image, registry):
    """The app a Windows process belongs to, from its image path: the Start
    entry that starts that program, or one named after the program."""
    if image:
        key = image.lower()
        for app_id, app in registry.items():
            if app.get("target", "").lower() == key:
                return app_id
        stem = exe_stem(image)
        if stem in KNOWN:
            return KNOWN[stem][0]
        for app_id, app in registry.items():
            if exe_stem(app.get("target", "")) == stem:
                return app_id
        return make_id(stem)
    return None


def app_id_for_aumid(aumid, registry):
    """The Store app a window belongs to, from the AUMID windoesnot-guest reports
    for a frame-hosted app, whose window's own program is
    ApplicationFrameHost."""
    if isinstance(aumid, str) and aumid:
        key = aumid.lower()
        for app_id, app in registry.items():
            if app.get("aumid", "").lower() == key:
                return app_id
    return None


def document_title(title, name):
    """What a window has open, from its title: Windows apps put their own
    name last ("Budget 2027.xlsx - Excel"), which the taskbar's panel
    already shows beside it."""
    title = (title or "").strip()
    name = (name or "").lower()
    head, sep, tail = title.rpartition(" - ")
    tail = tail.strip().lower()
    if sep and head and tail and (tail == name or name.endswith(" " + tail)):
        return head.strip()
    return "" if title.lower() == name else title


def open_windows(windows, registry):
    """The Windows app windows open now, each with its app's id, name and
    icon and the document in it, for the taskbar's Windows mode panel.
    Dialogs are left out: the window that owns one is listed already."""
    out = []
    for w in windows:
        if not isinstance(w, dict) or w.get("owner") or is_shell(w.get("image")):
            continue
        app_id = app_id_for_image(w.get("image"), registry)
        if not app_id:
            continue
        app = registry.get(app_id)
        name = app["name"] if app and app.get("name") else exe_stem(w.get("image")).capitalize()
        out.append({"id": app_id, "name": name, "icon": PREFIX + app_id if app else "windoesnot-windows-app",
                    "title": document_title(w.get("title"), name), "installed": app is not None})
    return out


def last_app(registry, last, history):
    """The app to offer to open again: the last one opened, or else the one
    opened most often. None when neither is still installed."""
    if last in registry:
        return last
    counts = [(n, i) for i, n in (history or {}).items() if i in registry and isinstance(n, int)]
    return max(counts)[1] if counts else None


def registry_file():
    return os.path.join(config.user_data_dir(), "apps.json")


def load_registry():
    data = config.read_json(registry_file(), {})
    return data if isinstance(data, dict) else {}


def icon_png(ico_b64):
    """The largest image in a program's .ico, as PNG bytes."""
    if not ico_b64:
        return None
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(base64.b64decode(ico_b64)))
        sizes = img.info.get("sizes") or [img.size]
        img.size = max(sizes, key=lambda s: s[0] * s[1])
        img = img.convert("RGBA")
        if img.size[0] < 256:
            img = img.resize((256, 256), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()
    except Exception:
        return None


def bundled_icon(app_id):
    """An icon shipped with Windows mode for programs whose own icon cannot be
    read out of Windows (Edge, Store apps): their own, else a generic window."""
    for root in ("/usr/share/windoesnot/winmode/icons",
                 os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "icons")):
        for name in (app_id, "generic"):
            try:
                with open(os.path.join(root, name + ".png"), "rb") as f:
                    return f.read()
            except OSError:
                pass
    return None


def _escape_exec(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def wm_class(app):
    """The app_id the taskbar sees for this app's windows, so it finds the
    entry and its icon: windoesnot-rdp names each window after its app's
    desktop entry (the agent tells it which app a window is)."""
    return PREFIX + app["id"]


def entry_text(app, icon_name, hidden=False):
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=" + app["name"].replace("\n", " "),
        "Comment=Runs in Windows mode",
        f"Exec=windoesnot-winmode launch {_escape_exec(app['id'])} %F",
        "Icon=" + icon_name,
        "StartupWMClass=" + wm_class(app),
        "StartupNotify=true",
        "NoDisplay=" + ("true" if hidden else "false"),
        "Terminal=false",
        "Categories=" + app["categories"],
        # Start and the launch feedback (board 5.3) read this. There is no
        # stand-in window while the app starts (brief 5.5a).
        "X-WinDoesNot-Engine=windows-mode",
    ]
    if app["mime"]:
        lines.append("MimeType=" + ";".join(app["mime"]) + ";")
    return "\n".join(lines) + "\n"


def write_all(guest_apps):
    """Writes a Start entry for each app windoesnot-guest listed, removes entries
    for apps that have gone, and saves the id to program map that window
    grouping uses. Returns the registry."""
    apps_dir, icons_dir = config.applications_dir(), config.icons_dir()
    os.makedirs(apps_dir, exist_ok=True)
    os.makedirs(icons_dir, exist_ok=True)
    settings = config.read_json(os.path.join(config.user_data_dir(), "visibility.json"), {}) or {}
    hidden = hidden_apps(settings)
    registry = {}
    for raw in guest_apps:
        if not isinstance(raw, dict) or not raw.get("target"):
            continue
        app = describe(raw)
        if app["id"] in registry:
            continue
        icon_name = "windoesnot-windows-app"
        png = icon_png(raw.get("icon")) or bundled_icon(app["id"])
        if png:
            with open(os.path.join(icons_dir, PREFIX + app["id"] + ".png"), "wb") as f:
                f.write(png)
            icon_name = PREFIX + app["id"]
        path = os.path.join(apps_dir, PREFIX + app["id"] + ".desktop")
        with open(path + ".new", "w", encoding="utf-8") as f:
            f.write(entry_text(app, icon_name, app["id"] in hidden))
        os.replace(path + ".new", path)
        registry[app["id"]] = app
    for name in os.listdir(apps_dir):
        if name.startswith(PREFIX) and name.endswith(".desktop") and name[len(PREFIX):-8] not in registry:
            os.remove(os.path.join(apps_dir, name))
            try:
                os.remove(os.path.join(icons_dir, name[:-8] + ".png"))
            except OSError:
                pass
    config.write_json(registry_file(), registry)
    refresh_menus()
    return registry


def set_visibility(app_id, visible):
    """Change one generated launcher without touching the user's other entries."""
    path = os.path.join(config.applications_dir(), PREFIX + app_id + ".desktop")
    try:
        with open(path, encoding="utf-8") as source:
            lines = source.read().splitlines()
    except OSError:
        return
    lines = [line for line in lines if not line.startswith("NoDisplay=")]
    lines.append("NoDisplay=" + ("false" if visible else "true"))
    with open(path + ".new", "w", encoding="utf-8") as target:
        target.write("\n".join(lines) + "\n")
    os.replace(path + ".new", path)


def remove_all():
    write_all([])
    set_defaults({}, False)


def refresh_menus():
    """The desktop's menus read the app entries again. kbuildsycoca6 can take
    seconds, so it runs beside the caller (the agent's main loop), which
    never waits for it."""
    def run():
        for cmd in (["update-desktop-database", config.applications_dir()], ["kbuildsycoca6"]):
            try:
                subprocess.run(cmd, capture_output=True, timeout=60)
            except (OSError, subprocess.TimeoutExpired):
                pass
    threading.Thread(target=run, daemon=True).start()


def mimeapps_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "mimeapps.list")


def shipped_defaults(path=None):
    """WinDoesNot's list of the file types Windows apps open by default, when
    "Open Windows files in Windows apps" is on (brief 5.7)."""
    wanted = {}
    try:
        with open(path or os.path.join(config.DATA, "mimeapps.list"), encoding="utf-8") as f:
            section = None
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    section = line
                elif section == "[Default Applications]" and "=" in line and not line.startswith("#"):
                    mime, desktop = line.split("=", 1)
                    wanted[mime.strip()] = desktop.strip().rstrip(";")
    except OSError:
        pass
    return wanted


def set_defaults(registry, on, shipped=None, path=None):
    """Makes the Windows apps the default for their file types in the
    person's mimeapps.list, or takes them out again, leaving every other
    line as it was."""
    path = path or mimeapps_path()
    shipped = shipped if shipped is not None else shipped_defaults()
    installed = {PREFIX + i + ".desktop" for i in registry}
    wanted = {m: d for m, d in shipped.items() if d in installed} if on else {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    out, section, seen_default = [], None, False
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            if section == "[Default Applications]":
                out.extend(f"{m}={d};" for m, d in sorted(wanted.items()))
                wanted = {}
            section = s
            seen_default = seen_default or s == "[Default Applications]"
            out.append(line)
            continue
        if section == "[Default Applications]" and "=" in s:
            mime, value = s.split("=", 1)
            mime = mime.strip()
            if mime in wanted or value.strip().startswith(PREFIX):
                continue
        out.append(line)
    if section == "[Default Applications]":
        out.extend(f"{m}={d};" for m, d in sorted(wanted.items()))
    elif wanted:
        if not seen_default:
            out.append("[Default Applications]")
        out.extend(f"{m}={d};" for m, d in sorted(wanted.items()))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.replace(path + ".new", path)
