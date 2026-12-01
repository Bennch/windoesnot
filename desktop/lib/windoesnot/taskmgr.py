#!/usr/bin/env python3
"""Task Manager backend: reads /proc (injectable root), no third-party modules, no shell.

Grouping: a process belongs to an application by (1) its systemd app scope in /proc/<pid>/cgroup
(`app-<launcher>-<desktop-id>-<n>.scope`, `app-<desktop-id>-<n>.scope`, `app-flatpak-<id>-<n>.scope`),
named from the matching .desktop file; otherwise (2) by the process tree: walk up while the parent has the
same user and is not init/systemd/the session; the topmost process is the application.
CPU % is the share of the whole machine (all cores = 100 %), from the delta of two samples.
"""
import os
from pathlib import Path
import pwd
import re
import signal
import time
import subprocess
import configparser
import json
import shutil
import ctypes

DISK_RE = re.compile(r'^(sd[a-z]+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|nvme\d+n\d+|mmcblk\d+)$')
SCOPE_RE = re.compile(r'^app-(.+?)(?:-\d+)?\.scope$')
BOUNDARY = {'systemd', 'init', 'sddm', 'login', 'sshd', 'hyprland', 'uwsm', 'dbus-daemon', 'dbus-broker-launch',
            'kthreadd', 'su', 'sudo', 'gdm', 'lightdm'}
APP_DIRS = ('/usr/share/applications', '/usr/local/share/applications', '/var/lib/flatpak/exports/share/applications')
UNIT_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.@:-]{0,200}\.service\Z')


def read(path, default=''):
    try:
        return Path(path).read_text(errors='replace')
    except OSError:
        return default


def username(uid, users=None):
    if users and uid in users:
        return users[uid]
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def parse_stat(text):
    """Return (name, state, ppid, ticks, starttime) from /proc/<pid>/stat; the name may contain spaces and ')'."""
    head, _, tail = text.rpartition(')')
    name = head.partition('(')[2]
    fields = tail.split()
    return name, fields[0], int(fields[1]), int(fields[11]) + int(fields[12]), int(fields[19])


def desktop_names(dirs=APP_DIRS, lang='en'):
    """Map desktop id (without .desktop) -> (Name, Icon)."""
    result = {}
    for directory in dirs:
        try:
            files = sorted(Path(directory).glob('*.desktop'))
        except OSError:
            continue
        for file in files:
            name = icon = localized = None
            for line in read(file).splitlines():
                if line.startswith('['):
                    if name is not None and line != '[Desktop Entry]':
                        break
                    continue
                if line.startswith('Name='): name = line[5:]
                elif line.startswith(f'Name[{lang}]='): localized = line.split('=', 1)[1]
                elif line.startswith('Icon='): icon = line[5:]
            if name or localized:
                result.setdefault(file.stem, (localized or name, icon or ''))
    return result


def startup_entries(user_dir=None, system_dirs=None):
    """XDG autostart entries. User overrides win without touching the system entry."""
    user_dir = Path(user_dir or Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'autostart')
    system_dirs = [Path(p) for p in (system_dirs if system_dirs is not None else
                   [Path(p) / 'autostart' for p in os.environ.get('XDG_CONFIG_DIRS', '/etc/xdg').split(':') if p])]
    entries = {}
    system_paths = {}
    system_entries = {}
    for folder in [*system_dirs, user_dir]:
        for path in sorted(folder.glob('*.desktop')):
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.optionxform = str
            try: parser.read(path, encoding='utf-8')
            except (OSError, configparser.Error): continue
            if not parser.has_section('Desktop Entry'): continue
            item = parser['Desktop Entry']
            entries[path.name] = {'id': path.name, 'name': item.get('Name', path.stem),
                                  'command': item.get('Exec', ''), 'enabled': item.get('Hidden', 'false').lower() != 'true',
                                  'path': str(path), 'user': path.parent == user_dir,
                                  'override': item.get('X-WinDoesNot-TaskManager-Override', 'false').lower() == 'true'}
            if path.parent != user_dir:
                system_paths[path.name] = str(path)
                system_entries[path.name] = entries[path.name]
    for entry in entries.values():
        entry['system_path'] = system_paths.get(entry['id'], '')
        if entry['override'] and entry['system_path']:
            entry['name'] = system_entries[entry['id']]['name']
            entry['command'] = system_entries[entry['id']]['command']
    return sorted(entries.values(), key=lambda entry: entry['name'].lower())


