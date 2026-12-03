#!/usr/bin/env python3
"""Offline controller inventory, action and QML loading checks."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import struct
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
    (pad / 'event24').mkdir()
    virtual = base / 'devices/virtual/input/input35/js1'
    (virtual / 'device/id').mkdir(parents=True)
    (virtual / 'device/name').write_text('DSTX Virtual Xpad #1\n')
    (virtual / 'device/id/bustype').write_text('0003\n')
    (virtual / 'device/event21').mkdir()
    (tree / 'js1').symlink_to(virtual, target_is_directory=True)
    assert actions.is_physical('/dev/input/js0', tree)
    assert not actions.is_physical('/dev/input/js1', tree)
    assert actions.event_node('/dev/input/js0', tree) == '/dev/input/event24'
    with mock.patch.object(actions.os, 'open') as opened:
        assert not actions.supports_rumble('/dev/input/js1', tree)
        opened.assert_not_called()
    with mock.patch.object(inventory, 'supports_rumble', return_value=False):
        devices = inventory.list_controllers(tree)
    assert devices == [{'name': 'Acme USB Gamepad', 'node': '/dev/input/js0',
                        'transport': 'usb', 'rumble': False, 'battery': 87}], devices
    (tree / 'js2/device').mkdir(parents=True)
    assert len(inventory.list_controllers(tree)) == 1, 'hot-unplug/missing name tolerated'
    shutil.rmtree(tree / 'js0')
    assert inventory.list_controllers(tree) == [], 'virtual pad remains, but tray inventory is empty'
    assert (tree / 'js1').exists(), 'virtual pad persists after physical unplug'

    # Stub the event device: verify bounded replay and stop + erase in finally.
    calls = []
    def fake_ioctl(fd, request, arg):
        calls.append(('ioctl', request))
        if request == actions.EVIOCSFF:
            assert struct.unpack_from('=H', arg, 10)[0] == 400
            struct.pack_into('=h', arg, 2, 7)
    def fake_write(fd, data):
        value = struct.unpack('@llHHi', data)[-1]
        calls.append(('write', value))
        return len(data)
    with mock.patch.object(actions, 'event_node', return_value='/dev/input/event24'), \
         mock.patch.object(actions, 'supports_rumble', return_value=True), \
         mock.patch.object(actions.os, 'open', return_value=42), \
         mock.patch.object(actions.os, 'write', side_effect=fake_write), \
         mock.patch.object(actions.os, 'close') as closed, \
         mock.patch.object(actions.fcntl, 'ioctl', side_effect=fake_ioctl), \
         mock.patch.object(actions.time, 'sleep') as slept:
        assert actions.rumble('/dev/input/js0') == 0
        slept.assert_called_once_with(0.4)
        closed.assert_called_once_with(42)
    assert calls == [('ioctl', actions.EVIOCSFF), ('write', 1),
                     ('write', 0), ('ioctl', actions.EVIOCRMFF)], calls
    calls.clear()
    with mock.patch.object(actions, 'event_node', return_value='/dev/input/event24'), \
         mock.patch.object(actions, 'supports_rumble', return_value=True), \
         mock.patch.object(actions.os, 'open', return_value=42), \
         mock.patch.object(actions.os, 'write', side_effect=OSError('device gone')), \
         mock.patch.object(actions.os, 'close'), \
         mock.patch.object(actions.fcntl, 'ioctl', side_effect=fake_ioctl), \
         mock.patch.object(actions.time, 'sleep'):
        assert actions.rumble('/dev/input/js0') == 4
    assert calls == [('ioctl', actions.EVIOCSFF), ('ioctl', actions.EVIOCRMFF)], calls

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
  visible: true; width: 320; height: 370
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
