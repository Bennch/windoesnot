#!/usr/bin/env python3
"""Rescue actions for installed systems, used by the live recovery screen through recovery_env.py.

Safety model: the screen is unprivileged and only calls fixed commands of the root helper. Every function that
touches a disk takes an `Env` (lsblk, command runner, temp directories) so tests can replace all of them.
 * Identity of device and filesystem is probed again immediately before every mutating action; a token handed out by
   the read-only diagnosis must still match, otherwise the action is refused.
 * Inspection mounts are read-only without journal replay (ext4 noload, XFS norecovery, Btrfs nologreplay).
 * No shell. Every command is an argv list with a timeout. Passwords only travel on stdin, never in argv or messages.
 * A mutating action mounts the target (and, for the boot repair, its ESP) under a temporary directory with bind
   mounts for /dev /proc /sys /run and always unmounts it again, also on failure.
"""
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import ExitStack, contextmanager

ENV = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8'}
FILESYSTEMS = ('ext4', 'btrfs', 'xfs')
BOOTLOADERS = ('systemd-boot', 'grub', 'limine', 'refind')
ESP_PARTTYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
ESP_TARGETS = ('/boot', '/efi', '/boot/efi')
DESTINATION_ROOTS = ('/run/media', '/media')
UUID_RE = re.compile(r'[0-9A-Fa-f-]{4,40}')
USER_RE = re.compile(r'[a-z_][a-z0-9_-]{0,31}')
FOLDER_RE = re.compile(r'[^/\x00]{1,255}')
LOADER_FILES = {
    'systemd-boot': ('EFI/systemd/systemd-bootx64.efi', 'EFI/BOOT/BOOTX64.EFI'),
    'grub': ('EFI/*/grubx64.efi', 'EFI/BOOT/BOOTX64.EFI'),
    'limine': ('EFI/limine/limine_x64.efi', 'EFI/BOOT/BOOTX64.EFI'),
    'refind': ('EFI/refind/refind_x64.efi', 'EFI/BOOT/BOOTX64.EFI'),
}
REINSTALL = {
    'systemd-boot': [['bootctl', 'install', '--esp-path={esp}']],
    'grub': [['grub-install', '--target=x86_64-efi', '--efi-directory={esp}', '--bootloader-id={id}'],
             ['grub-mkconfig', '-o', '/boot/grub/grub.cfg']],
    'limine': [['limine-update']],
    'refind': [['refind-install', '--yes']],
}


class RescueError(Exception):
    pass


def language():
    value = os.environ.get('LANG') or ''
    if not value:
        try:
            match = re.search(r'(?m)^LANG=(\S*)', Path('/etc/locale.conf').read_text())
            value = match[1] if match else ''
        except OSError:
            pass
    return 'de' if value.lower().startswith('de') else 'en'


def tr(de, en):
    return de if language() == 'de' else en


# ---------------------------------------------------------------- environment (replaceable in tests)

def default_runner(argv, input=None, timeout=120):
    try:
        return subprocess.run([str(a) for a in argv], env=ENV, input=input, text=True, capture_output=True,
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, '', 'timeout')
    except OSError as error:
        return subprocess.CompletedProcess(argv, 127, '', str(error))


def default_lsblk():
    out = subprocess.check_output(['lsblk', '-J', '-p', '-b', '-o', 'PATH,FSTYPE,UUID,PARTUUID,PARTTYPE,LABEL,SIZE,TYPE,MOUNTPOINTS,PKNAME'],
                                  text=True, timeout=30, env=ENV)
    return json.loads(out)


class Env:
    def __init__(self, lsblk=default_lsblk, runner=default_runner, tempdir=None, efi_present=None, findmnt=None):
        self.lsblk = lsblk
        self.runner = runner
        self.tempdir = tempdir or (lambda: tempfile.TemporaryDirectory(prefix='wdn-rescue-'))
        self.efi_present = efi_present or (lambda: Path('/sys/firmware/efi').is_dir())
        self.findmnt = findmnt or default_findmnt


def default_findmnt():
    out = subprocess.check_output(['findmnt', '-J', '-b', '-o', 'TARGET,FSTYPE,AVAIL,SIZE,SOURCE'], text=True, timeout=30, env=ENV)
    return json.loads(out)


# ---------------------------------------------------------------- block devices

def flatten(data):
    """lsblk -J tree -> flat list of block devices."""
    out = []

    def walk(items):
        for item in items:
            out.append({'path': item.get('path'), 'fstype': item.get('fstype'), 'uuid': item.get('uuid'),
                        'partuuid': item.get('partuuid'), 'parttype': (item.get('parttype') or '').lower(),
                        'label': item.get('label'), 'size': int(item.get('size') or 0), 'type': item.get('type'),
                        'mountpoints': [m for m in (item.get('mountpoints') or []) if m], 'pkname': item.get('pkname')})
            walk(item.get('children') or [])
    walk(data.get('blockdevices') or [])
    return out


def is_live_mount(mountpoint):
    return mountpoint == '/' or mountpoint.startswith(('/run/archiso', '/run/initramfs'))


def candidates(flat):
    """Filesystems that can hold an installed Linux system (not the running live system)."""
    return [d for d in flat if d['fstype'] in FILESYSTEMS and d['uuid'] and
            not any(is_live_mount(m) for m in d['mountpoints'])]


def identity(item):
    return {key: item.get(key) for key in ('path', 'uuid', 'partuuid', 'fstype', 'size')}


