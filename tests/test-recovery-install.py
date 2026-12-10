#!/usr/bin/env python3
"""Recovery image space and mount checks use fake FAT volumes, without root."""
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'iso'))
import installation

with tempfile.TemporaryDirectory(prefix='wdn-recovery-') as temporary:
    root = Path(temporary)
    assert not installation.install_recovery('efi', root)  # package absent
    for name in (installation.RECOVERY_INSTALLER, installation.RECOVERY_IMAGE):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).touch()
    with (root / installation.RECOVERY_IMAGE).open('wb') as stream:
        stream.truncate(68 * 1024 * 1024)
    (root / installation.RECOVERY_INSTALLER).write_text('#!/bin/bash\n' + installation.RECOVERY_ESP_LINE + '\n')
    boot = root / 'boot'; boot.mkdir()
    foreign = boot / 'efi'; foreign.mkdir()
    foreign_file = foreign / 'Windows-file'; foreign_file.write_text('keep')
    mounted = lambda path: Path(path) in (boot, foreign)
    def fake_run(command, **kwargs):
        if command[0] == '/bin/bash':
            assert 'esp=/boot' in Path(command[1]).read_text()
            assert installation.RECOVERY_ESP_LINE not in Path(command[1]).read_text()
        (boot / installation.RECOVERY_UKI).parent.mkdir(parents=True, exist_ok=True)
        (boot / installation.RECOVERY_UKI).write_text('image')
        (boot / installation.RECOVERY_ADDON).parent.mkdir(parents=True, exist_ok=True)
        (boot / installation.RECOVERY_ADDON).write_text('addon')
        return SimpleNamespace(returncode=0)
    with patch.object(installation.os.path, 'ismount', side_effect=mounted), patch.object(installation.shutil, 'disk_usage', return_value=SimpleNamespace(free=71*1024*1024)), patch.object(installation.subprocess, 'run', side_effect=fake_run) as run:
        assert not installation.install_recovery('bios', root) and not run.called
        assert installation.install_recovery('efi', root)
        command = run.call_args.args[0]
        assert command[0] == '/bin/bash' and command[-1] == 'install'
        assert foreign_file.read_text() == 'keep' and not (foreign / installation.RECOVERY_UKI).exists()
        with patch.object(installation.shutil, 'disk_usage', return_value=SimpleNamespace(free=69*1024*1024)):
            run.reset_mock()
            assert not installation.install_recovery('efi', root) and not run.called
        (root / installation.RECOVERY_INSTALLER).write_text('# changed upstream')
        run.reset_mock()
        assert not installation.install_recovery('efi', root) and not run.called
        (root / installation.RECOVERY_INSTALLER).write_text(installation.RECOVERY_ESP_LINE)
        with patch.object(installation.os.path, 'ismount', side_effect=lambda path: Path(path) == boot):
            assert installation.install_recovery('efi', root)
            assert run.call_args.args[0] == [str(root / installation.RECOVERY_INSTALLER), 'install']
        run.side_effect = subprocess.TimeoutExpired('x', 300)
        assert not installation.install_recovery('efi', root)
packages = (ROOT / 'iso/packages-extra.txt').read_text().split()
assert {'cachyos-recovery', 'gvfs-mtp', 'gst-plugin-dav1d', 'ghostty-terminfo'} <= set(packages)
print('PASS: recovery installation uses mounted /boot, preflights space, and preserves foreign ESP')
