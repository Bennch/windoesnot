#!/usr/bin/env python3
"""tools/make-package-inventory.py: parsing, merging, rendering and the CLI, all offline with sample inputs."""
import importlib.util
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('inventory', ROOT / 'tools/make-package-inventory.py')
inv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inv)

QI = '''Name            : hyprland
Version         : 0.57.2-3
Description     : Dynamic tiling Wayland compositor
Repository      : extra
Licenses        : BSD-3-Clause

Name            : linux-cachyos
Version         : 7.1.2-1
Repository      : cachyos
Licenses        : GPL-2.0-only

Name            : mesa
Version         : 26.1.0-1
Licenses        : MIT  GPL-2.0-or-later
Description     : Open-source OpenGL
                  continued line

Name            : odd
Version         : 1-1
Licenses        : None
'''
LIST = '# comment\nhyprland\nmesa 26.1.0-1 extra\nwindoesnot-desktop 0.2.1-1\nlinux-cachyos\nodd\nhyprland\n'


def check_parse():
    parsed = inv.parse_pacman_qi(QI)
    assert parsed['hyprland'] == {'name': 'hyprland', 'version': '0.57.2-3', 'repo': 'extra', 'license': 'BSD-3-Clause'}
    assert parsed['mesa']['license'] == 'MIT AND GPL-2.0-or-later' and parsed['mesa']['repo'] == 'unknown'
    assert parsed['odd']['license'] == 'unknown'
    listed = inv.read_package_list(LIST)
    assert list(listed) == ['hyprland', 'mesa', 'windoesnot-desktop', 'linux-cachyos', 'odd']
    assert listed['mesa']['repo'] == 'extra' and listed['hyprland']['version'] == 'unknown'
    try:
        inv.read_package_list('bad;name\n')
    except ValueError:
        pass
    else:
        raise AssertionError('invalid name accepted')


def check_merge_and_render():
    rows = inv.merge(inv.read_package_list(LIST), inv.parse_pacman_qi(QI))
    by = {r['name']: r for r in rows}
    assert by['hyprland']['version'] == '0.57.2-3' and by['hyprland']['repo'] == 'extra'
    assert by['mesa']['repo'] == 'extra', 'a value from the list must win over the database'
    assert by['windoesnot-desktop']['license'] == 'unknown'
    text = inv.render_inventory(rows, 'sample')
    assert text.splitlines()[0] == '# Package inventory of sample' and '5 packages' in text
    assert [r['name'] for r in inv.own_packages(rows)] == ['windoesnot-desktop']
    try:
        inv.render_offer('{{NOPE}}', {})
    except KeyError:
        pass
    else:
        raise AssertionError('unknown placeholder accepted')


def check_cli():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        profile = tmp / 'profile'
        profile.mkdir()
        (profile / 'packages.x86_64').write_text('hyprland\nmesa\nwindoesnot-tools\n')
        (tmp / 'qi.txt').write_text(QI)
        out = tmp / 'out'
        assert inv.main(['--profile', str(profile), '--pacman-qi', str(tmp / 'qi.txt'), '--name', 'sample-1',
                         '--release-tag', 'v9.9.9', '--date', '2030-01-02', '--output-dir', str(out)]) == 0
        packages = (out / 'PACKAGES-sample-1.txt').read_text()
        assert 'hyprland' in packages and 'BSD-3-Clause' in packages and '3 packages' in packages
        offer = (out / 'SOURCE-OFFER.md').read_text()
        assert 'v9.9.9' in offer and '2030-01-02' in offer and 'PACKAGES-sample-1.txt' in offer
        assert '- `windoesnot-tools` unknown' in offer and 'cachyos-live-iso' in offer
        assert '{{' not in offer and 'lawyer' in offer
        # plain list input, no metadata
        (tmp / 'list.txt').write_text('curl\n')
        assert inv.main(['--package-list', str(tmp / 'list.txt'), '--name', 'plain', '--output-dir', str(out)]) == 0
        assert 'unknown' in (out / 'PACKAGES-plain.txt').read_text()
        assert '(none listed in this release)' in (out / 'SOURCE-OFFER.md').read_text()


def check_template_fields():
    # every placeholder of the shipped template must be provided by the tool
    import re
    template = (ROOT / 'docs/SOURCE-OFFER.template.md').read_text()
    used = set(re.findall(r'\{\{([A-Z_]+)\}\}', template))
    assert used >= {'RELEASE_NAME', 'RELEASE_TAG', 'INVENTORY_FILE', 'PINNED_SOURCES'}
    assert 'lawyer' in template.lower()


check_parse()
check_merge_and_render()
check_cli()
check_template_fields()
print('ok')
