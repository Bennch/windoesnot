#!/usr/bin/python3 -I
"""Fingerprint login: reader detection and enrollment through fprintd (no root), and the PAM wiring
that system_tools.py applies as root (action fingerprint-pam-set).

User part (no root: fprintd authorises every user for their own prints by its own polkit rules):
    fingerprint.py status           JSON {reader, enrolled, pam: {sudo, lock, login}}
    fingerprint.py enroll <finger>  JSON lines {"event": "stage"|"retry"|"done", ...}
    fingerprint.py delete           delete all enrolled fingers of the caller
    fingerprint.py verify           {"match": bool}

PAM part: one managed block `auth sufficient pam_fprintd.so` is inserted as the first auth line of
/etc/pam.d/sudo, /etc/pam.d/hyprlock and optionally /etc/pam.d/sddm. It is never `required` and no
existing line is removed, so the password keeps working. Turning it off removes exactly that block.
The block carries `timeout=10 max-tries=1`. That bounds a reader that is present but not answering;
a hung fprintd daemon is still bound only by the D-Bus call timeout (about 25 s), which we cannot change.
"""
import json
import os
import pwd
import queue
import re
import stat
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ENV = {'PATH': '/usr/bin:/bin', 'LANG': 'C', 'LC_ALL': 'C'}
FINGERS = tuple(side + '-' + name for side in ('left', 'right')
                for name in ('thumb', 'index-finger', 'middle-finger', 'ring-finger', 'little-finger'))
LIST_TIMEOUT = 8
DELETE_TIMEOUT = 15
VERIFY_TIMEOUT = 30
ENROLL_TIMEOUT = 120
ENROLL_RETRY = ('enroll-retry-scan', 'enroll-swipe-too-short', 'enroll-finger-not-centered', 'enroll-remove-and-retry')
ENROLL_FAILED = ('enroll-failed', 'enroll-data-full', 'enroll-disconnected', 'enroll-unknown-error', 'enroll-duplicate')

PAM_DIR = Path('/etc/pam.d')
PAM_TARGETS = {'sudo': 'sudo', 'lock': 'hyprlock', 'login': 'sddm'}
PAM_MODULE_DIRS = (Path('/usr/lib/security'), Path('/lib/security'), Path('/usr/lib64/security'))
PAM_BACKUP_DIR = Path('/var/lib/windoesnot/pam-backup')
PAM_BEGIN = '# windoesnot-fingerprint: begin (managed by Settings, do not edit)'
PAM_END = '# windoesnot-fingerprint: end'
PAM_LINE = 'auth      sufficient   pam_fprintd.so max-tries=1 timeout=10'
PAM_MAX_BYTES = 64 * 1024
PAM_DIRECTIVE = re.compile(r'-?(auth|account|password|session)\s+(\[[^\]]*\]|\S+)\s+\S+')
PAM_INCLUDE = re.compile(r'@include\s+\S+')


# ---------------------------------------------------------------- fprintd (no root)

def default_runner(argv, timeout):
    """Returns (returncode, stdout+stderr). Raises OSError / subprocess.TimeoutExpired."""
    result = subprocess.run(list(argv), env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            timeout=timeout)
    return result.returncode, (result.stdout or '') + (result.stderr or '')


def current_user():
    return pwd.getpwuid(os.getuid()).pw_name


def valid_user(user):
    return isinstance(user, str) and re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}\$?', user) is not None


def valid_finger(finger):
    return finger in FINGERS


def parse_list(code, text):
    """fprintd-list output -> {'reader': bool, 'enrolled': [finger, ...]}."""
    low = text.lower()
    if 'no devices available' in low or 'nosuchdevice' in low:
        return {'reader': False, 'enrolled': []}
    reader = code == 0 and any(mark in low for mark in
                               ('using device', 'found ', 'fingerprints for user', 'has no fingerprints enrolled'))
    enrolled = []
    if reader:
        for line in text.splitlines():
            match = re.fullmatch(r'\s*-\s*(?:#\d+:\s*)?([a-z-]+)\s*', line)
            if match and match.group(1) in FINGERS and match.group(1) not in enrolled:
                enrolled.append(match.group(1))
    return {'reader': reader, 'enrolled': enrolled}


