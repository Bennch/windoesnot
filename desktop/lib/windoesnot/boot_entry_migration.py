#!/usr/bin/env python3
"""WinDoesNot boot entry migration and guard for systemd-boot systems (PLAN A4).

Old installations (<= 0.1.0-30) carry kernel-install entries ``<machine-id>-<kernel>.conf`` next to the generic
``linux-*.conf`` entries. After the first kernel update the old default boots a kernel without modules. The migration
retires exactly those entries, after it has validated the generic replacement and, if the default points at a
retired entry, repaired the default. Kernel copies are never deleted (only entries are retired; a backup is kept).

Modes
  --preflight          read only, PreTransaction: abort the update when a systemd-boot system has no usable /boot
  --post-transaction   PostTransaction (default): validate, repair default, retire obsolete entries, write result.json

Exit codes: 0 ok / not applicable, 1 problem on a supported layout (the hook message tells the user to fix it
before rebooting).
"""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MIN_FREE_BYTES = 64 * 1024 * 1024
STATE_DIR = 'var/lib/windoesnot/boot-migration'
KEEP_MARKER = '# windoesnot-keep'
COUNT_OPT_OUT = 'etc/windoesnot/boot-recovery.disabled'
COUNT_STATE = 'var/lib/windoesnot/boot-recovery.json'
COUNT_RE = re.compile(r'^(linux-cachyos(?:-lts)?)(?:\+(\d+)(?:-(\d+))?)?\.conf$')


def counted_entry(name):
    """Return (kernel family, tries left, tries done), or None for foreign entries."""
    match = COUNT_RE.fullmatch(name)
    return (match[1], int(match[2]) if match[2] is not None else None,
            int(match[3] or 0)) if match else None


def generic_entries(boot):
    entries = Path(boot) / 'loader/entries'
    if not entries.is_dir():
        return []
    return sorted(p for p in entries.iterdir()
                  if p.is_file() and not p.is_symlink() and (counted_entry(p.name) or p.name == 'linux-main.conf'))


def boot_fingerprint(boot, entry):
    """Cheap change key for pacman regeneration; do not hash a large initramfs on every update."""
    fields = validate_entry(boot, entry)
    parts = []
    for name in fields['linux'] + fields['initrd']:
        path = _inside(boot, name.split()[0])
        stat = path.stat()
        parts.append((name, stat.st_size, stat.st_mtime_ns))
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def arm_boot_count(root):
    """Arm only a changed main kernel, with a verified uncounted LTS escape route.

    Existing installations opt in through the package hook only after both entries are
    valid. Touch /etc/windoesnot/boot-recovery.disabled to opt out. Never rename an
    entry already being counted or one whose exhausted counter records a failure.
    """
    root = Path(root)
    if (root / COUNT_OPT_OUT).exists() or classify(root) != 'systemd-boot':
        return 'skipped'
    # Existing installations receive the package hook before they necessarily
    # have a health service. Never arm an entry that cannot be blessed after login.
    enabled_health = root / 'etc/systemd/system/boot-complete.target.requires/windoesnot-boot-health.service'
    if not (root / 'usr/bin/windoesnot-boot-health').is_file() or not enabled_health.exists() or \
       'ExecStart=/usr/bin/windoesnot-boot-health' not in enabled_health.read_text() or \
       'Before=boot-complete.target' not in enabled_health.read_text():
        return 'health service not enabled'
    boot = root / 'boot'
    entries = generic_entries(boot)
    main = [p for p in entries if counted_entry(p.name)[0] == 'linux-cachyos']
    lts = [p for p in entries if counted_entry(p.name)[0] == 'linux-cachyos-lts']
    if len(main) != 1 or len(lts) != 1 or counted_entry(lts[0].name)[1] is not None:
        return 'no safe main/LTS pair'
    recovery_entry = boot / 'loader/entries/linux-cachyos-recovery.conf'
    if loader_default(boot) != 'linux-cachyos*' or not recovery_entry.is_file() or recovery_entry.is_symlink():
        return 'recovery is not the configured fallback'
    if 'sort-key windoesnot-2-recovery' not in recovery_entry.read_text() or \
       'sort-key windoesnot-1-main' not in main[0].read_text() or \
       'sort-key windoesnot-3-lts' not in lts[0].read_text():
        return 'recovery ordering is not verified'
    validate_entry(boot, lts[0])
    validate_entry(boot, main[0])
    if counted_entry(main[0].name)[1] is not None:
        return 'already counted'
    fingerprint = boot_fingerprint(boot, main[0])
    state = root / COUNT_STATE
    try:
        previous = json.loads(state.read_text()).get('fingerprint')
    except (OSError, ValueError):
        previous = None
    if previous == fingerprint:
        return 'unchanged'
    target = main[0].with_name('linux-cachyos+3.conf')
    if target.exists() or target.is_symlink():
        return 'counted target exists'
    # The default glob linux-cachyos* still matches +3 and linux-cachyos-lts.
    # A bad +0-N entry sorts behind the healthy LTS entry in systemd-boot.
    main[0].rename(target)
    try:
        write_atomic(state, json.dumps({'fingerprint': fingerprint}) + '\n')
    except OSError:
        # A failed state write must not leave the sole normal entry renamed.
        target.rename(main[0])
        raise
    return 'armed'