def user_startup_units(run=subprocess.run):
    try:
        reply = run(['systemctl', '--user', 'list-unit-files', '--type=service', '--no-legend', '--no-pager'],
                    capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError): return []
    result = []
    for line in reply.stdout.splitlines() if reply.returncode == 0 else []:
        fields = line.split()
        if len(fields) >= 2 and UNIT_RE.fullmatch(fields[0]) and fields[1] in ('enabled', 'disabled'):
            result.append({'id': fields[0], 'name': fields[0], 'command': '', 'enabled': fields[1] == 'enabled',
                           'path': '', 'user': True, 'unit': True})
    return result


def startup_impact(run=subprocess.run):
    """User service startup durations in seconds, when systemd has boot timing data."""
    try:
        reply = run(['systemd-analyze', '--user', 'blame', '--no-pager'], capture_output=True,
                    text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError): return None
    if reply.returncode != 0: return None
    times = {}
    for line in reply.stdout.splitlines():
        match = re.match(r'\s*(\d+(?:\.\d+)?)(ms|s)\s+([^\s]+\.service)\s*$', line)
        if match and UNIT_RE.fullmatch(match.group(3)):
            times[match.group(3)] = float(match.group(1)) / (1000 if match.group(2) == 'ms' else 1)
    return times


def set_startup_enabled(entry, enabled, user_dir=None):
    """Write only a per-user override; preserve the original desktop entry."""
    if entry.get('unit'):
        if not UNIT_RE.fullmatch(entry['id']): raise ValueError('Invalid unit')
        subprocess.run(['systemctl', '--user', 'enable' if enabled else 'disable', entry['id']], check=True, timeout=10)
        return
    if not re.fullmatch(r'[A-Za-z0-9_.+-]+\.desktop', entry['id']): raise ValueError('Invalid desktop id')
    user_dir = Path(user_dir or Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'autostart')
    user_dir.mkdir(parents=True, exist_ok=True)
    destination = user_dir / entry['id']
    if enabled and entry.get('override'):
        destination.unlink(missing_ok=True)
    elif entry['user']:
        raw = destination.read_text()
        match = re.search(r'(?m)^\[Desktop Entry\]\s*$', raw)
        if not match: raise ValueError('Invalid user autostart entry')
        end = re.search(r'(?m)^\[', raw[match.end():])
        end_at = match.end() + end.start() if end else len(raw)
        block = raw[match.end():end_at]
        hidden = 'Hidden=' + ('false' if enabled else 'true')
        if re.search(r'(?m)^Hidden=.*$', block):
            block = re.sub(r'(?m)^Hidden=.*$', hidden, block, count=1)
        else:
            block = block.rstrip('\n') + '\n' + hidden + '\n'
        destination.write_text(raw[:match.end()] + block + raw[end_at:])
    elif enabled:
        return
    else:
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser['Desktop Entry'] = {'Type': 'Application', 'Name': entry['name'], 'Exec': entry['command'], 'Hidden': 'true',
                                   'X-WinDoesNot-TaskManager-Override': 'true'}
        with destination.open('w') as stream: parser.write(stream)


def parse_units(raw, scope):
    result = []
    for line in raw.splitlines():
        fields = line.lstrip(' ●').split(maxsplit=4)
        if len(fields) >= 4 and UNIT_RE.fullmatch(fields[0]):
            result.append({'name': fields[0], 'status': fields[2], 'description': fields[4] if len(fields) > 4 else '',
                           'scope': scope})
    return result


