"""JSON contract adapter around the ported Wild OS D-Bus services.

This file is WinDoesNot integration code; the lifecycle and guest control live
in the GPLv3 Wild OS port. No command silently accepts Windows licence terms.
"""

import json
import os
import locale
from pathlib import Path

from . import catalog, cli, config, i18n, launchers, paths


class BackendError(Exception):
    pass


def _call(which, method, args=None, signature=None, timeout=600):
    try:
        return getattr(cli, which)(method, args, signature, timeout=timeout)
    except Exception as exc:
        raise BackendError(f"{which}_unavailable: {exc}") from exc


def _json(which, method):
    return json.loads(_call(which, method, timeout=10))


def _result(which, method, args=None, signature=None, timeout=600):
    answer = _call(which, method, args, signature, timeout=timeout)
    if answer:
        raise BackendError(str(answer))
    return {"ok": True}


def _settings():
    value = config.read_json(os.path.join(config.user_data_dir(), "visibility.json"), {})
    return value if isinstance(value, dict) else {}


def _save_settings(value):
    config.write_json(os.path.join(config.user_data_dir(), "visibility.json"), value, mode=0o600)


FOLDER_LABELS = (("documents", "Documents", "Dokumente"),
                 ("downloads", "Downloads", "Downloads"),
                 ("pictures", "Pictures", "Bilder"),
                 ("desktop", "Desktop", "Desktop"))


def _folders(selected):
    user_paths = paths.user_dirs()
    return [{"id": slug, "label": label, "path": user_paths[name], "enabled": name in selected}
            for slug, name, label in FOLDER_LABELS]


def status(enabled, host_facts):
    facts = host_facts()
    try:
        user = _json("agent", "Status")
        host = _json("host", "Status")
        error = host.get("error")
    except (BackendError, ValueError) as exc:
        user, host, error = {}, {}, str(exc)
    states = {"none": "not_setup", "setup": "setting_up", "failed": "error"}
    state = states.get(user.get("state"), {
        "Running": "running", "Paused": "paused", "Saved": "saved",
        "Stopped": "stopped", "NotInstalled": "not_setup", "SettingUp": "setting_up",
    }.get(host.get("state"), "not_setup"))
    opts = user.get("options") or {}
    setup = host.get("setup") or {}
    version = ((host.get("setup") or {}).get("options") or {}).get("version") or "11" if host.get("state") != "NotInstalled" else ""
    return {"demo": False, "enabled": enabled(), "state": state, "version": version,
            "version_label": VERSION_LABELS.get(version, "Windows 11 Pro") if version else "", "ram_gb": round((host.get("memory_bytes") or 0) / 1024**3) or 4,
            "cpus": host.get("cpus") or 2, "disk_gb": 64, "disk_used_gb": round((host.get("disk_bytes") or 0) / 1024**3, 2),
            "clipboard": bool(opts.get("clipboard")), "printers": bool(opts.get("printers")),
            "options_pending": bool(user.get("options_pending")),
            "devices": opts.get("devices", "ask"),
            "folders": _folders(opts.get("folders") or []), "network": "internet", "autosave": host.get("when_idle") not in ("keep", "run"), "keepRunning": host.get("when_idle") == "run",
            "notepad_session": host.get("notepad_session") == "restore",
            "lean": True, "open_windows": user.get("windows") or 0,
            "memory_pending": bool(host.get("memory_pending")),
            "setup": {"phase": setup.get("stage") or user.get("stage") or "install", "percent": setup.get("percent", user.get("percent", 0)),
                      "problem": i18n.localize((user.get("problem") or {}).get("text") or ""), "paused": bool(user.get("paused")),
                      # The step Windows is on right now (tune: runtimes, theme ...), when known.
                      "detail": i18n.localize(_stage_detail(setup.get("stages"), setup.get("stage") or user.get("stage") or ""))}
            if state == "setting_up" else None, "error": error, **facts}


