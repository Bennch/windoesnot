#!/usr/bin/env python3
"""NVIDIA hint on the Updates page: shown while an update is pending, an NVIDIA driver is installed and cachyos-drm-awaiter is not (existing
installations that get CachyOS' November change); a fresh installation does not need it. Texts exist in German and English."""
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'desktop/config/quickshell/default'
page = (root / 'settings/UpdateCategory.qml').read_text()
assert 'readonly property bool chwdHint: !!installedWdn["nvidia-utils"] && !installedWdn["cachyos-drm-awaiter"]' in page
assert 'visible: updateCount > 0 && chwdHint' in page
assert '.concat(updatesPage.driverProbeNames)' in page and 'readonly property var driverProbeNames: ["nvidia-utils", "cachyos-drm-awaiter"]' in page
for lang, needle in (('de', 'sudo chwd -a -f'), ('en', 'sudo chwd -a -f')):
    text = (root / f'i18n/{lang}.js').read_text()
    match = re.search(r'"updates\.chwdHint": "([^"]+)"', text)
    assert match and needle in match.group(1), lang
print('PASS: the Updates page shows the NVIDIA hint only where it applies, in German and English')
