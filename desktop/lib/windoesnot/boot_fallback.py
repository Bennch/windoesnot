#!/usr/bin/python3 -I
"""Software fallback after failed boots for Limine and rEFInd (neither has a native boot counter).

Why not "arm on every clean shutdown": a default that points at the fallback entry after EVERY shutdown would boot the
fallback every time. The default must only change after boots that did not reach a stable login. So this helper is
armed by the boot itself, in early userspace, and counts like the other loaders do (N = 3 unblessed boots):

  boot-start  windoesnot-boot-fallback.service, early in every boot (state file must exist):
              count += 1. If the previous boot had armed the fallback, this boot IS the fallback boot (or the user chose
              another entry): restore the normal default first and restart the count. When count reaches N the loader
              default is switched to the fallback entry (LTS kernel, escalating to the recovery image if LTS was already
              tried) for the NEXT boot. Nothing is written to the ESP before that point.
  bless       windoesnot-boot-health, after 45 s of a stable graphical login: count = 0, restore the normal default if armed.
  refresh     pacman hook / path unit: while armed, re-resolve the fallback entry after the loader configuration was
              regenerated; if it vanished, restore the default and say why.

Not covered, by design of every bootloader without counters: failures before userspace runs (kernel or initramfs panic, root
not found). Nothing of ours runs then, and a static configuration cannot change itself. docs/ROLLBACK-PARITY.md has the table.

Rules: only active when /var/lib/windoesnot/boot-fallback.json exists (written by the installer for new installations or by an
explicit Settings action; a package update never arms anything). /etc/windoesnot/boot-recovery.disabled is honoured everywhere
(boot-start and refresh then restore the default). Unknown layouts, Limine under Secure Boot (config hash), foreign edits of the
default: refuse, change nothing, say why. Writes are atomic, the previous file is kept in /var/lib/windoesnot/boot-fallback/.
Never fails the boot: every command exits 0 except usage errors.
Not verified on real hardware: Limine's default_entry numbering and rEFInd's substring match of default_selection (see the doc).
"""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

STATE = 'var/lib/windoesnot/boot-fallback.json'
BACKUP_DIR = 'var/lib/windoesnot/boot-fallback'
LOCK = 'var/lib/windoesnot/boot-fallback.lock'
OPT_OUT = 'etc/windoesnot/boot-recovery.disabled'
INSTALLATION = 'var/lib/windoesnot/installation.json'
LIVE_MARKER = 'etc/windoesnot-image-build'
LIMINE_CONF = 'boot/limine.conf'
LIMINE_DEFAULTS = 'etc/default/limine'
REFIND_CONF = 'boot/EFI/refind/refind.conf'
SECURE_BOOT_VAR = 'sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c'
HEALTH_ENABLED = 'etc/systemd/system/boot-complete.target.requires/windoesnot-boot-health.service'
UNITS = ('windoesnot-boot-fallback.service', 'windoesnot-boot-fallback.path')
LIMIT = 3
LOADERS = ('limine', 'refind')
MARKER = '# windoesnot-boot-fallback: armed until the next stable login (windoesnot-boot-health restores the normal default)'
NORMAL_KERNEL = 'vmlinuz-linux-cachyos'
LTS_KERNEL = 'vmlinuz-linux-cachyos-lts'
RECOVERY_UKI = 'cachyos-recovery.efi'
ENV = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8'}


class Refusal(Exception):
    """Nothing was changed. `code` is a stable reason id (the Settings card translates it)."""

    def __init__(self, code, detail=''):
        super().__init__(code + (': ' + detail if detail else ''))
        self.code = code
        self.detail = detail


# ------------------------------------------------------------------------------------------------ files

