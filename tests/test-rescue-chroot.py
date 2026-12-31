#!/usr/bin/env python3
"""Repair boot and password reset: planned argv lists, mount order, re-probe before mutation, cleanup, refusals."""
from pathlib import Path
import copy
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rescue_fixtures as fx
from rescue_fixtures import rescue

EFI_ACTIVE = ('Boot0001* WinDoesNot\tHD(1,GPT,' + fx.ESP_PARTUUID + ',0x800,0x1)/File(\\EFI\\systemd\\systemd-bootx64.efi)\n')
flat = rescue.flatten(fx.lsblk())
root_item = [d for d in flat if d['path'] == '/dev/vda2'][0]
esp_item = [d for d in flat if d['path'] == '/dev/vda1'][0]

# ---- pure planning
steps = rescue.plan_mounts('/w', root_item, esp_item, '/boot')
assert [k for k, _ in steps] == ['root', 'esp', 'bind', 'bind', 'bind', 'bind', 'bind', 'bind']
assert steps[0][1] == ['mount', '-o', 'rw,nodev,nosuid', '/dev/vda2', '/w']
assert steps[1][1] == ['mount', '-o', 'rw,nodev,noexec,nosuid', '/dev/vda1', '/w/boot']
assert ['mount', '--rbind', '/sys', '/w/sys'] in [a for _, a in steps] and ['mount', '-t', 'proc', 'proc', '/w/proc'] in [a for _, a in steps]
btrfs = dict(root_item, fstype='btrfs')
assert rescue.plan_mounts('/w', btrfs, None, None, '@')[0][1][2] == 'rw,nodev,nosuid,subvol=@'
assert len(rescue.plan_mounts('/w', root_item)) == 7
assert rescue.cleanup_command('/w') == ['umount', '-R', '/w']
assert rescue.plan_reinstall('systemd-boot', '/boot') == [['bootctl', 'install', '--esp-path=/boot']]
assert rescue.plan_reinstall('grub', '/boot', 'WinDoesNot') == [['grub-install', '--target=x86_64-efi', '--efi-directory=/boot', '--bootloader-id=WinDoesNot'],
                                                                   ['grub-mkconfig', '-o', '/boot/grub/grub.cfg']]
assert rescue.plan_reinstall('limine', '/boot') == [['limine-update']] and rescue.plan_reinstall('refind', '/efi') == [['refind-install', '--yes']]
for bad in (('lilo', '/boot', 'x'), ('grub', '/mnt', 'x'), ('grub', '/boot', 'a b;c')):
    try:
        rescue.plan_reinstall(*bad)
    except ValueError:
        pass
    else:
        raise AssertionError('accepted ' + repr(bad))
assert rescue.plan_firmware_entry('/dev/vda', 1, '/EFI/systemd/systemd-bootx64.efi') == [
    'efibootmgr', '--create', '--disk', '/dev/vda', '--part', '1', '--loader', '\\EFI\\systemd\\systemd-bootx64.efi', '--label', 'WinDoesNot']
try:
    rescue.plan_firmware_entry('/dev/vda; rm', 1, '/EFI/x.efi')
except ValueError:
    pass
else:
    raise AssertionError('bad disk accepted')


class Dirs:
    """Hands out the fixture tree for the read-only view, a plain temp dir for read-write work."""
    def __init__(self, tree):
        self.tree, self.n = tree, 0

    def __call__(self):
        self.n += 1
        path = self.tree  # the fake mounts do nothing: the read-write 'mount' shows the same fixture tree

        class T:
            def __enter__(s): return str(path)
            def __exit__(s, *a): return False
        return T()


def environment(tmp, runner, lsblk=fx.lsblk, bootloader='systemd-boot', firmware='efi', efi=True):
    tree = Path(tmp) / 'ro'
    fx.make_system(tree, bootloader, firmware)
    return rescue.Env(lsblk=lsblk, runner=runner, tempdir=Dirs(tree), efi_present=lambda: efi)


