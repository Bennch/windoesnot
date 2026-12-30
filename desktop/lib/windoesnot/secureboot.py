#!/usr/bin/python3 -I
"""Secure Boot set-up with per-machine sbctl keys (docs/SECURE-BOOT-PLAN.md, phases 0 and 1). Stdlib only, no shell.

Nothing here runs by itself. status() and plan() are read-only; run_step() is called by system_tools.py only after the
user confirmed a step in Settings > Security. Rules:
  * Keys are per machine and are created on the installed system, never shipped, never at install time.
  * An existing sbctl key set (for example from CachyOS eac-setup) is never overwritten or regenerated; it is reused.
  * Only systemd-boot on UEFI is supported for now; other boot managers are reported with the reason.
  * The trust anchor (how the per-machine certificate becomes trusted) is a separate, swappable step:
    'enroll-firmware' (sbctl enroll-keys --microsoft, needs firmware Setup Mode) is implemented; 'enroll-mok'
    (shim + MOK, needs no Setup Mode) is reserved and reports "not implemented yet". create-keys, sign-all and verify
    do not depend on which anchor is used.
  * Future kernel and boot loader updates are signed by sbctl's own pacman hook (zz-sbctl.hook). Nothing here duplicates it.
Every function takes `root` (sysfs/efivars, ESP at <root>/boot, /var/lib/sbctl) and a `runner` so tests need no real system."""
import json
import re
import subprocess
import time
import uuid
from pathlib import Path

SBCTL = '/usr/bin/sbctl'
ENV = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8'}
ANCHORS = ('enroll-firmware', 'enroll-mok')
DEFAULT_ANCHOR = 'enroll-firmware'
STEP_IDS = ('create-keys', 'enroll-keys', 'sign-all', 'verify')   # payload values; 'enroll-keys' runs the chosen anchor
KEY_DIRS = ('var/lib/sbctl', 'usr/share/secureboot')            # sbctl default; CachyOS eac-setup location
MARKER = 'var/lib/windoesnot/secureboot.json'                    # written after OUR create-keys, so we can tell ownership
INSTALLATION = 'var/lib/windoesnot/installation.json'
KERNEL = re.compile(r'vmlinuz-linux[A-Za-z0-9_+-]*')
SUPPORTED_LOADER = 'systemd-boot'


def default_runner(argv, timeout=20):
    """(returncode, stdout). 127 when the program is missing, 124 on timeout. No shell, closed stdin, fixed environment."""
    try:
        result = subprocess.run(list(argv), env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
        return result.returncode, result.stdout or ''
    except FileNotFoundError:
        return 127, ''
    except subprocess.TimeoutExpired:
        return 124, ''
    except (OSError, subprocess.SubprocessError):
        return 126, ''


def efivar(root, prefix):
    """Payload of the first efivar prefix-* without the 4-byte attribute prefix; None if missing or empty."""
    try:
        for entry in sorted((Path(root) / 'sys/firmware/efi/efivars').glob(prefix + '-*')):
            data = entry.read_bytes()
            if len(data) > 4:
                return data[4:]
    except OSError:
        pass
    return None


def _json(text):
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def parse_sbctl_status(text):
    """-> {'installed': bool|None, 'guid': str, 'setup_mode': bool|None, 'secure_boot': bool|None, 'vendor_keys': [..]}. Defensive."""
    data = _json(text)
    result = {'installed': None, 'guid': '', 'setup_mode': None, 'secure_boot': None, 'vendor_keys': []}
    if not isinstance(data, dict):
        return result
    for key in ('installed', 'setup_mode', 'secure_boot'):
        if isinstance(data.get(key), bool):
            result[key] = data[key]
    if isinstance(data.get('guid'), str):
        result['guid'] = data['guid']
    if isinstance(data.get('vendor_keys'), list):
        result['vendor_keys'] = [v for v in data['vendor_keys'] if isinstance(v, str)]
    return result


def parse_files(text):
    """{path: signed(bool)} from `sbctl verify --json` / `sbctl list-files --json` (list of objects) or the plain text
    of `sbctl verify` ("✓ /boot/x is signed" / "✗ /boot/x is not signed"). Unknown shapes give {}."""
    found = {}
    data = _json(text)
    if isinstance(data, dict):
        data = data.get('files') if isinstance(data.get('files'), list) else [data]
    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict):
                continue
            path = next((entry[k] for k in ('file_name', 'file', 'path') if isinstance(entry.get(k), str)), None)
            signed = next((entry[k] for k in ('is_signed', 'signed') if isinstance(entry.get(k), bool)), None)
            if path and signed is not None:
                found[path] = signed
        return found
    for line in (text or '').splitlines():
        match = re.match(r'^\s*([✓✗])\s+(/\S.*?)\s+is\s+(not\s+)?signed\b', line)
        if match:
            found[match[2]] = match[1] == '✓' and not match[3]
    return found


