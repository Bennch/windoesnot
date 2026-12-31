#!/usr/bin/env python3
"""One-shot "Detect my time zone" for Settings > Input, language & time. Opt-in by design: nothing runs, and nothing is
sent anywhere, until the button is pressed.

Why not automatic-timezoned / geoclue: neither is in the package lists or the repositories of this project (checked in
iso/packages-extra.txt, packaging/PKGBUILD.in and the driver profiles), and a background service that locates the
computer on every network change is not something to ship switched on. So: one click, one request.

What is sent: an HTTPS GET to GEO_URL. The server sees the public IP address of this connection and the request itself;
we send no user name, no location, no device data, a generic User-Agent. The answer is one line, a tz database name such
as `Europe/Berlin`; it is accepted only if it is exactly one of `timedatectl list-timezones`. Settings shows the result
and asks before changing the time zone.

    python3 -I /usr/lib/windoesnot/timezone_geo.py detect      JSON {"timezone": "Europe/Berlin"} or {"error": "..."}
"""
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request

GEO_URL = 'https://ipapi.co/timezone/'
USER_AGENT = 'windoesnot-timezone-detect'
ZONE = re.compile(r'[A-Za-z0-9_+\-]+(?:/[A-Za-z0-9_+\-]+){0,2}')


def zone_list(runner=None):
    try:
        done = subprocess.run(['timedatectl', 'list-timezones'], capture_output=True, text=True, timeout=10, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return set()
    return set(done.stdout.split()) if done.returncode == 0 else set()


def fetch(url=GEO_URL):
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'text/plain'})
    with urllib.request.urlopen(request, timeout=10) as answer:
        return answer.read(256).decode('utf-8', 'replace')


def parse(text, zones):
    """The answer must be exactly one known zone name; anything else (an HTML error page, a rate-limit text) is refused."""
    value = text.strip()
    if not ZONE.fullmatch(value) or value not in zones:
        raise ValueError('The answer is not a known time zone')
    return value


def detect(fetcher=fetch, zones=None):
    zones = zone_list() if zones is None else zones
    if not zones:
        return {'error': 'no-zone-list'}
    try:
        return {'timezone': parse(fetcher(), zones)}
    except ValueError:
        return {'error': 'bad-answer'}
    except (OSError, urllib.error.URLError):
        return {'error': 'offline'}


if __name__ == '__main__':
    if sys.argv[1:] != ['detect']:
        print('Usage: timezone_geo.py detect', file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(detect()))
