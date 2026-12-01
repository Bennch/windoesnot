#!/usr/bin/env python3
"""Windows programs in the installer catalogue: fixed winget ids only, deferred until Windows mode, wish list written by pending-apps."""
import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'iso/software'))
import catalog as cat  # noqa: E402

catalog = cat.load_catalog(ROOT / 'iso/software/catalog.json')
win = [a for a in catalog['apps'] if a.get('source') in ('winget', 'office')]
assert win and all(a['category'] == 'windows' and not a['packages'] and not a.get('required') for a in win), 'Windows apps are optional and carry no Linux packages'
assert 'windows' in [c['id'] for c in catalog['categories']]
assert all(cat.pending_reference(a)[0] == a['source'] for a in win)
# never part of a profile
assert not any(a['id'] in profile.get('selected', []) for profile in catalog['profiles'] for a in win), 'profiles must not pull in Windows programs'
# offline package list never contains them
packages, _ = cat.packages_for(catalog, [a['id'] for a in win], 'en')
assert packages == [], packages
# bad ids are rejected
for bad in ('', 'x', 'Microsoft.Office; rm -rf /', '--source msstore', 'a b'):
    broken = copy.deepcopy(json.loads((ROOT / 'iso/software/catalog.json').read_text()))
    next(a for a in broken['apps'] if a.get('source') == 'winget')['winget_id'] = bad
    # an unknown Office product id is rejected as well

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'catalog.json'; path.write_text(json.dumps(broken))
        try:
            cat.load_catalog(path)
        except ValueError:
            continue
        raise AssertionError('accepted bad winget id ' + repr(bad))
# pending-apps writes the wish list (fixed ids from the catalogue) and installs nothing itself
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    pending = home / 'pending.json'
    pending.write_text(json.dumps({'schema_version': 1, 'pending': ['win-m365', 'win-adobe-cc']}))
    env = dict(os.environ, HOME=str(home), XDG_STATE_HOME=str(home / 'state'), WINDOESNOT_PENDING=str(pending), LANG='C', LC_ALL='C', PATH='/usr/bin:/bin')
    done = subprocess.run([sys.executable, str(ROOT / 'desktop/bin/windoesnot-pending-apps'), '--no-wait'], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    wish = json.loads((home / 'state/windoesnot/winmode-wishlist.json').read_text())
    assert wish['winget'] == ['Adobe.CreativeCloud'] and wish['office'] == ['O365HomePremRetail'], wish
    state = json.loads(subprocess.run([sys.executable, str(ROOT / 'desktop/bin/windoesnot-pending-apps'), '--status'], env=env, capture_output=True, text=True).stdout)
    assert [(x['id'], x['kind'], x['done']) for x in state['apps']] == [('win-m365', 'windows', False), ('win-adobe-cc', 'windows', False)], state
broken = json.loads((ROOT / 'iso/software/catalog.json').read_text())
next(a for a in broken['apps'] if a.get('source') == 'office')['office_product'] = 'Evil2024Retail'
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'catalog.json'; path.write_text(json.dumps(broken))
    try:
        cat.load_catalog(path); raise AssertionError('accepted unknown office product')
    except ValueError:
        pass
print('PASS: winget catalogue entries (fixed ids, optional, deferred, wish list written, bad ids rejected)')
