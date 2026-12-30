"""Opt-in hibernation (swap file + resume) and the critical-battery policy of UPower.

Pure planning/validation functions live here so they can be tested without root; system_tools.py
runs the plans (it owns the logged `command()` runner and the polkit entry points).

Why this is opt-in and never created by the installer: a swap file of RAM size plus 10 % costs
disk space (16 GB of RAM = 18 GB gone) and constant SSD writes only happen on hibernation, but a
Windows switcher on a 256 GB laptop may never hibernate. Settings > Power offers it instead.

Resume: our initramfs uses the mkinitcpio `systemd` hook (CachyOS /etc/mkinitcpio.conf). systemd
>= 253 stores the swap file location in the EFI variable HibernateLocation when it hibernates and
systemd-hibernate-resume in the initrd reads it back, so no `resume=`/`resume_offset=` kernel
parameter and no bootloader edit is needed on UEFI. On BIOS or with a busybox initramfs a boot
parameter would be needed; we do NOT edit bootloader entries (four bootloaders, LUKS, snapshot
entries) and report `needs-boot-parameter` instead. That is a documented limitation.
"""
import math
import os
import re
from pathlib import Path

GIB = 1024 ** 3
MIB = 1024 ** 2
MIN_FREE_BYTES = 10 * GIB
MIN_FREE_FRACTION = 0.15
SIZE_FACTOR = 1.10          # RAM + 10 %: hibernation images are at most RAM size, the margin covers swapped-out pages
SWAP_PRIORITY = 0           # zram-generator uses 100: the swap file is only reached when zram is full (and for hibernation)
SYSTEMD_MIN = 253           # HibernateLocation EFI variable and btrfs swap file offsets
SWAP_SUBVOLUME = '@swap'
BTRFS_SWAP_DIR = '/swap'
BTRFS_SWAPFILE = '/swap/swapfile'
EXT4_SWAPFILE = '/swapfile'
FSTAB_BEGIN = '# BEGIN windoesnot-hibernate (managed, Settings > Power)'
FSTAB_END = '# END windoesnot-hibernate'

UPOWER_CONF = Path('/etc/UPower/UPower.conf')
CRITICAL_POLICY_FILE = Path('/etc/windoesnot/battery-critical')
CRITICAL_CHOICES = ('auto', 'hibernate', 'hybrid-sleep', 'poweroff')
UPOWER_ACTIONS = {'hibernate': 'Hibernate', 'hybrid-sleep': 'HybridSleep', 'poweroff': 'PowerOff'}
# UPower needs PercentageLow > PercentageCritical > PercentageAction. It only acts at PercentageAction; our user
# daemon (windoesnot-battery-watch) announces earlier and runs the same action after its countdown.
UPOWER_PERCENT = {'UsePercentageForPolicy': 'true', 'PercentageLow': '20', 'PercentageCritical': '7', 'PercentageAction': '3'}


class HibernateError(ValueError):
    pass


# ---------------------------------------------------------------- sizes and preflight

def swap_size(ram_bytes):
    """RAM size plus 10 %, rounded up to whole MiB."""
    if type(ram_bytes) is not int or ram_bytes < 256 * MIB:
        raise HibernateError('Invalid memory size')
    return math.ceil(ram_bytes * SIZE_FACTOR / MIB) * MIB


def preflight(total_bytes, free_bytes, size):
    """Raise unless the disk keeps >= 15 % and >= 10 GiB free after the swap file is created."""
    if min(total_bytes, free_bytes, size) <= 0 or free_bytes > total_bytes:
        raise HibernateError('Invalid disk size')
    left = free_bytes - size
    if left < MIN_FREE_BYTES or left < total_bytes * MIN_FREE_FRACTION:
        raise HibernateError('no-space')
    return left


def parse_meminfo(text):
    match = re.search(r'^MemTotal:\s+(\d+) kB', text, re.M)
    if not match:
        raise HibernateError('Cannot read the memory size')
    return int(match.group(1)) * 1024


# ---------------------------------------------------------------- planning (pure, argv lists)

def validate_uuid(value):
    if type(value) is not str or not re.fullmatch(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}', value):
        raise HibernateError('Invalid filesystem UUID')
    return value


def btrfs_mount_options(root_options):
    """Options of the root mount minus subvolume selectors (same superblock, so they must agree), plus our subvolume."""
    options = [o for o in str(root_options).split(',') if o and not o.startswith(('subvol=', 'subvolid=')) and o not in ('ro', 'defaults')]
    return ','.join(['defaults'] + options + ['subvol=/' + SWAP_SUBVOLUME])


