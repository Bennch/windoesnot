#!/usr/bin/env python3
"""Every module in desktop/lib/windoesnot that a bin script or the shell imports is installed by the PKGBUILD (it lists them one by one:
browser_theme.py and accounts.py were missing once, so their commands would have failed in the image)."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
pkgbuild = (ROOT / 'packaging/PKGBUILD.in').read_text()
BUILD_ONLY = {'boot_language.py'}             # used while the profile is generated, not on the installed system
missing = []
for module in sorted((ROOT / 'desktop/lib/windoesnot').glob('*.py')):
    if module.name in BUILD_ONLY:
        continue
    if module.name not in pkgbuild:
        missing.append(module.name)
assert not missing, 'not installed by packaging/PKGBUILD.in: ' + ', '.join(missing)
# the bin scripts look for their module in /usr/lib/windoesnot first: every module they import must be installed there
for script in sorted((ROOT / 'desktop/bin').iterdir()):
    if not script.is_file():
        continue
    text = script.read_text(errors='replace')
    if "/usr/lib/windoesnot" not in text:
        continue
    for name in re.findall(r"\(LIB / '([\w.-]+\.py)'\)", text):
        assert name in pkgbuild, (script.name, name)
print('PASS: all lib modules are installed by the package')
