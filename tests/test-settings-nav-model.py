#!/usr/bin/env python3
"""Validate the Settings navigation model (classic + grouped layout), without a display.

NavModel.qml holds the data for both sidebars. This test reads its JSON block and checks it against Settings.qml, the
i18n files, NavPages.qml and the search index: every target page exists, no classic page is orphaned in the grouped
layout, ids are unique, every label key exists in de and en, icons exist, tabs are all reachable. The classic list must
equal the sidebar ListModel in Settings.qml (the classic layout stays selectable and must stay as it was).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QS = ROOT / 'desktop/config/quickshell/default'
failures = []


def check(ok, message):
    if not ok:
        failures.append(message)


model_source = (QS / 'settings/NavModel.qml').read_text()
block = re.search(r'// BEGIN-NAV-DATA\n(.*?)\n// END-NAV-DATA', model_source, re.S)
check(block is not None, 'NavModel.qml: BEGIN-NAV-DATA/END-NAV-DATA markers missing')
if block is None:
    sys.exit('\n'.join(failures))
data = json.loads(block.group(1))
settings = (QS / 'Settings.qml').read_text()
de = (QS / 'i18n/de.js').read_text()
en = (QS / 'i18n/en.js').read_text()
key_re = r'^\s*"%s"\s*:'


def has_key(source, key):
    return re.search(key_re % re.escape(key), source, re.M) is not None


# --- classic layout equals today's sidebar -------------------------------------------------------------------------
elements = re.findall(r'ListElement \{ category: "(\w+)";\s*labelKey: "([\w.]+)";\s*icon: "([^"]+)" \}', settings)
check(len(elements) >= 15, 'Settings.qml: sidebar ListModel not found')
classic = data['classic']
check([(c['id'], c['labelKey'], c['icon']) for c in classic] == [(a, b, c) for a, b, c in elements],
      'classic layout differs from the ListModel in Settings.qml (ids, labels, icons, order)')
check(all(c['id'] == c['page'] for c in classic), 'classic entries must open the page with their own id')
classic_pages = [c['page'] for c in classic]
check(len(set(classic_pages)) == len(classic_pages), 'classic: duplicate ids')
known = re.search(r'navKnownPages: \[(.*?)\]', settings).group(1)
check(re.findall(r'"(\w+)"', known) == classic_pages, 'Settings.qml navKnownPages must list the classic page ids in order')
valid = re.search(r'var valid = \[(.*?)\]', settings).group(1)
check(set(re.findall(r'"(\w+)"', valid)) == set(classic_pages), 'IPC setCategory list differs from the classic pages')
for page in classic_pages:
    check(re.search(r'currentCategory === "%s"' % page, settings) is not None, 'Settings.qml has no loader for classic page ' + page)

# --- grouped layout --------------------------------------------------------------------------------------------------
wrappers = data['wrappers']
tabs = data['tabs']
pages_source = (QS / 'settings/NavPages.qml').read_text()
group_ids, entry_ids, reachable, tab_seen = set(), set(), set(), set()
check(len(data['grouped']) >= 2, 'grouped: needs at least two groups')
for group in data['grouped']:
    check(group['id'] not in group_ids, 'duplicate group id ' + group['id'])
    group_ids.add(group['id'])
    check(has_key(de, group['headerKey']) and has_key(en, group['headerKey']), 'group header key missing in de/en: ' + group['headerKey'])
    check(len(group['entries']) > 0, 'empty group ' + group['id'])
    for entry in group['entries']:
        label = 'entry ' + entry['id']
        check(entry['id'] not in entry_ids, 'duplicate entry id ' + entry['id'])
        entry_ids.add(entry['id'])
        check(entry['page'] in classic_pages or entry['page'] in wrappers, label + ' opens unknown page ' + entry['page'])
        check(has_key(de, entry['labelKey']) and has_key(en, entry['labelKey']), label + ': label key missing in de/en: ' + entry['labelKey'])
        check((QS / entry['icon']).is_file(), label + ': icon missing: ' + entry['icon'])
        check(entry.get('requires', 'winmode') == 'winmode', label + ': unknown "requires"')
        if 'initialTab' in entry:
            check(entry['page'] in tabs and 0 <= entry['initialTab'] < tabs[entry['page']], label + ': initialTab out of range')
            tab_seen.add((entry['page'], entry['initialTab']))
        reachable.add(entry['page'])
for page in classic_pages:
    check(page in reachable, 'classic page %s is an orphan: no grouped entry opens it' % page)
for page, count in tabs.items():
    check(page in classic_pages, 'tabs: unknown page ' + page)
    for tab in range(count):
        check((page, tab) in tab_seen, 'tab %d of %s has no grouped entry' % (tab, page))
# the first entry of a tabbed page without tab must not hide another tab: a jump to the page lands on tab 0 or a plain entry
for page in tabs:
    check(any(e['page'] == page and e.get('initialTab', 0) == 0 for g in data['grouped'] for e in g['entries']),
          'tabbed page %s needs an entry for its first tab (jumps by page id land there)' % page)

# --- wrapper pages ----------------------------------------------------------------------------------------------------
for page, wrapper in wrappers.items():
    check(page.startswith('nav_') and page == 'nav_' + wrapper['kind'], 'wrapper id must be nav_<kind>: ' + page)
    check(wrapper['classic'] in classic_pages, 'wrapper %s: classic fallback page unknown' % page)
    check('page.kind === "%s"' % wrapper['kind'] in pages_source, 'NavPages.qml has no page for kind ' + wrapper['kind'])
    check(has_key(de, 'header.' + page) and has_key(en, 'header.' + page), 'header key missing in de/en: header.' + page)
    check(page in {e['page'] for g in data['grouped'] for e in g['entries']}, 'wrapper %s is used by no entry' % page)
for kind in re.findall(r'page\.kind === "(\w+)"', pages_source):
    check('nav_' + kind in wrappers, 'NavPages.qml kind %s is missing in the model' % kind)

# --- i18n of the layout switch ---------------------------------------------------------------------------------------
for key in ('layout.title', 'layout.desc', 'layout.classic', 'layout.grouped', 'layout.override', 'layout.keepTitle', 'layout.keep',
            'layout.revert', 'layout.countdown', 'navpages.panelsHint', 'navpages.gamingHint', 'navpages.openKernel'):
    check(has_key(de, key) and has_key(en, key), 'i18n key missing in de/en: ' + key)

# --- wiring: grouped is the default, persisted, listed in qmldir, search carries tabs -------------------------------
check('property string settingsLayout: "grouped"' in settings, 'settingsLayout must default to grouped')
check('key === "settingsLayout"' in settings and '"settingsLayout=" +' in settings, 'settingsLayout must be loaded and saved with the other settings')
check('settings-layout-override' in settings, 'Settings.qml must honour the settings-layout-override file')
check('[settings-nav]' in settings, 'Settings.qml must log fallbacks with [settings-nav]')
qmldir = (QS / 'settings/qmldir').read_text()
for name in ('NavModel', 'NavPages', 'SettingsLayoutCard'):
    check(re.search(r'^%s \d' % name, qmldir, re.M) is not None, name + ' is not listed in settings/qmldir')
index = (QS / 'settings/SearchIndex.js').read_text()
index_pages = json.loads(index[index.index('var PAGES = ') + len('var PAGES = '):])
check({p['page'] for p in index_pages} <= set(classic_pages), 'SearchIndex.js names a page that is not a classic page')
for entry in index_pages:
    for name, tab in entry.get('tabs', {}).items():
        check(entry['page'] in tabs and 0 <= tab < tabs[entry['page']], 'SearchIndex.js: bad tab for %s' % name)
check('!/docs/SETTINGS-LAYOUT.md' in (ROOT / '.gitignore').read_text(), '.gitignore must whitelist docs/SETTINGS-LAYOUT.md')
check((ROOT / 'docs/SETTINGS-LAYOUT.md').is_file(), 'docs/SETTINGS-LAYOUT.md missing')

if failures:
    sys.exit('FAIL:\n  ' + '\n  '.join(failures))
print('PASS: Settings nav model is consistent (%d classic entries, %d grouped entries in %d groups)'
      % (len(classic), len(entry_ids), len(group_ids)))