def find_device(flat, uuid):
    if not UUID_RE.fullmatch(uuid or ''):
        raise ValueError(tr('Ungültige Systemkennung', 'Invalid system ID'))
    matches = [d for d in candidates(flat) if d['uuid'].lower() == uuid.lower()]
    if len(matches) != 1:
        raise RescueError(tr('System nicht gefunden oder nicht eindeutig', 'System not found or not unique'))
    return matches[0]


def token_for(root_item, esp_item):
    data = json.dumps([identity(root_item), identity(esp_item) if esp_item else None], sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()[:32]


def unchanged(env, root_item, esp_item):
    """Probe again right now; the root filesystem and the ESP must be exactly what was inspected."""
    flat = flatten(env.lsblk())
    now = [d for d in flat if d['path'] == root_item['path']]
    if len(now) != 1 or identity(now[0]) != identity(root_item):
        return False
    if esp_item:
        esp_now = [d for d in flat if d['path'] == esp_item['path']]
        if len(esp_now) != 1 or identity(esp_now[0]) != identity(esp_item):
            return False
    return True


# ---------------------------------------------------------------- mounting

def ro_options(fstype):
    """Read-only, no journal replay, nothing executable."""
    base = 'ro,nodev,noexec,nosuid'
    if fstype == 'ext4':
        return base + ',noload'
    if fstype == 'xfs':
        return base + ',norecovery'
    if fstype == 'btrfs':
        return base + ',rescue=nologreplay,subvolid=5'
    if fstype == 'vfat':
        return base
    raise ValueError('Unsupported filesystem')


def locate_root(top):
    """Directory of the installed root inside a mounted filesystem (Btrfs keeps it in the subvolume @)."""
    for name in ('@', ''):
        candidate = top / name if name else top
        if candidate.is_dir() and not candidate.is_symlink() and (candidate / 'etc/fstab').is_file() and \
           ((candidate / 'etc/os-release').exists() or (candidate / 'usr/lib/os-release').exists()):
            return candidate, name
    return None, None


@contextmanager
def mount_ro(env, device, fstype, at=None):
    with ExitStack() as stack:
        if at is None:
            at = Path(stack.enter_context(env.tempdir()))
        result = env.runner(['mount', '-o', ro_options(fstype), device, str(at)])
        if result.returncode:
            raise RescueError(tr('Der Datenträger lässt sich nicht schreibgeschützt einhängen', 'The disk cannot be mounted read-only'))
        try:
            yield Path(at)
        finally:
            env.runner(['umount', '-l', str(at)])


def parse_fstab(text):
    entries = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        fields = line.split()
        if len(fields) >= 3:
            entries.append({'source': fields[0], 'target': fields[1], 'fstype': fields[2],
                            'options': fields[3] if len(fields) > 3 else ''})
    return entries


def resolve_source(source, flat):
    """fstab source -> block device, or None. UUID/PARTUUID/LABEL/path; ambiguous matches count as unresolved."""
    if '=' in source:
        key, _, value = source.partition('=')
        field = {'UUID': 'uuid', 'PARTUUID': 'partuuid', 'LABEL': 'label'}.get(key.upper())
        if not field:
            return None
        found = [d for d in flat if (d.get(field) or '').lower() == value.strip('"').lower() and value]
    elif source.startswith('/dev/'):
        found = [d for d in flat if d['path'] == source]
    else:
        return None
    return found[0] if len(found) == 1 else None


def esp_entry(fstab):
    """The one vfat entry that mounts the boot partition, else None."""
    found = [e for e in fstab if e['target'] in ESP_TARGETS and e['fstype'] in ('vfat', 'fat', 'msdos')]
    return found[0] if len(found) == 1 else None


def read_record(root):
    try:
        data = json.loads((root / 'var/lib/windoesnot/installation.json').read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('bootloader') not in BOOTLOADERS or data.get('firmware') not in ('efi', 'bios'):
        return None
    return data


def os_name(root):
    for name in ('etc/os-release', 'usr/lib/os-release'):
        try:
            match = re.search(r'(?m)^PRETTY_NAME="?([^"\n]*)"?', (root / name).read_text())
            if match:
                return match[1][:80]
        except OSError:
            pass
    return 'Linux'


@contextmanager
def open_view(env, uuid, with_esp=True):
    """Read-only view of an installed system: root (and its ESP at the fstab mount point) mounted under a temp dir.

    Yields a dict: root (Path), root_item, esp_item (or None), fstab, record, flat, mount_ok.
    """
    flat = flatten(env.lsblk())
    root_item = find_device(flat, uuid)
    with ExitStack() as stack:
        top = stack.enter_context(mount_ro(env, root_item['path'], root_item['fstype']))
        root, subvol = locate_root(top)
        if root is None:
            raise RescueError(tr('Auf diesem Datenträger wurde kein installiertes Linux erkannt', 'No installed Linux system was recognised on this disk'))
        try:
            fstab = parse_fstab((root / 'etc/fstab').read_text())
        except OSError:
            raise RescueError(tr('Die Datei fstab ist nicht lesbar', 'The fstab file cannot be read'))
        entry = esp_entry(fstab)
        esp_item = resolve_source(entry['source'], flat) if entry else None
        esp_ok = False
        if with_esp and esp_item and esp_item['fstype'] == 'vfat' and esp_item['parttype'] == ESP_PARTTYPE:
            mount_point = root / entry['target'].lstrip('/')
            if mount_point.is_dir() and not mount_point.is_symlink():
                stack.enter_context(mount_ro(env, esp_item['path'], 'vfat', mount_point))
                esp_ok = True
        yield {'root': root, 'root_item': root_item, 'esp_item': esp_item, 'esp_target': entry['target'] if entry else None,
               'esp_mounted': esp_ok, 'subvol': subvol, 'fstab': fstab, 'record': read_record(root), 'flat': flat}


# ---------------------------------------------------------------- systems list

def list_systems(env):
    out = []
    for item in candidates(flatten(env.lsblk())):
        try:
            with ExitStack() as stack:
                top = stack.enter_context(mount_ro(env, item['path'], item['fstype']))
                root, _ = locate_root(top)
                if root is None:
                    continue
                record = read_record(root)
                out.append({'id': item['uuid'], 'name': os_name(root), 'device': item['path'], 'fstype': item['fstype'],
                            'bootloader': record['bootloader'] if record else '', 'size': item['size']})
        except RescueError:
            continue
    return {'ok': True, 'systems': out}


# ---------------------------------------------------------------- boot diagnosis

def find_ci(base, relative):
    """Case-insensitive path lookup on a FAT tree; supports one '*' directory component. Returns existing paths."""
    parts = relative.split('/')
    current = [Path(base)]
    for part in parts:
        nxt = []
        for directory in current:
            if not directory.is_dir():
                continue
            for child in directory.iterdir():
                if (part == '*' and child.is_dir()) or child.name.lower() == part.lower():
                    nxt.append(child)
        current = nxt
    return [p for p in current if p.is_file()]


def parse_efibootmgr(text):
    """`efibootmgr -v` -> [{'num','active','label','partuuid','loader'}]; loader lower-case with forward slashes."""
    entries = []
    for line in text.splitlines():
        match = re.match(r'Boot([0-9A-Fa-f]{4})(\*?)\s+(.*)$', line)
        if not match:
            continue
        rest = match[3]
        part = re.search(r'HD\(\d+,GPT,([0-9A-Fa-f-]+),', rest)
        loader = re.search(r'File\(([^)]*)\)', rest)
        entries.append({'num': match[1], 'active': match[2] == '*', 'label': re.split(r'\t|HD\(', rest)[0].strip(),
                        'partuuid': part[1].lower() if part else None,
                        'loader': loader[1].replace('\\', '/').lower() if loader else None})
    return entries


def loader_candidates(esp_tree, bootloader):
    found = []
    for pattern in LOADER_FILES[bootloader]:
        found += find_ci(esp_tree, pattern)
    return found


def check(status, de, en):
    return {'status': status, 'text': tr(de, en)}


def run_checks(root, record, esp_item, esp_mounted, fstab, flat, efi_live, efibootmgr_text, root_mounts):
    """Pure checks over a mounted view of the installed system. Returns a list of {id, status, text}."""
    results = []
    boot = root / 'boot'
    bootloader = record['bootloader'] if record else None
    firmware = record['firmware'] if record else None
    results.append({'id': 'mount', **(check('ok', 'Das Dateisystem lässt sich lesen.', 'The root filesystem can be read.') if root_mounts
                                       else check('bad', 'Das Dateisystem lässt sich nicht einhängen.', 'The root filesystem cannot be mounted.'))})
    if record is None:
        results.append({'id': 'record', **check('warn', 'Die Installation ist nicht von WinDoesNot aufgezeichnet; die Bootloader-Prüfung ist eingeschränkt.',
                                                'The installation record is missing; the bootloader checks are limited.')})
    # kernel + initramfs pairs
    kernels = sorted(p.name[len('vmlinuz-'):] for p in boot.glob('vmlinuz-*') if p.is_file()) if boot.is_dir() else []
    ukis = [p for p in (boot / 'EFI/Linux').glob('*.efi') if 'recovery' not in p.name] if (boot / 'EFI/Linux').is_dir() else []
    if firmware == 'efi' and not esp_mounted and not kernels:
        results.append({'id': 'kernel', **check('bad', 'Die Boot-Partition (ESP) laut fstab ist nicht lesbar, deshalb fehlen die Kernel.',
                                                'The boot partition (ESP) named in fstab is not readable, so the kernels cannot be seen.')})
    elif not kernels and not ukis:
        results.append({'id': 'kernel', **check('bad', 'Es wurde kein Kernel in /boot gefunden.', 'No kernel was found in /boot.')})
    else:
        missing = [k for k in kernels if not (boot / ('initramfs-' + k + '.img')).is_file()]
        if missing:
            results.append({'id': 'kernel', **check('bad', 'Zu diesem Kernel fehlt das Initramfs: ' + ', '.join(missing),
                                                    'The initramfs is missing for kernel: ' + ', '.join(missing))})
        else:
            results.append({'id': 'kernel', **check('ok', str(len(kernels) + len(ukis)) + ' Kernel mit Initramfs gefunden.',
                                                    str(len(kernels) + len(ukis)) + ' kernel(s) with initramfs found.')})
    # bootloader entries
    if bootloader:
        results.append({'id': 'entries', **entries_check(boot, bootloader, firmware)})
    # EFI loader + firmware entry
    if firmware == 'efi' and bootloader:
        loaders = loader_candidates(boot, bootloader) if esp_mounted else []
        if not loaders:
            results.append({'id': 'loader', **check('bad', 'Die EFI-Startdatei des Bootloaders fehlt auf der Boot-Partition.',
                                                    'The bootloader EFI file is missing on the boot partition.')})
        else:
            results.append({'id': 'loader', **check('ok', 'EFI-Startdatei vorhanden.', 'EFI loader file present.')})
        if not efi_live:
            results.append({'id': 'firmware', **check('warn', 'Dieser Start ist kein UEFI-Start; der Firmware-Eintrag lässt sich nicht prüfen.',
                                                      'This session was not started in UEFI mode; the firmware entry cannot be checked.')})
        else:
            wanted = {p.relative_to(boot).as_posix().lower() for p in loaders}
            entries = parse_efibootmgr(efibootmgr_text or '')
            partuuid = (esp_item or {}).get('partuuid')
            match = [e for e in entries if e['active'] and e['loader'] and e['loader'].lstrip('/') in wanted and
                     (not partuuid or e['partuuid'] == partuuid.lower())]
            if match:
                results.append({'id': 'firmware', **check('ok', 'Aktiver Firmware-Eintrag gefunden: ' + match[0]['label'],
                                                          'Active firmware entry found: ' + match[0]['label'])})
            else:
                results.append({'id': 'firmware', **check('bad', 'Kein aktiver Firmware-Eintrag zeigt auf diesen Bootloader.',
                                                          'No active firmware entry points to this bootloader.')})
    # fstab
    unresolved, optional = [], []
    for entry in fstab:
        if entry['source'].partition('=')[0].upper() in ('UUID', 'PARTUUID', 'LABEL') or entry['source'].startswith('/dev/'):
            if resolve_source(entry['source'], flat) is None:
                (optional if 'nofail' in entry['options'].split(',') else unresolved).append(entry['source'])
    if unresolved:
        results.append({'id': 'fstab', **check('bad', 'In fstab fehlen Datenträger: ' + ', '.join(unresolved), 'fstab names disks that are missing: ' + ', '.join(unresolved))})
    elif optional:
        results.append({'id': 'fstab', **check('warn', 'Optionale Datenträger in fstab fehlen: ' + ', '.join(optional), 'Optional disks in fstab are missing: ' + ', '.join(optional))})
    else:
        results.append({'id': 'fstab', **check('ok', 'Alle Datenträger aus fstab sind vorhanden.', 'All disks named in fstab are present.')})
    return results


def entries_check(boot, bootloader, firmware):
    if bootloader == 'systemd-boot':
        entries = sorted((boot / 'loader/entries').glob('*.conf')) if (boot / 'loader/entries').is_dir() else []
        if not entries:
            return check('bad', 'Es gibt keine Startmenü-Einträge (loader/entries).', 'There are no boot menu entries (loader/entries).')
        broken = []
        for entry in entries:
            text = entry.read_text(errors='replace')
            for key in ('linux', 'initrd'):
                for match in re.finditer(r'(?m)^' + key + r'\s+(\S+)', text):
                    if not (boot / match[1].lstrip('/')).is_file():
                        broken.append(entry.name)
        if broken:
            return check('bad', 'Einträge zeigen auf fehlende Dateien: ' + ', '.join(sorted(set(broken))),
                         'Entries point to missing files: ' + ', '.join(sorted(set(broken))))
        return check('ok', str(len(entries)) + ' Startmenü-Einträge in Ordnung.', str(len(entries)) + ' boot menu entries look fine.')
    if bootloader == 'grub':
        if firmware == 'bios' and not (boot / 'grub/i386-pc').is_dir():
            return check('bad', 'GRUB (BIOS) ist nicht in /boot/grub installiert.', 'GRUB (BIOS) is not installed in /boot/grub.')
        cfg = boot / 'grub/grub.cfg'
        if not cfg.is_file() or 'menuentry' not in cfg.read_text(errors='replace'):
            return check('bad', 'grub.cfg fehlt oder enthält keine Einträge.', 'grub.cfg is missing or has no entries.')
        return check('ok', 'grub.cfg mit Einträgen vorhanden.', 'grub.cfg with entries present.')
    names = {'limine': ('limine.conf', 'EFI/BOOT/limine.conf', 'EFI/limine/limine.conf'), 'refind': ('EFI/refind/refind.conf',)}[bootloader]
    if not any(find_ci(boot, n) for n in names):
        return check('bad', 'Die Konfiguration des Bootloaders fehlt.', 'The bootloader configuration is missing.')
    return check('ok', 'Konfiguration des Bootloaders vorhanden.', 'Bootloader configuration present.')


def worst(results):
    order = {'ok': 0, 'warn': 1, 'bad': 2}
    return max((r['status'] for r in results), key=lambda s: order[s], default='ok')


def diagnose(env, uuid):
    """Read-only diagnosis of one installed system. The token identifies device + ESP for a following repair."""
    with open_view(env, uuid) as view:
        efi_live = env.efi_present()
        text = ''
        if efi_live:
            result = env.runner(['efibootmgr', '-v'], timeout=30)
            text = result.stdout if result.returncode == 0 else ''
        checks = run_checks(view['root'], view['record'], view['esp_item'], view['esp_mounted'], view['fstab'], view['flat'],
                            efi_live and bool(text), text, True)
        token = token_for(view['root_item'], view['esp_item'])
        repairable = bool(view['record'] and view['record']['firmware'] == 'efi' and efi_live and view['esp_item'] and
                          view['esp_item']['parttype'] == ESP_PARTTYPE)
        return {'ok': True, 'checks': checks, 'worst': worst(checks), 'token': token, 'can_repair': repairable,
                'name': os_name(view['root'])}


# ---------------------------------------------------------------- chroot plan (repair boot, reset password)

def plan_mounts(work, root_item, esp_item=None, esp_target=None, subvol=''):
    """Ordered (kind, argv) steps: root rw, ESP rw, then the bind mounts a chroot needs."""
    work = str(work)
    options = 'rw,nodev,nosuid'
    if root_item['fstype'] == 'btrfs' and subvol:
        options += ',subvol=' + subvol
    steps = [('root', ['mount', '-o', options, root_item['path'], work])]
    if esp_item is not None:
        steps.append(('esp', ['mount', '-o', 'rw,nodev,noexec,nosuid', esp_item['path'], work + esp_target]))
    steps += [('bind', ['mount', '--rbind', '/dev', work + '/dev']), ('bind', ['mount', '--make-rslave', work + '/dev']),
              ('bind', ['mount', '-t', 'proc', 'proc', work + '/proc']),
              ('bind', ['mount', '--rbind', '/sys', work + '/sys']), ('bind', ['mount', '--make-rslave', work + '/sys']),
              ('bind', ['mount', '--bind', '/run', work + '/run'])]
    return steps


def cleanup_command(work):
    return ['umount', '-R', str(work)]


def grub_bootloader_id(loaders, esp_tree):
    """Directory name under EFI/ of an existing grubx64.efi, so grub-install reuses the same firmware label."""
    for path in loaders:
        parts = path.relative_to(esp_tree).parts
        if len(parts) == 3 and parts[0].lower() == 'efi' and parts[1].lower() != 'boot':
            return parts[1]
    return 'GRUB'


def plan_reinstall(bootloader, esp_target, loader_id='GRUB'):
    if bootloader not in REINSTALL or esp_target not in ESP_TARGETS or not re.fullmatch(r'[A-Za-z0-9_.-]{1,40}', loader_id):
        raise ValueError('Unsupported bootloader or ESP mount point')
    return [[part.format(esp=esp_target, id=loader_id) for part in cmd] for cmd in REINSTALL[bootloader]]


def disk_and_partition(env, esp_item):
    """('/dev/sda', 1) for an ESP like /dev/sda1 or /dev/nvme0n1p1, from lsblk PKNAME and sysfs."""
    disk = esp_item.get('pkname')
    name = Path(esp_item['path']).name
    try:
        number = int(Path('/sys/class/block/' + name + '/partition').read_text())
    except (OSError, ValueError):
        raise RescueError(tr('Die Partitionsnummer der ESP ist unbekannt', 'The partition number of the ESP is unknown'))
    if not disk:
        raise RescueError(tr('Die Festplatte der ESP ist unbekannt', 'The disk of the ESP is unknown'))
    return disk, number


def plan_firmware_entry(disk, number, loader, label='WinDoesNot'):
    if not re.fullmatch(r'/dev/[A-Za-z0-9/_.-]{1,60}', disk) or number < 1 or not re.fullmatch(r'/EFI/[A-Za-z0-9_./-]{1,100}', loader):
        raise ValueError('Invalid firmware entry')
    return ['efibootmgr', '--create', '--disk', disk, '--part', str(number), '--loader', loader.replace('/', '\\'), '--label', label]


def fail(result, de, en):
    # Never include stdin-derived text; only our own sentence plus the tool's stderr tail.
    detail = (result.stderr or '').strip().splitlines()[-1:] or ['']
    return RescueError(tr(de, en) + (' (' + detail[0][:200] + ')' if detail[0] else ''))


@contextmanager
def chroot_session(env, steps, work, probe):
    """Run the mount steps (`probe()` runs immediately before the first mutating mount); always unmount again."""
    mounted = False
    try:
        for kind, argv in steps:
            if kind == 'root':
                probe()
            result = env.runner(argv)
            if result.returncode:
                raise fail(result, 'Einhängen fehlgeschlagen', 'Mounting failed')
            mounted = mounted or kind == 'root'
        yield Path(work)
    finally:
        if mounted:
            env.runner(cleanup_command(work))


def repair_boot(env, uuid, token):
    """Reinstall the bootloader of an installed UEFI system and make sure an active firmware entry exists."""
    if not env.efi_present():
        raise RescueError(tr('Die Reparatur braucht einen UEFI-Start des Rettungssystems', 'The repair needs the rescue system to be started in UEFI mode'))
    if not re.fullmatch(r'[0-9a-f]{32}', token or ''):
        raise ValueError(tr('Ungültiger Prüfwert', 'Invalid check value'))
    with open_view(env, uuid) as view:
        record, esp_item = view['record'], view['esp_item']
        if record is None:
            raise RescueError(tr('Das System wird nicht erkannt: Die Installationsaufzeichnung fehlt', 'The system is not recognised: the installation record is missing'))
        if record['firmware'] != 'efi':
            raise RescueError(tr('Nur UEFI-Systeme werden repariert', 'Only UEFI systems can be repaired'))
        if esp_item is None or esp_item['fstype'] != 'vfat' or esp_item['parttype'] != ESP_PARTTYPE or not view['esp_mounted']:
            raise RescueError(tr('Die in fstab genannte ESP wurde nicht gefunden oder ist keine ESP', 'The ESP named in fstab was not found or is not an ESP'))
        if token_for(view['root_item'], esp_item) != token:
            raise RescueError(tr('Der Datenträger hat sich seit der Diagnose verändert', 'The disk changed since the diagnosis'))
        root_item, esp_target, bootloader, subvol = view['root_item'], view['esp_target'], record['bootloader'], view['subvol']
        esp_tree = view['root'] / esp_target.lstrip('/')
        loader_id = grub_bootloader_id(loader_candidates(esp_tree, 'grub'), esp_tree) if bootloader == 'grub' else 'GRUB'
    # The read-only view is closed; everything below works on a fresh read-write mount.
    commands = plan_reinstall(bootloader, esp_target, loader_id)

    def probe():
        if not unchanged(env, root_item, esp_item):
            raise RescueError(tr('Der Datenträger hat sich seit der Diagnose verändert', 'The disk changed since the diagnosis'))
    with env.tempdir() as temporary:
        steps = plan_mounts(temporary, root_item, esp_item, esp_target, subvol or '')
        with chroot_session(env, steps, temporary, probe) as work:
            for command in commands:
                result = env.runner(['chroot', str(work)] + command, timeout=600)
                if result.returncode:
                    raise fail(result, 'Der Bootloader konnte nicht neu installiert werden', 'The bootloader could not be reinstalled')
            esp_tree = work / esp_target.lstrip('/')
            loaders = loader_candidates(esp_tree, bootloader)
            if not loaders:
                raise RescueError(tr('Nach der Installation fehlt die EFI-Startdatei', 'The EFI loader file is missing after the installation'))
            current = env.runner(['efibootmgr', '-v'], timeout=30)
            wanted = {p.relative_to(esp_tree).as_posix().lower() for p in loaders}
            present = [e for e in parse_efibootmgr(current.stdout if current.returncode == 0 else '')
                       if e['active'] and e['partuuid'] == (esp_item['partuuid'] or '').lower() and (e['loader'] or '').lstrip('/') in wanted]
            created = False
            if not present:
                probe()
                disk, number = disk_and_partition(env, esp_item)
                result = env.runner(plan_firmware_entry(disk, number, '/' + loaders[0].relative_to(esp_tree).as_posix()), timeout=30)
                if result.returncode:
                    raise fail(result, 'Der Firmware-Eintrag konnte nicht angelegt werden', 'The firmware entry could not be created')
                created = True
            return {'ok': True, 'bootloader': bootloader, 'firmware_entry_created': created}


# ---------------------------------------------------------------- users, password

def parse_users(passwd_text):
    """Regular login users: uid 1000..59999, a real shell, a safe name and a home below /home."""
    users = []
    for line in passwd_text.splitlines():
        fields = line.split(':')
        if len(fields) < 7 or not USER_RE.fullmatch(fields[0]):
            continue
        try:
            uid = int(fields[2])
        except ValueError:
            continue
        if 1000 <= uid <= 59999 and not fields[6].endswith(('nologin', 'false')) and fields[5] == '/home/' + fields[0]:
            users.append({'name': fields[0], 'uid': uid, 'home': fields[5]})
    return users


def validate_password(password):
    if not isinstance(password, str) or not 1 <= len(password) <= 127:
        raise ValueError(tr('Das Passwort muss 1 bis 127 Zeichen lang sein', 'The password must be 1 to 127 characters'))
    if any(ord(c) < 32 or ord(c) == 127 for c in password):
        raise ValueError(tr('Das Passwort enthält ungültige Zeichen', 'The password contains invalid characters'))
    return password


def reset_password(env, uuid, username, password):
    """Set a new password for an installed regular user. The password goes to chpasswd on stdin only."""
    if not USER_RE.fullmatch(username or ''):
        raise ValueError(tr('Ungültiger Benutzername', 'Invalid user name'))
    validate_password(password)
    with open_view(env, uuid, with_esp=False) as view:
        users = parse_users((view['root'] / 'etc/passwd').read_text())
        if username not in [u['name'] for u in users]:
            raise RescueError(tr('Dieser Benutzer existiert auf dem System nicht', 'This user does not exist on the system'))
        root_item, subvol = view['root_item'], view['subvol']

    def probe():
        if not unchanged(env, root_item, None):
            raise RescueError(tr('Der Datenträger hat sich verändert', 'The disk changed'))
    with env.tempdir() as temporary:
        steps = plan_mounts(temporary, root_item, None, None, subvol or '')
        with chroot_session(env, steps, temporary, probe) as work:
            result = env.runner(['chroot', str(work), 'chpasswd'], input=username + ':' + password + '\n', timeout=60)
            if result.returncode:
                raise RescueError(tr('Das Passwort konnte nicht gesetzt werden', 'The password could not be set'))
            env.runner(['chroot', str(work), 'faillock', '--user', username, '--reset'], timeout=30)  # best effort
            return {'ok': True}


# ---------------------------------------------------------------- rescue files

def list_homes(env, uuid):
    """Users of the system with the visible folders of their home (no symlinks), from a read-only mount."""
    with open_view(env, uuid, with_esp=False) as view:
        result = []
        for user in parse_users((view['root'] / 'etc/passwd').read_text()):
            home = view['root'] / 'home' / user['name']
            folders = []
            if home.is_dir() and not home.is_symlink():
                folders = sorted(c.name for c in home.iterdir() if not c.name.startswith('.') and c.is_dir() and not c.is_symlink())
            result.append({'name': user['name'], 'folders': folders})
        return {'ok': True, 'users': result}


def filter_destinations(findmnt_json, live_home=None):
    """Mounted disks below /run/media or /media (plus the live user's home), with free space."""
    found = []

    def walk(items):
        for item in items:
            target = item.get('target') or ''
            if any(target == r or target.startswith(r + '/') for r in DESTINATION_ROOTS) and target not in DESTINATION_ROOTS:
                found.append({'path': target, 'fstype': item.get('fstype') or '', 'free': int(item.get('avail') or 0)})
            walk(item.get('children') or [])
    walk(findmnt_json.get('filesystems') or [])
    if live_home:
        found.append({'path': str(live_home), 'fstype': '', 'free': shutil.disk_usage(live_home).free if Path(live_home).is_dir() else 0})
    return found


def live_user_home():
    name = os.environ.get('SUDO_USER') or ''
    try:
        return Path(pwd.getpwnam(name).pw_dir) if name and name != 'root' else None
    except KeyError:
        return None


def validate_destination(path, live_home=None, roots=DESTINATION_ROOTS):
    """Destination must be a real (symlink-free) directory under /run/media, /media or the live user's home."""
    if not isinstance(path, str) or not path.startswith('/') or '\x00' in path:
        raise ValueError(tr('Ungültiges Ziel', 'Invalid destination'))
    real = os.path.realpath(path)
    if real != os.path.normpath(path) or not os.path.isdir(real):
        raise ValueError(tr('Das Ziel ist kein gewöhnlicher Ordner', 'The destination is not a plain folder'))
    allowed = [Path(r) for r in roots] + ([Path(live_home)] if live_home else [])
    inside = [a for a in allowed if Path(real) != a and a in Path(real).parents]
    if not inside:
        raise ValueError(tr('Das Ziel muss auf einem eingehängten Datenträger liegen', 'The destination must be on a mounted disk'))
    return Path(real)


def validate_folder(name):
    if not isinstance(name, str) or not FOLDER_RE.fullmatch(name) or name in ('.', '..') or name.startswith('.'):
        raise ValueError(tr('Ungültiger Ordnername', 'Invalid folder name'))
    return name


def tree_size(src):
    total, files = 0, 0
    for entry in os.scandir(src):
        if entry.is_symlink():
            continue
        if entry.is_dir(follow_symlinks=False):
            sub_total, sub_files = tree_size(entry.path)
            total, files = total + sub_total, files + sub_files
        elif entry.is_file(follow_symlinks=False):
            total, files = total + entry.stat(follow_symlinks=False).st_size, files + 1
    return total, files


def copy_tree(src, dst):
    """Copy regular files and directories only. Symlinks and special files are skipped, never followed."""
    copied = skipped = 0
    os.mkdir(dst, 0o700)
    for entry in os.scandir(src):
        target = os.path.join(dst, entry.name)
        if entry.is_symlink():
            skipped += 1
        elif entry.is_dir(follow_symlinks=False):
            sub_copied, sub_skipped = copy_tree(entry.path, target)
            copied, skipped = copied + sub_copied, skipped + sub_skipped
        elif entry.is_file(follow_symlinks=False):
            try:
                source = os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
            except OSError:
                skipped += 1
                continue
            with os.fdopen(source, 'rb') as reader, open(target, 'xb') as writer:
                shutil.copyfileobj(reader, writer, 1024 * 1024)
            try:
                os.utime(target, ns=(entry.stat(follow_symlinks=False).st_atime_ns, entry.stat(follow_symlinks=False).st_mtime_ns))
            except OSError:
                pass
            copied += 1
        else:
            skipped += 1
    return copied, skipped


def rescue_files(env, uuid, username, destination, folders, live_home=None, now=None, roots=DESTINATION_ROOTS):
    """Copy selected home folders of an installed system to a mounted disk, read-only on the source side."""
    if not USER_RE.fullmatch(username or ''):
        raise ValueError(tr('Ungültiger Benutzername', 'Invalid user name'))
    folders = [validate_folder(f) for f in folders]
    if not folders or len(set(folders)) != len(folders):
        raise ValueError(tr('Wähle mindestens einen Ordner', 'Choose at least one folder'))
    target = validate_destination(destination, live_home, roots)
    with open_view(env, uuid, with_esp=False) as view:
        if username not in [u['name'] for u in parse_users((view['root'] / 'etc/passwd').read_text())]:
            raise RescueError(tr('Dieser Benutzer existiert auf dem System nicht', 'This user does not exist on the system'))
        home = view['root'] / 'home' / username
        if home.is_symlink() or not home.is_dir():
            raise RescueError(tr('Der Home-Ordner wurde nicht gefunden', 'The home folder was not found'))
        sources = []
        for name in folders:
            source = home / name
            if source.is_symlink() or not source.is_dir():
                raise RescueError(tr('Ordner nicht gefunden: ', 'Folder not found: ') + name)
            sources.append(source)
        if os.stat(target).st_dev == os.stat(home).st_dev:
            raise RescueError(tr('Das Ziel liegt auf demselben Datenträger wie die Quelle', 'The destination is on the same disk as the source'))
        need = sum(tree_size(s)[0] for s in sources)
        if shutil.disk_usage(target).free < need + 16 * 1024 * 1024:
            raise RescueError(tr('Auf dem Ziel ist nicht genug Platz frei', 'There is not enough free space on the destination'))
        stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
        base = target / ('WinDoesNot-Rettung-' + username + '-' + stamp)
        base.mkdir(mode=0o700)
        copied = skipped = 0
        for source in sources:
            done, left = copy_tree(str(source), str(base / source.name))
            copied, skipped = copied + done, skipped + left
        return {'ok': True, 'copied': copied, 'skipped': skipped, 'folder': str(base)}


# ---------------------------------------------------------------- boot once into recovery (installed, running system)
# The next start only, then the normal default again. Native one-shot where the loader has one (systemd-boot, GRUB). Limine and
# rEFInd have none, but the recovery image is a standalone EFI binary, so the firmware can start it directly: a firmware entry
# that is NOT added to BootOrder plus BootNext (the firmware clears BootNext after one use). Nothing is persisted otherwise.

SYSFS_BLOCK = Path('/sys/class/block')
RECOVERY_UKI = 'EFI/Linux/cachyos-recovery.efi'
RECOVERY_LABEL = 'WinDoesNot Recovery'
SDBOOT_ONCE = {'recovery': ('linux-cachyos-recovery.conf', 'cachyos-recovery.efi.conf'), 'lts': ('linux-cachyos-lts.conf',)}


def recovery_mount(root):
    """/boot or /boot/efi, whichever holds the recovery image; None when there is none."""
    root = Path(root)
    for mount in ('boot', 'boot/efi'):
        if (root / mount / RECOVERY_UKI).is_file():
            return '/' + mount
    return None


def grub_once_ids(cfg_text):
    """{'recovery': id|None, 'lts': id|None} read from the generated grub.cfg, never guessed."""
    recovery = re.search(r"--id\s+'?windoesnot-recovery'?[\s{]", cfg_text)
    submenu = re.search(r"submenu\s+'[^']*'[^{\n]*?(?:\$menuentry_id_option|--id)\s+'(gnulinux-advanced-[0-9A-Za-z-]+)'", cfg_text)
    lts = re.search(r"menuentry\s+'[^']*linux-cachyos-lts[^']*'[^{\n]*?(?:\$menuentry_id_option|--id)\s+'(gnulinux-linux-cachyos-lts-advanced-[0-9A-Za-z-]+)'", cfg_text)
    return {'recovery': 'windoesnot-recovery' if recovery else None,
            'lts': (submenu[1] + '>' + lts[1]) if submenu and lts else None}


def firmware_recovery_entry(env, root):
    """Number (e.g. '0005') of a firmware entry that starts the recovery image; created without touching BootOrder."""
    mount = recovery_mount(root)
    if not mount:
        raise RescueError(tr('Das Wiederherstellungsabbild ist nicht installiert.', 'The recovery image is not installed.'))
    source = env.runner(['findmnt', '-n', '-o', 'SOURCE', '--target', mount], timeout=30).stdout.strip()
    if not re.fullmatch(r'/dev/[A-Za-z0-9/_.-]{1,60}', source):
        raise RescueError(tr('Die Boot-Partition konnte nicht bestimmt werden.', 'The boot partition could not be determined.'))
    facts = dict(re.findall(r'(\w+)="([^"]*)"', env.runner(['lsblk', '-n', '-P', '-o', 'PKNAME,PARTUUID', source], timeout=30).stdout))
    partuuid = facts.get('PARTUUID', '').lower() or None

    def find():
        listing = env.runner(['efibootmgr', '-v'], timeout=30)
        if listing.returncode:
            raise RescueError(tr('efibootmgr ist nicht verfügbar.', 'efibootmgr is not available.'))
        for item in parse_efibootmgr(listing.stdout):
            if item['loader'] == '/' + RECOVERY_UKI.lower() and (not item['partuuid'] or not partuuid or item['partuuid'] == partuuid):
                return item['num']
        return None

    number = find()
    if number:
        return number
    disk = facts.get('PKNAME') or None
    try:
        part = int((SYSFS_BLOCK / Path(source).name / 'partition').read_text())
    except (OSError, ValueError):
        part = 0
    if not disk or part < 1:
        raise RescueError(tr('Datenträger oder Partitionsnummer der Boot-Partition sind unbekannt.', 'Disk or partition number of the boot partition are unknown.'))
    create = plan_firmware_entry('/dev/' + disk, part, '/' + RECOVERY_UKI, RECOVERY_LABEL)
    create[create.index('--create')] = '--create-only'     # never change BootOrder
    result = env.runner(create, timeout=30)
    number = find() if result.returncode == 0 else None
    if not number:
        raise RescueError(tr('Der Firmware-Eintrag konnte nicht angelegt werden.', 'The firmware entry could not be created.'))
    return number


def boot_once_recovery(env=None, bootloader='', firmware=None, root=Path('/'), prefer='recovery'):
    """Select the recovery image (or, where there is none, the LTS kernel) for the next start only.

    -> {'target': 'recovery'|'lts', 'method': ..., 'entry': ...}. Raises RescueError with a reason that fits the user."""
    env = env or Env()
    root = Path(root)
    firmware = firmware or ('efi' if env.efi_present() else 'bios')
    if bootloader not in BOOTLOADERS:
        raise RescueError(tr('Der Bootloader ist unbekannt.', 'The boot loader is unknown.'))
    has_image = firmware == 'efi' and recovery_mount(root) is not None
    wanted = 'recovery' if prefer == 'recovery' and has_image else 'lts'
    if bootloader == 'systemd-boot':
        if firmware != 'efi':
            raise RescueError(tr('systemd-boot braucht UEFI.', 'systemd-boot needs UEFI.'))
        entries = root / 'boot/loader/entries'
        name = next((n for n in SDBOOT_ONCE[wanted] if (entries / n).is_file()), None)
        if not name:
            raise RescueError(tr('Der Startmenü-Eintrag fehlt.', 'The boot menu entry is missing.'))
        argv, method, entry = ['bootctl', 'set-oneshot', name], 'bootctl', name
    elif bootloader == 'grub':
        cfg = root / 'boot/grub/grub.cfg'
        ids = grub_once_ids(cfg.read_text(errors='replace') if cfg.is_file() else '')
        entry = ids[wanted] or (ids['lts'] if wanted == 'recovery' else None)
        wanted = wanted if ids[wanted] else 'lts'
        if not entry:
            raise RescueError(tr('Der GRUB-Eintrag wurde in grub.cfg nicht gefunden.', 'The GRUB entry was not found in grub.cfg.'))
        argv, method = ['grub-reboot', entry], 'grub-reboot'
    else:
        if firmware != 'efi' or not has_image or wanted != 'recovery':
            raise RescueError(tr('Ohne UEFI und Wiederherstellungsabbild ist das bei diesem Bootloader nicht möglich.',
                                 'Without UEFI and the recovery image this is not possible with this boot loader.'))
        entry = firmware_recovery_entry(env, root)
        argv, method = ['efibootmgr', '--bootnext', entry], 'efibootmgr'
    result = env.runner(argv, timeout=30)
    if result.returncode:
        raise RescueError(tr('Der einmalige Start konnte nicht vorgemerkt werden: ', 'The one-time start could not be set: ') + (result.stderr or '').strip()[-200:])
    return {'target': wanted, 'method': method, 'entry': entry}
