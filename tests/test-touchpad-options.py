#!/usr/bin/env python3
"""Touchpad options of Settings > Input: validation, defaults equal today's behaviour, state/Lua/QML agree."""
import copy
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/config/hypr/lua/bin'))
import hypr_state  # noqa: E402
import touchpad_options as tp  # noqa: E402

QML = ROOT / 'desktop/config/quickshell/default'
LUA = ROOT / 'desktop/config/hypr/lua'
BASE_INPUT = {'sensitivity': 0, 'accel_profile': 'flat', 'follow_mouse': 1, 'kb_layout': 'us', 'repeat_rate': 25,
              'repeat_delay': 600, 'numlock_by_default': True, 'natural_scroll': False, 'disable_while_typing': True,
              'tap_to_click': True}
EXTRA_DEFAULTS = {'touchpad_click_method': 'areas', 'touchpad_middle_emulation': False, 'touchpad_tap_and_drag': True,
                  'touchpad_drag_lock': False, 'touchpad_scroll_factor': 1.0, 'touchpad_speed': None}


def fresh_state():
    return {'options': {'input.sensitivity': 0}, 'rules': {}, 'monitors': [], 'buttons': []}


def apply(**extra):
    return hypr_state.update(fresh_state(), {'input': {**BASE_INPUT, **extra}})