def _stage_detail(stages, stage):
    """The detail line of the current setup stage; the agent sends stages as a list of {id, detail, ...}."""
    if isinstance(stages, dict):
        stages = [dict(v, id=k) for k, v in stages.items() if isinstance(v, dict)]
    for item in stages if isinstance(stages, list) else []:
        if isinstance(item, dict) and item.get("id") == stage:
            return item.get("detail") or ""
    return ""


def apps():
    settings = _settings()
    hidden = launchers.hidden_apps(settings)
    pinned = settings.get("pinned_apps", [])
    pinned = pinned if isinstance(pinned, list) else []
    history = config.read_json(os.path.join(config.user_data_dir(), "history.json"), {})
    history = history if isinstance(history, dict) else {}
    registry = launchers.load_registry()
    return {"demo": False, "apps": [
        {"id": app_id, "name": app.get("name", app_id), "exe": app.get("target", ""),
         "wm_class": launchers.wm_class(dict(app, id=app_id)), "visible": app_id not in hidden,
         "icon": str(icon) if (icon := Path(config.icons_dir()) / (launchers.PREFIX + app_id + ".png")).is_file() else "",
         "launches": count if isinstance((count := history.get(app_id)), int) and not isinstance(count, bool) and count >= 0 else 0,
         "pinned": app_id in pinned, "pin_order": pinned.index(app_id) if app_id in pinned else -1}
        for app_id, app in sorted(registry.items())]}


# Versions setup can install. 11t and 11c use the same Microsoft Windows 11
# ISO as 11, with tune.ps1 at -Level tiny or core; 10 comes from Microsoft's
# Windows 10 page, 11l (Enterprise LTSC evaluation) from the Evaluation Center.
SETUP_VERSIONS = ("11", "11t", "11c", "10", "11l")
VERSION_LABELS = {"10": "Windows 10 Pro", "11l": "Windows 11 LTSC"}


