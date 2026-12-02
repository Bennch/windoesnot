#!/usr/bin/env python3
"""Install a released ISO in a disposable VM, update it, and compare boots."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent
GUEST = '/var/lib/windoesnot-canary'
SUSPECT = re.compile(r'^(qt6-|quickshell$|windoesnot-quickshell$|hyprland|nvidia|mesa|libffi$|firefox$)', re.I)
LOG_ISSUE = re.compile(r'WARN|ERROR|built against', re.I)
ANSI = re.compile(r'\x1b\[[0-9;]*m')
PACMAN_ISSUE = re.compile(r'error:|fehler:|failed|conflict|konflikt|invalid|could not satisfy|:: .*\?', re.I)


def packages(text):
    return dict(line.rsplit(' ', 1) for line in text.splitlines() if ' ' in line)


def log_issues(text):
    return [ANSI.sub('', line).strip() for line in text.splitlines() if LOG_ISSUE.search(line)]


def pacman_events(text):
    return [line for line in text.splitlines() if PACMAN_ISSUE.search(line)]


def release_version(path):
    match = re.fullmatch(r'release-(\d+)\.(\d+)\.(\d+)-(\d+)', path.parent.name)
    return tuple(map(int, match.groups())) if match else (0, 0, 0, 0)


def assess(before, after, update, log):
    old_packages = packages(update.get('before', before.get('packages', '')))
    new_packages = packages(update.get('after', after.get('packages', '')))
    changes = {name: {'before': old_packages.get(name), 'after': new_packages.get(name)}
               for name in sorted(old_packages.keys() | new_packages.keys()) if old_packages.get(name) != new_packages.get(name)}
    serious = []
    caution = []
    if update.get('exit_code') != 0:
        serious.append('pacman -Syu failed')
    if not after or before.get('boot_id') == after.get('boot_id'):
        serious.append('post-update boot unavailable')
    for key in ('packages_exit', 'failed_units_exit'):
        if after.get(key) != 0:
            serious.append(key + ' failed')
    if after.get('failed_units', '').strip():
        serious.append('failed systemd units')
    for key in ('plugins', 'configerrors'):
        item = after.get(key, {})
        if item.get('exit') != 0:
            serious.append(key + ' unavailable')
    if after.get('configerrors', {}).get('output', '').strip():
        serious.append('Hyprland configerrors')
    if after.get('checks_script', {}).get('exit', 0) != 0:
        caution.append('checks.sh returned nonzero')
    plugin_count = lambda x: len(re.findall(r'^Plugin ', x.get('plugins', {}).get('output', ''), re.M))
    if plugin_count(after) == 0 or plugin_count(after) < plugin_count(before):
        serious.append('Hyprland plugins missing')
    if 'quickshell' not in after.get('processes', '').lower():
        serious.append('Quickshell process missing')
    if after.get('layers', {}).get('exit', 0) != 0:
        serious.append('Hyprland layers unavailable')
    elif 'quickshell' not in after.get('layers', {}).get('output', '').lower():
        serious.append('Quickshell panel layers missing')
    if after.get('quickshell_log', {}).get('exit') != 0:
        caution.append('Quickshell log unavailable')
    old = set(log_issues(before.get('quickshell_log', {}).get('output', '')))
    new = set(log_issues(after.get('quickshell_log', {}).get('output', '')))
    if any('built against' in line.lower() for line in new - old):
        serious.append('Quickshell/Qt binary mismatch after update')
    if new - old:
        caution.append('new Quickshell warnings/errors')
    if pacman_events(log):
        caution.append('pacman log contains errors or questions')
    grade = 'rot' if serious else 'gelb' if caution else 'grün'
    return {'grade': grade, 'serious': serious, 'caution': caution, 'package_changes': changes,
            'suspect_packages': {n: v for n, v in changes.items() if SUSPECT.search(n)},
            'quickshell_issues_before': sorted(old), 'quickshell_issues_after': sorted(new),
            'plugins_before': plugin_count(before), 'plugins_after': plugin_count(after)}


class Canary:
    def __init__(self, iso):
        self.iso = iso.resolve(strict=True)
        self.name = 'update-canary-' + uuid.uuid4().hex[:12]
        self.vm = ROOT / 'vm' / self.name
        self.run = ROOT / 'out' / 'update-canary' / self.name
        self.run.mkdir(parents=True)
        self.result = {'iso': str(self.iso), 'vm': self.name, 'started': datetime.now(timezone.utc).isoformat()}
        self.proc = None

    def cmd(self, *args, timeout=None, check=True):
        return subprocess.run(args, cwd=ROOT, text=True, capture_output=True, timeout=timeout, check=check)

    def vmctl(self, *args, check=True):
        return self.cmd(sys.executable, 'tools/vmctl.py', '--vm-name', self.name, *args, timeout=45, check=check)

    def ready(self, old=None, timeout=300):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                result = self.vmctl('exec', '/usr/bin/cat', '/proc/sys/kernel/random/boot_id')
                if result.stdout.strip() and result.stdout.strip() != old:
                    return result.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass
            time.sleep(4)
        raise TimeoutError('guest agent/new boot did not appear')

    def boot(self, installed=False):
        args = ['./build-and-run.sh', '--boot-installed' if installed else '--run-only',
                *([] if installed else [str(self.iso)]), '--headless', '--graphics', 'gl',
                '--vm-name', self.name, '--memory', '4096', '--cpus', '2']
        with (self.run / ('installed-boot.log' if installed else 'live-boot.log')).open('w') as log:
            self.proc = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                         stderr=subprocess.STDOUT, start_new_session=True)
        return self.ready(timeout=360)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            # Shut the guest down cleanly first: a hard QMP quit right after pacman left the new initramfs on the
            # (journal-less) ESP truncated and the next boot panicked, which looked like a failed update but was the harness.
            try:
                self.vmctl('exec', '/usr/bin/bash', '-c', 'sync; (sleep 1; systemctl poweroff) >/dev/null 2>&1 &', check=False)
                self.proc.wait(timeout=120)
            except subprocess.TimeoutExpired:
                self.vmctl('exec', '/usr/bin/sync', check=False)
                self.vmctl('stop', check=False)
                try:
                    self.proc.wait(timeout=40)
                except subprocess.TimeoutExpired:
                    raise RuntimeError('VM did not stop; retained for inspection')
        self.proc = None

    def install(self):
        self.vm.mkdir()
        (self.vm / '.update-canary-owner').write_text(self.name + '\n')
        self.boot()
        self.vmctl('push', 'tools/vm-test/guest-env.sh', '/tmp/guest-env.sh')
        language = 'de' if '-de-' in self.iso.name else 'en'
        installer = 'tools/vm-test/drive-install-' + language + '.sh'
        argument = '536' if language == 'de' else 'grub'
        run = self.cmd('bash', installer, self.name, argument, timeout=300, check=False)
        (self.run / 'installer-driver.log').write_text(run.stdout + run.stderr)
        if run.returncode:
            raise RuntimeError('installer UI driver failed: ' + str(run.returncode))
        # Calamares stays open on its completion page. The root must be populated
        # and unmounted by its final job before we can safely stop the live VM.
        end = time.monotonic() + 1800
        while time.monotonic() < end:
            status = self.vmctl('exec', '/usr/bin/bash', '-c',
                                'mkdir -p /mnt/canary-root; '
                                'test "$(lsblk -no FSTYPE /dev/vda2 2>/dev/null)" = btrfs || exit 1; '
                                'findmnt -rn -S /dev/vda2 >/dev/null && exit 1; '
                                'mount -o ro,subvol=@ /dev/vda2 /mnt/canary-root 2>/dev/null || exit 1; '
                                'test -s /mnt/canary-root/etc/fstab && '
                                'test -s /mnt/canary-root/usr/bin/pacman && '
                                'test -d /mnt/canary-root/var/lib/pacman/local; '
                                'rc=$?; umount /mnt/canary-root; '
                                'test "$rc" -eq 0 && echo CANARY_INSTALLED', check=False)
            if status.returncode == 0 and status.stdout.strip() == 'CANARY_INSTALLED':
                self.result['install_confirmation'] = 'populated root unmounted after Calamares jobs'
                break
            time.sleep(10)
        else:
            raise TimeoutError('Calamares completion not confirmed')
        log = self.vmctl('exec', '/usr/bin/bash', '-c',
                         'journalctl -b --no-pager -o cat | tail -n 250', check=False)
        (self.run / 'calamares.log').write_text(log.stdout + log.stderr)
        self.stop()
        self.boot(installed=True)
        # This setting exists only on the fresh VM disk and survives the update reboot.
        self.vmctl('exec', '/usr/bin/bash', '-c',
                   'printf "[Autologin]\\nUser=maxt\\nSession=windoesnot.desktop\\n" '
                   '> /etc/sddm.conf.d/zz-canary-autologin.conf; systemctl restart sddm')

    def probe(self, stage):
        self.vmctl('exec', '/usr/bin/mkdir', '-p', GUEST)
        self.vmctl('push', 'tools/vm-test/checks.sh', '/tmp/checks.sh')
        self.vmctl('push', 'tools/vm-test/canary-guest.py', GUEST + '/guest.py')
        end = time.monotonic() + 150
        while True:
            p = self.vmctl('exec', '/usr/bin/python3', GUEST + '/guest.py', 'observe', check=False)
            try:
                observation = json.loads(p.stdout)
            except json.JSONDecodeError:
                observation = {}
            if observation.get('plugins', {}).get('exit') == 0 or time.monotonic() >= end:
                break
            time.sleep(5)
        checks = self.vmctl('exec', '/usr/bin/bash', '/tmp/checks.sh', check=False)
        observation['checks_script'] = {'exit': checks.returncode, 'output': checks.stdout + checks.stderr}
        self.result[stage] = observation
        (self.run / (stage + '.json')).write_text(json.dumps(observation, indent=2) + '\n')

    def candidate_repo(self, repo):
        """Serve a signed candidate repository to the guest instead of the public channel (signatures stay required)."""
        self.vmctl('exec', '/usr/bin/mkdir', '-p', GUEST + '/repo')
        for item in sorted(Path(repo).iterdir()):
            if item.is_file():
                self.cmd(sys.executable, 'tools/vmctl.py', '--vm-name', self.name, 'push', str(item), GUEST + '/repo/' + item.name, timeout=300)
        self.vmctl('exec', '/usr/bin/bash', '-c',
                   "sed -i 's#^Server = .*#Server = file://" + GUEST + "/repo#' /etc/pacman.d/windoesnot.conf && grep -n '^Server' /etc/pacman.d/windoesnot.conf")
        self.result['candidate_repo'] = str(repo)

    def update(self):
        if os.environ.get('WINDOESNOT_CANARY_REPO'):
            self.candidate_repo(os.environ['WINDOESNOT_CANARY_REPO'])
        self.vmctl('exec', '/usr/bin/bash', '-c',
                   'nohup /usr/bin/python3 ' + GUEST + '/guest.py update </dev/null >' + GUEST + '/launcher.log 2>&1 &')
        end = time.monotonic() + 7200
        while time.monotonic() < end:
            p = self.vmctl('exec', '/usr/bin/cat', GUEST + '/update-result.json', check=False)
            if p.returncode == 0:
                self.result['update'] = json.loads(p.stdout)
                break
            time.sleep(10)
        else:
            raise TimeoutError('pacman -Syu did not finish in two hours')
        self.vmctl('pull', GUEST + '/pacman-syu.log', 'pacman-syu.log')
        shutil.copy2(self.vm / 'pacman-syu.log', self.run / 'pacman-syu.log')
        self.stop()
        self.boot(installed=True)

    def cleanup(self, retain):
        self.stop()
        if not retain:
            marker = self.vm / '.update-canary-owner'
            if marker.read_text().strip() != self.name:
                raise RuntimeError('VM ownership marker invalid; disk retained')
            shutil.rmtree(self.vm)

    def execute(self):
        try:
            self.install()
            self.probe('before')
            self.update()
            self.probe('after')
            log = (self.run / 'pacman-syu.log').read_text(errors='replace')
            self.result['pacman_events'] = pacman_events(log)
            self.result['assessment'] = assess(self.result['before'], self.result['after'], self.result['update'], log)
        except Exception as exc:
            self.result['error'] = str(exc)
            if 'before' in self.result and 'update' in self.result:
                path = self.run / 'pacman-syu.log'
                log = path.read_text(errors='replace') if path.is_file() else ''
                self.result['pacman_events'] = pacman_events(log)
                assessment = assess(self.result['before'], {}, self.result['update'], log)
                assessment['grade'] = 'rot'
                assessment['serious'].insert(0, str(exc))
                self.result['assessment'] = assessment
            else:
                self.result['assessment'] = {'grade': 'rot', 'serious': [str(exc)]}
        finally:
            red = self.result['assessment']['grade'] == 'rot'
            try:
                self.cleanup(red)
            except Exception as exc:
                self.result['cleanup_error'] = str(exc)
                red = True
            self.result['retained_vm'] = self.name if red else None
            self.result['finished'] = datetime.now(timezone.utc).isoformat()
            (self.run / 'result.json').write_text(json.dumps(self.result, indent=2) + '\n')
            a = self.result['assessment']
            lines = ['# Update-Canary: ' + a['grade'], '', 'ISO: `' + str(self.iso) + '`',
                     'VM: `' + self.name + '`' if red else 'VM-Platte entfernt.',
                     'pacman -Syu: ' + str(self.result.get('update', {}).get('exit_code', 'nicht erreicht')), '',
                     '## Befund', *('- ' + x for x in a.get('serious', []) + a.get('caution', [])), '',
                     '## Basis → Nachher',
                     'Plugins: ' + str(a.get('plugins_before', '?')) + ' → ' + str(a.get('plugins_after', '?')),
                     'Fehlgeschlagene Units: ' + str(self.result.get('before', {}).get('failed_units', '').strip() or 'keine') +
                     ' → ' + str(self.result.get('after', {}).get('failed_units', '').strip() or 'keine'),
                     'Hyprland-Konfigurationsfehler: ' + str(self.result.get('before', {}).get('configerrors', {}).get('output', '').strip() or 'keine') +
                     ' → ' + str(self.result.get('after', {}).get('configerrors', {}).get('output', '').strip() or 'keine'),
                     'Neue Quickshell-Meldungen: ' + str(len(set(a.get('quickshell_issues_after', [])) - set(a.get('quickshell_issues_before', [])))), '',
                     '## Paketänderungen',
                     str(len(a.get('package_changes', {}))) + ' Pakete geändert; vollständiger Diff in `result.json`.', '',
                     '## Mögliche Verursacher',
                     *('- ' + n + ': ' + str(v['before']) + ' → ' + str(v['after']) for n, v in a.get('suspect_packages', {}).items()),
                     '', '## Pacman-Rückfragen und Konflikte',
                     *('- ' + event for event in self.result.get('pacman_events', [])[:30]), '',
                     'Details: `result.json`, `before.json`, `after.json`, `pacman-syu.log`.']
            (self.run / 'report.md').write_text('\n'.join(lines) + '\n')
        return 1 if red else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iso', type=Path, help='published ISO; default: newest release ISO in out/')
    args = parser.parse_args()
    candidates = list((ROOT / 'out').glob('release-*/*.iso'))
    iso = args.iso or (max(candidates, key=lambda x: (release_version(x), x.stat().st_mtime)) if candidates else None)
    if iso is None or not iso.is_file():
        parser.error('no release ISO found; pass --iso')
    run = Canary(iso)
    code = run.execute()
    print(run.run / 'report.md')
    return code


if __name__ == '__main__':
    sys.exit(main())
