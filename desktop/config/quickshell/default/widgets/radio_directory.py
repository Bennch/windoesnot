#!/usr/bin/env python3
"""Station directory for the radio in the media window: the community directory radio-browser.info (free, no account).

Prints one JSON value. Subcommands:
  search [--tag T] [--name N] [--country CC] [--order votes|clickcount|name] [--limit N]
                         stations as [{id, name, url, codec, bitrate, country, favicon, tags, votes}] (best voted first,
                         one entry per station name, broken streams hidden); answers are cached for ten minutes and an
                         old cached answer is used when the network is down
  cliamp                 the music streams: Chilltrax and the curated channels of the cliamp project (https://radio.cliamp.stream)
  favorites              the stations the user starred
  favorite-add           reads one station (JSON) from stdin and stars it
  favorite-remove ID     removes a star
  click ID               tells the directory a station was played (its popularity count, no personal data)

Standard library only. Every network call has a timeout.
"""
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SERVERS = [s for s in (os.environ.get("WDN_RADIO_DIRECTORY"),) if s] or [
    "https://all.api.radio-browser.info",
    "https://de1.api.radio-browser.info",
    "https://at1.api.radio-browser.info",
    "https://nl1.api.radio-browser.info",
]
CLIAMP_URL = os.environ.get("WDN_RADIO_CLIAMP") or "https://radio.cliamp.stream/stations"
USER_AGENT = "WinDoesNot-Radio/1.0"
CACHE_SECONDS = 600
TIMEOUT = 6


def cache_dir():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "windoesnot" / "radio"


def favorites_file():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "windoesnot" / "radio-favorites.json"


def fetch(path, params=None, post=False):
    """Asks the directory, trying its servers one after the other; returns parsed JSON or raises OSError."""
    query = urllib.parse.urlencode(params or {})
    last = OSError("no server")
    for server in SERVERS:
        url = server + path + ("?" + query if query and not post else "")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="POST" if post else "GET")
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
                return json.loads(answer.read().decode("utf-8", "replace"))
        except (urllib.error.URLError, OSError, ValueError) as error:
            last = error if isinstance(error, OSError) else OSError(str(error))
    raise last


def clean(raw):
    """One directory entry in the shape the shell uses, or None when it cannot be played."""
    url = (raw.get("url_resolved") or raw.get("url") or "").strip()
    name = re.sub(r"\s+", " ", (raw.get("name") or "")).strip()
    if not url or not name or not url.startswith(("http://", "https://")):
        return None
    tags = [t.strip() for t in (raw.get("tags") or "").split(",") if t.strip()][:4]
    return {"id": raw.get("stationuuid") or hashlib.sha1(url.encode()).hexdigest(), "name": name, "url": url,
            "codec": (raw.get("codec") or "").upper(), "bitrate": int(raw.get("bitrate") or 0),
            "country": raw.get("countrycode") or "", "favicon": raw.get("favicon") or "",
            "tags": ", ".join(tags), "votes": int(raw.get("votes") or 0)}


def unique(stations):
    """The directory lists a station once per stream (HD, Opus, backup ...): keep the best voted one of each name."""
    seen = {}
    for station in stations:
        key = re.sub(r"[^a-z0-9]+", "", station["name"].lower())
        if key not in seen or station["votes"] > seen[key]["votes"]:
            seen[key] = station
    return sorted(seen.values(), key=lambda s: -s["votes"])


def search(tag="", name="", country="", order="votes", limit=60):
    params = {"hidebroken": "true", "order": order if order in ("votes", "clickcount", "name") else "votes",
              "reverse": "false" if order == "name" else "true", "limit": min(max(int(limit), 1), 200) * 2}
    if tag:
        params["tag"] = tag
        params["tagExact"] = "true"
    if name:
        params["name"] = name
    if country:
        params["countrycode"] = country.upper()
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    cached = cache_dir() / (key + ".json")
    now = time.time()
    if cached.is_file() and now - cached.stat().st_mtime < CACHE_SECONDS:
        try:
            return json.loads(cached.read_text())[:limit]
        except (OSError, ValueError):
            pass
    try:
        raw = fetch("/json/stations/search", params)
    except OSError:
        if cached.is_file():                                  # offline: an old answer is better than none
            try:
                return json.loads(cached.read_text())[:limit]
            except (OSError, ValueError):
                pass
        raise
    stations = unique([s for s in (clean(r) for r in raw if isinstance(r, dict)) if s])
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(stations))
    except OSError:
        pass
    return stations[:limit]


