#!/usr/bin/env python3
"""Install explicitly inventoried repository and Flatpak applications once."""
import json
import os
from pathlib import Path
import re
import subprocess

NAME = re.compile(r'^[a-z0-9@._+-]+$')
FLATPAK = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_.-]*$')
DENY = re.compile(r'^(linux|grub|systemd-boot|nvidia|mesa|.*(?:driver|drivers|firmware|microcode|bootloader|kernel|headers|xf86-video|vulkan))')


def allowed(name):
    return isinstance(name, str) and bool(NAME.fullmatch(name)) and not name.startswith('-') and not DENY.search(name)


def installed(name, run=subprocess.run):
    return run(['pacman', '-Qq', '--', name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def repositories_ready(run=subprocess.run, sync=Path('/var/lib/pacman/sync')):
    """True once the system was updated: sync databases exist and no update is pending. Installing from fresh
    databases into an older system would be a partial upgrade (new apps against old libraries), so the move waits."""
    if not any(sync.glob('*.db')):
        return False
    return run(['pacman', '-Qu'], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0


def process(folder, run=subprocess.run, ready=None):
    folder = Path(folder)
    done = folder / 'done'
    if done.exists():
        return
    data = json.loads((folder / 'packages.json').read_text(encoding='utf-8'))
    home = Path(data['home'])
    source = data['source']
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', source) or source in ('.', '..'):
        raise ValueError('Invalid source')
    if not home.is_absolute() or home.is_symlink() or not home.is_dir() or home.resolve() != home:
        raise ValueError('Unsafe home')
    archive = home / ('Umzug-' + source)
    if archive.is_symlink():
        raise ValueError('Unsafe report directory')
    archive.mkdir(exist_ok=True)
    report = ['Paketumzug / Package migration']
    failed = False
    foreign = data.get('arch_foreign')
    wanted = [name for name in data.get('arch_explicit', []) if not (allowed(name) and installed(name, run))]
    present = len(data.get('arch_explicit', [])) - len(wanted)
    if present:
        report.append(f'Schon installiert / Already installed: {present}')
    installable = [n for n in wanted if allowed(n) and not (foreign is not None and n in foreign)]
    waiting = bool(installable) and not (repositories_ready(run) if ready is None else ready)
    if waiting:
        report.append('Wartet auf das erste Systemupdate (Einstellungen > Updates), danach beim nächsten Start: '
                      + ', '.join(installable))
        report.append('Waiting for the first system update (Settings > Updates), then at the next start.')
        wanted = [n for n in wanted if n not in installable]   # still report the skipped ones now
    for name in wanted:
        if not allowed(name) or (foreign is not None and name in foreign):
            report.append('Ausgelassen / Skipped: ' + str(name))
            continue
        result = run(['pacman', '-S', '--needed', '--noconfirm', '--', name], check=False)
        if result.returncode == 0:
            report.append('OK: ' + name)
        elif foreign is None:
            # The old system had no package database to tell AUR packages apart: a name the repositories do not know
            # is reported, not retried on every start.
            report.append('Nicht in den Paketquellen (AUR?) / Not in the repositories (AUR?): ' + name)
        else:
            report.append('Fehler / Failed: ' + name)
            failed = True
    for app in data.get('flatpak', []):
        if not isinstance(app, str) or not FLATPAK.fullmatch(app) or '.' not in app:
            report.append('Ausgelassen / Skipped: ' + str(app)); continue
        if run(['flatpak', 'info', '--', app], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            report.append('Schon installiert / Already installed: ' + app); continue
        result = run(['flatpak', 'install', '--noninteractive', '--', app], check=False)
        report.append(('OK: ' if result.returncode == 0 else 'Fehler / Failed: ') + app)
        failed |= result.returncode != 0
    report.append('Fremdpakete / Foreign packages: ' + (', '.join(foreign) if foreign is not None else 'unbekannt / unknown'))
    report.append('Debian (manuell) / Debian (manual): ' + ', '.join(data.get('deb_manual', [])))
    target = archive / 'BERICHT.txt'
    if target.is_symlink():
        raise ValueError('Unsafe report')
    target.write_text('\n'.join(report) + '\n', encoding='utf-8')
    if not failed and not waiting:
        done.touch()
    # Session notification is best effort; root services normally lack a user bus.
    message = 'Paketumzug abgeschlossen' if os.environ.get('LANG', '').lower().startswith('de') else 'Package migration finished'
    run(['notify-send', 'WinDoesNot', message], check=False)
    if failed:
        raise RuntimeError('Some packages failed')


def main():
    root = Path('/var/lib/windoesnot/mirror')
    if root.is_dir():
        for folder in sorted(root.iterdir()):
            if folder.is_dir() and not folder.is_symlink() and (folder / 'packages.json').is_file():
                process(folder)


if __name__ == '__main__':
    main()
