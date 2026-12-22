#!/usr/bin/env python3
"""Build the standalone Linux download of the move app (Finder): one tar.gz that runs on any desktop Linux with
Python 3, GTK 4.10+ and libadwaita 1.5+. Output: out/finder-linux-<version>/WinDoesNot-Umzug-Linux-<version>.tar.gz
plus .sha256. Only repository files go in; nothing personal."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    'windoesnot-umzug': 'packaging/finder-linux/windoesnot-umzug',
    'README.txt': 'packaging/finder-linux/README.txt',
    'LICENSE': 'LICENSE',
    'bin/windoesnot-finder': 'desktop/bin/windoesnot-finder',
    'lib/windoesnot/finder.py': 'desktop/lib/windoesnot/finder.py',
    'lib/windoesnot/mirror.py': 'desktop/lib/windoesnot/mirror.py',
    'config/quickshell/default/img/brand/windoesnot-logo-hell.png': 'desktop/config/quickshell/default/img/brand/windoesnot-logo-hell.png',
    'config/quickshell/default/img/brand/windoesnot-logo-dunkel.png': 'desktop/config/quickshell/default/img/brand/windoesnot-logo-dunkel.png',
    'share/icons/windoesnot-umzug.svg': 'desktop/config/quickshell/default/img/Win11-dark/apps/scalable/windoesnot-finder.svg',
}
EXECUTABLE = {'windoesnot-umzug', 'bin/windoesnot-finder'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True, help='e.g. 0.2.0-2')
    args = parser.parse_args()
    dirty = subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain', '--', *FILES.values()], capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit('Uncommitted changes in bundled files:\n' + dirty)
    name = 'WinDoesNot-Umzug-Linux-' + args.version
    out = ROOT / 'out' / ('finder-linux-' + args.version)
    if out.exists():
        shutil.rmtree(out)
    stage = out / 'windoesnot-umzug'
    for target, source in FILES.items():
        path = stage / target
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / source, path)
        path.chmod(0o755 if target in EXECUTABLE else 0o644)
    commit = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    (stage / 'VERSION').write_text('%s (%s)\n' % (args.version, commit))
    archive = out / (name + '.tar.gz')
    def clean(info):
        info.uid = info.gid = 0
        info.uname = info.gname = 'root'
        return info
    with tarfile.open(archive, 'w:gz') as tar:
        tar.add(stage, arcname='windoesnot-umzug', filter=clean)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out / (archive.name + '.sha256')).write_text('%s  %s\n' % (digest, archive.name))
    print('%s\n%d bytes\nsha256 %s' % (archive, archive.stat().st_size, digest))


if __name__ == '__main__':
    main()