def keys_info(root):
    """{'present': bool, 'dir': str, 'guid': str}: first key directory that holds a PK.key (never created here)."""
    for relative in KEY_DIRS:
        base = Path(root) / relative
        if (base / 'keys/PK/PK.key').is_file() or (base / 'PK/PK.key').is_file():
            try:
                guid = (base / 'GUID').read_text().strip()
            except OSError:
                guid = ''
            return {'present': True, 'dir': '/' + relative, 'guid': guid}
    return {'present': False, 'dir': '', 'guid': ''}


def guid_in_db(root, guid):
    """True when the firmware db holds a certificate whose owner GUID is this key set's GUID."""
    try:
        wanted = uuid.UUID(guid).bytes_le
    except (ValueError, AttributeError, TypeError):
        return None
    data = efivar(root, 'db')
    return None if data is None else wanted in data


def bootloader_name(root):
    """'systemd-boot', 'grub', 'refind', 'limine' or 'unknown' (installer record first, then files on the ESP)."""
    try:
        name = json.loads((Path(root) / INSTALLATION).read_text()).get('bootloader')
        if name in ('grub', 'limine', 'systemd-boot', 'refind'):
            return name
    except (OSError, ValueError, AttributeError):
        pass
    boot = Path(root) / 'boot'
    if (boot / 'loader/entries').is_dir() and any((boot / p).exists() for p in ('EFI/systemd', 'loader/loader.conf')):
        return SUPPORTED_LOADER
    if (boot / 'EFI/refind').is_dir():
        return 'refind'
    if (boot / 'EFI/limine').is_dir() or (boot / 'limine.conf').exists() or (boot / 'limine.cfg').exists():
        return 'limine'
    if (boot / 'EFI/grub').is_dir() or (boot / 'grub').is_dir():
        return 'grub'
    return 'unknown'


def signing_files(root, esp=None):
    """Files to sign, in order: [{'path', 'kind', 'save': bool}]. Only files that exist. 'save' = register with sign -s so
    sbctl's pacman hook re-signs them; restore-point copies are static copies and are signed without -s (no stale database
    entries when sdboot_snapshots.py removes them)."""
    esp = Path(esp) if esp else Path(root) / 'boot'
    candidates = [('EFI/systemd/systemd-bootx64.efi', 'bootloader', True), ('EFI/BOOT/BOOTX64.EFI', 'bootloader', True)]
    for kernel in sorted(esp.glob('vmlinuz-linux*'), key=lambda p: (p.name != 'vmlinuz-linux-cachyos', p.name)):
        if KERNEL.fullmatch(kernel.name):
            candidates.append((kernel.name, 'kernel', True))
    candidates.append(('EFI/Linux/cachyos-recovery.efi', 'recovery', True))
    for kernel in sorted(esp.glob('windoesnot-restore/*/vmlinuz')):
        candidates.append((str(kernel.relative_to(esp)), 'restore-point', False))
    result = []
    for relative, kind, save in candidates:
        path = esp / relative
        if path.is_file() and not path.is_symlink():
            result.append({'path': str(path), 'kind': kind, 'save': save})
    return result


