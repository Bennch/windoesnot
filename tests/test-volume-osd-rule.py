#!/usr/bin/env python3
"""The volume OSD is a small pill inside a larger transparent window (10 px margin). The window must have no blur, no border and no
rounding of its own, otherwise the compositor draws a visible frosted box with a border around the pill (regression of the glass work,
which removed no_blur from every popup rule)."""
import re
from pathlib import Path

reference = (Path(__file__).resolve().parents[1] / 'desktop/config/hypr/lua/reference.lua').read_text()
match = re.search(r'\{\["match"\]=\{\["title"\]="\^\(quickshell-volume-osd\)\$"\}.*?\}(?=,\{\["match"\])', reference)
assert match, 'volume OSD rule missing'
rule = match.group(0)
for needed in ('["no_blur"]=true', '["border_size"]=0', '["rounding"]=0', '["decorate"]=false', '["no_shadow"]=true'):
    assert needed in rule, f'volume OSD rule lacks {needed}'
print('PASS: volume OSD window has no blur, border or rounding of its own')
