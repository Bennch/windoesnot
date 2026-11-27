#!/usr/bin/env python3
"""Offline controller inventory, action and QML loading checks."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
WIDGETS = ROOT / 'desktop/config/quickshell/default/widgets'

def load(name):
    spec = importlib.util.spec_from_file_location(name, WIDGETS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

actions = load('controller_actions')
inventory = load('controller_inventory')

with tempfile.TemporaryDirectory(prefix='wdn-controller-') as temp:
    base = Path(temp)
    tree = base / 'sys/class/input'
    tree.mkdir(parents=True)
    assert inventory.list_controllers(tree) == [], 'paired but disconnected: no js node'
    pad = tree / 'js0/device'
    (pad / 'id').mkdir(parents=True)
    (pad / 'name').write_text('Kernel pad\n')
    (pad / 'id/bustype').write_text('0003\n')
    (pad / 'product').write_text('USB Gamepad\n')
    (pad / 'manufacturer').write_text('Acme\n')
    (pad / 'power_supply/BAT0').mkdir(parents=True)
    (pad / 'power_supply/BAT0/capacity').write_text('87\n')
    with mock.patch.object(inventory, 'supports_rumble', return_value=False):
        devices = inventory.list_controllers(tree)
    assert devices == [{'name': 'Acme USB Gamepad', 'node': '/dev/input/js0',
                        'transport': 'usb', 'rumble': False, 'battery': 87}], devices
    (tree / 'js1/device').mkdir(parents=True)
    assert len(inventory.list_controllers(tree)) == 1, 'hot-unplug/missing name tolerated'
    shutil.rmtree(tree / 'js0')
    assert inventory.list_controllers(tree) == [], 'hot unplug removes icon'

    for bad in ('js0', '/dev/input/event0', '/tmp/js0', '/dev/input/js0/../js1', '/dev/input/jsx'):
        try:
            actions.js_name(bad)
            raise AssertionError('accepted ' + bad)
        except ValueError:
            pass
    assert actions.js_name('/dev/input/js12') == 'js12'
    assert actions.main(['controller_actions.py', 'rumble']) == 2
    assert actions.main(['controller_actions.py', 'invalid', '/dev/input/js0']) == 2
    assert actions.main(['controller_actions.py', 'disconnect', '/tmp/js0']) == 2
    assert actions.main(['controller_actions.py', 'rumble', '/dev/input/js0']) == 3

    (pad / 'id').mkdir(parents=True)
    (pad / 'uniq').write_text('aa:bb:cc:dd:ee:ff\n')
    stub = base / 'bluetoothctl'
    log = base / 'calls'
    stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "' + str(log) + '"\n')
    stub.chmod(0o755)
    with mock.patch.dict(os.environ, {'WINDOESNOT_BLUETOOTHCTL': str(stub)}):
        # Keep the production sysfs path out of this host-only test.
        original = actions.disconnect
        def fixture_disconnect(node):
            with mock.patch.object(actions, 'Path', side_effect=lambda p: tree if p == '/sys/class/input' else Path(p)):
                return original(node)
        assert fixture_disconnect('/dev/input/js0') == 0
    assert log.read_text().strip() == 'disconnect AA:BB:CC:DD:EE:FF'
    (pad / 'uniq').write_text('invalid\n')
    with mock.patch.object(actions, 'Path', side_effect=lambda p: tree if p == '/sys/class/input' else Path(p)):
        assert actions.disconnect('/dev/input/js0') == 3
    assert log.read_text().count('disconnect') == 1

# Quickshell loads the panel offscreen; a missing optional runtime is an explicit skip.
if shutil.which('quickshell'):
    with tempfile.TemporaryDirectory(prefix='wdn-controller-qml-') as temp:
        base = Path(temp)
        profile = base / 'profile'
        (profile / 'widgets').mkdir(parents=True)
        shutil.copytree(ROOT / 'desktop/config/quickshell/default/i18n', profile / 'i18n')
        shutil.copytree(ROOT / 'desktop/config/quickshell/default/img', profile / 'img')
        for name in ('ControllerPanel.qml', 'ProjectIcon.qml', 'qmldir'):
            shutil.copy2(WIDGETS / name, profile / 'widgets' / name)
        (profile / 'shell.qml').write_text('''import QtQuick
import QtQuick.Window
import Quickshell
ShellRoot {
 Window {
  visible: true; width: 320; height: 340
  Loader { id: panel; anchors.fill: parent; source: "widgets/ControllerPanel.qml"
    onLoaded: { item.controllers = [{name:"Pro Controller",node:"/dev/input/js0",transport:"bluetooth",rumble:false,battery:null}] }
  }
  Timer { interval: 500; running: true; repeat: false; onTriggered: {
    if (!panel.item || panel.item.controllers.length !== 1) console.error("CONTROLLER_UI_FAIL")
    else console.log("CONTROLLER_UI_PASS")
    Qt.quit()
  } }
 }
}''')
        runtime = base / 'run'; runtime.mkdir(mode=0o700)
        env = dict(os.environ, HOME=str(base), XDG_CONFIG_HOME=str(base / 'config'),
                   XDG_CACHE_HOME=str(base / 'cache'), XDG_RUNTIME_DIR=str(runtime),
                   QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software',
                   QT_QPA_PLATFORMTHEME='basic', DISPLAY='', WAYLAND_DISPLAY='', DBUS_SESSION_BUS_ADDRESS='')
        result = subprocess.run(['quickshell', '--no-color', '-p', str(profile / 'shell.qml')],
                                env=env, capture_output=True, text=True, timeout=20)
        output = result.stdout + result.stderr
        assert 'CONTROLLER_UI_PASS' in output, output[-3000:]
        for error in ('ReferenceError', 'TypeError', 'Binding loop', 'Cannot assign', 'CONTROLLER_UI_FAIL'):
            assert error not in output, output[-3000:]
else:
    print('SKIP: quickshell unavailable; QML smoke load')
print('PASS: controller inventory, actions and QML smoke')
