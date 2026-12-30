#!/usr/bin/env python3
"""Laptop function keys: bindings (no duplicates, executables exist), keyboard backlight and touchpad logic, OSD wiring."""
import importlib.util
import json
from pathlib import Path
import re
import stat
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop/config/hypr/lua/bin'))
spec = importlib.util.spec_from_file_location('fnkeys', ROOT / 'desktop/lib/windoesnot/fnkeys.py')
fk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fk)
from hypr_bridge import lua  # noqa: E402

LUA = ROOT / 'desktop/config/hypr/lua'
QML = ROOT / 'desktop/config/quickshell/default'
NEW_KEYS = {'XF86KbdBrightnessUp', 'XF86KbdBrightnessDown', 'XF86KbdLightOnOff', 'XF86TouchpadToggle', 'XF86TouchpadOn',
            'XF86TouchpadOff', 'XF86Display', 'SUPER + SHIFT + P', 'XF86Sleep', 'XF86ScreenSaver', 'XF86Calculator'}
# keysyms that exist in xkbcommon (xkbcommon-keysyms.h); an unknown name would be a config error and roll back Settings changes
KNOWN_KEYSYMS = {'XF86KbdBrightnessUp', 'XF86KbdBrightnessDown', 'XF86KbdLightOnOff', 'XF86TouchpadToggle', 'XF86TouchpadOn',
                 'XF86TouchpadOff', 'XF86Display', 'XF86Sleep', 'XF86ScreenSaver', 'XF86Calculator'}


def bindings():
    entries = []
    for path in LUA.glob('*.lua'):
        for line in path.read_text().splitlines():
            match = re.match(r'^\s*hl\.bind\("([^"]+)",\s*hl\.dsp\.(\w+(?:\.\w+)*)\((.*)\),\s*(\{.*\})\)', line)
            if match:
                entries.append((path.name, match.group(1), match.group(2), match.group(3), match.group(4)))
    return entries


class Result:
    def __init__(self, code=0, out='ok'):
        self.returncode, self.stdout, self.stderr = code, out, ''


class Bindings(unittest.TestCase):
    def test_new_binds_present_and_unique(self):
        entries = bindings()
        chords = [(e[1].upper()) for e in entries]
        self.assertEqual(len(chords), len(set(chords)), 'duplicate chord')
        found = {e[1] for e in entries}
        self.assertTrue(NEW_KEYS <= found, NEW_KEYS - found)
        self.assertTrue(KNOWN_KEYSYMS <= NEW_KEYS)

    def test_existing_binds_unchanged(self):
        text = (LUA / 'bindings.lua').read_text()
        self.assertIn('hl.bind("SUPER + P", hl.dsp.exec_cmd("hyprpicker -a -f hex"), {}) -- legacy:284', text)
        self.assertIn('hl.bind("XF86MonBrightnessUp", hl.dsp.exec_cmd("brightnessctl -e4 -n2 set 5%+"), {["repeating"]=true,["locked"]=true}) -- legacy:347', text)
        self.assertEqual([e for e in bindings() if e[1].upper() == 'SUPER + P'][0][3], '"hyprpicker -a -f hex"')

    def test_referenced_executables_exist(self):
        for _, key, action, argument, options in bindings():
            if key not in NEW_KEYS or action != 'exec_cmd':
                continue
            command = argument.strip('"').split()[0]
            if command.startswith('windoesnot-'):
                path = ROOT / 'desktop/bin' / command
                self.assertTrue(path.is_file() and path.stat().st_mode & stat.S_IXUSR, command)
            elif command.startswith('~/.config/quickshell/default/'):
                self.assertTrue((ROOT / 'desktop/config/quickshell/default' / command.split('default/', 1)[1]).is_file(), command)
            else:
                self.assertIn(command, ('systemctl', 'gnome-calculator'))

    def test_lock_keys_use_the_super_l_script_and_sleep_suspends(self):
        by = {e[1]: e for e in bindings()}
        self.assertEqual(by['XF86ScreenSaver'][3], by['SUPER + L'][3])
        self.assertEqual(by['XF86Sleep'][3], '"systemctl suspend"')
        self.assertNotIn('XF86Eject', by)
        self.assertNotIn('XF86RFKill', by)  # airplane mode belongs to the network work

    def test_function_keys_work_on_the_lock_screen_where_they_should(self):
        by = {e[1]: e for e in bindings()}
        for key in ('XF86KbdBrightnessUp', 'XF86KbdBrightnessDown', 'XF86TouchpadToggle', 'XF86Sleep'):
            self.assertIn('["locked"]=true', by[key][4], key)
        self.assertNotIn('locked', by['XF86Display'][4])


