#!/usr/bin/env python3
"""Program list: the finder lists what was installed on purpose, the package carries it, the installer writes packages.json."""
import io
import json
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import finder  # noqa: E402
import mirror  # noqa: E402


def desc(name, reason=None):
    text = '%%NAME%%\n%s\n\n%%VERSION%%\n1-1\n' % name
    return text + ('\n%%REASON%%\n%s\n' % reason if reason is not None else '')


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    old = tmp / 'old'
    for name, reason in (('firefox', None), ('libfoo', '1'), ('yay-bin', None)):
        entry = old / 'var/lib/pacman/local' / (name + '-1-1')
        entry.mkdir(parents=True)
        (entry / 'desc').write_text(desc(name, reason))
    sync = old / 'var/lib/pacman/sync'
    sync.mkdir(parents=True)
    with tarfile.open(sync / 'extra.db', 'w:gz') as db:
        for name in ('firefox', 'libfoo'):
            data = desc(name).encode()
            info = tarfile.TarInfo(name + '-1-1/desc'); info.size = len(data)
            db.addfile(info, io.BytesIO(data))
    (old / 'var/lib/flatpak/app/org.gimp.GIMP').mkdir(parents=True)
    (old / 'home/anna/Dokumente').mkdir(parents=True)
    (old / 'home/anna/Dokumente/brief.txt').write_text('hallo')

    found = {f['id']: f for f in finder.scan_system(old)}
    programs = found['sys:programs']
    assert programs['selected'] and programs['note'] == 'inventory', programs
    inv = programs['inventory']
    assert inv['arch_explicit'] == ['firefox', 'yay-bin'] and inv['arch_foreign'] == ['yay-bin'] and inv['flatpak'] == ['org.gimp.GIMP'], inv
    names = {c['name']: c['detail'] for c in programs['contents']}
    assert names == {'firefox': '', 'yay-bin': 'AUR', 'org.gimp.GIMP': 'Flatpak'}, names

    manifest = {'source_root': str(old), 'user': {'name': 'anna', 'home': '/home/anna', 'uid': 1000, 'gid': 1000}, 'groups': [],
                'findings': [programs, finder.finding('dir:Dokumente', 'files', ('Dokumente', 'Documents'), ('', ''), ['Dokumente'], 5, 1, 50)]}
    out = tmp / 'stick'; out.mkdir()
    package = finder.export_package(manifest, out)['package']
    view = finder.package_manifest(package)
    location = [loc for loc in view['locations'] if loc['id'] == 'sys:programs']
    assert location and location[0]['selected'] and '3 Programme' in location[0]['label'], view['locations']
    assert view['packages']['arch_explicit'] == ['firefox', 'yay-bin'], view['packages']

    target = tmp / 'new'
    home = target / 'home/anna'
    home.mkdir(parents=True)
    result = mirror.copy_package(view, str(home), str(target))
    assert not result['errors'], result
    written = list((target / 'var/lib/windoesnot/mirror').glob('*/packages.json'))
    assert len(written) == 1, written
    data = json.loads(written[0].read_text())
    assert data['home'] == '/home/anna' and data['source'] == 'anna' and data['flatpak'] == ['org.gimp.GIMP'], data
    assert (home / 'Dokumente/brief.txt').read_text() == 'hallo'

    # Unticked in the installer: no package list is written.
    target2 = tmp / 'new2'; home2 = target2 / 'home/anna'; home2.mkdir(parents=True)
    for loc in view['locations']:
        if loc['id'] == 'sys:programs':
            loc['selected'] = False
    assert not mirror.copy_package(view, str(home2), str(target2))['errors']
    assert not (target2 / 'var/lib/windoesnot/mirror').exists()

    # Copying straight to another system keeps the list as a reference file.
    direct = tmp / 'direct/home/anna'; direct.mkdir(parents=True)
    finder.copy(dict(manifest, findings=[programs]), str(direct), str(tmp / 'direct'))
    assert json.loads((finder.archive_target(direct, 'anna') / 'programme.json').read_text())['flatpak'] == ['org.gimp.GIMP']
print('PASS finder programs')
