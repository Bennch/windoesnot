"""Local user accounts: list them and delete one (Settings > Account).

Listing is read-only and works as the normal user. Deleting runs in system_tools.py (root, through pkexec with its own polkit
action that asks for the administrator password every time). The checks below keep it from removing the wrong account:

- only regular accounts (uid 1000..59999) with a login shell, never root or system accounts
- never the account that asked for the deletion, never an account that is logged in or has running processes
- never the last account with administrator rights (group wheel or sudo)
- the home folder is removed only when asked for, and only below /home and when no other account uses it
"""
import json
import os
from pathlib import Path
import pwd
import grp
import re
import subprocess
import sys

UID_MIN, UID_MAX = 1000, 59999
ADMIN_GROUPS = ('wheel', 'sudo')
NOLOGIN = ('/usr/bin/nologin', '/sbin/nologin', '/usr/sbin/nologin', '/bin/false', '/usr/bin/false', '/bin/nologin')
NAME = re.compile(r'[a-z_][a-z0-9_-]{0,31}')
ACCOUNTS_SERVICE = Path('/var/lib/AccountsService')
USERDEL = '/usr/bin/userdel'


def valid_name(name):
    return type(name) is str and NAME.fullmatch(name) is not None


def admin_members(groups=None):
    """Names that belong to wheel or sudo (members list and primary group)."""
    names = set()
    for entry in groups if groups is not None else grp.getgrall():
        if entry.gr_name in ADMIN_GROUPS:
            names.update(entry.gr_mem)
    return names


def process_uids(proc=Path('/proc')):
    """Real uids that own a process (kernel threads included, they do not matter for regular accounts)."""
    found = set()
    try:
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                for line in (entry / 'status').read_text().splitlines():
                    if line.startswith('Uid:'):
                        found.add(int(line.split()[1]))
                        break
            except (OSError, ValueError, IndexError):
                continue
    except OSError:
        pass
    return found


def logged_in(uid, run_dir=Path('/run/user'), uids=None):
    uids = process_uids() if uids is None else uids
    return (run_dir / str(uid)).is_dir() or uid in uids


def regular_accounts(entries=None, groups=None):
    """Account records of every regular, login-capable user."""
    entries = pwd.getpwall() if entries is None else entries
    admins = admin_members(groups)
    primary_admin_gids = {g.gr_gid for g in (groups if groups is not None else grp.getgrall()) if g.gr_name in ADMIN_GROUPS}
    accounts = []
    for e in sorted(entries, key=lambda item: item.pw_uid):
        if not UID_MIN <= e.pw_uid <= UID_MAX or e.pw_shell in NOLOGIN or not e.pw_shell:
            continue
        accounts.append({'name': e.pw_name, 'uid': e.pw_uid, 'fullname': (e.pw_gecos or '').split(',')[0],
                         'home': e.pw_dir, 'shell': e.pw_shell,
                         'admin': e.pw_name in admins or e.pw_gid in primary_admin_gids})
    return accounts


def avatar_of(account):
    """Path of the account's profile picture, or '' (same lookup order as the start menu: ~/.face, ~/.face.icon, AccountsService)."""
    for candidate in (Path(account['home']) / '.face', Path(account['home']) / '.face.icon',
                      ACCOUNTS_SERVICE / 'icons' / account['name']):
        try:
            if candidate.is_file() and os.access(candidate, os.R_OK):
                return str(candidate)
        except OSError:
            continue
    return ''


def list_accounts(current_uid=None, entries=None, groups=None, run_dir=Path('/run/user'), uids=None):
    """Accounts for the page: every regular user with flags for the interface (you, logged in, administrator, deletable)."""
    current_uid = os.getuid() if current_uid is None else current_uid
    uids = process_uids() if uids is None else uids
    accounts = regular_accounts(entries, groups)
    admins = [a for a in accounts if a['admin']]
    for account in accounts:
        account['current'] = account['uid'] == current_uid
        account['logged_in'] = logged_in(account['uid'], run_dir, uids)
        last_admin = account['admin'] and len(admins) <= 1
        account['home_exists'] = Path(account['home']).is_dir()
        account['avatar'] = avatar_of(account)
        account['deletable'] = not account['current'] and not account['logged_in'] and not last_admin
        account['reason'] = ('current' if account['current'] else 'logged_in' if account['logged_in']
                             else 'last_admin' if last_admin else '')
    return accounts


def check_deletable(name, caller_uid, remove_home, entries=None, groups=None, run_dir=Path('/run/user'), uids=None):
    """The account record when it may be deleted; ValueError with a plain reason otherwise."""
    if not valid_name(name):
        raise ValueError('Invalid account name')
    accounts = list_accounts(caller_uid, entries, groups, run_dir, uids)
    account = next((a for a in accounts if a['name'] == name), None)
    if account is None:
        raise ValueError('This is not a regular account that can be removed here')
    if account['current']:
        raise ValueError('You cannot delete the account you are using')
    if account['logged_in']:
        raise ValueError('This account is logged in or still has running programs')
    if account['reason'] == 'last_admin':
        raise ValueError('This is the last account with administrator rights')
    if remove_home:
        home = Path(account['home'])
        others = [Path(a['home']) for a in accounts if a['name'] != name]
        if home.parent != Path('/home') or home.name in ('', '.', '..') or home in others:
            raise ValueError('The home folder is not a private folder below /home, it will not be removed')
    return account


def delete_account(name, remove_home, caller_uid, run=subprocess.run, log=None, **checks):
    """Delete one account (root). Keeps the home folder unless remove_home; returns what was done."""
    account = check_deletable(name, caller_uid, remove_home, **checks)
    command = [USERDEL] + (['-r'] if remove_home else []) + [name]
    result = run(command, capture_output=True, text=True, timeout=300, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
    if result.returncode not in (0, 12 if remove_home else 0):
        raise RuntimeError('The account was not deleted: ' + (result.stderr or result.stdout or 'userdel failed').strip()[:300])
    for leftover in (ACCOUNTS_SERVICE / 'users' / name, ACCOUNTS_SERVICE / 'icons' / name):
        try:
            leftover.unlink()
        except OSError:
            pass
    if log:
        log.write('Account %s deleted (uid %d), home folder %s\n' % (name, account['uid'], 'removed' if remove_home else 'kept'))
    return {'reboot': False, 'name': name, 'home_removed': bool(remove_home), 'home': account['home']}


if __name__ == '__main__':
    if sys.argv[1:] == ['list']:
        print(json.dumps(list_accounts()))
    else:
        print('Usage: accounts.py list', file=sys.stderr)
        sys.exit(2)