class BootProblem(Exception):
    """The layout is supported but unsafe or inconsistent: nothing may be changed."""


def machine_id(root):
    value = (Path(root) / 'etc/machine-id').read_text().strip()
    if not re.fullmatch(r'[0-9a-f]{32}', value):
        raise BootProblem('invalid machine ID')
    return value


def classify(root):
    """-> 'systemd-boot', 'not-applicable' or 'systemd-boot-unavailable'.

    The mount check comes first and does not depend on any boot manager: when fstab declares a vfat /boot (or /efi),
    that partition must be mounted and populated, whatever lives on it (stale GRUB/rEFInd/Limine files left in the
    hidden directory of an unmounted ESP must not let a kernel update through). Everything else (GRUB, rEFInd, Limine,
    syslinux, EFISTUB, UKI, BIOS, a later switch of boot manager) is none of our business and never blocks."""
    declared = declared_esp_targets(root)
    if declared and not esp_present(root, declared):
        return 'systemd-boot-unavailable'
    boot = Path(root) / 'boot'
    has_entries = (boot / 'loader/entries').is_dir()
    has_loader = any((boot / p).exists() for p in ('EFI/systemd', 'EFI/BOOT/BOOTX64.EFI', 'loader/loader.conf'))
    if has_entries and has_loader:
        return 'systemd-boot'
    return 'not-applicable'


def is_real_root(root):
    return str(root) == '/'


def is_mountpoint(path):
    return os.path.ismount(str(path))


def declared_esp_targets(root):
    """The vfat boot partitions fstab declares at /boot and /efi."""
    targets = []
    try:
        for line in (Path(root) / 'etc/fstab').read_text().splitlines():
            fields = line.split()
            if len(fields) >= 3 and not line.lstrip().startswith('#') and fields[1] in ('/boot', '/efi') and fields[2] == 'vfat':
                targets.append(fields[1])
    except OSError:
        pass
    return targets


def esp_present(root, targets=None):
    """True when every declared vfat boot target is mounted (real system) and holds something: an unmounted ESP is an empty directory."""
    for target in (targets if targets is not None else declared_esp_targets(root)):
        path = Path(root) / target.lstrip('/')
        try:
            if is_real_root(root) and not is_mountpoint(path):
                return False
            if not any(path.iterdir()):
                return False
        except OSError:
            return False
    return True


def mount_info(root='/'):
    """Facts about the boot filesystem: {'mounted', 'fstype', 'rw', 'free'} (real system only)."""
    boot = Path(root) / 'boot'
    out = subprocess.run(['findmnt', '-n', '-o', 'FSTYPE,OPTIONS', '--target', str(boot)], capture_output=True, text=True)
    mounted = subprocess.run(['mountpoint', '-q', str(boot)]).returncode == 0
    fstype, options = '', ''
    if out.returncode == 0 and out.stdout.strip():
        parts = out.stdout.split(None, 1)
        fstype = parts[0]
        options = parts[1] if len(parts) > 1 else ''
    rw = 'rw' in options.split(',')
    return {'mounted': mounted, 'fstype': fstype, 'rw': rw, 'free': shutil.disk_usage(boot).free if boot.exists() else 0}


def check_mount(info):
    if not info.get('mounted'):
        raise BootProblem('/boot is not mounted')
    if info.get('fstype') != 'vfat':
        raise BootProblem('/boot is %s, expected vfat' % (info.get('fstype') or 'unknown'))
    if not info.get('rw'):
        raise BootProblem('/boot is read-only')
    if info.get('free', 0) < MIN_FREE_BYTES:
        raise BootProblem('/boot has less than 64 MiB free')


