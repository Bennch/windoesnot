#!/usr/bin/env python3
"""mirror-packages.py: skips installed packages, waits for the first system update, installs afterwards."""
import importlib.util
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('mp', ROOT / 'desktop/lib/windoesnot/mirror-packages.py')
mp = importlib.util.module_from_spec(spec); spec.loader.exec_module(mp)


class Result:
    def __init__(self, code): self.returncode = code


def fake(installed=(), flatpaks=(), fail=()):
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        if args[:2] == ['pacman', '-Qq']: return Result(0 if args[-1] in installed else 1)
        if args[:2] == ['flatpak', 'info']: return Result(0 if args[-1] in flatpaks else 1)
        if args[:2] == ['pacman', '-S']: return Result(1 if args[-1] in fail else 0)
        return Result(0)
    return run, calls


def setup(tmp):
    home = Path(tmp) / 'home'; home.mkdir()
    folder = Path(tmp) / 'mirror'; folder.mkdir()
    (folder / 'packages.json').write_text(json.dumps({'home': str(home), 'source': 'maxt',
        'arch_explicit': ['bash', 'gimp', 'yay-bin', 'linux'], 'arch_foreign': ['yay-bin'], 'flatpak': ['org.example.App']}))
    return home, folder


with tempfile.TemporaryDirectory() as tmp:
    home, folder = setup(tmp)
    run, calls = fake(installed={'bash'})
    mp.process(folder, run=run, ready=False)
    report = (home / 'Umzug-maxt/BERICHT.txt').read_text()
    assert not any(c[:2] == ['pacman', '-S'] for c in calls), calls
    assert 'Wartet auf das erste Systemupdate' in report and 'gimp' in report and 'yay-bin' not in report.split('Waiting')[0].split(':', 2)[-1]
    assert 'Schon installiert / Already installed: 1' in report
    assert 'Ausgelassen / Skipped: linux' in report
    assert not (folder / 'done').exists()

    run, calls = fake(installed={'bash'}, flatpaks={'org.example.App'})
    mp.process(folder, run=run, ready=True)
    report = (home / 'Umzug-maxt/BERICHT.txt').read_text()
    installs = [c[-1] for c in calls if c[:2] == ['pacman', '-S']]
    assert installs == ['gimp'], installs
    assert 'Ausgelassen / Skipped: yay-bin' in report and 'Ausgelassen / Skipped: linux' in report
    assert not any(c[:2] == ['flatpak', 'install'] for c in calls)
    assert (folder / 'done').exists()

with tempfile.TemporaryDirectory() as tmp:
    # only kernel/driver names left: nothing to wait for, the move is done
    home = Path(tmp) / 'home'; home.mkdir(); folder = Path(tmp) / 'm'; folder.mkdir()
    (folder / 'packages.json').write_text(json.dumps({'home': str(home), 'source': 'maxt', 'arch_explicit': ['bash', 'linux', 'nvidia-utils']}))
    run, calls = fake(installed={'bash'})
    mp.process(folder, run=run, ready=False)
    report = (home / 'Umzug-maxt/BERICHT.txt').read_text()
    assert 'Wartet' not in report and 'Ausgelassen / Skipped: nvidia-utils' in report and (folder / 'done').exists()

with tempfile.TemporaryDirectory() as tmp:
    sync = Path(tmp)
    run, _ = fake()
    assert not mp.repositories_ready(run, sync=sync)
    (sync / 'core.db').write_bytes(b'')
    assert mp.repositories_ready(lambda a, **k: Result(1), sync=sync)       # pacman -Qu: nothing pending
    assert not mp.repositories_ready(lambda a, **k: Result(0), sync=sync)   # updates pending

print('PASS')
