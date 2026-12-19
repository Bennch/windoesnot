"""Small, private history of Windows mode failures."""

import datetime
import os
import re

from . import config

LIMIT = 20
DETAIL_LIMIT = 2000
KINDS = {"setup", "start", "app", "connection"}


def _path():
    return os.path.join(config.user_data_dir(), "problems.json")


def mask(value):
    text = str(value or "")
    # Remove whole paths, since a path component can itself identify a person.
    text = re.sub(r"/home/[^\s'\"<>;,)}\]]+", "[home path]", text)
    text = re.sub(r"(?i)[a-z]:\\users\\[^\\\s]+(?:\\[^\s'\"<>;,)}\]]+)*", "[user path]", text)
    text = re.sub(r"(?i)(?:/p:|--password[= ])[^\s,;]+", "[password]", text)
    text = re.sub(r'(?i)"(password|passwd|secret|token|account|username|user)"\s*:\s*"[^"]*"',
                  lambda m: '"' + m.group(1) + '": "[redacted]"', text)
    text = re.sub(r"(?i)\b(password|passwd|secret|token|account|username|user)\s*[:=]\s*[^\s,;]+",
                  lambda m: m.group(1) + "=[redacted]", text)
    return text[:DETAIL_LIMIT]


def read():
    value = config.read_json(_path(), [])
    return value[:LIMIT] if isinstance(value, list) else []


def add(kind, title, app="", details=""):
    if kind not in KINDS:
        raise ValueError("invalid problem kind")
    entry = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
             "kind": kind, "title": mask(title)[:160], "app": mask(app)[:100], "details": mask(details)}
    config.write_json(_path(), [entry, *read()][:LIMIT], mode=0o600)
    return entry


def clear():
    config.write_json(_path(), [], mode=0o600)