def _inside(boot, name):
    path = (boot / name.lstrip('/')).resolve()
    if not path.is_relative_to(boot.resolve()):
        raise BootProblem('boot file outside /boot: %s' % name)
    return path


def parse_entry(text):
    fields = {}
    for line in text.splitlines():
        match = re.match(r'\s*(\w[\w-]*)\s+(.*\S)\s*$', line)
        if match and not line.lstrip().startswith('#'):
            fields.setdefault(match.group(1), []).append(match.group(2))
    return fields


def validate_entry(boot, entry):
    """A generic entry must name a kernel and at least one initrd that exist, are plain files and are not empty."""
    fields = parse_entry(entry.read_text())
    if not fields.get('linux') or not fields.get('initrd'):
        raise BootProblem('incomplete boot entry: %s' % entry.name)
    for name in fields['linux'] + fields['initrd']:
        path = _inside(boot, name.split()[0])
        if not path.is_file() or path.stat().st_size == 0:
            raise BootProblem('missing or empty boot file %s (entry %s)' % (name, entry.name))
    if not any(re.search(r'\broot=', o) for o in fields.get('options', [])):
        raise BootProblem('boot entry without root= option: %s' % entry.name)
    return fields


def loader_default(boot):
    """Default pattern from loader.conf (e.g. 'linux-main.conf', '*-6.1*', '@saved') or None."""
    conf = boot / 'loader/loader.conf'
    if not conf.is_file():
        return None
    for line in conf.read_text().splitlines():
        match = re.match(r'\s*default\s+(\S+)', line)
        if match:
            return match.group(1)
    return None


def plan(root, mid=None):
    root = Path(root)
    boot = root / 'boot'
    mid = mid or machine_id(root)
    entries = boot / 'loader/entries'
    generic = generic_entries(boot)
    if not generic:
        raise BootProblem('no generic linux boot entries')
    for entry in generic:
        validate_entry(boot, entry)
    retire, keep = [], []
    for entry in sorted(entries.glob(mid + '-*.conf')):
        if entry.is_symlink():
            keep.append((entry.name, 'symlink'))
            continue
        text = entry.read_text()
        fields = parse_entry(text)
        kernel = (fields.get('linux') or [''])[0]
        if KEEP_MARKER in text:
            keep.append((entry.name, 'marked as keep'))
        elif not kernel.startswith('/%s/' % mid):
            keep.append((entry.name, 'not a kernel-install entry'))
        else:
            retire.append(entry)
    return {'machine_id': mid, 'generic': [e.name for e in generic], 'retire': [e.name for e in retire], 'keep': keep}


def default_target(boot, retire_names):
    """Entry that the default should be repaired to, or None when the default stays valid."""
    pattern = loader_default(boot)
    if pattern is None or pattern == '@saved':
        return None  # @saved is resolved from the EFI variable by the caller (see saved_default_id)
    from fnmatch import fnmatch
    retired = [n for n in retire_names if fnmatch(n, pattern) or fnmatch(n[:-5], pattern)]
    others = [p.name for p in (boot / 'loader/entries').glob('*.conf') if p.name not in retire_names and (fnmatch(p.name, pattern) or fnmatch(p.name[:-5], pattern))]
    return 'repair' if retired and not others else None