def plan_enable(fstype, size, uuid=None, top_mount='/run/windoesnot-hibernate/top'):
    """argv lists to create the swap file. Btrfs: dedicated top-level @swap subvolume (a sibling of @, like @winmode:
    snapshots of @ never contain it, and the restore refuses nested subvolumes), file made by `btrfs filesystem mkswapfile`
    (NOCOW, no compression, contiguous). ext4: preallocated file."""
    if type(size) is not int or size < GIB or size % MIB:
        raise HibernateError('Invalid swap size')
    if fstype == 'btrfs':
        validate_uuid(uuid)
        return {
            'prepare': [['/usr/bin/mount', '-t', 'btrfs', '-o', 'subvolid=5,nosuid,nodev,noexec', 'UUID=' + uuid, top_mount]],
            'subvolume': ['/usr/bin/btrfs', 'subvolume', 'create', top_mount + '/' + SWAP_SUBVOLUME],
            'release': [['/usr/bin/umount', top_mount]],
            'file': [['/usr/bin/btrfs', 'filesystem', 'mkswapfile', '--size', str(size), BTRFS_SWAPFILE]],
            'swapfile': BTRFS_SWAPFILE,
        }
    if fstype == 'ext4':
        return {
            'file': [['/usr/bin/fallocate', '-l', str(size), EXT4_SWAPFILE],
                     ['/usr/bin/chmod', '600', EXT4_SWAPFILE],
                     ['/usr/bin/mkswap', EXT4_SWAPFILE]],
            'swapfile': EXT4_SWAPFILE,
        }
    raise HibernateError('fs-unsupported')


def plan_activate(swapfile):
    return [['/usr/bin/swapon', swapfile]]


def plan_disable(fstype, top_mount='/run/windoesnot-hibernate/top', uuid=None):
    if fstype == 'btrfs':
        validate_uuid(uuid)
        return {'off': [['/usr/bin/swapoff', BTRFS_SWAPFILE]],
                'unmount': [['/usr/bin/umount', BTRFS_SWAP_DIR]],
                'prepare': [['/usr/bin/mount', '-t', 'btrfs', '-o', 'subvolid=5,nosuid,nodev,noexec', 'UUID=' + uuid, top_mount]],
                'subvolume': ['/usr/bin/btrfs', 'subvolume', 'delete', top_mount + '/' + SWAP_SUBVOLUME],
                'release': [['/usr/bin/umount', top_mount]]}
    if fstype == 'ext4':
        return {'off': [['/usr/bin/swapoff', EXT4_SWAPFILE]], 'remove': EXT4_SWAPFILE}
    raise HibernateError('fs-unsupported')


# ---------------------------------------------------------------- fstab (idempotent, marker block)

def fstab_block(fstype, uuid=None, root_options=''):
    lines = [FSTAB_BEGIN]
    if fstype == 'btrfs':
        validate_uuid(uuid)
        lines.append(f'UUID={uuid} {BTRFS_SWAP_DIR} btrfs {btrfs_mount_options(root_options)} 0 0')
        lines.append(f'{BTRFS_SWAPFILE} none swap defaults,pri={SWAP_PRIORITY} 0 0')
    elif fstype == 'ext4':
        lines.append(f'{EXT4_SWAPFILE} none swap defaults,pri={SWAP_PRIORITY} 0 0')
    else:
        raise HibernateError('fs-unsupported')
    lines.append(FSTAB_END)
    return lines


def fstab_without_block(text):
    out, skipping = [], False
    for line in text.splitlines():
        if line.strip() == FSTAB_BEGIN:
            skipping = True
        elif skipping and line.strip() == FSTAB_END:
            skipping = False
        elif not skipping:
            out.append(line)
    if skipping:
        raise HibernateError('fstab has an unterminated windoesnot-hibernate block')
    return '\n'.join(out).rstrip('\n') + '\n' if out else ''


def fstab_with_block(text, block):
    """Replace (never duplicate) our block. Refuse when the user already has their own swap file entry."""
    base = fstab_without_block(text)
    for line in base.splitlines():
        fields = line.split()
        if len(fields) >= 3 and not line.lstrip().startswith('#') and fields[2] == 'swap' and not fields[0].startswith('/dev/zram'):
            raise HibernateError('swap-exists')
    return base + '\n'.join(block) + '\n'


def has_fstab_block(text):
    return FSTAB_BEGIN in text and FSTAB_END in text


def write_atomic(path, text, mode=0o644):
    temporary = path.with_name(path.name + '.windoesnot-new')
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, 'w') as out:
            out.write(text); out.flush(); os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------- status (read-only, no root)

def systemd_version(text):
    match = re.match(r'systemd (\d+)', text or '')
    return int(match.group(1)) if match else 0