def status(root='/', runner=default_runner, anchor=DEFAULT_ANCHOR):
    """Read-only snapshot. Never raises for a missing tool or odd output."""
    root = Path(root)
    uefi = (root / 'sys/firmware/efi').is_dir()
    secure, setup = efivar(root, 'SecureBoot'), efivar(root, 'SetupMode')
    rc, out = runner([SBCTL, 'status', '--json'], 20)
    installed_tool = rc not in (126, 127)
    sbctl = parse_sbctl_status(out) if rc == 0 else parse_sbctl_status('')
    keys = keys_info(root)
    present = keys['present'] or sbctl['installed'] is True
    guid = keys['guid'] or sbctl['guid']
    owner = ''
    if present:
        owner = 'windoesnot' if (root / MARKER).is_file() else ('cachyos-secureboot' if keys['dir'] == '/usr/share/secureboot' else 'other')
    verify = {}
    if installed_tool and present and uefi:
        rc, out = runner([SBCTL, 'verify', '--json'], 30)
        verify = parse_files(out) if rc in (0, 1) else {}
        if not verify:
            rc, out = runner([SBCTL, 'verify'], 30)
            verify = parse_files(out)
    files = signing_files(root)
    known = {f['path'] for f in files if f['save']}
    in_db = sorted(known & set(verify))
    return {
        'uefi': uefi,
        'secure_boot': None if secure is None else secure[0] == 1,
        'setup_mode': None if setup is None else setup[0] == 1,
        'sbctl_installed': installed_tool,
        'keys_present': present,
        'keys_dir': keys['dir'],
        'keys_owner': owner,            # '' | 'windoesnot' | 'cachyos-secureboot' | 'other'
        'enrolled': guid_in_db(root, guid) if present else False,   # None = cannot tell
        'vendor_keys': sbctl['vendor_keys'],
        'bootloader': bootloader_name(root),
        'windows': (root / 'boot/EFI/Microsoft').is_dir(),   # BitLocker warning in the wizard
        'files': files,
        'verified': verify,
        'unsigned': sorted(p for p in in_db if not verify[p]),
        'unregistered': sorted(known - set(verify)) if present and verify is not None else [],
        'anchor': anchor if anchor in ANCHORS else DEFAULT_ANCHOR,
    }


def _argv(*args):
    return [SBCTL, *args]


def plan(state, keep_microsoft=True):
    """Ordered steps and what blocks. Pure function of status().
    -> {'supported': bool, 'blocked': reason|'', 'anchor': str, 'complete': bool, 'next': step id|'',
        'steps': [{'id', 'anchor_step', 'argv', 'done', 'blocked'}], 'notes': [...]}
    Reasons: no-uefi, unsupported-loader:<name>, no-sbctl, not-setup-mode, anchor-not-implemented, no-keys, secure-boot-unreadable."""
    notes = []
    loader = state.get('bootloader', 'unknown')
    anchor = state.get('anchor') if state.get('anchor') in ANCHORS else DEFAULT_ANCHOR
    blocked = ''
    if not state.get('uefi'):
        blocked = 'no-uefi'
    elif loader != SUPPORTED_LOADER:
        blocked = 'unsupported-loader:' + loader
    elif not state.get('sbctl_installed'):
        blocked = 'no-sbctl'
    keys = bool(state.get('keys_present'))
    enrolled = state.get('enrolled') is True
    if keys and state.get('keys_owner') in ('other', 'cachyos-secureboot'):
        notes.append('foreign-keys-reused')
    enroll_block = ''
    if not keys:
        enroll_block = 'no-keys'
    elif anchor == 'enroll-mok':
        enroll_block = 'anchor-not-implemented'
    elif state.get('setup_mode') is None:
        enroll_block = 'secure-boot-unreadable'
    elif state.get('setup_mode') is False and not enrolled:
        enroll_block = 'not-setup-mode'
    sign_block = '' if keys else 'no-keys'
    enroll_args = ('enroll-keys', '--microsoft') if keep_microsoft else ('enroll-keys',)
    signed_all = bool(state.get('files')) and not state.get('unsigned') and not state.get('unregistered')
    steps = [
        {'id': 'create-keys', 'anchor_step': False, 'argv': _argv('create-keys'), 'done': keys, 'blocked': blocked},
        {'id': 'enroll-keys', 'anchor_step': True, 'argv': _argv(*enroll_args), 'done': keys and enrolled,
         'blocked': blocked or enroll_block},
        {'id': 'sign-all', 'anchor_step': False, 'argv': _argv('sign', '-s', '<file>'), 'done': keys and signed_all,
         'blocked': blocked or sign_block},
        {'id': 'verify', 'anchor_step': False, 'argv': _argv('verify'), 'done': False, 'blocked': blocked or sign_block},
    ]
    complete = all(s['done'] for s in steps[:3]) and bool(state.get('secure_boot'))
    pending = next((s['id'] for s in steps[:3] if not s['done']), '')
    return {'supported': not blocked, 'blocked': blocked, 'anchor': anchor, 'complete': complete,
            'next': pending, 'steps': steps, 'notes': notes}