def service_units(run=subprocess.run):
    units = []
    for scope, args in [('system', []), ('user', ['--user'])]:
        try:
            reply = run(['systemctl', *args, 'list-units', '--type=service', '--all', '--no-legend', '--plain', '--no-pager'],
                        capture_output=True, text=True, timeout=5, check=False)
            if reply.returncode != 0: continue
            current = parse_units(reply.stdout, scope)
            files = run(['systemctl', *args, 'list-unit-files', '--type=service', '--no-legend', '--no-pager'],
                        capture_output=True, text=True, timeout=5, check=False)
            starts = {}
            if files.returncode == 0:
                for line in files.stdout.splitlines():
                    fields = line.split()
                    if len(fields) >= 2 and UNIT_RE.fullmatch(fields[0]): starts[fields[0]] = fields[1]
            for entry in current:
                entry['startup'] = starts.get(entry['name'], '')
                entry['pid'] = 0
            active = [entry['name'] for entry in current if entry['status'] == 'active']
            if active:
                details = run(['systemctl', *args, 'show', '-p', 'Id', '-p', 'MainPID', *active],
                              capture_output=True, text=True, timeout=10, check=False)
                pids = {}
                for block in details.stdout.split('\n\n') if details.returncode == 0 else []:
                    fields = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
                    if UNIT_RE.fullmatch(fields.get('Id', '')):
                        try: pids[fields['Id']] = int(fields.get('MainPID', '0'))
                        except ValueError: pass
                for entry in current: entry['pid'] = pids.get(entry['name'], 0)
            units.extend(current)
        except (OSError, subprocess.SubprocessError): pass
    return units


def login_sessions(run=subprocess.run):
    try:
        reply = run(['loginctl', 'list-sessions', '--no-legend', '--no-pager'], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError): return []
    sessions = []
    for line in reply.stdout.splitlines() if reply.returncode == 0 else []:
        fields = line.split()
        if len(fields) >= 3 and fields[0].isdigit() and fields[1].isdigit():
            sessions.append({'session': fields[0], 'uid': int(fields[1]), 'user': fields[2],
                             'seat': fields[3] if len(fields) > 3 else ''})
    return sessions


def interface_addresses(run=subprocess.run):
    try:
        reply = run(['ip', '-j', 'address', 'show'], capture_output=True, text=True, timeout=2, check=False)
        if reply.returncode != 0: return {}
        result = {}
        for item in json.loads(reply.stdout):
            addresses = {'ipv4': [], 'ipv6': []}
            for entry in item.get('addr_info', []):
                key = 'ipv4' if entry.get('family') == 'inet' else 'ipv6' if entry.get('family') == 'inet6' else None
                if key: addresses[key].append(entry.get('local', ''))
            result[item['ifname']] = addresses
        return result
    except (OSError, ValueError, KeyError, subprocess.SubprocessError): return {}


def io_priority(pid):
    """Linux ioprio_get on x86-64: class in the high three bits, level in the low bits."""
    if os.uname().machine != 'x86_64': return ''
    value = ctypes.CDLL(None, use_errno=True).syscall(252, 1, pid)
    if value < 0: return ''
    priority_class = (value >> 13) & 7
    return {0: 'default', 1: 'realtime', 2: 'best-effort', 3: 'idle'}.get(priority_class, '')