def token(env):
    return rescue.diagnose(env, fx.SYSTEM_ID)['token']


with tempfile.TemporaryDirectory() as tmp:
    # ---- repair: happy path, firmware entry exists already
    runner = fx.Runner(outputs={'efibootmgr': EFI_ACTIVE})
    env = environment(tmp, runner)
    tok = token(env)
    env = rescue.Env(lsblk=fx.lsblk, runner=runner, tempdir=Dirs(Path(tmp) / 'ro'), efi_present=lambda: True)
    runner.calls.clear()
    work_tree = Path(tmp) / 'work'
    result = rescue.repair_boot(env, fx.SYSTEM_ID, tok)
    assert result == {'ok': True, 'bootloader': 'systemd-boot', 'firmware_entry_created': False}, result
    names = [c[0] for c in runner.calls]
    rw = [c for c in runner.calls if c[0] == 'mount' and 'rw,nodev,nosuid' in c[2]]
    assert len(rw) == 1 and rw[0][3] == '/dev/vda2'
    first_rw = runner.calls.index(rw[0])
    assert names[first_rw:].index('umount') > 0 and runner.calls[-1][:2] == ['umount', '-R'], runner.calls[-3:]
    chroots = [c for c in runner.calls if c[0] == 'chroot']
    assert [c[2:] for c in chroots] == [['bootctl', 'install', '--esp-path=/boot']], chroots
    assert names.index('chroot') > max(i for i, c in enumerate(runner.calls) if c[0] == 'mount')
    assert not any(c[0] == 'efibootmgr' and '--create' in c for c in runner.calls)

    # ---- repair: no active entry after reinstall -> created (needs the ESP number from sysfs; patched)
    runner = fx.Runner(outputs={'efibootmgr': 'Boot0003  Other\tHD(2,GPT,dddd,0x1,0x1)/File(\\x.efi)\n'})
    env = rescue.Env(lsblk=fx.lsblk, runner=runner, tempdir=Dirs(Path(tmp) / 'ro'), efi_present=lambda: True)
    original = rescue.disk_and_partition
    rescue.disk_and_partition = lambda e, item: ('/dev/vda', 1)
    result = rescue.repair_boot(env, fx.SYSTEM_ID, tok)
    rescue.disk_and_partition = original
    assert result['firmware_entry_created'] is True
    create = [c for c in runner.calls if c[0] == 'efibootmgr' and '--create' in c]
    assert create == [['efibootmgr', '--create', '--disk', '/dev/vda', '--part', '1', '--loader', '\\EFI\\systemd\\systemd-bootx64.efi', '--label', 'WinDoesNot']], create
    assert runner.calls[-1][:2] == ['umount', '-R']

    # ---- refusals: nothing may be mounted read-write
    def refused(message, **kw):
        runner = fx.Runner()
        env = environment(tmp, runner, **{k: v for k, v in kw.items() if k in ('lsblk', 'bootloader', 'firmware', 'efi')})
        try:
            rescue.repair_boot(env, kw.get('uuid', fx.SYSTEM_ID), kw.get('token', tok))
        except (rescue.RescueError, ValueError):
            pass
        else:
            raise AssertionError('not refused: ' + message)
        assert not any(c[0] in ('chroot', 'efibootmgr') for c in runner.calls), message
        assert not any(c[0] == 'mount' and c[1] == '-o' and c[2].startswith('rw') for c in runner.calls), message
    refused('wrong token', token='0' * 32)
    refused('bad token format', token='x; reboot')
    refused('not uefi session', efi=False)
    refused('bios record', firmware='bios')
    refused('unknown uuid', uuid='ffffffff-0000-0000-0000-000000000000')
    changed = fx.lsblk()
    changed['blockdevices'][0]['children'][0]['partuuid'] = 'eeeeeeee-0000-4000-8000-000000000002'
    refused('ESP identity changed since diagnosis', lsblk=lambda: copy.deepcopy(changed))
    no_record = Path(tmp) / 'norecord'
    fx.make_system(no_record)
    (no_record / 'var/lib/windoesnot/installation.json').unlink()
    runner = fx.Runner()
    env = rescue.Env(lsblk=fx.lsblk, runner=runner, tempdir=Dirs(no_record), efi_present=lambda: True)
    try:
        rescue.repair_boot(env, fx.SYSTEM_ID, tok)
    except rescue.RescueError as error:
        assert 'record' in str(error) or 'Installationsaufzeichnung' in str(error)
    else:
        raise AssertionError('system without installation record was repaired')
    # ESP named in fstab is not an ESP partition
    wrong = fx.lsblk()
    wrong['blockdevices'][0]['children'][0]['parttype'] = '0fc63daf-8483-4772-8e79-3d69d8477de4'
    refused('fstab ESP is not an ESP', lsblk=lambda: copy.deepcopy(wrong))

    # ---- failure in the middle (the bootloader command fails): still unmounts
    runner = fx.Runner(fail={'bootctl': 1})
    env = rescue.Env(lsblk=fx.lsblk, runner=runner, tempdir=Dirs(Path(tmp) / 'ro'), efi_present=lambda: True)
    try:
        rescue.repair_boot(env, fx.SYSTEM_ID, tok)
    except rescue.RescueError:
        pass
    else:
        raise AssertionError('failed reinstall reported success')
    assert runner.calls[-1][:2] == ['umount', '-R'], 'cleanup must run after a failure'
    # mount failure of the ESP: root is mounted, so it is unmounted again
    runner = fx.Runner(fail={'/dev/vda1': 1})
    env = rescue.Env(lsblk=fx.lsblk, runner=runner, tempdir=Dirs(Path(tmp) / 'ro'), efi_present=lambda: True)
    try:
        rescue.repair_boot(env, fx.SYSTEM_ID, tok)
    except rescue.RescueError:
        pass
    assert runner.calls[-1][:2] == ['umount', '-R'] or runner.calls[-1][:2] == ['umount', '-l']

    # ---- reset password: stdin only, never argv, unit-level checks
    secret = 'S3cr3t:pw ü!'
    runner = fx.Runner()
    env = environment(tmp, runner)
    assert rescue.reset_password(env, fx.SYSTEM_ID, 'anna', secret) == {'ok': True}
    assert not any(secret in ' '.join(c) for c in runner.calls), 'password leaked into argv'
    index = [i for i, c in enumerate(runner.calls) if c[0] == 'chroot' and c[2] == 'chpasswd']
    assert len(index) == 1 and runner.inputs[index[0]] == 'anna:' + secret + '\n'
    assert [i for i in runner.inputs if i] == ['anna:' + secret + '\n']
    assert runner.calls[-1][:2] == ['umount', '-R']
    assert not any(c[0] == 'mount' and '/dev/vda1' in c and 'rw' in c[2].split(',') for c in runner.calls), 'no ESP needed for a password'
    for user in ('root', 'bot', 'nobody', 'anna; id', '../x', ''):
        runner = fx.Runner()
        env = environment(tmp, runner)
        try:
            rescue.reset_password(env, fx.SYSTEM_ID, user, 'pw')
        except (ValueError, rescue.RescueError):
            pass
        else:
            raise AssertionError('user accepted: ' + repr(user))
        assert not any(c[0] == 'chroot' for c in runner.calls)
    # failing chpasswd: error text never contains the password
    runner = fx.Runner(fail={'chpasswd': 1})
    env = environment(tmp, runner)
    try:
        rescue.reset_password(env, fx.SYSTEM_ID, 'anna', secret)
    except rescue.RescueError as error:
        assert secret not in str(error)
    else:
        raise AssertionError('failure hidden')
    assert runner.calls[-1][:2] == ['umount', '-R'] or runner.calls[-2][:2] == ['umount', '-R']
print('PASS: rescue chroot planning, mount order, re-probe, cleanup after failure, refusals, password on stdin only')
