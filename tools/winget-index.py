#!/usr/bin/env python3
"""Export the official WinGet SQLite source and a bounded icon sample."""

import argparse
import concurrent.futures
import io
import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

import yaml
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build/winget-index"
DATA = ROOT / "winmode/data"
SOURCE = "https://cdn.winget.microsoft.com/cache/source.msix"
CDN = "https://cdn.winget.microsoft.com/cache/"
HEADERS = {"User-Agent": "WinDoesNot-winget-index/1.0"}
PREFERRED = (
    "Microsoft", "Google", "Mozilla", "Adobe", "Apple", "VideoLAN", "Spotify",
    "Discord", "Valve", "Git", "7zip", "Notepad++", "JetBrains", "Docker",
    "Python", "OpenJS", "Nodejs", "Oracle", "Amazon", "Zoom", "Slack",
    "Dropbox", "Bitwarden", "KeePass", "GIMP", "BlenderFoundation", "OBSProject",
    "TheDocumentFoundation", "LibreOffice", "Audacity", "WinSCP", "PuTTY",
    "Postman", "MicrosoftCorporation", "Autodesk", "Canva", "ShareX",
    "KDE", "IBM", "Intel", "Nvidia", "Logitech", "Samsung", "Cisco",
    "Lenovo", "HP", "EclipseAdoptium", "EclipseFoundation", "RiotGames",
    "PostgreSQL", "Hashicorp", "Kubernetes", "Unity", "Synology",
    "GitHub", "RubyInstallerTeam", "GNU", "Zoho", "CPUID", "CrystalDewWorld",
)
BLOCKED_FAVICON_HOSTS = {"github.com", "raw.githubusercontent.com", "sourceforge.net",
                         "microsoft.com", "apps.microsoft.com", "aka.ms"}


def get(url, limit=2_000_000, same_host=False):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=12) as res:
        if same_host and urllib.parse.urlparse(res.url).hostname != urllib.parse.urlparse(url).hostname:
            raise ValueError(f"favicon redirected off manufacturer host: {url}")
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"oversized response: {url}")
    return data


def load_source(refresh=False):
    WORK.mkdir(parents=True, exist_ok=True)
    msix, db = WORK / "source.msix", WORK / "index.db"
    if refresh or not msix.exists():
        msix.write_bytes(get(SOURCE, 100_000_000))
    if refresh or not db.exists():
        with zipfile.ZipFile(msix) as archive:
            db.write_bytes(archive.read("Public/index.db"))
    return db


def version_key(value):
    return tuple((1, int(x)) if x.isdigit() else (0, x.lower())
                 for x in re.findall(r"\d+|[^\d]+", value))


def source_rows(db):
    """Use newest version per ID; index stores only normalized publisher tokens."""
    con = sqlite3.connect(db)
    sql = """SELECT m.rowid, i.id, n.name, v.version, mo.moniker, m.pathpart,
             group_concat(DISTINCT t.tag), group_concat(DISTINCT p.norm_publisher)
             FROM manifest m JOIN ids i ON i.rowid=m.id
             JOIN names n ON n.rowid=m.name JOIN versions v ON v.rowid=m.version
             LEFT JOIN monikers mo ON mo.rowid=m.moniker
             LEFT JOIN tags_map tm ON tm.manifest=m.rowid
             LEFT JOIN tags t ON t.rowid=tm.tag
             LEFT JOIN norm_publishers_map pm ON pm.manifest=m.rowid
             LEFT JOIN norm_publishers p ON p.rowid=pm.norm_publisher
             GROUP BY m.rowid"""
    latest = {}
    for rowid, ident, name, version, moniker, pathpart, tags, publishers in con.execute(sql):
        if not name or not name.strip():
            continue
        old = latest.get(ident)
        if old is None or version_key(version) > version_key(old["version"]):
            tokens = [x for x in (tags or "").split(",") if x]
            if moniker and moniker not in tokens:
                tokens.append(moniker)
            # The index has search-normalized publisher tokens, never the display name.
            # Preserve the ID's publisher namespace as the compact display proxy.
            publisher = ident.split(".", 1)[0]
            latest[ident] = dict(id=ident, name=name.strip(), publisher=publisher,
                                 version=version, tags=sorted(set(tokens), key=str.casefold),
                                 _pathpart=pathpart, _rowid=rowid,
                                 _publishers=publishers or "")
    parts = {r: (parent, part) for r, parent, part in con.execute(
        "SELECT rowid,parent,pathpart FROM pathparts")}
    for item in latest.values():
        node, path = item.pop("_pathpart"), []
        while node:
            node, part = parts[node]
            path.append(part)
        item["_path"] = "/".join(reversed(path))
    con.close()
    return list(latest.values())