def status(root=Path('/'), run=None, statvfs=os.statvfs):
    """{available, enabled, supported, reason, ...}. `run(argv) -> (returncode, stdout)` is injected (systemctl only).

    available: hibernation works right now (the power menu may show Hibernate).
    enabled:   our swap file is configured and active.
    supported: Settings may offer to enable it.
    reason:    ready | not-enabled | live-session | no-uefi | initramfs-not-systemd | systemd-too-old | fs-unsupported
               | lockdown | kernel-no-hibernate | no-space | swap-exists | not-possible
    """
    root = Path(root)

    def read(relative):
        try:
            return (root / relative).read_text()
        except OSError:
            return ''

    ram = 0
    try:
        ram = parse_meminfo(read('proc/meminfo'))
    except HibernateError:
        pass
    fstab = read('etc/fstab')
    managed = has_fstab_block(fstab)
    swaps = read('proc/swaps')
    active = any(line.split()[0] in (BTRFS_SWAPFILE, EXT4_SWAPFILE) for line in swaps.splitlines()[1:] if line.split())
    result = {'available': False, 'enabled': managed and active, 'supported': False, 'reason': '',
              'ramBytes': ram, 'sizeBytes': swap_size(ram) if ram >= 256 * MIB else 0, 'fs': '', 'freeBytes': 0, 'totalBytes': 0}

    def finish(reason, supported=False):
        result['reason'] = reason
        result['supported'] = supported
        return result

    if (root / 'etc/windoesnot-image-build').exists():
        return finish('live-session')
    fstype = ''
    for line in read('proc/self/mountinfo').splitlines():
        fields = line.split()
        if len(fields) > 9 and fields[4] == '/' and '-' in fields:
            fstype = fields[fields.index('-') + 1]
    result['fs'] = fstype
    try:
        st = statvfs(str(root))
        result['totalBytes'], result['freeBytes'] = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
    except OSError:
        pass
    if not (root / 'sys/firmware/efi').exists():
        return finish('no-uefi')
    hooks = re.findall(r'^\s*HOOKS=\(([^)]*)\)', read('etc/mkinitcpio.conf'), re.M)
    if not hooks or 'systemd' not in hooks[-1].split():
        return finish('initramfs-not-systemd')
    version = 0
    if run:
        code, out = run(['/usr/bin/systemctl', '--version'])
        version = systemd_version(out) if code == 0 else 0
        if version and version < SYSTEMD_MIN:
            return finish('systemd-too-old')
    if 'disk' not in read('sys/power/state').split():
        return finish('kernel-no-hibernate')
    if re.search(r'\[(integrity|confidentiality)\]', read('sys/kernel/security/lockdown')):
        return finish('lockdown')
    if fstype not in ('btrfs', 'ext4'):
        return finish('fs-unsupported')
    if result['enabled']:
        code, out = run(['/usr/bin/systemctl', 'can-hibernate']) if run else (1, '')
        result['available'] = code == 0 and out.strip() == 'yes'
        return finish('ready' if result['available'] else 'not-possible', True)
    if any(len(l.split()) >= 3 and l.split()[2] == 'swap' and not l.startswith('#') and not l.startswith('/dev/zram')
           for l in fstab.splitlines()):
        return finish('swap-exists')
    if result['ramBytes'] and result['totalBytes']:
        try:
            preflight(result['totalBytes'], result['freeBytes'], result['sizeBytes'])
        except HibernateError:
            return finish('no-space')
    return finish('not-enabled', True)


# ---------------------------------------------------------------- critical battery action (UPower)

def critical_action(policy, hibernate_available):
    """UPower's CriticalPowerAction for a policy. Windows hibernates and then shuts down: so do we.
    `auto` = Hibernate when it works, else PowerOff. Never plain Suspend: a suspended laptop at 3 % keeps draining
    and dies without saving anything. HybridSleep (suspend + hibernate image) needs the same swap file, so an explicit
    hibernate/hybrid choice falls back to PowerOff when hibernation is not available."""
    if policy not in CRITICAL_CHOICES:
        raise HibernateError('Unsupported critical battery action')
    if policy == 'poweroff':
        return 'PowerOff'
    if not hibernate_available:
        return 'PowerOff'
    return 'HybridSleep' if policy == 'hybrid-sleep' else 'Hibernate'


def upower_conf_with(text, action):
    """Set the managed keys in the [UPower] section, keeping everything else (comments, other keys) as it is."""
    wanted = {**UPOWER_PERCENT, 'CriticalPowerAction': action}
    lines = text.splitlines()
    seen = set()
    for index, line in enumerate(lines):
        match = re.match(r'^\s*([A-Za-z]+)\s*=', line)
        if match and match.group(1) in wanted and not line.lstrip().startswith('#'):
            if match.group(1) in seen:
                lines[index] = '#' + line
                continue
            seen.add(match.group(1))
            lines[index] = f'{match.group(1)}={wanted[match.group(1)]}'
    missing = ['# WinDoesNot: critical battery policy (Settings > Power)'] + [f'{k}={v}' for k, v in wanted.items() if k not in seen]
    if len(missing) > 1:
        header = next((i for i, l in enumerate(lines) if l.strip() == '[UPower]'), None)
        if header is None:
            lines += ['[UPower]'] + missing
        else:
            lines[header + 1:header + 1] = missing
    return '\n'.join(lines).rstrip('\n') + '\n'


def parse_upower_conf(text):
    values = {}
    for line in text.splitlines():
        match = re.match(r'^\s*([A-Za-z]+)\s*=\s*(\S*)', line)
        if match and not line.lstrip().startswith('#'):
            values.setdefault(match.group(1), match.group(2))
    return values
