#!/usr/bin/env python3
"""Drop CachyOS mirrors whose database does not match its signature.

cachyos-rate-mirrors ranks by speed only. A half-synced mirror (old database, new signature) then comes first, and
pacman does not try the next server after a bad signature: nothing can be installed or updated (seen 26.12.2026).
Only the servers ahead of the first good one are commented out, and only if a good one exists (offline changes
nothing). Run as root after ranking."""
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

DIRECTORY = Path('/etc/pacman.d')
LISTS = {'cachyos-mirrorlist': ('cachyos', 'x86_64'), 'cachyos-v3-mirrorlist': ('cachyos-v3', 'x86_64_v3'),
         'cachyos-v4-mirrorlist': ('cachyos-v4', 'x86_64_v4')}
MARK = '# broken (bad signature), skipped by WinDoesNot: '
TRIES = 6


def signature_ok(server, repo, arch):
    """True: database and signature of this server belong together."""
    base = server.replace('$arch_v3', arch).replace('$arch_v4', arch).replace('$arch', arch).replace('$repo', repo)
    with tempfile.TemporaryDirectory() as work:
        paths = []
        for name in (repo + '.db', repo + '.db.sig'):
            path = Path(work) / name
            try:
                request = urllib.request.Request(f'{base}/{name}', headers={'User-Agent': 'pacman'})
                with urllib.request.urlopen(request, timeout=20) as response:
                    path.write_bytes(response.read(20_000_000))
            except (OSError, ValueError):
                return False
            paths.append(str(path))
        return subprocess.run(['/usr/bin/pacman-key', '--verify', paths[1], paths[0]],
                              capture_output=True, timeout=60).returncode == 0


def clean(path, repo, arch, check=signature_ok):
    """Comment out the failing servers ahead of the first good one; returns how many."""
    lines = path.read_text().split('\n')
    bad = []
    for index, line in enumerate(lines):
        key, _, value = line.partition('=')
        if key.strip() != 'Server':
            continue
        if check(value.strip(), repo, arch):
            break
        bad.append(index)
        if len(bad) == TRIES:
            return 0
    else:
        return 0
    for index in bad:
        print('Skipping broken mirror:', lines[index], file=sys.stderr)
        lines[index] = MARK + lines[index]
    if bad:
        path.write_text('\n'.join(lines))
    return len(bad)


def main():
    for name, (repo, arch) in LISTS.items():
        path = DIRECTORY / name
        if path.is_file():
            try:
                clean(path, repo, arch)
            except (OSError, subprocess.SubprocessError) as error:
                print(f'Mirror check of {name} failed: {error}', file=sys.stderr)


if __name__ == '__main__':
    main()