def choose_sample(rows, curated, count=300):
    """Curated IDs first; then familiar publisher namespaces, capped at 25 each."""
    curated = set(curated)
    order = {p.casefold(): i for i, p in enumerate(PREFERRED)}
    ranked = sorted(rows, key=lambda r: (
        0 if r["id"] in curated else 1,
        order.get(r["publisher"].casefold(), len(order)),
        r["name"].casefold(), r["id"].casefold()))
    result, per_publisher = [], Counter()
    for row in ranked:
        publisher = row["publisher"].casefold()
        if row["id"] not in curated and per_publisher[publisher] >= 25:
            continue
        result.append(row)
        per_publisher[publisher] += 1
        if len(result) == count:
            break
    return result


def manifest(row):
    path = row["_path"]
    cache = WORK / "manifests" / (row["id"] + ".yaml")
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        cache.write_bytes(get(CDN + urllib.parse.quote(path), 2_000_000))
    return yaml.safe_load(cache.read_text()) or {}


def has_x64(man):
    installers = man.get("Installers") or []
    if not installers:
        return None
    archs = {str(x.get("Architecture", man.get("Architecture", ""))).casefold()
             for x in installers}
    return bool(archs & {"x64", "neutral"})


def icon_urls(man):
    return [x.get("IconUrl") for x in man.get("Icons", []) if isinstance(x, dict)
            and x.get("IconUrl", "").startswith("https://cdn.winget.microsoft.com/icons/")]


def favicon_urls(man):
    for field in ("PackageUrl", "PublisherUrl"):
        url = man.get(field, "")
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host or host in BLOCKED_FAVICON_HOSTS:
            continue
        # A site's own icon is used only from the site named in its manifest.
        origin = f"https://{host}"
        yield origin + "/apple-touch-icon.png"
        yield origin + "/favicon.ico"


def save_icon(url, destination, same_host=False):
    raw = get(url, 1_000_000, same_host=same_host)
    with Image.open(io.BytesIO(raw)) as im:
        im.seek(0)
        im = ImageOps.contain(im.convert("RGBA"), (128, 128), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (128, 128))
        canvas.alpha_composite(im, ((128-im.width)//2, (128-im.height)//2))
        destination.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(destination, "PNG", optimize=True)


def inspect_manifest(row):
    try:
        man = manifest(row)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return row["id"], None, None, str(exc)
    return row["id"], has_x64(man), man.get("Publisher"), None


def process_sample(row):
    try:
        man = manifest(row)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return row["id"], "error", str(exc)
    destination = DATA / "winget-icons" / (row["id"] + ".png")
    for kind, urls in (("manifest", icon_urls(man)), ("favicon", favicon_urls(man))):
        for url in urls:
            try:
                if not destination.exists():
                    save_icon(url, destination, same_host=(kind == "favicon"))
                return row["id"], kind, None
            except (OSError, ValueError):
                continue
    return row["id"], "none", None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="download the source again")
    parser.add_argument("--icons", type=int, default=300, help="bounded manifest sample")
    args = parser.parse_args()
    started = time.monotonic()
    rows = source_rows(load_source(args.refresh))
    curated = [a["wingetId"] for a in json.loads((DATA / "catalog.json").read_text())
               if a.get("source") == "winget" and "wingetId" in a]
    candidates = choose_sample(rows, curated, args.icons + max(60, args.icons // 3))
    architectures, publishers, errors = {}, {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for ident, arch, publisher, error in pool.map(inspect_manifest, candidates):
            architectures[ident] = arch
            if isinstance(publisher, str) and publisher.strip():
                publishers[ident] = publisher.strip()
            if error:
                errors[ident] = error
    selected = [r for r in candidates if architectures.get(r["id"]) is not False][:args.icons]
    if len(selected) != args.icons:
        raise RuntimeError(f"only {len(selected)} suitable icon candidates")
    icon_dir = DATA / "winget-icons"
    icon_dir.mkdir(parents=True, exist_ok=True)
    selected_ids = {r["id"] for r in selected}
    for old in icon_dir.glob("*.png"):
        if old.stem not in selected_ids:
            old.unlink()
    stats = Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for ident, kind, error in pool.map(process_sample, selected):
            stats[kind] += 1
            if error:
                errors[ident] = error
    # Architecture is unavailable in index.db. Exclude only sampled packages
    # whose actual latest manifest conclusively lacks x64/neutral installers.
    rows = [r for r in rows if architectures.get(r["id"]) is not False]
    for row in rows:
        row["publisher"] = publishers.get(row["id"], row["publisher"])
    output = DATA / "winget-index.json"
    output.write_text("[\n" + ",\n".join("  " + json.dumps(
        {**{k: row[k] for k in ("id", "name", "publisher", "version", "tags")}, "manifest": row["_path"]},
        ensure_ascii=False, separators=(",", ":")) for row in sorted(rows, key=lambda x: x["id"].casefold()))
        + "\n]\n")
    summary = dict(packages=len(rows), bytes=output.stat().st_size, sample=len(selected),
                   icons=dict(stats), manifests_checked=len(candidates),
                   architecture_excluded=sum(x is False for x in architectures.values()),
                   errors=errors, seconds=round(time.monotonic()-started, 1),
                   source=SOURCE)
    (WORK / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
