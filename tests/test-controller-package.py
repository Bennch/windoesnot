#!/usr/bin/env python3
"""The controller (DSTX fork) is part of every image: pinned in sources.json, staged by prepare-profile, built by
build-image-connectivity.sh, units enabled and the dstx group given to the live account and installed users.
A gamepad button in the tray must never lead to a missing app."""
import json
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
pin = json.loads((root / 'sources.json').read_text())['windoesnot-controller']
assert pin['path'] == 'controller' and re.fullmatch(r'[0-9a-f]{40}', pin['commit']), pin
show = lambda name: subprocess.check_output(['git', '-C', str(root / 'controller'), 'show', f"{pin['commit']}:{name}"], text=True)
version = show('VERSION').strip()
recipe = show('PKGBUILD')
assert f'pkgver={version}' in recipe and 'pkgname=windoesnot-controller' in recipe
for needed in ('make -C dstx dynamic-core dynamic-bridge', 'arch-meson dstx-gui build', 'packaging/stage.sh'):
    assert needed in recipe, needed
for path in ('packaging/stage.sh', 'packaging/dstx-daemon.service', 'packaging/dstx-dbus.service', 'packaging/dstx.sysusers',
             'packaging/windoesnot-controller.modules', 'dstx/data/99-dstx.rules', 'dstx/data/org.dstx.Bridge.conf', 'dstx-gui/meson.build'):
    show(path)                                   # exists at the pinned commit
assert 'dstxapp.org' not in show('dstx-gui/data/org.dstx.gui.appdata.xml')

profile = (root / 'tools/prepare-profile.py').read_text()
assert "stage_controller(pins['windoesnot-controller']" in profile and "'name': 'dstx'" in profile
assert 'windoesnot-controller' in (root / 'tools/build-image-connectivity.sh').read_text()
customize = (root / 'iso/customize-image.sh').read_text()
assert 'systemctl enable dstx-daemon.service dstx-dbus.service' in customize and 'usermod -aG dstx liveuser' in customize
build_only = (root / 'iso/packages-build-only.txt').read_text().split()
extra = (root / 'iso/packages-extra.txt').read_text().split()
assert 'vala' in build_only and {'cjson', 'libgee', 'json-glib', 'gettext'} <= set(extra)
assert 'windoesnot-controller' in (root / 'tools/build-repository.py').read_text()
print('PASS: controller is pinned, staged, built in the image, enabled and its group is given to live and installed users')