def atomic_write(path, text, backup_dir=None):
    """Replace `path` in one step (same directory, fsync). The previous content is kept in backup_dir/<name>.pre-arm."""
    path = Path(path)
    if backup_dir is not None and path.is_file():
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        (backup_dir / (path.name + '.pre-arm')).write_bytes(path.read_bytes())
    temporary = path.with_name('.' + path.name + '.windoesnot-tmp')
    try:
        with temporary.open('w') as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        if path.exists():
            try:
                os.chmod(temporary, path.stat().st_mode & 0o7777)
            except OSError:
                pass  # FAT without permissions
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def load_state(root):
    try:
        data = json.loads((Path(root) / STATE).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_state(root, state):
    atomic_write(Path(root) / STATE, json.dumps(state, indent=1, sort_keys=True) + '\n')


def new_state(loader, limit=LIMIT):
    return {'version': 1, 'loader': loader, 'limit': limit, 'count': 0, 'armed': False, 'armed_target': None,
            'escalate': False, 'written': None, 'original': None, 'identity': None, 'boot_id': None, 'error': None}


# ------------------------------------------------------------------------------------------------ Limine

HEADING = re.compile(r'^(/+)(\+?)[ \t]*(.*?)[ \t]*$')
OPTION = re.compile(r'^[ \t]*([A-Za-z_][A-Za-z0-9_]*):[ \t]*(.*?)[ \t]*$')


def limine_parse(text):
    """-> (entries, global_lines). `index` is the 1-based position among ALL heading lines (directories count)."""
    lines = text.split('\n')
    entries = []
    for number, line in enumerate(lines):
        match = HEADING.match(line)
        if match:
            entries.append({'index': len(entries) + 1, 'depth': len(match[1]), 'expanded': bool(match[2]),
                            'title': match[3], 'line': number, 'opts': {}, 'modules': [], 'dir': False, 'parent': None})
        elif entries and not line.lstrip().startswith('#'):
            option = OPTION.match(line)
            if option:
                if option[1] == 'module_path':
                    entries[-1]['modules'].append(option[2])
                if option[1] not in entries[-1]['opts']:
                    entries[-1]['opts'][option[1]] = option[2]
    stack = []
    for entry in entries:
        while stack and stack[-1]['depth'] >= entry['depth']:
            stack.pop()
        if stack:
            entry['parent'] = stack[-1]['index']
            stack[-1]['dir'] = True
        stack.append(entry)
    first = entries[0]['line'] if entries else len(lines)
    return entries, list(enumerate(lines[:first]))


def entry_path(entry):
    return re.sub(r'#.*$', '', entry['opts'].get('path') or entry['opts'].get('kernel_path') or '')


def snapshotish(entry, entries):
    chain, current = [], entry
    while current is not None:
        chain.append(current)
        current = next((e for e in entries if e['index'] == current['parent']), None)
    return any('snapshot' in (e['title'] + ' ' + e['opts'].get('comment', '') + ' ' + entry_path(e)).lower() for e in chain)


def limine_candidates(entries):
    found = {'normal': [], 'lts': [], 'recovery': []}
    for entry in entries:
        if entry['dir'] or snapshotish(entry, entries):
            continue
        path = entry_path(entry).lower()
        base = path.rsplit('/', 1)[-1]
        title = entry['title'].lower()
        if RECOVERY_UKI in path:
            found['recovery'].append(entry)
        elif base == LTS_KERNEL or title == 'linux-cachyos-lts':
            found['lts'].append(entry)
        elif base == NORMAL_KERNEL or title == 'linux-cachyos':
            found['normal'].append(entry)
    return found


def boot_file(root, value, prefix):
    """Only paths on the mounted boot volume can be checked reliably."""
    if not value.startswith(prefix):
        return False
    relative = (value if prefix == '/' else value[len(prefix):]).split('#', 1)[0].strip()
    if not relative.startswith('/') or any(part in ('', '.', '..') for part in relative[1:].split('/')):
        return False
    boot = (Path(root) / 'boot').resolve()
    path = (boot / relative.lstrip('/')).resolve()
    return path.is_relative_to(boot) and path.is_file()


def limine_entry_files_exist(root, entry, kind):
    path = entry_path(entry).strip()
    if kind == 'recovery':
        return (entry['opts'].get('protocol') == 'efi' and
                path.rsplit('/', 1)[-1] == RECOVERY_UKI and boot_file(root, path, 'boot():'))
    modules = entry['modules']
    return (entry['opts'].get('protocol') == 'linux' and
            path.rsplit('/', 1)[-1] == (LTS_KERNEL if kind == 'lts' else NORMAL_KERNEL) and
            bool(modules) and any('initramfs' in module.lower() or 'initrd' in module.lower() for module in modules) and
            boot_file(root, path, 'boot():') and all(boot_file(root, module, 'boot():') for module in modules))


def limine_pick(entries, kind, root=None):
    """The single entry of this kind, or a Refusal. Collapsed directories before it would make the index uncertain."""
    options = limine_candidates(entries)[kind]
    if root is not None:
        options = [entry for entry in options if limine_entry_files_exist(root, entry, kind)]
    if not options:
        raise Refusal('no-' + kind + '-entry')
    if len(options) > 1:
        raise Refusal('ambiguous-entries', kind)
    entry = options[0]
    if any(e['dir'] and not e['expanded'] and e['index'] < entry['index'] for e in entries):
        raise Refusal('unknown-layout', 'collapsed directory before the fallback entry')
    return entry


def limine_globals(lines, name):
    return [(number, line) for number, line in lines if re.match(r'^' + name + r':', line)]


def limine_check(text, entries, global_lines):
    if not entries:
        raise Refusal('unknown-layout', 'no entries in limine.conf')
    for _, line in limine_globals(global_lines, 'remember_last_entry'):
        if re.search(r'(?i):\s*yes\b', line):
            raise Refusal('remember-last-entry')
    if len(limine_globals(global_lines, 'default_entry')) > 1:
        raise Refusal('unknown-layout', 'several default_entry lines')


def identity_of(entry):
    return {'title': entry['title'], 'path': entry_path(entry)}


def limine_find(entries, identity):
    for entry in entries:
        if not entry['dir'] and entry['title'] == identity['title'] and entry_path(entry) == identity['path']:
            return entry
    return None


def limine_armed_line(lines):
    """Index of our default_entry line (the one after the marker), or None."""
    for number, line in enumerate(lines[:-1]):
        if line == MARKER and lines[number + 1].startswith('default_entry:'):
            return number + 1
    return None


def limine_arm(text, kind, state, root=None):
    """-> (new text, record). `record` is merged into the state. Pure."""
    entries, global_lines = limine_parse(text)
    limine_check(text, entries, global_lines)
    target = limine_pick(entries, kind, root)
    lines = text.split('\n')
    ours = limine_armed_line(lines)
    written = str(target['index'])
    if ours is not None:
        lines[ours] = 'default_entry: ' + written
        return '\n'.join(lines), {'written': written, 'armed_target': kind}
    found = limine_globals(global_lines, 'default_entry')
    record = {'written': written, 'armed_target': kind, 'original': None, 'identity': None}
    if found:
        number, line = found[0]
        record['original'] = line.split(':', 1)[1].strip()
        if re.fullmatch(r'[1-9][0-9]*', record['original']):
            original = next((e for e in entries if e['index'] == int(record['original'])), None)
            record['identity'] = identity_of(original) if original and not original['dir'] else None
        lines[number:number + 1] = [MARKER, 'default_entry: ' + written]
    else:
        lines[0:0] = [MARKER, 'default_entry: ' + written]
    return '\n'.join(lines), record


def limine_disarm(text, state):
    """Restore the normal default. Raises Refusal('external-default') when the line is not what we wrote."""
    lines = text.split('\n')
    ours = limine_armed_line(lines)
    if ours is None or lines[ours] != 'default_entry: ' + str(state.get('written')):
        raise Refusal('external-default')
    replacement = []
    original = state.get('original')
    if original is not None:
        value = original
        if state.get('identity'):
            entries, _ = limine_parse('\n'.join(lines[:ours - 1] + lines[ours + 1:]))
            entry = limine_find(entries, state['identity'])
            value = str(entry['index']) if entry else None
        if value is not None:
            replacement = ['default_entry: ' + value]
    lines[ours - 1:ours + 1] = replacement
    return '\n'.join(lines)


def limine_secure_boot_refusal(root, secure_boot):
    if secure_boot is None:
        raise Refusal('secure-boot', 'state of Secure Boot unreadable; limine.conf may be bound to a config hash')
    if secure_boot:
        raise Refusal('secure-boot', 'Secure Boot is on; limine enroll-config binds limine.conf to a hash')
    try:
        defaults = (Path(root) / LIMINE_DEFAULTS).read_text()
    except OSError:
        return
    if re.search(r'(?m)^\s*(?:ENABLE_ENROLL_LIMINE_CONFIG|ENABLE_VERIFICATION)\s*=\s*"?(?:yes|true|1)', defaults):
        raise Refusal('secure-boot', 'limine-entry-tool enrols the config hash (/etc/default/limine)')


# ------------------------------------------------------------------------------------------------ rEFInd

DEFAULT_SELECTION = re.compile(r'^[ \t]*default_selection[ \t]+(.*?)[ \t]*$')
INCLUDE = re.compile(r'^[ \t]*include[ \t]+(\S+)[ \t]*$')
MENUENTRY = re.compile(r'^[ \t]*menuentry[ \t]+(?:"([^"]*)"|(\S+))[ \t]*\{')


def refind_texts(directory, main_text, reader, depth=0):
    """[(relative name, text)] of refind.conf and everything it includes (a missing file is skipped)."""
    result = [('refind.conf', main_text)]
    seen = {'refind.conf'}
    queue = [('refind.conf', main_text)]
    while queue and depth < 4:
        depth += 1
        following = []
        for _, text in queue:
            for line in text.split('\n'):
                match = INCLUDE.match(line)
                if match and match[1] not in seen and '..' not in match[1].split('/') and not match[1].startswith('/'):
                    seen.add(match[1])
                    included = reader(directory / match[1])
                    if included is not None:
                        result.append((match[1], included))
                        following.append((match[1], included))
        queue = following
    return result


def refind_entries(texts):
    entries = []
    for name, text in texts:
        lines = text.split('\n')
        number = 0
        while number < len(lines):
            match = MENUENTRY.match(lines[number])
            if not match:
                number += 1
                continue
            body, level, end = [], lines[number].count('{') - lines[number].count('}'), number + 1
            while end < len(lines) and level > 0:
                level += lines[end].count('{') - lines[end].count('}')
                body.append(lines[end])
                end += 1
            loader = next((m[1] for m in (re.match(r'^[ \t]*loader[ \t]+(\S+)', b) for b in body) if m), '')
            initrds = [m[1] for m in (re.match(r'^[ \t]*initrd[ \t]+(\S+)', b) for b in body) if m]
            volume = any(re.match(r'^[ \t]*volume[ \t]+', b) for b in body)
            entries.append({'title': match[1] if match[1] is not None else match[2], 'loader': loader,
                            'initrds': initrds, 'volume': volume, 'file': name})
            number = end
    return entries


def refind_candidates(entries):
    found = {'normal': [], 'lts': [], 'recovery': []}
    for entry in entries:
        loader = entry['loader'].lower()
        base = loader.rsplit('/', 1)[-1]
        if 'snapshot' in entry['title'].lower() or 'snapshot' in loader:
            continue
        if RECOVERY_UKI in loader:
            found['recovery'].append(entry)
        elif base == LTS_KERNEL:
            found['lts'].append(entry)
        elif base == NORMAL_KERNEL:
            found['normal'].append(entry)
    return found


def refind_entry_files_exist(root, entry, kind):
    loader = entry['loader']
    if entry['volume'] or loader.rsplit('/', 1)[-1] != (RECOVERY_UKI if kind == 'recovery' else
                                                        LTS_KERNEL if kind == 'lts' else NORMAL_KERNEL):
        return False
    if not boot_file(root, loader, '/'):
        return False
    return kind == 'recovery' or (bool(entry['initrds']) and all(boot_file(root, path, '/') for path in entry['initrds']))


def refind_pick(entries, kind, root=None):
    options = refind_candidates(entries)[kind]
    if root is not None:
        options = [entry for entry in options if refind_entry_files_exist(root, entry, kind)]
    if not options:
        raise Refusal('no-' + kind + '-entry')
    if len(options) > 1:
        raise Refusal('ambiguous-entries', kind)
    title = options[0]['title']
    # rEFInd matches default_selection as a case-insensitive substring of the title: exactly one known title may contain it.
    # Snapshot stanzas (refind-btrfs) are generated after our entries and carry the source title as a prefix; they do not count.
    rivals = [e for e in entries if title.lower() in e['title'].lower() and 'snapshot' not in e['title'].lower()]
    if not title or '"' in title or len(rivals) != 1:
        raise Refusal('ambiguous-entries', 'title of the ' + kind + ' entry is not unique')
    return options[0]


def refind_check(directory, main_text, reader):
    texts = refind_texts(directory, main_text, reader)
    for name, text in texts[1:]:
        if any(DEFAULT_SELECTION.match(line) for line in text.split('\n')):
            raise Refusal('unknown-layout', 'default_selection inside ' + name)
    lines = main_text.split('\n')
    if sum(1 for line in lines if DEFAULT_SELECTION.match(line)) > 1:
        raise Refusal('unknown-layout', 'several default_selection lines')
    return refind_entries(texts)


def refind_armed_line(lines):
    for number, line in enumerate(lines[:-1]):
        if line == MARKER and lines[number + 1].lstrip().startswith('default_selection'):
            return number + 1
    return None


def refind_arm(text, kind, state, directory, reader, root=None):
    entries = refind_check(directory, text, reader)
    target = refind_pick(entries, kind, root)
    line = 'default_selection "' + target['title'] + '"'
    lines = text.split('\n')
    ours = refind_armed_line(lines)
    if ours is not None:
        lines[ours] = line
        return '\n'.join(lines), {'written': line, 'armed_target': kind}
    record = {'written': line, 'armed_target': kind, 'original': None, 'identity': None}
    for number, current in enumerate(lines):
        match = DEFAULT_SELECTION.match(current)
        if match:
            record['original'] = current
            lines[number:number + 1] = [MARKER, line]
            return '\n'.join(lines), record
    return text.rstrip('\n') + '\n' + MARKER + '\n' + line + '\n', record


def refind_disarm(text, state):
    lines = text.split('\n')
    ours = refind_armed_line(lines)
    if ours is None or lines[ours] != state.get('written'):
        raise Refusal('external-default')
    lines[ours - 1:ours + 1] = [state['original']] if state.get('original') is not None else []
    return '\n'.join(lines)


# ------------------------------------------------------------------------------------------------ environment

def read_optional(path):
    try:
        return Path(path).read_text()
    except OSError:
        return None


def installed_loader(root):
    try:
        loader = json.loads((Path(root) / INSTALLATION).read_text()).get('bootloader')
    except (OSError, ValueError, AttributeError):
        return ''
    return loader if loader in ('grub', 'limine', 'systemd-boot', 'refind') else ''


def secure_boot_state(root):
    """True / False, or None when it cannot be read. A firmware without the variable has no Secure Boot."""
    path = Path(root) / SECURE_BOOT_VAR
    if not (Path(root) / 'sys/firmware/efi').is_dir():
        return False
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return False
    except OSError:
        return None
    return bool(data) and data[-1] == 1


def config_path(root, loader):
    return Path(root) / (LIMINE_CONF if loader == 'limine' else REFIND_CONF)


def current_boot_id():
    return read_optional('/proc/sys/kernel/random/boot_id') or ''


def running_from_snapshot(cmdline=None):
    text = cmdline if cmdline is not None else (read_optional('/proc/cmdline') or '')
    return '.snapshots' in text or 'rd.live' in text or 'windoesnot.recovery' in text


def arm_text(loader, text, kind, state, root, secure_boot):
    if loader == 'limine':
        limine_secure_boot_refusal(root, secure_boot)
        return limine_arm(text, kind, state, root)
    directory = config_path(root, 'refind').parent
    return refind_arm(text, kind, state, directory, read_optional, root)


def disarm_text(loader, text, state):
    return (limine_disarm if loader == 'limine' else refind_disarm)(text, state)


def choose_kind(root, loader, state):
    """LTS first (it runs our services and clears the armed state itself), the recovery image once LTS was tried."""
    text = read_optional(config_path(root, loader)) or ''
    if loader == 'limine':
        entries = limine_parse(text)[0]
        options = limine_candidates(entries)
        valid = limine_entry_files_exist
    else:
        directory = config_path(root, loader).parent
        entries = refind_entries(refind_texts(directory, text, read_optional))
        options = refind_candidates(entries)
        valid = refind_entry_files_exist
    if not entries:
        raise Refusal('unknown-layout', 'no boot entries found in the configuration')
    order = ['recovery', 'lts'] if state.get('escalate') else ['lts', 'recovery']
    for kind in order:
        if any(valid(root, entry, kind) for entry in options[kind]):
            return kind
    raise Refusal('no-fallback-entry')


def plan(root, loader=None, secure_boot='read', require_health_enabled=False):
    """Check that this system is supported; returns {'loader', 'target'} or raises Refusal. Writes nothing."""
    root = Path(root)
    loader = loader or installed_loader(root)
    if loader not in LOADERS:
        raise Refusal('unsupported-loader', loader or 'unknown')
    if (root / OPT_OUT).exists():
        raise Refusal('opt-out')
    if (root / LIVE_MARKER).exists():
        raise Refusal('live-session')
    if not (root / 'usr/bin/windoesnot-boot-health').is_file() or \
            (require_health_enabled and not (root / HEALTH_ENABLED).exists()):
        raise Refusal('no-health-service')
    text = read_optional(config_path(root, loader))
    if text is None:
        raise Refusal('unknown-layout', 'no ' + str(config_path(root, loader).relative_to(root)))
    state = {}
    kind = choose_kind(root, loader, state)
    secure = secure_boot_state(root) if secure_boot == 'read' else secure_boot
    arm_text(loader, text, kind, state, root, secure)       # dry run: raises on every unsafe layout
    return {'loader': loader, 'target': kind}


def systemctl(root, *args):
    argv = ['systemctl'] + (['--root=' + str(root)] if str(root) != '/' else []) + list(args)
    return subprocess.run(argv, env=ENV, capture_output=True, text=True, timeout=60, check=False)


def enable(root, loader=None, limit=LIMIT, secure_boot='read', require_health_enabled=False):
    """Create the state file and enable the units. Returns the plan; raises Refusal."""
    root = Path(root)
    found = plan(root, loader, secure_boot, require_health_enabled)
    state = load_state(root)
    created = state is None or state.get('loader') != found['loader']
    if created:
        (root / STATE).parent.mkdir(parents=True, exist_ok=True)
        save_state(root, new_state(found['loader'], limit))
    result = systemctl(root, 'enable', *UNITS)
    if result.returncode:
        if created:
            (root / STATE).unlink(missing_ok=True)
        raise Refusal('units', result.stderr.strip()[-200:])
    return found


def disable(root):
    """Restore the normal default, remove the state file and disable the units."""
    root = Path(root)
    state = load_state(root)
    if state is not None and state.get('armed'):
        disarm(root, state)
        if state.get('armed'):
            raise Refusal('write-failed')
    systemctl(root, 'disable', *UNITS)
    try:
        (root / STATE).unlink()
    except FileNotFoundError:
        pass
    return {'enabled': False}


def configure(bootloader, firmware, root=Path('/')):
    """Installer finish step (new installations only). Returns the changed paths; never raises."""
    root = Path(root)
    if bootloader not in LOADERS or firmware != 'efi':
        return []
    try:
        if load_state(root) is not None:
            return []
        enable(root, bootloader)
        return [str(root / STATE)]
    except Refusal as refusal:
        print('Boot fallback not configured:', refusal, file=sys.stderr)
    except (OSError, subprocess.SubprocessError) as error:
        print('Boot fallback not configured:', error, file=sys.stderr)
    return []


# ------------------------------------------------------------------------------------------------ arming transitions

def arm(root, state, secure_boot='read'):
    """Point the loader default at the fallback entry. Mutates `state`; raises Refusal (state then stays disarmed)."""
    loader = state['loader']
    path = config_path(root, loader)
    text = read_optional(path)
    if text is None:
        raise Refusal('unknown-layout', 'configuration missing')
    kind = choose_kind(root, loader, state)
    secure = secure_boot_state(root) if secure_boot == 'read' else secure_boot
    new_text, record = arm_text(loader, text, kind, state, root, secure)
    if new_text != text:
        try:
            atomic_write(path, new_text, Path(root) / BACKUP_DIR)
        except OSError as error:
            raise Refusal('write-failed', str(error)) from None
    state.update(record)
    state['armed'] = True
    state['error'] = None
    return kind


def disarm(root, state):
    """Restore the normal default. A default somebody else changed is left alone (state only)."""
    loader = state['loader']
    path = config_path(root, loader)
    text = read_optional(path)
    try:
        if text is None:
            raise Refusal('external-default')
        new_text = disarm_text(loader, text, state)
        if new_text != text:
            atomic_write(path, new_text, Path(root) / BACKUP_DIR)
    except OSError:
        state['error'] = 'write-failed'      # still armed: the next blessing or refresh tries again
        return state
    except Refusal as refusal:
        state['error'] = refusal.code
    state.update({'armed': False, 'written': None, 'original': None, 'identity': None})
    return state


def locked(root):
    path = Path(root) / LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open('a')
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def guard(root, state):
    """None when this boot may change things, otherwise the reason it must not."""
    if (Path(root) / LIVE_MARKER).exists():
        return 'live-session'
    return None


def boot_start(root=Path('/'), boot_id=None, secure_boot='read', cmdline=None):
    root = Path(root)
    with locked(root):
        state = load_state(root)
        if state is None:
            return {'action': 'not-enabled'}
        if (root / OPT_OUT).exists():
            if state.get('armed'):
                disarm(root, state)
                save_state(root, state)
            return {'action': 'opt-out'}
        if guard(root, state) or running_from_snapshot(cmdline):
            return {'action': 'skipped'}
        boot_id = boot_id if boot_id is not None else current_boot_id()
        if boot_id and state.get('boot_id') == boot_id:
            return {'action': 'already-counted'}
        state['boot_id'] = boot_id
        result = 'counted'
        if state.get('armed'):
            tried = state.get('armed_target')
            disarm(root, state)
            state['escalate'] = tried == 'lts'
            state['count'] = 0
            result = 'fallback-boot'
        state['count'] = int(state.get('count', 0)) + 1
        if state['count'] >= int(state.get('limit', LIMIT)) and not state.get('armed'):
            try:
                arm(root, state, secure_boot)
                result = 'armed'
            except Refusal as refusal:
                state['error'] = refusal.code
                result = 'refused:' + refusal.code
        save_state(root, state)
        return {'action': result, 'count': state['count']}


def bless(root=Path('/')):
    """Stable graphical login reached: restart counting and restore the normal default."""
    root = Path(root)
    with locked(root):
        state = load_state(root)
        if state is None:
            return {'action': 'not-enabled'}
        before = json.dumps(state, sort_keys=True)
        if state.get('armed'):
            disarm(root, state)
        state.update({'count': 0, 'escalate': False})
        if json.dumps(state, sort_keys=True) != before:
            save_state(root, state)
        return {'action': 'blessed'}


def refresh(root=Path('/'), secure_boot='read'):
    """After a configuration change: keep an armed fallback pointing at a live entry, honour the opt-out."""
    root = Path(root)
    with locked(root):
        state = load_state(root)
        if state is None or not state.get('armed'):
            return {'action': 'idle'}
        if (root / OPT_OUT).exists():
            disarm(root, state)
            save_state(root, state)
            return {'action': 'opt-out'}
        try:
            arm(root, state, secure_boot)
            action = 'rearmed'
        except Refusal as refusal:
            disarm(root, state)
            state['error'] = refusal.code
            action = 'disarmed:' + refusal.code
        save_state(root, state)
        return {'action': action}


def manual_disarm(root=Path('/')):
    root = Path(root)
    with locked(root):
        state = load_state(root)
        if state is None:
            return {'action': 'not-enabled'}
        if state.get('armed'):
            disarm(root, state)
        state.update({'count': 0, 'escalate': False})
        save_state(root, state)
        return {'action': 'disarmed'}


def status(root=Path('/'), secure_boot='read'):
    """Read-only facts for the Settings card (no root needed for the state file, which is world readable)."""
    root = Path(root)
    loader = installed_loader(root)
    state = load_state(root) or {}
    result = {'loader': loader, 'relevant': loader in LOADERS, 'enabled': bool(state), 'armed': bool(state.get('armed')),
              'count': int(state.get('count', 0)), 'limit': int(state.get('limit', LIMIT)),
              'target': state.get('armed_target'), 'optOut': (root / OPT_OUT).exists(), 'error': state.get('error'),
              'supported': False, 'reason': ''}
    if loader not in LOADERS:
        result['reason'] = 'unsupported-loader'
        return result
    config = config_path(root, loader)
    if config.exists() and not os.access(config, os.R_OK):
        result['supported'] = None   # the ESP is root only: the privileged enable action checks the layout itself
        return result
    try:
        plan(root, loader, secure_boot, True)
        result['supported'] = True
    except Refusal as refusal:
        result['reason'] = refusal.code
    return result


def main(argv):
    command = argv[0] if argv else ''
    root = Path('/')
    try:
        if command == 'status':
            print(json.dumps(status(root)))
        elif command in ('boot-start', 'bless', 'refresh', 'disarm'):
            action = {'boot-start': boot_start, 'bless': bless, 'refresh': refresh, 'disarm': manual_disarm}[command]
            try:
                print(json.dumps(action(root)))
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print(json.dumps({'action': 'error', 'detail': str(error)}))
        elif command in ('enable', 'disable'):
            if os.geteuid() != 0:
                raise PermissionError('root only')
            try:
                print(json.dumps(enable(root, require_health_enabled=True) if command == 'enable' else disable(root)))
            except Refusal as refusal:
                print(json.dumps({'refused': refusal.code, 'detail': refusal.detail}))
                return 1
        else:
            print('usage: boot_fallback.py status|boot-start|bless|refresh|disarm|enable|disable', file=sys.stderr)
            return 2
    except (OSError, PermissionError) as error:
        print(json.dumps({'error': str(error)}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