class KeyboardBacklight(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(fk.parse_info('tpacpi::kbd_backlight,leds,1,50%,2\n'), (1, 2))
        for bad in ('', 'x', 'a,b,c,d,0', 'a,b,x,d,3'):
            with self.assertRaises(fk.FnKeyError):
                fk.parse_info(bad)

    def test_targets(self):
        self.assertEqual([fk.kbd_target('up', c, 3) for c in range(4)], [1, 2, 3, 3])
        self.assertEqual([fk.kbd_target('down', c, 3) for c in range(4)], [0, 0, 1, 2])
        self.assertEqual(fk.kbd_target('toggle', 2, 3), 0)
        self.assertEqual(fk.kbd_target('toggle', 0, 3, saved=2), 2)
        self.assertEqual(fk.kbd_target('toggle', 0, 3), 3)
        self.assertEqual(fk.kbd_target('toggle', 0, 3, saved=9), 3)
        with self.assertRaises(fk.FnKeyError):
            fk.kbd_target('sideways', 0, 3)

    def test_argv_has_no_shell_and_the_device_pattern(self):
        self.assertEqual(fk.brightnessctl_argv('set', '2'), ['brightnessctl', '--device=*::kbd_backlight', 'set', '2'])
        self.assertEqual(fk.percent(1, 3), 33)
        self.assertEqual(fk.percent(3, 3), 100)

    def run_action(self, action, current, maximum, state_file):
        calls = []

        def runner(argv):
            calls.append(argv)
            if argv[-1] == 'info':
                return Result(0, f'x::kbd_backlight,leds,{current},0%,{maximum}\n')
            return Result()
        return fk.keyboard_backlight(action, runner, state_file), calls

    def test_up_down_toggle_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / 'kbd'
            result, calls = self.run_action('up', 1, 3, state)
            self.assertEqual(result, ('kbd', 67))
            self.assertEqual(calls[-1], ['brightnessctl', '--device=*::kbd_backlight', 'set', '2'])
            result, calls = self.run_action('up', 3, 3, state)  # at the top: nothing to set, OSD still shows
            self.assertEqual((result, len(calls)), (('kbd', 100), 1))
            result, calls = self.run_action('toggle', 2, 3, state)
            self.assertEqual((result, state.read_text()), (('kbd', 0), '2'))
            result, calls = self.run_action('toggle', 0, 3, state)
            self.assertEqual(result, ('kbd', 67))

    def test_no_device(self):
        with self.assertRaises(fk.FnKeyError):
            fk.keyboard_backlight('up', lambda argv: Result(1, ''), Path('/nonexistent/x'))


class Touchpad(unittest.TestCase):
    DEVICES = {'mice': [{'name': 'logitech-usb-receiver'}, {'name': 'syna2b66:00-06cb:cef1-touchpad'}, {'name': 'Apple Magic Trackpad'},
                        {'name': 'syna2b66:00-06cb:cef1-touchpad'}, {'name': 'bad"name touchpad'}]}

    def test_names(self):
        self.assertEqual(fk.touchpad_names(self.DEVICES), ['syna2b66:00-06cb:cef1-touchpad', 'Apple Magic Trackpad'])
        self.assertEqual(fk.touchpad_names({}), [])
        self.assertEqual(fk.touchpad_names(None), [])

    def test_eval_payload(self):
        self.assertEqual(fk.touchpad_eval('x-touchpad', False, lua), 'hl.device({["name"]="x-touchpad",["enabled"]=false}); return true')
        with self.assertRaises(fk.FnKeyError):
            fk.touchpad_eval('a"); os.exit() --', True, lua)

    def test_targets(self):
        self.assertEqual([fk.touchpad_target('toggle', True), fk.touchpad_target('toggle', False)], [False, True])
        self.assertEqual([fk.touchpad_target('on', False), fk.touchpad_target('off', True)], [True, False])
        with self.assertRaises(fk.FnKeyError):
            fk.touchpad_target('x', True)

    def test_toggle_via_hyprctl(self):
        sent = []

        def runner(argv):
            if argv[1:] == ['-j', 'devices']:
                return Result(0, json.dumps(self.DEVICES))
            sent.append(argv)
            return Result()
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / 'tp'
            self.assertEqual(fk.touchpad('toggle', lua, runner, state), ('touchpad-off', 0))
            self.assertEqual(state.read_text(), 'off')
            self.assertEqual(len(sent), 2)
            self.assertTrue(all(argv[:2] == ['/usr/bin/hyprctl', 'eval'] and '["enabled"]=false' in argv[2] for argv in sent))
            self.assertEqual(fk.touchpad('toggle', lua, runner, state), ('touchpad-on', 100))
            self.assertEqual(fk.touchpad('on', lua, runner, state), ('touchpad-on', 100))

    def test_no_touchpad_is_an_error(self):
        with self.assertRaises(fk.FnKeyError):
            fk.touchpad('toggle', lua, lambda argv: Result(0, '{"mice": []}'), Path('/nonexistent/x'))


class Osd(unittest.TestCase):
    def test_argv(self):
        self.assertEqual(fk.osd_argv('kbd', 50), ['/usr/bin/qs', '-c', 'default', 'ipc', 'call', 'windoesnot-osd', 'show', 'kbd', '50'])
        for bad in (('volume', 5), ('kbd', -1), ('kbd', 101), ('kbd', '5')):
            with self.assertRaises(fk.FnKeyError):
                fk.osd_argv(*bad)

    def test_show_osd_never_raises(self):
        def broken(argv):
            raise OSError('no qs')
        fk.show_osd('kbd', 10, broken)

    def test_qml_side(self):
        osd = (QML / 'Osd.qml').read_text()
        self.assertIn('target: "windoesnot-osd"', osd)
        self.assertIn('mask: Region { width: 0; height: 0 }', osd)  # click-through
        shell = (QML / 'shell.qml').read_text()
        self.assertIn('Osd {', shell)
        self.assertIn('DisplayModePicker {', shell)
        for lang in ('de', 'en'):
            text = (QML / f'i18n/{lang}.js').read_text()
            for key in ('keyboardBacklight', 'touchpadOn', 'touchpadOff'):
                self.assertIn(f'"osd.{key}":', text)

    def test_packaging_and_subprocess_timeouts(self):
        pkg = (ROOT / 'packaging/PKGBUILD.in').read_text()
        self.assertIn('desktop/lib/windoesnot/fnkeys.py', pkg)
        self.assertTrue((ROOT / 'desktop/bin/windoesnot-fnkey').stat().st_mode & stat.S_IXUSR)
        for path in ('desktop/lib/windoesnot/fnkeys.py', 'desktop/lib/windoesnot/display_mode.py', 'desktop/bin/windoesnot-display-mode',
                     'desktop/bin/windoesnot-fnkey'):
            text = (ROOT / path).read_text()
            for match in re.finditer(r'subprocess\.run\(', text):
                self.assertIn('timeout=', text[match.start():match.start() + 300], path)


if __name__ == '__main__':
    unittest.main()
