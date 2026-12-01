# Port from Wild OS 36397e8 (GPLv3); KDE settings replaced with WinDoesNot settings.
"""Send the desktop's appearance to the Windows guest."""

import os
import re


def theme_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "quickshell", "default", "settings.txt")


def read(path=None):
    settings = {}
    try:
        with open(path or theme_path(), encoding="utf-8") as source:
            for line in source:
                key, sep, value = line.partition("=")
                if sep:
                    settings[key.strip()] = value.strip()
    except OSError:
        pass
    accent = settings.get("accentColor", "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = ""
    return {"dark": settings.get("darkMode", "true").lower() == "true", "accent": accent}