class TouchpadOptions(unittest.TestCase):
    def test_defaults_write_nothing_new(self):
        # the Settings page always sends every value: at their defaults the state must equal what it was before this feature
        self.assertEqual(apply(**EXTRA_DEFAULTS), apply())
        self.assertNotIn('touchpad', apply(**EXTRA_DEFAULTS))
        for key in apply(**EXTRA_DEFAULTS)['options']:
            self.assertNotIn(key.rsplit('.', 1)[-1], {'clickfinger_behavior', 'middle_button_emulation', 'tap_and_drag', 'drag_lock', 'scroll_factor'})

    def test_non_default_values_and_back(self):
        state = apply(touchpad_click_method='clickfinger', touchpad_middle_emulation=True, touchpad_tap_and_drag=False,
                      touchpad_drag_lock=True, touchpad_scroll_factor=2.5, touchpad_speed=-0.35)
        options = state['options']
        self.assertIs(options['input.touchpad.clickfinger_behavior'], True)
        self.assertIs(options['input.touchpad.middle_button_emulation'], True)
        self.assertIs(options['input.touchpad.tap_and_drag'], False)
        self.assertEqual(options['input.touchpad.drag_lock'], 1)
        self.assertEqual(options['input.touchpad.scroll_factor'], 2.5)
        self.assertEqual(state['touchpad'], {'sensitivity': -0.35})
        back = hypr_state.update(state, {'input': {**BASE_INPUT, **EXTRA_DEFAULTS}})
        self.assertEqual(back, apply())

    def test_existing_payloads_without_the_new_keys_keep_working(self):
        state = apply(touchpad_scroll_factor=3.0)
        again = hypr_state.update(state, {'input': dict(BASE_INPUT)})
        self.assertEqual(again['options']['input.touchpad.scroll_factor'], 3.0)  # not mentioned -> untouched

    def test_validation(self):
        for bad in ({'touchpad_click_method': 'both'}, {'touchpad_middle_emulation': 1}, {'touchpad_tap_and_drag': 'yes'},
                    {'touchpad_drag_lock': 2}, {'touchpad_scroll_factor': 0}, {'touchpad_scroll_factor': 11},
                    {'touchpad_scroll_factor': True}, {'touchpad_scroll_factor': 'fast'}, {'touchpad_speed': 1.5},
                    {'touchpad_speed': -2}, {'touchpad_speed': True}):
            with self.assertRaises(ValueError, msg=str(bad)):
                apply(**bad)

    def test_input_is_not_mutated(self):
        original = fresh_state()
        before = copy.deepcopy(original)
        hypr_state.update(original, {'input': {**BASE_INPUT, 'touchpad_speed': 0.5}})
        self.assertEqual(original, before)

    def test_option_names_against_repo(self):
        # already used (and so proven) by the repo before this feature
        used = hypr_state.__file__
        source = Path(used).read_text()
        for known in ('input.touchpad.natural_scroll', 'input.touchpad.disable_while_typing', 'input.touchpad.tap_to_click'):
            self.assertIn(known, source)
        # the ones taken from the Hyprland wiki (cannot be verified offline); the keys must be the Lua form of the wiki names
        wiki = {'input.touchpad.clickfinger_behavior': 'input:touchpad:clickfinger_behavior',
                'input.touchpad.middle_button_emulation': 'input:touchpad:middle_button_emulation',
                'input.touchpad.tap_and_drag': 'input:touchpad:tap-and-drag',
                'input.touchpad.drag_lock': 'input:touchpad:drag_lock',
                'input.touchpad.scroll_factor': 'input:touchpad:scroll_factor'}
        self.assertEqual({v[0] for v in tp.OPTIONS.values()}, set(wiki))
        for lua_key, wiki_key in wiki.items():
            self.assertEqual(lua_key, wiki_key.replace(':', '.').replace('-', '_'))  # the rule hypr_bridge.keyword() applies

    def test_settings_qml_matches_backend(self):
        settings = (QML / 'Settings.qml').read_text()
        sent = set(re.findall(r'^\s+(touchpad_\w+):', settings, re.M))
        self.assertEqual(sent, set(tp.OPTIONS) | {'touchpad_speed'})
        defaults = {
            'touchpadClickMethod': 'areas', 'touchpadMiddleEmulation': False, 'touchpadTapAndDrag': True,
            'touchpadDragLock': False, 'touchpadScrollFactor': 1.0, 'touchpadSpeedCustom': False, 'touchpadSpeed': 0.0}
        for name, expected in defaults.items():
            match = re.search(r'property \w+ ' + name + r': ([^\s/]+)', settings)
            self.assertIsNotNone(match, name)
            raw = match.group(1)
            value = raw.strip('"') if raw.startswith('"') else (raw == 'true' if raw in ('true', 'false') else float(raw))
            self.assertEqual(value, expected, name)
        # every property is saved, loaded and applied
        for name in defaults:
            self.assertEqual(len(re.findall(r'"%s="' % name, settings)), 1, name)
            self.assertIn('key === "%s"' % name, settings)
            self.assertIn('onT' + name[1:] + 'Changed', settings)
        # the backend defaults are what Hyprland does without the option (and what the page starts with)
        self.assertEqual({k: v[1] for k, v in tp.OPTIONS.items()},
                         {'touchpad_click_method': False, 'touchpad_middle_emulation': False, 'touchpad_tap_and_drag': True,
                          'touchpad_drag_lock': 0, 'touchpad_scroll_factor': 1.0})

    def test_lua_side_is_optional_and_guarded(self):
        init = (LUA / 'init.lua').read_text()
        self.assertIn('io.open(root .. "touchpad.lua", "r")', init)  # fixtures without the file keep working
        lua = (LUA / 'touchpad.lua').read_text()
        self.assertIn('state.touchpad', lua)
        self.assertIn('/proc/bus/input/devices', lua)
        self.assertIn('if type(touchpad) ~= "table" or type(touchpad.sensitivity) ~= "number" then return end', lua)
        # the state with a touchpad speed still encodes to Lua
        encoded = hypr_state.encode(apply(touchpad_speed=0.4))
        self.assertIn('["touchpad"]={["sensitivity"]=0.4}', encoded)

    def test_page_uses_translated_labels_in_both_languages(self):
        page = (QML / 'settings/InputCategory.qml').read_text()
        keys = set(re.findall(r'Lang\.get\("(input\.[\w]+)"', page)) | set(re.findall(r'labelKey: "(input\.\w+)"', page))
        for lang in ('de', 'en'):
            text = (QML / f'i18n/{lang}.js').read_text()
            for key in keys:
                self.assertIn(f'"{key}":', text, (lang, key))


if __name__ == '__main__':
    unittest.main()
