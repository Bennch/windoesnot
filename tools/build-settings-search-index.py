#!/usr/bin/env python3
"""Generate settings/SearchIndex.js: which i18n keys and fixed texts appear on
which Settings page. Run after adding or moving settings; --check verifies it."""
import argparse
import json
from pathlib import Path
import re
import sys

QS = Path(__file__).resolve().parent.parent / 'desktop/config/quickshell/default'
OUT = QS / 'settings/SearchIndex.js'
# Page -> files that render it (see the Loaders in Settings.qml and nested pages).
PAGES = {
    'desktop': ['DesktopCategory'],
    'monitors': ['MonitorsCategory', 'MonitorProfiles'],
    'background': ['BackgroundCategory'],
    'appearance': ['AppearanceCategory', 'ColorsCategory', 'StartOrbSettings'],
    'alignment': ['AlignmentCategory'],
    'input': ['InputCategory', 'PrinterCategory'],
    'accessibility': ['AccessibilityCategory'],
    'power': ['PowerCategory', 'BatteryAlertsCard', 'HibernateCard'],
    'apps': ['AppsCategory', 'ShellSettings', 'VmClipboardSettings'],
    'maintenance': ['SystemCategory', 'AccountCategory', 'MaintenanceCategory', 'KernelCategory'],
    'backups': ['BackupsCategory'],
    'security': ['SecurityCenterCategory'],
    'updates': ['UpdateCategory'],
    'info': ['InfoCategory', 'AboutCategory', 'HelpCategory'],
}
# Cards that sit inside the pages above (own files, same page).
PAGES['input'] += ['RtcCard', 'TimezoneDetectCard']
PAGES['maintenance'] += ['HybridGpuCard']
PAGES['info'] += ['ConnectivityCard']
# More files that render inside the pages above (found by docs/SETTINGS-MAP.md; they were missing from the search).
PAGES['appearance'] += ['ThemePresets']
PAGES['alignment'] += ['NotificationSettings']
PAGES['apps'] += ['FileManagerSettings', 'FlatpakPermissions', 'SharedFolders', 'CustomWebApp']
PAGES['maintenance'] += ['DiagnoseCategory', 'ExportSystem']
PAGES['backups'] += ['FileBackupCard']
PAGES['backups'] += ['BootFallbackCard']
# Shared section/row building blocks (docs/SETTINGS-LAYOUT.md); they hold no texts of their own, listed so words added to them stay searchable.
PAGES['power'] += ['SettingsSection', 'SettingsRow', 'SettingsNote']
PAGES['appearance'] += ['SettingsSectionHeader']
# Tabbed pages: which tab renders a file. The grouped Settings layout (docs/SETTINGS-LAYOUT.md) opens a hit on the entry of
# its tab. Additive: entries get an optional "tabs" map (key or text -> tab number); without it a hit has no tab.
TABS = {'maintenance': {'AccountCategory': 0, 'ExportSystem': 0, 'MaintenanceCategory': 1, 'KernelCategory': 2, 'HybridGpuCard': 2, 'DiagnoseCategory': 3}}
EXTRA_TABS = {'maintenance': {'diagnose.open.network': 3, 'diagnose.open.bluetooth': 3, 'diagnose.open.audio': 3}}
# Settings that live in a panel opened from a page: found under that page.
EXTRA_KEYS = {'power': ['power.brightness', 'power.nightLight'],
              'security': ['security.title'] + ['security.item.' + n for n in ('firewall', 'updates', 'backups', 'restore_points', 'encryption', 'secure_boot', 'screen_lock', 'password', 'fingerprint', 'dns', 'hardening')],
              # NotificationSettings builds its keys as "notifySettings." + name, which the scan cannot see.
              'alignment': ['notifySettings.title', 'notifySettings.popups', 'notifySettings.position'],
              # Tools that the Diagnose tab opens (network, Bluetooth and sound live in the taskbar panels, not in Settings).
              'maintenance': ['diagnose.open.network', 'diagnose.open.bluetooth', 'diagnose.open.audio']}