def detect(user=None, runner=default_runner):
    user = user or current_user()
    if not valid_user(user):
        raise ValueError('Invalid user name')
    try:
        code, text = runner(['/usr/bin/fprintd-list', user], LIST_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return {'reader': False, 'enrolled': []}
    return parse_list(code, text)


def delete_all(user=None, runner=default_runner):
    user = user or current_user()
    if not valid_user(user):
        raise ValueError('Invalid user name')
    code, text = runner(['/usr/bin/fprintd-delete', user], DELETE_TIMEOUT)
    return {'ok': code == 0, 'detail': text.strip()[-300:]}


def parse_verify(text):
    low = text.lower()
    if 'verify-match' in low:
        return True
    return False


def verify(runner=default_runner):
    try:
        code, text = runner(['/usr/bin/fprintd-verify'], VERIFY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {'match': False, 'detail': 'timeout'}
    return {'match': parse_verify(text), 'detail': text.strip()[-300:]}


def classify_enroll_line(line):
    """One output line of fprintd-enroll -> event name or None."""
    match = re.search(r'enroll result:\s*([a-z-]+)', line.lower())
    if not match:
        return None
    return match.group(1)


def enroll(finger, user=None, emit=None, spawn=None, timeout=ENROLL_TIMEOUT):
    """Run fprintd-enroll and report progress through emit(dict). Returns the final dict."""
    if not valid_finger(finger):
        raise ValueError('Unknown finger')
    user = user or current_user()
    if not valid_user(user):
        raise ValueError('Invalid user name')
    emit = emit or (lambda event: None)
    spawn = spawn or (lambda argv: subprocess.Popen(argv, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                    stderr=subprocess.STDOUT, text=True, bufsize=1))
    deadline = time.monotonic() + timeout
    proc = spawn(['/usr/bin/fprintd-enroll', '-f', finger, user])
    lines = queue.Queue()

    def pump():
        try:
            for line in proc.stdout:
                lines.put(line)
        finally:
            lines.put(None)
    threading.Thread(target=pump, daemon=True).start()
    stages, final = 0, None
    emit({'event': 'start', 'finger': finger})
    while final is None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            final = {'event': 'done', 'ok': False, 'reason': 'timeout'}
            break
        try:
            line = lines.get(timeout=min(remaining, 1.0))
        except queue.Empty:
            continue
        if line is None:
            final = {'event': 'done', 'ok': False, 'reason': 'ended'}
            break
        result = classify_enroll_line(line)
        if result == 'enroll-stage-passed':
            stages += 1
            emit({'event': 'stage', 'count': stages})
        elif result == 'enroll-completed':
            final = {'event': 'done', 'ok': True, 'count': stages}
        elif result in ENROLL_RETRY:
            emit({'event': 'retry', 'reason': result})
        elif result in ENROLL_FAILED:
            final = {'event': 'done', 'ok': False, 'reason': result}
        elif result is not None:
            final = {'event': 'done', 'ok': False, 'reason': 'enroll-unknown-error'}
        elif 'no devices available' in line.lower() or 'nosuchdevice' in line.lower():
            final = {'event': 'done', 'ok': False, 'reason': 'no-device'}
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    emit(final)
    return final


# ---------------------------------------------------------------- PAM wiring (root)

def pam_line_kind(line):
    stripped = line.strip()
    if not stripped or stripped.startswith('#'):
        return 'skip'
    if PAM_INCLUDE.fullmatch(stripped):
        return 'include'
    match = PAM_DIRECTIVE.match(stripped)
    return match.group(1) if match else None


def resolve_pam_path(name, pam_dir=PAM_DIR):
    """Real file behind /etc/pam.d/<name>. A symlink is followed only while it stays inside pam_dir."""
    path = Path(pam_dir) / name
    try:
        real = path.resolve(strict=True)
    except OSError:
        return None
    base = Path(pam_dir).resolve()
    if real.parent != base:
        raise ValueError(f'{name}: the PAM file is a link to somewhere else, not touching it')
    return real


def read_pam(path, trusted_uid=0):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f'{path.name}: not a regular file')
    if info.st_uid != trusted_uid or info.st_mode & 0o022:
        raise ValueError(f'{path.name}: wrong owner or writable by others')
    if info.st_size > PAM_MAX_BYTES:
        raise ValueError(f'{path.name}: unexpectedly large')
    data = path.read_bytes()
    if b'\0' in data:
        raise ValueError(f'{path.name}: binary content')
    return data.decode('utf-8')


def block_span(lines):
    """(begin, end) indexes of our managed block, or None. Raises when it is broken."""
    begins = [i for i, line in enumerate(lines) if line.strip() == PAM_BEGIN]
    ends = [i for i, line in enumerate(lines) if line.strip() == PAM_END]
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or ends[0] != begins[0] + 2 or lines[begins[0] + 1].strip() != PAM_LINE:
        raise ValueError('The fingerprint block was edited by hand, not touching it')
    return begins[0], ends[0]


def has_foreign_fprintd(lines, span):
    for i, line in enumerate(lines):
        if span and span[0] <= i <= span[1]:
            continue
        if not line.lstrip().startswith('#') and 'pam_fprintd' in line:
            return True
    return False


def pam_enabled_text(text, name='file'):
    lines = text.splitlines(keepends=True)
    span = block_span([l.rstrip('\n') for l in lines])
    if span:
        return text
    kinds = [pam_line_kind(l) for l in lines]
    if None in kinds or 'auth' not in kinds:
        raise ValueError(f'{name}: the PAM file looks unfamiliar, not touching it')
    if has_foreign_fprintd(lines, None):
        raise ValueError(f'{name}: fingerprint is already set up here by hand')
    if not text.endswith('\n'):
        raise ValueError(f'{name}: the PAM file does not end with a newline, not touching it')
    index = kinds.index('auth')
    block = [PAM_BEGIN + '\n', PAM_LINE + '\n', PAM_END + '\n']
    return ''.join(lines[:index] + block + lines[index:])


def pam_disabled_text(text):
    lines = text.splitlines(keepends=True)
    span = block_span([l.rstrip('\n') for l in lines])
    if not span:
        return text
    return ''.join(lines[:span[0]] + lines[span[1] + 1:])


def pam_state_text(text):
    try:
        return block_span([l.rstrip('\n') for l in text.splitlines()]) is not None
    except ValueError:
        return False


def pam_state(pam_dir=PAM_DIR):
    """{sudo, lock, login}: is our block present? Readable without root."""
    state = {}
    for key, name in PAM_TARGETS.items():
        try:
            state[key] = pam_state_text((Path(pam_dir) / name).read_text(encoding='utf-8', errors='replace'))
        except OSError:
            state[key] = False
    return state


def module_exists(module_dirs=PAM_MODULE_DIRS):
    return any((Path(d) / 'pam_fprintd.so').is_file() for d in module_dirs)


def write_atomic(path, text, mode):
    temp = path.with_name(path.name + '.windoesnot-' + uuid.uuid4().hex)
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            out.write(text); out.flush(); os.fsync(out.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def pam_apply(wanted, pam_dir=PAM_DIR, module_dirs=PAM_MODULE_DIRS, backup_dir=PAM_BACKUP_DIR, trusted_uid=0):
    """wanted: {sudo, lock, login} bools. All files are checked first; nothing is written when one is refused."""
    plan = []
    for key, name in PAM_TARGETS.items():
        want = wanted[key]
        real = resolve_pam_path(name, pam_dir)
        if real is None:
            if want:
                raise ValueError(f'{name}: no PAM file for this service')
            continue
        text = read_pam(real, trusted_uid)
        if want:
            if not module_exists(module_dirs):
                raise ValueError('pam_fprintd.so is not installed (package fprintd)')
            new = pam_enabled_text(text, name)
        else:
            new = pam_disabled_text(text)
        if new != text:
            plan.append((name, real, text, new))
    for name, real, text, new in plan:
        if PAM_LINE in new and PAM_LINE not in text:
            backup_dir = Path(backup_dir)
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / (name + '.orig')
            if not backup.exists():
                write_atomic(backup, text, 0o600)
        write_atomic(real, new, real.stat().st_mode & 0o777)
    return pam_state(pam_dir)


# ---------------------------------------------------------------- command line

def status(runner=default_runner):
    result = detect(runner=runner)
    result['module'] = module_exists()
    result['pam'] = pam_state()
    return result


def main(argv):
    out = lambda data: (sys.stdout.write(json.dumps(data) + '\n'), sys.stdout.flush())
    if argv[:1] == ['status'] and len(argv) == 1:
        out(status()); return 0
    if argv[:1] == ['enroll'] and len(argv) == 2:
        result = enroll(argv[1], emit=out)
        return 0 if result['ok'] else 1
    if argv[:1] == ['delete'] and len(argv) == 1:
        result = delete_all(); out(result); return 0 if result['ok'] else 1
    if argv[:1] == ['verify'] and len(argv) == 1:
        result = verify(); out(result); return 0 if result['match'] else 1
    out({'error': 'usage: fingerprint.py status|enroll <finger>|delete|verify'})
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(json.dumps({'error': str(error)})); sys.exit(1)
