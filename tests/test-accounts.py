#!/usr/bin/env python3
"""Accounts: the list for Settings > Account and the rules for deleting one (never the wrong one, never the last administrator)."""
from pathlib import Path
import importlib.util
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'desktop/lib/windoesnot'))
import accounts


def user(name, uid, shell='/usr/bin/fish', gid=None, home=None, gecos=''):
    return NS(pw_name=name, pw_uid=uid, pw_gid=gid or uid, pw_gecos=gecos, pw_dir=home or f'/home/{name}', pw_shell=shell)


ENTRIES = [user('root', 0, '/bin/bash', home='/root'), user('daemon', 1, '/usr/bin/nologin'), user('benni', 1000, gecos='Benni,,,'),
           user('test', 1001, '/bin/bash', gecos='Test User'), user('kid', 1002, '/usr/bin/zsh'),
           user('svc', 1003, '/usr/bin/nologin'), user('nobody', 65534, '/usr/bin/nologin'), user('shared', 1004, home='/home/kid')]
GROUPS = [NS(gr_name='wheel', gr_gid=998, gr_mem=['benni', 'test']), NS(gr_name='users', gr_gid=100, gr_mem=['kid']),
          NS(gr_name='sudo', gr_gid=27, gr_mem=[])]

with tempfile.TemporaryDirectory() as t:
    run_dir = Path(t)
    # --- profile pictures: ~/.face first, then AccountsService; unreadable or missing means no picture
    home = Path(t) / 'home'; (home / 'face').mkdir(parents=True)
    (home / 'face/.face').write_bytes(b'png')
    icons = Path(t) / 'AccountsService/icons'; icons.mkdir(parents=True)
    (icons / 'kid').write_bytes(b'png')
    accounts.ACCOUNTS_SERVICE = Path(t) / 'AccountsService'
    assert accounts.avatar_of({'name': 'x', 'home': str(home / 'face')}) == str(home / 'face/.face')
    assert accounts.avatar_of({'name': 'kid', 'home': str(home / 'nothing')}) == str(icons / 'kid')
    assert accounts.avatar_of({'name': 'nobody-here', 'home': str(home / 'nothing')}) == ''

    # --- list: regular accounts with a login shell only
    listed = accounts.list_accounts(1000, ENTRIES, GROUPS, run_dir, set())
    assert [a['name'] for a in listed] == ['benni', 'test', 'kid', 'shared'], [a['name'] for a in listed]
    by = {a['name']: a for a in listed}
    assert by['benni']['current'] and not by['benni']['deletable'] and by['benni']['reason'] == 'current'
    assert by['benni']['admin'] and by['test']['admin'] and not by['kid']['admin']
    assert by['benni']['fullname'] == 'Benni' and by['test']['fullname'] == 'Test User'
    assert by['test']['deletable'] and by['kid']['deletable'] and by['test']['reason'] == ''
    assert by['kid']['avatar'] == str(icons / 'kid') and by['test']['avatar'] == '' and 'avatar' in by['benni']
    # logged in (a /run/user/<uid> folder, or any running process of that uid)
    (run_dir / '1002').mkdir()
    listed = {a['name']: a for a in accounts.list_accounts(1000, ENTRIES, GROUPS, run_dir, set())}
    assert listed['kid']['logged_in'] and not listed['kid']['deletable'] and listed['kid']['reason'] == 'logged_in'
    listed = {a['name']: a for a in accounts.list_accounts(1000, ENTRIES, GROUPS, run_dir, {1001})}
    assert listed['test']['logged_in'] and not listed['test']['deletable']
    (run_dir / '1002').rmdir()

    # --- the last administrator can never be deleted
    only_admin = [NS(gr_name='wheel', gr_gid=998, gr_mem=['test'])]
    listed = {a['name']: a for a in accounts.list_accounts(1000, ENTRIES, only_admin, run_dir, set())}
    assert listed['test']['reason'] == 'last_admin' and not listed['test']['deletable']

    def refused(name, caller=1000, remove_home=False, groups=GROUPS, uids=set(), expect=''):
        try:
            accounts.check_deletable(name, caller, remove_home, ENTRIES, groups, run_dir, uids)
        except ValueError as error:
            assert expect in str(error), (name, str(error))
            return True
        return False

    assert refused('root', expect='regular account')
    assert refused('daemon', expect='regular account') and refused('nobody', expect='regular account') and refused('missing', expect='regular account')
    assert refused('benni', expect='you are using')
    assert refused('test; rm -rf /', expect='Invalid') and refused('../x', expect='Invalid') and refused('', expect='Invalid')
    assert refused('test', uids={1001}, expect='logged in')
    assert refused('test', groups=only_admin, expect='last account')
    assert not refused('test') and not refused('kid')
    # the home folder is removed only below /home and when nobody else uses it
    assert refused('kid', remove_home=True, expect='home folder')               # 'shared' uses /home/kid too
    assert not refused('test', remove_home=True)
    odd = [user('benni', 1000), user('odd', 1005, home='/srv/data')]
    try:
        accounts.check_deletable('odd', 1000, True, odd, GROUPS, run_dir, set())
    except ValueError as error:
        assert 'home folder' in str(error)
    else:
        raise AssertionError('a home outside /home must not be removed')
    accounts.check_deletable('odd', 1000, False, odd, GROUPS, run_dir, set())   # deleting the account itself is fine, the files stay

    # --- delete: the right command, errors, AccountsService leftovers
    service = Path(t) / 'AccountsService'
    (service / 'users').mkdir(parents=True, exist_ok=True); (service / 'icons').mkdir(exist_ok=True)
    (service / 'users/test').write_text('x'); (service / 'icons/test').write_text('x')
    accounts.ACCOUNTS_SERVICE = service
    calls = []
    log = []
    def fake(code=0, err=''):
        def run(command, **kwargs):
            calls.append(command)
            return subprocess.CompletedProcess(command, code, '', err)
        return run
    kw = dict(entries=ENTRIES, groups=GROUPS, run_dir=run_dir, uids=set())
    out = accounts.delete_account('test', False, 1000, run=fake(), log=NS(write=log.append), **kw)
    assert calls[-1] == ['/usr/bin/userdel', 'test'] and out['home_removed'] is False and out['name'] == 'test'
    assert not (service / 'users/test').exists() and not (service / 'icons/test').exists()
    assert log and 'kept' in log[-1]
    out = accounts.delete_account('test', True, 1000, run=fake(), **kw)
    assert calls[-1] == ['/usr/bin/userdel', '-r', 'test'] and out['home_removed'] is True
    accounts.delete_account('test', True, 1000, run=fake(12), **kw)               # userdel -r: 12 = the home folder was already gone
    try:
        accounts.delete_account('test', False, 1000, run=fake(1, 'user is currently used'), **kw)
    except RuntimeError as error:
        assert 'not deleted' in str(error)
    else:
        raise AssertionError('a failing userdel must be reported')
    before = len(calls)
    try:
        accounts.delete_account('benni', False, 1000, run=fake(), **kw)
    except ValueError:
        pass
    assert len(calls) == before, 'a refused account must never reach userdel'

