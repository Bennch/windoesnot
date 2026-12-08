#!/usr/bin/env python3
"""Glass settings: the Hyprland state group, the shared opacity singleton and the Appearance sliders."""
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'desktop/config/quickshell/default'
sys.path.insert(0, str(ROOT / 'desktop/config/hypr/lua/bin'))
import hypr_state

state = json.loads((ROOT / 'desktop/defaults/hypr-state.json').read_text())
on = hypr_state.update(state, {'glass': {'blur': 14}})['options']
assert on['decoration.blur.enabled'] is True and on['decoration.blur.size'] == 14, on
off = hypr_state.update(state, {'glass': {'blur': 0}})['options']
assert off['decoration.blur.enabled'] is False and off['decoration.blur.size'] == 1, off
for bad in (-1, 21, 3.5, True, '5'):
    try:
        hypr_state.update(state, {'glass': {'blur': bad}})
    except ValueError:
        continue
    raise AssertionError(f'blur {bad!r} must be rejected')

assert (BASE / 'i18n/qmldir').read_text().count('singleton Glass 1.0 Glass.qml') == 1
glass = (BASE / 'i18n/Glass.qml').read_text()
assert 'property real alpha: 0.62' in glass and 'Math.min(1.0, alpha + 0.10)' in glass

# No panel keeps a hard-coded glass alpha: every dark/light panel background reads the singleton.
for path in BASE.rglob('*.qml'):
    if any(part in ('extras', 'terminalmodule', 'img') for part in path.parts):
        continue
    text = path.read_text()
    assert not re.search(r'Qt\.rgba\(0\.125, 0\.125, 0\.125, 0\.(62|9\d)\)', text), path
settings = (BASE / 'Settings.qml').read_text()
for needle in ('property int glassOpacity: 62', 'property int glassBlur: 10', '"glassOpacity=" + glassOpacity', '"glassBlur=" + glassBlur',
               'key === "glassOpacity"', 'key === "glassBlur"', 'property bool glassAdaptive: true', '"glassAdaptive="', 'key === "glassAdaptive"', 'UiI.Glass.adaptive =', 'requestHyprState("glass"', 'UiI.Glass.alpha ='):
    assert needle in settings, needle
page = (BASE / 'settings/AppearanceCategory.qml').read_text()
assert 'glassOpacitySlider' in page and 'glassBlurSlider' in page and 'settingsMenu.glassAdaptive = !settingsMenu.glassAdaptive' in page
for lang in ('de', 'en'):
    table = (BASE / f'i18n/{lang}.js').read_text()
    for key in ('appearance.glassOpacity', 'appearance.glassBlur', 'appearance.glassBlurOff', 'appearance.glassAdaptive', 'appearance.glassAdaptiveDesc'):
        assert f'"{key}"' in table, (lang, key)
print('PASS: glass settings (blur state group, shared opacity, sliders, persistence, translations)')
