#!/usr/bin/env python3
"""Small actions for generic controllers: rumble test and Bluetooth disconnect.

Usage: controller_actions.py rumble|disconnect /dev/input/jsN
Exit status: 0 ok, 2 bad request, 3 not supported, 4 failed.
"""
import fcntl
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

EV_FF, FF_RUMBLE = 0x15, 0x50
FF_EFFECT = struct.Struct('=HhHHHHH')  # type id dir trigger(2) replay(2); union at offset 16
EVIOCSFF = (1 << 30) | (48 << 16) | (ord('E') << 8) | 0x80
EVIOCRMFF = (1 << 30) | (4 << 16) | (ord('E') << 8) | 0x81
EVIOCGBIT_FF = (2 << 30) | (16 << 16) | (ord('E') << 8) | (0x20 + EV_FF)


def js_name(node):
    if not isinstance(node, str) or not re.fullmatch(r'/dev/input/js[0-9]+', node):
        raise ValueError('not a joystick node')
    name = os.path.basename(node)
    if not re.fullmatch(r'js[0-9]+', name):
        raise ValueError('not a joystick node')
    return name


def event_node(node, sys_class_input=Path('/sys/class/input')):
    base = Path(sys_class_input) / js_name(node) / 'device'
    for entry in sorted(base.glob('event*')):
        if entry.is_dir():
            return '/dev/input/' + entry.name
    return None


def is_physical(node, sys_class_input=Path('/sys/class/input')):
    """A persistent uinput pad is not evidence of a connected controller."""
    entry = Path(sys_class_input) / js_name(node)
    try:
        path = entry.resolve(strict=True)
    except OSError:
        return False
    return 'virtual' not in path.parts


def supports_rumble(node, sys_class_input=Path('/sys/class/input')):
    if not is_physical(node, sys_class_input):
        return False
    event = event_node(node, sys_class_input)
    if event is None:
        return False
    try:
        fd = os.open(event, os.O_RDWR | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        bits = bytearray(16)
        fcntl.ioctl(fd, EVIOCGBIT_FF, bits)
        return bool(bits[FF_RUMBLE // 8] & (1 << (FF_RUMBLE % 8)))
    except OSError:
        return False
    finally:
        os.close(fd)


def rumble(node, seconds=0.4):
    # Keep even direct CLI calls bounded; the kernel replay timer is a second stop.
    seconds = min(max(seconds, 0.05), 0.5)
    event = event_node(node)
    if event is None or not supports_rumble(node):
        return 3
    effect_id = None
    try:
        fd = os.open(event, os.O_RDWR | os.O_CLOEXEC)
    except OSError:
        return 4
    try:
        effect = bytearray(48)
        FF_EFFECT.pack_into(effect, 0, FF_RUMBLE, -1, 0, 0, 0, int(seconds * 1000), 0)
        struct.pack_into('=HH', effect, 16, 0xC000, 0x8000)  # strong, weak magnitude
        fcntl.ioctl(fd, EVIOCSFF, effect)
        effect_id = struct.unpack_from('=h', effect, 2)[0]
        os.write(fd, struct.pack('@llHHi', 0, 0, EV_FF, effect_id, 1))
        time.sleep(seconds)
        return 0
    except OSError:
        return 4
    finally:
        if effect_id is not None:
            try:
                os.write(fd, struct.pack('@llHHi', 0, 0, EV_FF, effect_id, 0))
            except OSError:
                pass
            try:
                fcntl.ioctl(fd, EVIOCRMFF, effect_id)
            except OSError:
                pass
        os.close(fd)


def disconnect(node):
    path = Path('/sys/class/input') / js_name(node) / 'device' / 'uniq'
    try:
        address = path.read_text(encoding='ascii').strip().upper()
    except OSError:
        return 3
    if not re.fullmatch(r'([0-9A-F]{2}:){5}[0-9A-F]{2}', address):
        return 3
    try:
        result = subprocess.run([os.environ.get('WINDOESNOT_BLUETOOTHCTL', 'bluetoothctl'), 'disconnect', address], capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return 4
    return 0 if result.returncode == 0 else 4


def main(argv):
    if len(argv) != 3 or argv[1] not in ('rumble', 'disconnect'):
        return 2
    try:
        return {'rumble': rumble, 'disconnect': disconnect}[argv[1]](argv[2])
    except ValueError:
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