def run(argv, versions, enabled, host_facts):
    if not argv:
        raise BackendError("missing_command")
    command, args = argv[0], argv[1:]
    if command == "catalog" and not args:
        rows = [dict(row, installed=False) for row in catalog.load()]
        try:
            wake = json.loads(_call("host", "Wake", timeout=180))
            if not wake.get("ok"):
                return {"ok": True, "apps": rows, "status_available": False}
            state = json.loads(_call("host", "CatalogStatus", timeout=120))
            installed = set(state.get("installed") or [])
            for row in rows:
                row["installed"] = row["id"] in installed
            return {"ok": True, "apps": rows, "status_available": bool(state.get("ok"))}
        except (BackendError, ValueError):
            return {"ok": True, "apps": rows, "status_available": False}
    if command == "install-winget" and len(args) == 1:
        package_id = args[0]
        if not catalog.winget_known(package_id):
            raise BackendError("unknown_winget_app")
        wake = json.loads(_call("host", "Wake", timeout=180))
        if not wake.get("ok"):
            return {"ok": False, "error": wake.get("message") or wake.get("error")}
        result = json.loads(_call("host", "CatalogAction", ("winget:" + package_id, "install", "", "winget"), "(ssss)", timeout=5600))
        if result.get("ok"):
            try:
                _call("agent", "RefreshApps", timeout=180)
            except BackendError:
                pass
        return i18n.localize_fields(result)
    if command in ("install-catalog", "uninstall-catalog") and args:
        if command == "uninstall-catalog" and len(args) != 1:
            raise BackendError("invalid_catalog_source")
        if command == "install-catalog" and len(args) not in (1, 3):
            raise BackendError("invalid_catalog_source")
        row = catalog.get(args[0])
        if row is None:
            raise BackendError("unknown_catalog_app")
        source = ""
        if command == "install-catalog":
            if len(args) == 3 and args[1] != "--source":
                raise BackendError("invalid_catalog_source")
            source = args[2] if len(args) == 3 else (row.get("sources") or [row["source"]])[0]
            if source not in (row.get("sources") or [row["source"]]):
                raise BackendError("invalid_catalog_source")
        wake = json.loads(_call("host", "Wake", timeout=180))
        if not wake.get("ok"):
            return {"ok": False, "error": wake.get("message") or wake.get("error")}
        language = (locale.getlocale()[0] or "").replace("_", "-")
        action = "install" if command == "install-catalog" else "uninstall"
        result = json.loads(_call("host", "CatalogAction", (args[0], action, language, source), "(ssss)", timeout=5600))
        if result.get("ok"):
            try:
                _call("agent", "RefreshApps", timeout=180)
            except BackendError:
                pass
        return i18n.localize_fields(result)
    if command == "status" and not args:
        return status(enabled, host_facts)
    if command == "problems" and not args:
        return {"problems": _json("agent", "Problems")}
    if command == "problems-clear" and not args:
        return _result("agent", "ClearProblems")
    if command == "versions" and not args:
        return {"demo": False, "versions": [dict(v, available=v["id"] in SETUP_VERSIONS) for v in versions]}
    if command == "apps" and not args:
        return apps()
    if command == "permissions" and len(args) <= 1:
        registry = launchers.load_registry()
        if args and args[0] not in registry:
            raise BackendError("unknown_app")
        saved = _json("host", "Status").get("app_internet") or {}
        ids = args if args else sorted(registry)
        return {app_id: {"internet": bool(saved.get(app_id, {}).get("internet", True))}
                for app_id in ids}
    if command == "set-permission" and len(args) == 3:
        app_id, permission, value = args
        if app_id not in launchers.load_registry():
            raise BackendError("unknown_app")
        if permission != "internet" or value not in ("on", "off"):
            raise BackendError("bad_permission_or_value")
        return _result("agent", "SetOption", ("appInternet", json.dumps({
            "id": app_id, "internet": value == "on"})), "(ss)")
    if command == "setup" and len(args) == 1:
        if args[0] not in SETUP_VERSIONS:
            raise BackendError("version_not_supported")
        if os.environ.get("WINDOESNOT_WINMODE_TERMS_ACCEPTED") != "1":
            raise BackendError("licence_terms_required")
        req = {"terms": {"windows": True}, "licence": {"source": "none"},
               "options": {"office": False, "openFiles": False, "memoryGb": 4, "version": args[0]}, "background": True}
        if os.environ.get("WINDOESNOT_WINMODE_ISO"):
            req["iso"] = str(Path(os.environ["WINDOESNOT_WINMODE_ISO"]).expanduser().resolve())
        return _result("agent", "StartSetup", (json.dumps(req),), "(s)")
    if command == "cancel-setup" and not args:
        return _result("agent", "CancelSetup")
    if command in ("start", "pause", "save", "shutdown") and not args:
        return _result("agent", "Power", (command,), "(s)")
    if command == "launch" and args:
        if args[0] not in launchers.load_registry():
            raise BackendError("unknown_app")
        files = []
        if len(args) > 1:
            user = _json("agent", "Status")
            host = _json("host", "Status")
            folders = (user.get("options") or {}).get("folders")
            if not isinstance(folders, list):
                raise BackendError("shared_folders_unavailable")
            mapping = paths.folder_map(folders, host.get("share_root", ""))
            drive = host.get("drive", "Z")
            for name in args[1:]:
                path = Path(name).expanduser().resolve()
                if not path.is_file():
                    raise BackendError("file_not_found")
                if paths.to_guest(path, mapping, drive) is None:
                    raise BackendError("file_not_shared")
                files.append(str(path))
        # The agent's Launch interface takes host paths and applies to_guest
        # again before starting the Windows program.
        out = _result("agent", "Launch", (args[0], files), "(sas)", timeout=2200)
        out["launched"] = args[0]
        return out
    if command == "open-file" and len(args) in (1, 2):
        mode = args[0] if len(args) == 2 else None
        if mode not in (None, "--silent", "--portable"):
            raise BackendError("invalid_mode")
        path = Path(args[-1]).expanduser().resolve()
        if path.suffix.lower() not in (".exe", ".msi", ".msix", ".appx", ".msixbundle", ".appxbundle"):
            raise BackendError("not_a_windows_program")
        if not path.is_file():
            raise BackendError("file_not_found")
        if mode:
            out = json.loads(_call("agent", "RunFile", (str(path), mode[2:]), "(ss)", timeout=2200))
        else:
            out = _result("agent", "RunInstaller", (str(path),), "(s)")
        out["file"] = str(path)
        return out
    if command == "set" and len(args) == 2:
        key, value = args
        if key == "devices" and value in ("ask", "always", "never"):
            return _result("agent", "SetOption", ("devices", value), "(ss)")
        if key == "ram_gb":
            return _result("agent", "SetOption", ("memoryGb", str(int(value))), "(ss)")
        if key in ("clipboard", "printers") and value in ("on", "off", "true", "false", "1", "0"):
            answer = _call("agent", "SetOption", (key, value), "(ss)")
            if answer not in ("", "pending"):
                raise BackendError(str(answer))
            return {"ok": True, "pending": answer == "pending"}
        if key == "folders":
            selected = value.split(",") if value else []
            if any(folder not in config.FOLDER_CHOICES for folder in selected):
                raise BackendError("bad_folder")
            return _result("agent", "SetOption", ("folders", value), "(ss)")
        if key == "autosave" and value in ("on", "off", "true", "false", "1", "0"):
            policy = "automatic" if value in ("on", "true", "1") else "memory"
            return _result("agent", "SetOption", ("whenIdle", policy), "(ss)")
        if key == "keeprunning" and value in ("on", "off"):
            return _result("agent", "SetOption", ("whenIdle", "run" if value == "on" else "automatic"), "(ss)")
        if key == "notepad_session" and value in ("on", "off"):
            return _result("agent", "SetOption", ("notepadSession", "restore" if value == "on" else "new"), "(ss)")
        raise BackendError("unsupported_setting")
    if command == "app-visible" and len(args) == 2:
        app_id, value = args
        if app_id not in launchers.load_registry() or value not in ("on", "off"):
            raise BackendError("bad_app_or_value")
        settings = _settings()
        hidden = launchers.hidden_apps(settings)
        (hidden.discard if value == "on" else hidden.add)(app_id)
        settings["hidden_apps"] = sorted(hidden)
        _save_settings(settings)
        launchers.set_visibility(app_id, value == "on")
        return {"ok": True}
    if command == "app-pinned" and len(args) == 2:
        app_id, value = args
        registry = launchers.load_registry()
        if app_id not in registry or value not in ("on", "off"):
            raise BackendError("bad_app_or_value")
        settings = _settings()
        pinned = settings.get("pinned_apps", [])
        pinned = pinned if isinstance(pinned, list) else []
        pinned = [item for item in pinned if item in registry]
        if value == "on" and app_id not in pinned:
            pinned.append(app_id)
        elif value == "off":
            pinned = [item for item in pinned if item != app_id]
        settings["pinned_apps"] = pinned
        _save_settings(settings)
        return {"ok": True}
    if command == "uninstall-app" and len(args) == 1:
        if args[0] not in launchers.load_registry():
            raise BackendError("unknown_app")
        answer = _call("agent", "UninstallApp", (args[0],), "(s)")
        result = json.loads(answer)
        return {"ok": result.get("state") in ("removed", "opened"), **result}
    if command == "folder" and len(args) == 2:
        slug, value = args
        names = {item[0]: item[1] for item in FOLDER_LABELS}
        if slug not in names or value not in ("on", "off"):
            raise BackendError("bad_folder_or_value")
        user = _json("agent", "Status")
        selected = set((user.get("options") or {}).get("folders") or [])
        (selected.add if value == "on" else selected.discard)(names[slug])
        ordered = [name for _, name, _ in FOLDER_LABELS if name in selected]
        return _result("agent", "SetOption", ("folders", ",".join(ordered)), "(ss)")
    if command in ("folder-add", "folder-remove"):
        raise BackendError("custom_folders_not_supported")
    if command in ("reset", "remove") and not args:
        out = _result("agent", "Remove")
        Path(config.user_data_dir(), "visibility.json").unlink(missing_ok=True)
        return out
    raise BackendError("bad_command")
