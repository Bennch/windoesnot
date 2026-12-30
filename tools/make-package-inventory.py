#!/usr/bin/env python3
"""Write PACKAGES-<name>.txt and SOURCE-OFFER.md for a release.

Works offline from files; it never runs pacman.

Input (one of):
  --profile DIR        a generated archiso profile (build/<id>/profile); reads DIR/packages.x86_64
  --package-list FILE  a plain list: `name`, `name version` or `name version repo` per line, `#` comments

Optional metadata:
  --pacman-qi FILE     output of `pacman -Qi` (or `-Si`) for the packages; gives version, repository and licence

Output (in --output-dir): PACKAGES-<name>.txt and SOURCE-OFFER.md rendered from the template
(docs/SOURCE-OFFER.template.md). Fields that are not known are written as `unknown`, never guessed.
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UNKNOWN = 'unknown'
OWN_PREFIX = 'windoesnot-'
NAME_RE = re.compile(r'[A-Za-z0-9@._+-]+')


def read_package_list(text):
    """Lines of `name [version [repo]]`; blank lines and comments are skipped; the first entry per name wins."""
    found = {}
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        fields = line.split()
        if not NAME_RE.fullmatch(fields[0]):
            raise ValueError(f'Invalid package name: {fields[0]!r}')
        found.setdefault(fields[0], {'name': fields[0], 'version': fields[1] if len(fields) > 1 else UNKNOWN,
                                     'repo': fields[2] if len(fields) > 2 else UNKNOWN, 'license': UNKNOWN})
    return found


def parse_pacman_qi(text):
    """Blocks of `pacman -Qi` / `-Si` output separated by blank lines -> {name: {...}}.
    `Licenses` can be a list ("GPL-3.0-or-later  MIT") or `None`; `Repository` only exists in -Si and new -Qi output."""
    found = {}
    for block in re.split(r'\n\s*\n', text):
        fields = {}
        key = None
        for line in block.splitlines():
            match = re.match(r'^([A-Za-z][A-Za-z ]*?)\s*:\s?(.*)$', line)
            if match and not line.startswith(' '):
                key = match[1].strip()
                fields[key] = match[2].strip()
            elif key and line.startswith(' '):
                fields[key] += ' ' + line.strip()
        name = fields.get('Name')
        if not name:
            continue
        licence = fields.get('Licenses') or fields.get('License') or ''
        licence = UNKNOWN if licence in ('', 'None') else ' AND '.join(licence.split('  ')) if '  ' in licence else licence
        repo = fields.get('Repository') or UNKNOWN
        found[name] = {'name': name, 'version': fields.get('Version') or UNKNOWN, 'repo': repo, 'license': licence}
    return found


def merge(listed, described):
    """Every name of `listed` appears; metadata from `described` fills what the list did not say."""
    rows = []
    for name in sorted(listed):
        row = dict(listed[name])
        for field, value in described.get(name, {}).items():
            if row.get(field, UNKNOWN) == UNKNOWN and value != UNKNOWN:
                row[field] = value
        rows.append(row)
    return rows


def render_inventory(rows, name):
    width = max([4] + [len(r['name']) for r in rows])
    version = max([7] + [len(r['version']) for r in rows])
    repo = max([4] + [len(r['repo']) for r in rows])
    lines = [f'# Package inventory of {name}', f'# {len(rows)} packages; unknown fields are not guessed',
             f"{'name':<{width}}  {'version':<{version}}  {'repo':<{repo}}  license"]
    for row in rows:
        lines.append(f"{row['name']:<{width}}  {row['version']:<{version}}  {row['repo']:<{repo}}  {row['license']}")
    return '\n'.join(lines) + '\n'


def own_packages(rows):
    return [r for r in rows if r['name'].startswith(OWN_PREFIX)]


def pins_table(sources):
    """Markdown table of the pinned sources (sources.json)."""
    lines = ['| Name | Repository | Pinned to |', '|---|---|---|']
    for name, entry in sorted(sources.items()):
        url = entry.get('url') or entry.get('upstream')
        pin = entry.get('commit') or entry.get('version')
        if not pin:
            continue
        lines.append(f"| {name} | {url or UNKNOWN} | `{pin}` |")
    return '\n'.join(lines)


def render_offer(template, values):
    def replace(match):
        key = match[1]
        if key not in values:
            raise KeyError(f'Unknown template field: {key}')
        return values[key]
    return re.sub(r'\{\{([A-Z_]+)\}\}', replace, template)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--profile', type=Path, help='generated archiso profile directory')
    source.add_argument('--package-list', type=Path, help='plain package list file')
    parser.add_argument('--pacman-qi', type=Path, help='file with `pacman -Qi` output for version, repository and licence')
    parser.add_argument('--name', required=True, help='release name used in file names, e.g. windoesnot-0.2.1')
    parser.add_argument('--release-tag', help='git tag of the release (default: v<version> from packaging/version.json)')
    parser.add_argument('--date', help='date written into the offer (YYYY-MM-DD, default today UTC)')
    parser.add_argument('--sources', type=Path, default=ROOT / 'sources.json')
    parser.add_argument('--template', type=Path, default=ROOT / 'docs/SOURCE-OFFER.template.md')
    parser.add_argument('--output-dir', type=Path, default=Path('.'))
    args = parser.parse_args(argv)
    if not re.fullmatch(r'[A-Za-z0-9._+-]+', args.name):
        parser.error('--name may only contain letters, digits and . _ + -')

    list_file = args.package_list or args.profile / 'packages.x86_64'
    if not list_file.is_file():
        parser.error(f'Package list not found: {list_file}')
    listed = read_package_list(list_file.read_text())
    described = parse_pacman_qi(args.pacman_qi.read_text(errors='replace')) if args.pacman_qi else {}
    rows = merge(listed, described)

    tag = args.release_tag
    if not tag:
        try:
            tag = 'v' + json.loads((ROOT / 'packaging/version.json').read_text())['version']
        except (OSError, KeyError, ValueError):
            tag = UNKNOWN
    date = args.date or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')
    sources = json.loads(args.sources.read_text()) if args.sources.is_file() else {}
    inventory = f'PACKAGES-{args.name}.txt'
    own = own_packages(rows)
    values = {
        'RELEASE_NAME': args.name, 'RELEASE_TAG': tag, 'DATE': date,
        'PACKAGE_COUNT': str(len(rows)), 'INVENTORY_FILE': inventory,
        'OWN_PACKAGES': '\n'.join(f"- `{r['name']}` {r['version']}" for r in own) or '- (none listed in this release)',
        'PINNED_SOURCES': pins_table(sources),
        'UNKNOWN_COUNT': str(sum(1 for r in rows if r['license'] == UNKNOWN)),
    }
    template = args.template.read_text()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / inventory).write_text(render_inventory(rows, args.name))
    (args.output_dir / 'SOURCE-OFFER.md').write_text(render_offer(template, values))
    print(f'{inventory}: {len(rows)} packages ({values["UNKNOWN_COUNT"]} without licence information), SOURCE-OFFER.md written')
    return 0


if __name__ == '__main__':
    sys.exit(main())