class Sampler:
    def __init__(self, root='/proc', uid=None, own_pid=None, clock=time.monotonic, page_size=None, users=None,
                 app_dirs=APP_DIRS, lang='en', sys_root='/sys'):
        self.root = Path(root)
        self.sys_root = Path(sys_root)
        self.uid = os.getuid() if uid is None else uid
        self.own_pid = os.getpid() if own_pid is None else own_pid
        self.clock = clock
        self.page = page_size or os.sysconf('SC_PAGE_SIZE')
        self.users = users
        self.apps = desktop_names(app_dirs, lang)
        self.previous = None
        self.history = {}
        self.device_previous = None

    # --- reading -------------------------------------------------------------------------------
    def cpu_times(self):
        """Return {'cpu': (busy, total), 'cpu0': ...} from /proc/stat."""
        result = {}
        for line in read(self.root / 'stat').splitlines():
            parts = line.split()
            if parts and parts[0].startswith('cpu'):
                values = [int(x) for x in parts[1:9]]
                idle = values[3] + values[4]
                result[parts[0]] = (sum(values) - idle, sum(values))
        return result

    def read_process(self, pid, details=False):
        base = self.root / str(pid)
        try:
            name, state, ppid, ticks, start = parse_stat((base / 'stat').read_text(errors='replace'))
        except (OSError, ValueError, IndexError):
            return None
        status = {}
        for line in read(base / 'status').splitlines():
            key, _, value = line.partition(':')
            status[key] = value.strip()
        uid = int(status.get('Uid', '0').split()[0] or 0)
        statm = read(base / 'statm').split()
        rss = int(statm[1]) * self.page if len(statm) > 1 else 0
        cmd = read(base / 'cmdline').replace('\0', ' ').strip()
        kernel = pid == 2 or ppid == 2 or (statm[:1] == ['0'] and not cmd)
        io = {}
        for line in read(base / 'io').splitlines():
            key, _, value = line.partition(':')
            if key in ('read_bytes', 'write_bytes'):
                try: io[key] = int(value)
                except ValueError: pass
        nice = 0
        if details and self.root == Path('/proc'):
            try: nice = os.getpriority(os.PRIO_PROCESS, pid)
            except (OSError, PermissionError): pass
        return {'pid': pid, 'ppid': ppid, 'name': name, 'state': state, 'uid': uid, 'user': username(uid, self.users),
                'ticks': ticks, 'start': start, 'memory': rss, 'command': cmd or f'[{name}]', 'kernel': kernel,
                'cgroup': read(base / 'cgroup'), 'disk_bytes': io.get('read_bytes', 0) + io.get('write_bytes', 0),
                'threads': int(status.get('Threads', '0') or 0), 'nice': nice,
                'path': os.path.realpath(base / 'exe') if details and (base / 'exe').exists() else '',
                'affinity': self.affinity(pid) if details else [],
                'io_priority': io_priority(pid) if details and self.root == Path('/proc') else ''}

    def affinity(self, pid):
        if self.root != Path('/proc'): return []
        try: return sorted(os.sched_getaffinity(pid))
        except (OSError, AttributeError): return []

    def app_scope(self, cgroup):
        for line in cgroup.splitlines():
            leaf = line.rsplit('/', 1)[-1]
            if leaf.startswith('app-') and leaf.endswith('.scope'):
                match = SCOPE_RE.match(leaf)
                if match:
                    return match.group(1)
        return None

    def window_info(self):
        """{pid: (class, title)} of mapped windows in the running Hyprland session (read-only `hyprctl clients -j`, cached for two seconds)."""
        if self.root != Path('/proc') or self.sys_root != Path('/sys'): return {}
        now = self.clock()
        cached = getattr(self, '_window_cache', None)
        if cached and now - cached[0] < 2: return cached[1]
        info = {}
        try:
            out = subprocess.run(['hyprctl', 'clients', '-j'], capture_output=True, text=True, timeout=2, check=False).stdout
            for c in json.loads(out):
                if c.get('mapped', True) and int(c.get('pid', 0)) > 0:
                    info.setdefault(int(c['pid']), (str(c.get('class') or ''), str(c.get('title') or '')))
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError): pass
        self._window_cache = (now, info)
        return info

    def window_pids(self):
        return set(self.window_info())

    def window_label(self, group, info):
        """Readable app name for a group that owns a window: desktop entry of the window class, else the window title."""
        for pid in group['pids']:
            if pid in info:
                cls, title = info[pid]
                for key in (cls, cls.lower()):
                    if key in self.apps: return self.apps[key]
                return (title or cls or group['name'], '')
        return None

    def group_key(self, proc, table):
        scope = self.app_scope(proc['cgroup'])
        if scope:
            return 'app:' + scope, scope
        current = proc
        for _ in range(64):
            parent = table.get(current['ppid'])
            if not parent or parent['uid'] != proc['uid'] or parent['name'].lower() in BOUNDARY or parent['kernel']:
                break
            current = parent
        return f"pid:{current['pid']}", current['name']

    # --- sampling ------------------------------------------------------------------------------
    def sample(self, details=False):
        """Take one snapshot. CPU numbers are 0 on the first call and deltas afterwards."""
        now = self.clock()
        cpu = self.cpu_times()
        procs = {}
        for entry in os.listdir(self.root):
            if entry.isdigit():
                proc = self.read_process(int(entry), details=details)
                if proc:
                    procs[proc['pid']] = proc
        previous = self.previous
        net, disk = self.io_counters()
        total_delta = cpu.get('cpu', (0, 0))[1] - previous['cpu'].get('cpu', (0, 0))[1] if previous else 0
        for pid, proc in procs.items():
            before = previous['ticks'].get((pid, proc['start'])) if previous else None
            proc['cpu'] = 100.0 * (proc['ticks'] - before) / total_delta if before is not None and total_delta > 0 else 0.0
            proc['cpu'] = max(0.0, min(100.0, proc['cpu']))
            before_io = previous['proc_io'].get((pid, proc['start'])) if previous else None
            elapsed = now - previous['time'] if previous else 0
            proc['disk'] = max(0, proc['disk_bytes'] - before_io) / elapsed if before_io is not None and elapsed > 0 else 0.0
            proc['category'] = 'system' if proc['uid'] == 0 or proc['kernel'] else 'background'
        groups = {}
        for proc in procs.values():
            key, fallback = self.group_key(proc, procs)
            group = groups.setdefault(key, {'key': key, 'name': fallback, 'icon': '', 'pids': [], 'states': [], 'cpu': 0.0, 'cpu_ticks': 0, 'memory': 0,
                                            'disk': 0.0, 'category': proc['category'], 'user': proc['user'], 'own': proc['uid'] == self.uid, 'kernel': True})
            group['pids'].append(proc['pid'])
            group['kernel'] = group['kernel'] and proc['kernel']
            group['states'].append(proc['state'])
            group['cpu'] += proc['cpu']
            if previous:
                group['cpu_ticks'] += max(0, proc['ticks'] - previous['ticks'].get((proc['pid'], proc['start']), proc['ticks']))
            group['memory'] += proc['memory']
            group['disk'] += proc['disk']
            proc['group'] = key
        windows = self.window_pids()
        window_info = self.window_info()
        for group in groups.values():
            if windows.intersection(group['pids']):
                group['category'] = 'apps'
                if group['key'].startswith('pid:'):
                    label = self.window_label(group, window_info)
                    if label: group['name'], group['icon'] = label[0], label[1] or group['icon']
        for key, group in groups.items():
            if key.startswith('app:'):
                parts = key[4:].split('-')  # launcher prefixes ("hyprland-", "flatpak-") are dropped until a .desktop id matches
                for index in range(len(parts)):
                    found = self.apps.get('-'.join(parts[index:]))
                    if found:
                        group['name'], group['icon'] = found
                        group['category'] = 'apps'
                        break
            group['pids'].sort()
            states = group.pop('states')
            group['status'] = 'stopped' if all(state in ('T', 't') for state in states) else 'zombie' if all(state in ('Z', 'X') for state in states) else 'running'
            kernel_only = group.pop('kernel')
            if kernel_only or not (group['own'] or group['category'] == 'apps'):  # app history: the user's own programs, no kernel threads or system daemons
                del group['cpu_ticks']
                continue
            item = self.history.setdefault(key, {'cpu_seconds': 0.0, 'disk_bytes': 0.0, 'name': group['name'],
                                                 'category': group['category']})
            item['name'] = group['name']
            item['category'] = group['category']
            if previous:
                item['cpu_seconds'] += group['cpu_ticks'] / os.sysconf('SC_CLK_TCK')
                item['disk_bytes'] += group['disk'] * max(0, now - previous['time'])
            del group['cpu_ticks']
        system = self.system_numbers(cpu, previous, now, net, disk)
        system['process_count'] = len(procs)
        system['thread_count'] = sum(p['threads'] for p in procs.values())
        system['devices'] = self.devices(now)
        self.previous = {'time': now, 'cpu': cpu, 'net': net, 'disk': disk,
                         'ticks': {(p['pid'], p['start']): p['ticks'] for p in procs.values()},
                         'proc_io': {(p['pid'], p['start']): p['disk_bytes'] for p in procs.values()}}
        return {'processes': sorted(procs.values(), key=lambda p: p['pid']),
                'groups': sorted(groups.values(), key=lambda g: g['name'].lower()), 'system': system,
                'history': dict(self.history)}

    def reset_history(self):
        self.history.clear()

    def tree(self, pid, snapshot):
        """Descendants from a snapshot, deepest first, with PID start times for reuse checks."""
        table = {p['pid']: p for p in snapshot['processes']}
        if pid not in table: return []
        found = []
        def walk(parent):
            for child in table.values():
                if child['ppid'] == parent and child['pid'] != parent:
                    walk(child['pid'])
            found.append((parent, table[parent]['start']))
        walk(pid)
        return found

    def set_priority(self, pid, start, nice, setter=os.setpriority):
        if type(nice) is not int or not -20 <= nice <= 19: return 'invalid'
        if self.check_endable(pid): return 'protected'
        if self.read_process(pid)['start'] != start: return 'gone'
        try: setter(os.PRIO_PROCESS, pid, nice)
        except (OSError, PermissionError): return 'denied'
        return 'ok'

    def set_affinity(self, pid, start, cpus, setter=os.sched_setaffinity):
        if not cpus or not isinstance(cpus, set) or any(type(cpu) is not int or cpu < 0 or cpu >= os.cpu_count() for cpu in cpus): return 'invalid'
        if self.check_endable(pid): return 'protected'
        if self.read_process(pid)['start'] != start: return 'gone'
        try: setter(pid, cpus)
        except (OSError, PermissionError): return 'denied'
        return 'ok'

    def set_io_priority(self, pid, start, mode, run=subprocess.run):
        if mode not in ('idle', 'normal'): return 'invalid'
        if self.check_endable(pid): return 'protected'
        if self.read_process(pid)['start'] != start: return 'gone'
        args = ['ionice', '-c', '3' if mode == 'idle' else '2']
        if mode == 'normal': args += ['-n', '4']
        try:
            reply = run([*args, '-p', str(pid)], capture_output=True, timeout=5, check=False)
        except (OSError, subprocess.SubprocessError): return 'denied'
        return 'ok' if reply.returncode == 0 else 'denied'

    def io_counters(self):
        net = [0, 0]
        for line in read(self.root / 'net/dev').splitlines()[2:]:
            name, _, rest = line.partition(':')
            fields = rest.split()
            if name.strip() != 'lo' and len(fields) >= 9:
                net[0] += int(fields[0]); net[1] += int(fields[8])
        disk = [0, 0]
        for line in read(self.root / 'diskstats').splitlines():
            fields = line.split()
            if len(fields) >= 10 and DISK_RE.match(fields[2]):
                disk[0] += int(fields[5]) * 512; disk[1] += int(fields[9]) * 512
        return net, disk

    def devices(self, now):
        """Device counters from sysfs, with rates computed from the preceding sample."""
        previous = self.device_previous or {}
        elapsed = now - previous.get('time', now)
        current = {'time': now, 'disk': {}, 'network': {}}
        result = {'disk': [], 'network': [], 'gpu': [], 'battery': []}
        addresses = interface_addresses() if self.sys_root == Path('/sys') else {}
        for path in self.sys_root.glob('block/*'):
            if not DISK_RE.fullmatch(path.name): continue
            fields = read(path / 'stat').split()
            if len(fields) < 10: continue
            try: sectors = (int(fields[2]), int(fields[6]), int(fields[9]))
            except ValueError: continue
            current['disk'][path.name] = sectors
            old = previous.get('disk', {}).get(path.name)
            def disk_rate(index): return max(0, sectors[index] - old[index]) * (512 if index < 2 else 1) / elapsed if old and elapsed > 0 else 0.0
            result['disk'].append({'name': path.name, 'model': read(path / 'device/model').strip(),
                                   'type': 'SSD' if read(path / 'queue/rotational').strip() == '0' else 'HDD',
                                   'read': disk_rate(0), 'write': disk_rate(1),
                                   'active': min(100.0, disk_rate(2) / 10.0)})
        for path in self.sys_root.glob('class/net/*'):
            # Only real devices have a /device link; bridges, veth pairs (Docker) and tunnels would flood the Performance list.
            if path.name == 'lo' or not (path / 'device').exists(): continue
            try: counters = (int(read(path / 'statistics/rx_bytes')), int(read(path / 'statistics/tx_bytes')))
            except ValueError: continue
            current['network'][path.name] = counters
            old = previous.get('network', {}).get(path.name)
            wireless = (path / 'wireless').exists()
            ssid = ''
            if wireless and self.sys_root == Path('/sys'):
                try:
                    link = subprocess.run(['iw', 'dev', path.name, 'link'], capture_output=True, text=True, timeout=2, check=False)
                    ssid = next((line.partition(':')[2].strip() for line in link.stdout.splitlines() if line.strip().startswith('SSID:')), '')
                except (OSError, subprocess.SubprocessError): pass
            result['network'].append({'name': path.name,
                                      'receive': max(0, counters[0] - old[0]) / elapsed if old and elapsed > 0 else 0.0,
                                      'send': max(0, counters[1] - old[1]) / elapsed if old and elapsed > 0 else 0.0,
                                      'speed': read(path / 'speed').strip(),
                                      'wireless': wireless, 'ssid': ssid,
                                      **addresses.get(path.name, {'ipv4': [], 'ipv6': []})})
        for path in self.sys_root.glob('class/power_supply/BAT*'):
            try: capacity = int(read(path / 'capacity'))
            except ValueError: continue
            result['battery'].append({'name': path.name, 'capacity': capacity,
                                      'status': read(path / 'status').strip(),
                                      'energy': read(path / 'energy_now').strip()})
        for path in self.sys_root.glob('class/drm/card[0-9]*'):
            busy = read(path / 'device/gpu_busy_percent').strip()
            if not busy: continue
            try: utilisation = int(busy)
            except ValueError: continue
            result['gpu'].append({'name': path.name, 'utilisation': utilisation,
                                  'memory_used': int(read(path / 'device/mem_info_vram_used', '0') or '0'),
                                  'memory_total': int(read(path / 'device/mem_info_vram_total', '0') or '0'),
                                  'temperature': self.gpu_temperature(path), 'encoder': None, 'decoder': None})
        if not result['gpu'] and self.sys_root == Path('/sys') and shutil.which('nvidia-smi'):
            try:
                reply = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,utilization.encoder,utilization.decoder',
                                        '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=2, check=False)
                if reply.returncode == 0:
                    for index, line in enumerate(reply.stdout.splitlines()):
                        fields = [part.strip() for part in line.split(',')]
                        if len(fields) != 6: continue
                        number = lambda value: int(value) if value.isdigit() else None
                        result['gpu'].append({'name': f'NVIDIA {index}', 'utilisation': number(fields[0]) or 0,
                                              'memory_used': (number(fields[1]) or 0) * 1048576,
                                              'memory_total': (number(fields[2]) or 0) * 1048576,
                                              'temperature': number(fields[3]), 'encoder': number(fields[4]),
                                              'decoder': number(fields[5])})
            except (OSError, subprocess.SubprocessError): pass
        self.device_previous = current
        return result

    @staticmethod
    def gpu_temperature(path):
        for sensor in (path / 'device/hwmon').glob('hwmon*/temp1_input'):
            try: return int(read(sensor)) / 1000
            except ValueError: pass
        return None

    def system_numbers(self, cpu, previous, now, net, disk):
        usage = {}
        elapsed = now - previous['time'] if previous else 0
        for key, (busy, total) in cpu.items():
            if previous and key in previous['cpu'] and total > previous['cpu'][key][1]:
                usage[key] = 100.0 * (busy - previous['cpu'][key][0]) / (total - previous['cpu'][key][1])
            else:
                usage[key] = 0.0
        def rate(new, old):
            return [max(0, a - b) / elapsed for a, b in zip(new, old)] if previous and elapsed > 0 else [0.0, 0.0]
        meminfo = {}
        for line in read(self.root / 'meminfo').splitlines():
            key, _, value = line.partition(':')
            parts = value.split()
            if parts: meminfo[key] = int(parts[0]) * 1024
        total = meminfo.get('MemTotal', 0)
        available = meminfo.get('MemAvailable', meminfo.get('MemFree', 0))
        swap_total = meminfo.get('SwapTotal', 0)
        uptime = read(self.root / 'uptime').split()
        down, up = rate(net, previous['net'] if previous else net)
        rd, wr = rate(disk, previous['disk'] if previous else disk)
        cpuinfo = read(self.root / 'cpuinfo')
        cpu_model = next((line.partition(':')[2].strip() for line in cpuinfo.splitlines() if line.startswith('model name')), '')
        sockets = len({line.partition(':')[2].strip() for line in cpuinfo.splitlines() if line.startswith('physical id')})
        core_ids = set()
        for block in cpuinfo.split('\n\n'):
            fields = dict(line.split(':', 1) for line in block.splitlines() if ':' in line)
            if 'core id' in fields: core_ids.add((fields.get('physical id', '0').strip(), fields['core id'].strip()))
        speed = next((line.partition(':')[2].strip() for line in cpuinfo.splitlines() if line.startswith('cpu MHz')), '')
        flags = next((line.partition(':')[2].split() for line in cpuinfo.splitlines() if line.startswith('flags')), [])
        caches = {}
        for path in self.sys_root.glob('devices/system/cpu/cpu0/cache/index*'):
            level = read(path / 'level').strip()
            kind = read(path / 'type').strip()
            value = read(path / 'size').strip()
            if level and value: caches[f'L{level} {kind}'] = value
        handles = int((read(self.root / 'sys/fs/file-nr').split() or ['0'])[0])
        return {'cpu': usage.get('cpu', 0.0), 'cores': [usage[k] for k in sorted((k for k in usage if k != 'cpu'), key=lambda k: int(k[3:]))],
                'memory_total': total, 'memory_used': total - available, 'swap_total': swap_total,
                'swap_used': swap_total - meminfo.get('SwapFree', swap_total), 'memory_available': available,
                'memory_cached': meminfo.get('Cached', 0), 'memory_buffers': meminfo.get('Buffers', 0),
                'memory_zram': sum(int(parts[2]) for path in self.sys_root.glob('block/zram*/mm_stat')
                                   if (parts := read(path).split()) and len(parts) > 2),
                'cpu_model': cpu_model, 'cpu_speed_mhz': speed, 'sockets': sockets or 1,
                'physical_cores': len(core_ids) or len(usage) - 1, 'logical_processors': len(usage) - 1,
                'virtualisation': bool({'vmx', 'svm'} & set(flags)), 'caches': caches, 'handles': handles,
                'net_down': down, 'net_up': up, 'disk_read': rd, 'disk_write': wr,
                'uptime': float(uptime[0]) if uptime else 0.0}

    # --- ending tasks --------------------------------------------------------------------------
    def check_endable(self, pid):
        """Return None if the process may be ended, otherwise a short reason code."""
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
            return 'protected'
        if pid == self.own_pid:
            return 'self'
        proc = self.read_process(pid)
        if not proc:
            return 'gone'
        if proc['kernel']:
            return 'kernel'
        if proc['uid'] != self.uid:
            return 'not-owner'
        return None

    def end_task(self, pid, timeout=5.0, kill=os.kill, sleep=time.sleep, start=None):
        """SIGTERM, then SIGKILL after `timeout` seconds. Returns 'ended', 'killed', or a refusal code.
        `start` (from a sample) guards against pid reuse."""
        reason = self.check_endable(pid)
        if reason:
            return reason
        if start is not None and self.read_process(pid)['start'] != start:
            return 'gone'
        def alive():
            proc = self.read_process(pid)
            return bool(proc) and proc['state'] not in ('Z', 'X') and (start is None or proc['start'] == start)
        try:
            kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return 'ended'
        except PermissionError:
            return 'not-owner'
        deadline = self.clock() + timeout
        while self.clock() < deadline:
            if not alive():
                return 'ended'
            sleep(0.1)
        if not alive():
            return 'ended'
        if self.check_endable(pid):
            return 'gone'
        try:
            kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return 'ended'
        except PermissionError:
            return 'not-owner'
        return 'killed'