# Added by hand to the top of the music streams (not part of the cliamp list)
EXTRA_STREAMS = [
    {"stationuuid": "windoesnot-chilltrax", "name": "Chilltrax", "url_resolved": "http://server1.chilltrax.com:9000/", "codec": "MP3",
     "bitrate": 128, "countrycode": "US", "tags": "chillout, lounge, downtempo", "favicon": ""},
]


# Channels of the cliamp list that are not shown (advertising for another distribution)
EXCLUDED_STREAMS = ("omarchy",)


def allowed(station):
    text = (station.get("name", "") + " " + station.get("url", "")).lower()
    return not any(word in text for word in EXCLUDED_STREAMS)


def cliamp():
    """The music streams: Chilltrax first, then the curated channels of the cliamp project (lofi, synthwave, chiptune,
    NoCopyrightSounds ...), a short fixed list."""
    cached = cache_dir() / "cliamp.json"
    if cached.is_file() and time.time() - cached.stat().st_mtime < CACHE_SECONDS:
        try:
            return [s for s in json.loads(cached.read_text()) if allowed(s)]
        except (OSError, ValueError):
            pass
    try:
        request = urllib.request.Request(CLIAMP_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            raw = json.loads(answer.read().decode("utf-8", "replace")).get("stations", [])
    except (urllib.error.URLError, OSError, ValueError):
        if cached.is_file():
            try:
                return [s for s in json.loads(cached.read_text()) if allowed(s)]
            except (OSError, ValueError):
                pass
        raise OSError("cliamp radio not reachable")
    stations = [s for s in (clean(dict(extra)) for extra in EXTRA_STREAMS) if s]
    for entry in raw:
        station = clean({"stationuuid": "cliamp-" + str(entry.get("id", "")), "name": entry.get("name"), "url_resolved": entry.get("stream"),
                         "tags": entry.get("genre"), "codec": "MP3"})
        if station and allowed(station):
            stations.append(station)
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(stations))
    except OSError:
        pass
    return stations


def favorites():
    try:
        data = json.loads(favorites_file().read_text())
        return [s for s in data if isinstance(s, dict) and s.get("id") and s.get("url")]
    except (OSError, ValueError):
        return []


def save_favorites(items):
    target = favorites_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(items, ensure_ascii=False))
    os.replace(temp, target)


def favorite_add(station):
    item = clean({"stationuuid": station.get("id"), "name": station.get("name"), "url": station.get("url"),
                  "codec": station.get("codec"), "bitrate": station.get("bitrate"), "countrycode": station.get("country"),
                  "favicon": station.get("favicon"), "tags": station.get("tags"), "votes": station.get("votes")})
    if not item:
        return {"ok": False}
    items = [s for s in favorites() if s["id"] != item["id"]] + [item]
    save_favorites(items)
    return {"ok": True}


def favorite_remove(station_id):
    save_favorites([s for s in favorites() if s["id"] != station_id])
    return {"ok": True}


def click(station_id):
    if re.fullmatch(r"[0-9a-fA-F-]{8,64}", station_id or ""):
        try:
            fetch("/json/url/" + station_id)
        except OSError:
            pass
    return {"ok": True}


def main(argv):
    command = argv[1] if len(argv) > 1 else "search"
    args = argv[2:]

    def option(name, default=""):
        return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default

    try:
        if command == "search":
            out = {"ok": True, "stations": search(option("--tag"), option("--name"), option("--country"),
                                                  option("--order", "votes"), int(option("--limit", "60")))}
        elif command == "cliamp":
            out = {"ok": True, "stations": cliamp()}
        elif command == "favorites":
            out = {"ok": True, "stations": favorites()}
        elif command == "favorite-add":
            out = favorite_add(json.loads(sys.stdin.read()))
        elif command == "favorite-remove" and args:
            out = favorite_remove(args[0])
        elif command == "click" and args:
            out = click(args[0])
        else:
            out = {"ok": False, "error": "usage"}
    except OSError as error:
        out = {"ok": False, "error": "network", "detail": str(error)}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