# Extra search words for settings people name differently than the label does.
SYNONYMS = {'power.nightLight': 'nachtlicht nachtmodus blaulicht night light blue light', 'power.brightness': 'dimmen heller dunkler dim', 'background.sddmThemeTitle': 'login sddm anmeldung lockscreen', 'apps.shellTitle': 'bash fish zsh terminal', 'apps.vmClipboardTitle': 'vm vmware qemu spice virtualbox clipboard copy paste kopieren einfügen zwischenablage virtuelle maschine', 'kernel.kernels': 'linux arch cachyos lto mainline kernel update aktualisieren', 'kernel.eac': 'anticheat anti-cheat easy anti cheat secure boot tpm iommu fortnite epic spiele games gaming',
            # Aliases added after the search audit (docs/SETTINGS-MAP.md): words people type that no label contains.
            'notifySettings.title': 'benachrichtigung benachrichtigungen meldungen notification notifications nicht stören do not disturb dnd popups',
            'notifySettings.popups': 'nicht stören do not disturb dnd stumm',
            'power.battery': 'batterie energiesparen stromsparen laufzeit akkulaufzeit battery saver',
            'power.idle.title': 'sperrbildschirm bildschirmsperre lock screen sperren automatisch sperren',
            'power.idle.lock': 'sperrbildschirm bildschirmsperre lock screen',
            'security.item.dns': 'dns verschlüsselt encrypted dns dot doh nameserver',
            'security.item.hardening': 'hardening härtung haerten sysctl schutzstufe',
            'security.item.fingerprint': 'fingerabdruck fingerprint finger sensor fprintd',
            'security.item.screen_lock': 'sperrbildschirm lock screen bildschirm sperren',
            'monitors.resolution': 'bildschirm display auflösung hertz bildwiederholrate refresh rate',
            'appearance.mode': 'dunkelmodus dark mode darkmode hell dunkel light theme',
            'apps.defaultApps': 'standard-apps standardapps standardprogramme default apps programme öffnen mit',
            'maintenance.printers': 'scanner drucker printer cups',
            'diagnose.open.network': 'netzwerk network wlan wifi wi-fi internet vpn hotspot flugmodus airplane mode proxy lan ethernet',
            'diagnose.open.bluetooth': 'bluetooth kopfhörer headset funk maus pairing',
            'diagnose.open.audio': 'ton sound lautstärke volume audio lautsprecher mikrofon',
            'hwcheck.disks': 'festplatte ssd hdd speicher laufwerk disk storage',
            'input.systemLanguage': 'sprache language locale region'}
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--check', action='store_true', help='fail if SearchIndex.js is out of date')
args = parser.parse_args()

known = set(re.findall(r'^\s*"([^"]+)"\s*:', (QS / 'i18n/de.js').read_text(), re.M))
# Status and result messages are not settings; leave them out of the search.
noise = re.compile(r'(Saved|Error|Failed|Loading|Done|Working|Busy|Result|Toast|Progress|Confirm|Unavailable|Unknown)$|^(state|systemTools\.)', re.I)
key_re = re.compile(r'["\']([A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z0-9_]+)+)["\']')
lit_re = re.compile(r'\b(?:text|title|label|description)\s*:\s*"([^"\\]{3,120})"')
entries = []
for page, files in PAGES.items():
    keys, texts, tabs = [], [], {}
    for name in files:
        tab = TABS.get(page, {}).get(name)
        source = (QS / 'settings' / (name + '.qml')).read_text()
        for key in key_re.findall(source):
            if key in known and key not in keys and not key.startswith(('nav.', 'header.', 'common.')) and not noise.search(key.split('.',1)[1] if '.' in key else key) and not key.startswith('systemTools.'):
                keys.append(key)
                if tab is not None:
                    tabs[key] = tab
        for text in lit_re.findall(source):
            if text in known:
                if text not in keys:
                    keys.append(text)
                    if tab is not None:
                        tabs[text] = tab
            elif re.search(r'[A-Za-zÄÖÜäöü]{3}', text) and not re.search(r'["#{}$\\/]|^img', text) and text not in texts:
                texts.append(text)
                if tab is not None:
                    tabs[text] = tab
    keys += [k for k in EXTRA_KEYS.get(page, []) if k in known and k not in keys]
    tabs.update({k: t for k, t in EXTRA_TABS.get(page, {}).items() if k in keys and k not in tabs})
    entry = {'page': page, 'keys': keys, 'texts': texts, 'extra': {k: SYNONYMS[k] for k in keys if k in SYNONYMS}}
    if tabs:
        entry['tabs'] = tabs
    entries.append(entry)
body = '// Generated by tools/build-settings-search-index.py; do not edit.\n.pragma library\nvar PAGES = ' + json.dumps(entries, ensure_ascii=False, indent=1) + '\n'
if args.check:
    sys.exit(0 if OUT.exists() and OUT.read_text() == body else 'settings/SearchIndex.js is out of date')
OUT.write_text(body)
print(OUT, sum(len(e['keys']) + len(e['texts']) for e in entries), 'entries')
for e in entries:
    print(' %-12s %3d keys %2d texts' % (e['page'], len(e['keys']), len(e['texts'])))