def run_step(step, root='/', runner=default_runner, executor=None, now=None):
    """Perform ONE step after re-checking everything. executor(argv, timeout) must raise on failure (default: runner,
    raising RuntimeError on a non-zero exit). Returns {'step', 'reboot', 'signed'?, 'output'?}. Raises ValueError when blocked."""
    if step not in STEP_IDS:
        raise ValueError('Unknown step')

    def execute(argv, timeout=120):
        if executor:
            return executor(argv, timeout)
        rc, out = runner(argv, timeout)
        if rc != 0:
            raise RuntimeError(f'{Path(argv[0]).name}: exit {rc}')
        return out

    state = status(root, runner)
    current = plan(state)
    entry = next(s for s in current['steps'] if s['id'] == step)
    if entry['blocked']:
        raise ValueError('Blocked: ' + entry['blocked'])
    if step == 'create-keys':
        if state['keys_present']:
            raise ValueError('Keys already exist and are never overwritten')
        execute(entry['argv'], 120)
        marker = Path(root) / MARKER
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({'created_by': 'windoesnot', 'time': int(time.time() if now is None else now)}) + '\n')
        return {'step': step, 'reboot': False}
    if step == 'enroll-keys':
        if entry['done']:
            raise ValueError('Keys are already enrolled')
        execute(entry['argv'], 120)
        return {'step': step, 'reboot': True}
    if step == 'sign-all':
        failed = []
        for item in state['files']:
            argv = _argv('sign', '-s', item['path']) if item['save'] else _argv('sign', item['path'])
            try:
                execute(argv, 120)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                failed.append(f"{item['path']}: {error}")
        if failed:
            raise RuntimeError('Signing failed for ' + '; '.join(failed))
        return {'step': step, 'reboot': False, 'signed': [f['path'] for f in state['files']]}
    rc, out = runner(entry['argv'], 120)   # read-only; a non-zero exit only means something is unsigned
    found = parse_files(out)
    return {'step': step, 'reboot': False, 'verified': found, 'ok': rc == 0 and bool(found) and all(found.values())}


def restore_signing_active(root='/', runner=default_runner):
    """Guard for sdboot_snapshots.py: True only when Secure Boot is ON, sbctl exists and has a key set. Otherwise nothing is signed."""
    secure = efivar(root, 'SecureBoot')
    if secure is None or secure[0] != 1 or not keys_info(root)['present']:
        return False
    return runner([SBCTL, '--version'], 10)[0] == 0


def sign_restore_copy(path, root='/', runner=default_runner):
    """Sign one restore-point kernel copy with the existing keys (no database entry). Returns True when signed."""
    return runner([SBCTL, 'sign', str(path)], 60)[0] == 0
