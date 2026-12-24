"""Refresh the winget package index from Microsoft's official source.

The ISO ships a snapshot (data/winget-index.json, made by tools/winget-index.py).
This module rebuilds the same file format from the current source so the Store
search and the install allowlist (catalog.winget_known) see new programs and
versions without a new ISO. Standard library only; runs as root from a weekly
system timer and writes REFRESHED atomically.
"""

import json
import os
import re
import sqlite3
import tempfile
import urllib.request
import zipfile

SOURCE = "https://cdn.winget.microsoft.com/cache/source.msix"
REFRESHED = "/var/lib/windoesnot/winmode/winget-index.json"
SHIPPED = "/usr/share/windoesnot/winmode/winget-index.json"
HEADERS = {"User-Agent": "WinDoesNot-winget-index/1.0"}
LIMIT = 100_000_000
# A real source has well over ten thousand packages; anything far smaller is broken.
MIN_PACKAGES = 5000

SQL = """SELECT i.id, n.name, v.version, mo.moniker, m.pathpart, group_concat(DISTINCT t.tag)
         FROM manifest m JOIN ids i ON i.rowid=m.id
         JOIN names n ON n.rowid=m.name JOIN versions v ON v.rowid=m.version
         LEFT JOIN monikers mo ON mo.rowid=m.moniker
         LEFT JOIN tags_map tm ON tm.manifest=m.rowid
         LEFT JOIN tags t ON t.rowid=tm.tag
         GROUP BY m.rowid"""


def version_key(value):
    return tuple((1, int(x)) if x.isdigit() else (0, x.lower())
                 for x in re.findall(r"\d+|[^\d]+", value))


def download(url=SOURCE, limit=LIMIT):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("winget source is unexpectedly large")
    return data


def rows_from_db(db_path, publishers=None):
    """Newest version per id, in the shipped index format."""
    publishers = publishers or {}
    con = sqlite3.connect(db_path)
    try:
        latest = {}
        for ident, name, version, moniker, pathpart, tags in con.execute(SQL):
            if not name or not name.strip():
                continue
            old = latest.get(ident)
            if old is not None and version_key(version) <= version_key(old["version"]):
                continue
            tokens = [x for x in (tags or "").split(",") if x]
            if moniker and moniker not in tokens:
                tokens.append(moniker)
            latest[ident] = {
                "id": ident, "name": name.strip(),
                # The index only has normalised publisher tokens: keep a known
                # display name from the shipped index, else the id's namespace.
                "publisher": publishers.get(ident) or ident.split(".", 1)[0],
                "version": version, "tags": sorted(set(tokens), key=str.casefold),
                "_pathpart": pathpart,
            }
        parts = {r: (parent, part) for r, parent, part in con.execute(
            "SELECT rowid,parent,pathpart FROM pathparts")}
    finally:
        con.close()
    rows = []
    for item in latest.values():
        node, path = item.pop("_pathpart"), []
        while node:
            node, part = parts[node]
            path.append(part)
        item["manifest"] = "/".join(reversed(path))
        rows.append(item)
    return sorted(rows, key=lambda r: r["id"].casefold())


def dump(rows):
    return "[\n" + ",\n".join("  " + json.dumps(row, ensure_ascii=False, separators=(",", ":"))
                             for row in rows) + "\n]\n"


def known_publishers(path=SHIPPED):
    try:
        with open(path, encoding="utf-8") as f:
            return {r["id"]: r["publisher"] for r in json.load(f)
                    if isinstance(r, dict) and r.get("id") and r.get("publisher")}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def refresh(dest=REFRESHED, msix_bytes=None, shipped=SHIPPED):
    """Download (or take) the source, rebuild the index and replace dest atomically."""
    data = msix_bytes if msix_bytes is not None else download()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with tempfile.TemporaryDirectory(dir=os.path.dirname(dest)) as work:
        msix = os.path.join(work, "source.msix")
        with open(msix, "wb") as f:
            f.write(data)
        db = os.path.join(work, "index.db")
        with zipfile.ZipFile(msix) as archive, open(db, "wb") as out:
            out.write(archive.read("Public/index.db"))
        rows = rows_from_db(db, known_publishers(shipped))
        if len(rows) < MIN_PACKAGES:
            raise ValueError(f"winget source has only {len(rows)} packages")
        tmp = os.path.join(work, "winget-index.json")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(dump(rows))
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    return len(rows)