# --- the root helper validates the payload before anything runs
spec = importlib.util.spec_from_file_location('system_tools', ROOT / 'desktop/lib/windoesnot/system_tools.py')
tools = importlib.util.module_from_spec(spec); spec.loader.exec_module(tools)
tools.validate('account-delete', {'name': 'test', 'remove_home': False})
tools.validate('account-delete', {'name': 'a_b-9', 'remove_home': True})
for bad in ({}, {'name': 'test'}, {'name': 'test', 'remove_home': 1}, {'name': 'Test', 'remove_home': False},
            {'name': 'te st', 'remove_home': False}, {'name': 'test', 'remove_home': False, 'extra': 1}, {'name': 'x' * 40, 'remove_home': False},
            {'name': '-r', 'remove_home': False}):
    try:
        tools.validate('account-delete', bad)
    except ValueError:
        continue
    raise AssertionError(f'payload {bad!r} must be rejected')
policy = (ROOT / 'desktop/share/polkit-1/actions/org.windoesnot.system.policy').read_text()
block = policy[policy.index('org.windoesnot.system.account-delete'):]
block = block[:block.index('</action>')]
assert '<allow_active>auth_admin</allow_active>' in block and 'auth_admin_keep' not in block       # asks for the password every time
assert 'exec.argv1">account-delete<' in block
print('PASS: accounts (list, deletion rules, last administrator, home folder safety, helper payload, polkit)')