def saved_default_id(run=subprocess.run):
    """Entry id that systemd-boot would pick via the saved EFI variable, or None when unknown."""
    try:
        out = run(['bootctl', 'list', '--no-pager'], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    for block in re.split(r'(?m)^\s*type:', out.stdout)[1:]:
        if '(default)' in block:
            match = re.search(r'(?m)^\s*id:\s*(\S+)', block)
            return match.group(1) if match else None
    return None


def preferred_replacement(generic, retire_names, boot, selected=None):
    """Preserve the selected kernel family when replacing an old entry."""
    from fnmatch import fnmatch
    matches = [name for name in retire_names if selected and
               (fnmatch(name, selected) or fnmatch(name[:-5], selected))]
    if len(matches) == 1:
        # Prefer the longest suffix: cachyos-lts must not match cachyos.
        for candidate in sorted(generic, key=len, reverse=True):
            family = candidate.removeprefix('linux-').removesuffix('.conf')
            if matches[0].endswith('-' + family + '.conf'):
                return candidate
    # Ambiguous globs use the standard non-LTS entry where available.
    for candidate in ('linux-main.conf', 'linux-cachyos.conf'):
        if candidate in generic:
            return candidate
    return sorted(generic)[0]


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix='.tmp-')
    with os.fdopen(fd, 'w') as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def apply(root, set_default=None, mid=None, now=None):
    """Retire obsolete entries. set_default(entry_id) repairs the default; it must raise on failure.
    Returns the result dict (also written to result.json)."""
    root = Path(root)
    boot = root / 'boot'
    state = Path(root) / STATE_DIR
    result = {'state': 'ok', 'started': (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(), 'removed': [], 'kept': [], 'default_repaired': None, 'error': None}
    state.mkdir(parents=True, exist_ok=True)
    lock = open(state / 'lock', 'w')
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        try:
            p = plan(root, mid)
        except BootProblem as exc:
            result.update(state='error', error=str(exc))
            raise
        result['kept'] = p['keep']
        if not p['retire']:
            result['state'] = 'nothing-to-do'
            return result
        configured_default = loader_default(boot)
        selected = saved_default_id() if configured_default == '@saved' else configured_default
        if configured_default == '@saved' and selected is None:
            raise BootProblem('the saved default boot entry is unknown; no entries were retired')
        replacement = preferred_replacement(p['generic'], p['retire'], boot, selected)
        if default_target(boot, p['retire']) == 'repair' or (configured_default == '@saved' and selected in [n[:-5] for n in p['retire']] + p['retire']):
            if set_default is None:
                raise BootProblem('default points to an obsolete entry and cannot be repaired')
            try:
                set_default(replacement)
            except Exception as exc:  # the default must be valid before anything is retired
                raise BootProblem('could not repair the default boot entry: %s' % exc)
            result['default_repaired'] = replacement
        backup = state / ('backup-' + re.sub(r'[^0-9A-Za-z]', '', result['started']))
        backup.mkdir(parents=True, exist_ok=True)
        for name in p['retire']:
            shutil.copy2(boot / 'loader/entries' / name, backup / name)
        for name in p['retire']:
            (boot / 'loader/entries' / name).unlink()
            result['removed'].append(name)
        result['backup'] = str(backup)
        return result
    except (BootProblem, OSError) as exc:
        result.update(state='error', error=str(exc), partial=bool(result['removed'] or result['default_repaired']))
        if isinstance(exc, BootProblem):
            raise
        raise BootProblem('boot migration I/O failure: %s' % exc) from exc
    finally:
        result['finished'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            write_atomic(state / 'result.json', json.dumps(result, indent=2))
        finally:
            lock.close()


def bootctl_set_default(entry_id):
    out = subprocess.run(['bootctl', '--esp-path=/boot', 'set-default', entry_id], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or 'bootctl set-default failed')


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--post-transaction', action='store_true')
    parser.add_argument('--root', default='/')
    args = parser.parse_args(argv)
    kind = classify(args.root)
    if kind == 'systemd-boot-unavailable':
        print('windoesnot boot %s FAILED: a vfat /boot or /efi listed in fstab is not mounted or empty (ESP not mounted?)' % ('guard' if args.preflight else 'migration'), file=sys.stderr)
        print('Mount the EFI system partition on /boot BEFORE updating the kernel or rebooting.', file=sys.stderr)
        return 1
    if kind == 'not-applicable':
        print('windoesnot boot migration: not a systemd-boot layout (GRUB, rEFInd, Limine, BIOS or other); nothing to do')
        return 0
    try:
        check_mount(mount_info(args.root))
        if args.preflight:
            plan(args.root)
            print('windoesnot boot guard: /boot and boot entries are usable')
            return 0
        result = apply(args.root, set_default=bootctl_set_default)
        if args.root == '/' and not (Path(args.root) / COUNT_OPT_OUT).exists() and \
           Path('/usr/bin/windoesnot-boot-health').is_file():
            subprocess.run(['/usr/bin/windoesnot-boot-health', '--install'],
                           capture_output=True, timeout=30, check=False)
        result['counting'] = arm_boot_count(args.root)
        print('windoesnot boot migration: %s%s' % (result['state'], (': removed ' + ', '.join(result['removed'])) if result['removed'] else ''))
        return 0
    except BootProblem as exc:
        print('windoesnot boot %s FAILED: %s' % ('guard' if args.preflight else 'migration', exc), file=sys.stderr)
        print('Fix the boot partition BEFORE rebooting; do not continue the update.' if args.preflight else
              'Boot entries may have been changed (see /var/lib/windoesnot/boot-migration/result.json). Do not reboot before this is fixed (see https://windoesnot.me/hilfe/bekannte-einschraenkungen/).', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
