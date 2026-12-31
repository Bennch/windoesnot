#!/usr/bin/python3 -I
"""Security hardening levels (sysctl drop-ins). Standard library only.

Three shipped files (standard/strict/maximum.conf) set security keys and nothing else;
performance tuning stays with cachyos-settings. The chosen level is installed by copying
exactly one file to /etc/sysctl.d/99-windoesnot-hardening.conf. Reading needs no root;
writing is done by system_tools.py (action hardening-set), which calls apply_level().
Paths and the command runner are injectable for tests."""
import os
import re
import subprocess
import uuid
from pathlib import Path

LEVELS = ('standard', 'strict', 'maximum')
CHOICES = ('default',) + LEVELS
SHARE_DIR = Path('/usr/share/windoesnot/hardening')
TARGET = Path('/etc/sysctl.d/99-windoesnot-hardening.conf')
PROC_SYS = Path('/proc/sys')
KEY = re.compile(r'[a-z0-9_]+(?:\.[a-z0-9_]+)+\Z')

DESCRIPTIONS = {
    'default': {
        'de': 'Keine eigenen Einstellungen: es gelten die Voreinstellungen von CachyOS und des Kernels.',
        'en': 'No settings of our own: the CachyOS and kernel defaults apply.'},
    'standard': {
        'de': 'Sinnvolle Grundabsicherung ohne Nebenwirkungen: Kernel-Adressen und Kernel-Log verbergen, Schutz vor '
              'Link-Tricks in /tmp, ICMP-Umleitungen und Broadcast-Pings ignorieren. Spiele, Browser, Container und VMs laufen unverändert.',
        'en': 'Sensible baseline without side effects: hide kernel addresses and the kernel log, protect against link tricks '
              'in /tmp, ignore ICMP redirects and broadcast pings. Games, browsers, containers and VMs run unchanged.'},
    'strict': {
        'de': 'Wie Standard, zusätzlich: eBPF für normale Nutzer aus, gehärteter eBPF-JIT, strengere /tmp-Regeln, '
              'ptrace nur auf eigene Kindprozesse, Protokollierung gefälschter Absenderadressen. Im Alltag und beim Spielen nicht spürbar.',
        'en': 'Like Standard, plus: eBPF off for normal users, hardened eBPF JIT, stricter /tmp rules, ptrace only on your own '
              'child processes, logging of spoofed source addresses. Not noticeable in daily use or gaming.'},
    'maximum': {
        'de': 'Wie Strikt, zusätzlich: kein kexec, perf für normale Nutzer gesperrt, ptrace nur für root, TTY-Module nicht automatisch laden. '
              'Achtung: Debugger (gdb, strace), Profiler und manche Wine-/Proton-Setups können nicht mehr funktionieren. '
              'Zurücksetzen wirkt vollständig erst nach einem Neustart.',
        'en': 'Like Strict, plus: no kexec, perf blocked for normal users, ptrace for root only, no automatic TTY module loading. '
              'Warning: debuggers (gdb, strace), profilers and some Wine/Proton setups may stop working. '
              'Going back takes full effect only after a restart.'},
}


def parse_conf(text):
    """key = value lines of a sysctl drop-in as a dict; comments and blank lines are ignored."""
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in '#;':
            continue
        key, sep, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if not sep or not KEY.match(key):
            raise ValueError('Invalid sysctl line: ' + line[:80])
        values[key] = value
    return values


def load_levels(share_dir=SHARE_DIR):
    return {level: parse_conf((Path(share_dir) / (level + '.conf')).read_text()) for level in LEVELS}


def validate_level(level):
    if type(level) is not str or level not in CHOICES:
        raise ValueError('Unsupported protection level')
    return level


def list_levels():
    return [{'id': level, 'description': dict(DESCRIPTIONS[level])} for level in CHOICES]


def detect(share_dir=SHARE_DIR, target=TARGET):
    """'default' when our drop-in is absent, a level name when it matches a shipped file, else 'custom'."""
    try:
        text = Path(target).read_text()
    except FileNotFoundError:
        return 'default'
    except OSError:
        return 'unknown'
    try:
        current = parse_conf(text)
        levels = load_levels(share_dir)
    except (OSError, ValueError):
        return 'custom'
    for level in LEVELS:
        if levels[level] == current:
            return level
    return 'custom'


def runtime_value(key, proc_sys=PROC_SYS):
    if not KEY.match(key):
        return None
    try:
        return ' '.join((Path(proc_sys) / key.replace('.', '/')).read_text().split())
    except OSError:
        return None


def status(share_dir=SHARE_DIR, target=TARGET, proc_sys=PROC_SYS):
    """{'level', 'active': bool|None, 'keys': n, 'matching': n, 'mismatched': [...], 'missing': [...]}.
    The runtime check compares /proc/sys with the keys of the configured level: a key can be
    overridden by a later sysctl file or be absent (e.g. Yama not built in)."""
    level = detect(share_dir, target)
    result = {'level': level, 'active': None, 'keys': 0, 'matching': 0, 'mismatched': [], 'missing': []}
    if level not in LEVELS:
        return result
    expected = load_levels(share_dir)[level]
    result['keys'] = len(expected)
    for key, want in expected.items():
        have = runtime_value(key, proc_sys)
        if have is None:
            result['missing'].append(key)
        elif have == ' '.join(want.split()):
            result['matching'] += 1
        else:
            result['mismatched'].append(key)
    result['active'] = not result['mismatched'] and not result['missing']
    return result


def atomic_write(path, text, mode=0o644):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.windoesnot-' + uuid.uuid4().hex)
    try:
        with temporary.open('x') as out:
            os.chmod(temporary, mode)
            out.write(text); out.flush(); os.fsync(out.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _run(args, timeout=30):
    # sysctl exits 1 when a single key is missing (e.g. Yama absent) although the rest was applied.
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,
                            env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
    return result.returncode, (result.stderr or result.stdout or '').strip()[-1500:]


def apply_level(level, share_dir=SHARE_DIR, target=TARGET, runner=_run, writer=atomic_write):
    """Install the drop-in of `level` (idempotent) or remove ours for 'default', then reload sysctl.
    Returns {'reboot': bool, 'level': level, 'warnings': str}; reboot is true when the change relaxes
    restrictions, because some keys (kexec, eBPF, ptrace 3) cannot be lowered at runtime."""
    validate_level(level)
    previous = detect(share_dir, target)
    if level == 'default':
        Path(target).unlink(missing_ok=True)
    else:
        text = (Path(share_dir) / (level + '.conf')).read_text()
        parse_conf(text)
        try:
            same = Path(target).read_text() == text
        except OSError:
            same = False
        if not same:
            writer(Path(target), text)
    code, detail = runner(['/usr/bin/sysctl', '--system'])
    if code not in (0, 1):
        raise RuntimeError('sysctl: exit %d. %s' % (code, detail))
    rank = {'default': 0, 'standard': 1, 'strict': 2, 'maximum': 3}
    relaxed = previous in rank and rank[level] < rank[previous] or previous == 'custom' and level == 'default'
    return {'reboot': bool(relaxed), 'level': level, 'warnings': detail if code == 1 else ''}
