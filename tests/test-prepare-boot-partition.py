#!/usr/bin/env python3
"""A separate FAT /boot next to a small ESP is marked as Extended Boot Loader partition; nothing else is touched."""
from pathlib import Path
from types import SimpleNamespace
import importlib.util
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.modules['libcalamares'] = SimpleNamespace(utils=SimpleNamespace(warning=lambda message: None), globalstorage=None, job=None)
spec = importlib.util.spec_from_file_location('prepare', ROOT / 'iso/modules/windoesnotprepare/main.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

calls = []


def fake(esp_mounted, fstype, pttype):
    def run(command, **kwargs):
        calls.append(command)
        if command[0] == 'findmnt' and '--json' not in command:
            return SimpleNamespace(returncode=0 if esp_mounted else 1, stdout='')
        if command[0] == 'findmnt':
            return SimpleNamespace(returncode=0, stdout=json.dumps({'filesystems': [{'source': '/dev/vdb5', 'fstype': fstype}]}))
        if command[0] == 'lsblk':
            return SimpleNamespace(returncode=0, stdout=json.dumps({'blockdevices': [{'pkname': 'vdb', 'partn': 5, 'pttype': pttype}]}))
        return SimpleNamespace(returncode=0, stdout='')
    return run


module.subprocess.run = fake(True, 'vfat', 'gpt')
module.mark_separate_boot(Path('/tmp/target'))
assert calls[-1] == ['sfdisk', '--part-type', '/dev/vdb', '5', module.XBOOTLDR], calls
for esp_mounted, fstype, pttype in ((False, 'vfat', 'gpt'), (True, 'btrfs', 'gpt'), (True, 'vfat', 'dos')):
    calls.clear()
    module.subprocess.run = fake(esp_mounted, fstype, pttype)
    module.mark_separate_boot(Path('/tmp/target'))
    assert not any(command[0] == 'sfdisk' for command in calls), (esp_mounted, fstype, pttype)


def failing(command, **kwargs):
    raise subprocess.CalledProcessError(1, command)


module.subprocess.run = failing
module.mark_separate_boot(Path('/tmp/target'))  # must not raise: a failed type change never fails the installation
print('PASS: separate /boot is marked as boot loader partition only next to a separate ESP on GPT')
