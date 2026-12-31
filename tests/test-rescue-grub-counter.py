#!/usr/bin/env python3
"""GRUB boot counter: golden generated config, configure() rules, blessing from the health service."""
from importlib.machinery import SourceFileLoader
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'iso'))
import grub_boot_count as counter

health_path = ROOT / 'desktop/bin/windoesnot-boot-health'
spec = importlib.util.spec_from_loader('health', SourceFileLoader('health', str(health_path)))
health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)

GOLDEN_BODY = '''# WinDoesNot boot counter: 3 boots without a stable login select the fallback entry.
load_env windoesnot_boot_tries
if [ "${windoesnot_boot_tries}" = "3" ]; then
    set windoesnot_boot_tries=0
    save_env windoesnot_boot_tries
    set default="windoesnot-recovery"
elif [ "${windoesnot_boot_tries}" = "2" ]; then
    set windoesnot_boot_tries=3
    save_env windoesnot_boot_tries
elif [ "${windoesnot_boot_tries}" = "1" ]; then
    set windoesnot_boot_tries=2
    save_env windoesnot_boot_tries
else
    set windoesnot_boot_tries=1
    save_env windoesnot_boot_tries
fi
'''
assert counter.counter_body('windoesnot-recovery') == GOLDEN_BODY
for bad in ('', 'a b', 'x"; reboot; "', 'a$(id)', None):
    try:
        counter.counter_body(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('bad target accepted: ' + repr(bad))

GOLDEN_UEFI = '''#!/bin/sh
# WinDoesNot: boot counter for GRUB. Written by installation.py.
[ -e /etc/windoesnot/boot-recovery.disabled ] && exit 0
if [ -f /boot/EFI/Linux/cachyos-recovery.efi ] || [ -f /boot/efi/EFI/Linux/cachyos-recovery.efi ]; then
    target=windoesnot-recovery
elif [ -f /boot/vmlinuz-linux-cachyos-lts ] && [ -n "${GRUB_DEVICE_UUID}" ]; then
    target="gnulinux-advanced-${GRUB_DEVICE_UUID}>gnulinux-linux-cachyos-lts-advanced-${GRUB_DEVICE_UUID}"
else
    exit 0
fi
cat <<'EOF' | sed "s|@TARGET@|${target}|"
''' + GOLDEN_BODY.replace('windoesnot-recovery', '@TARGET@') + 'EOF\n'
assert counter.grub_script(True) == GOLDEN_UEFI
bios = counter.grub_script(False)
assert 'cachyos-recovery.efi' not in bios and 'target="gnulinux-advanced-' in bios and bios.count('exit 0') == 2
assert bios.startswith('#!/bin/sh\n') and bios.endswith('EOF\n')

# the generated shell script is valid sh and picks the recovery id when the image exists
with tempfile.TemporaryDirectory() as tmp:
    script = Path(tmp) / 'gen.sh'
    script.write_text(GOLDEN_UEFI.replace('/boot/EFI/Linux', tmp + '/EFI/Linux').replace('/boot/efi/EFI', tmp + '/efi/EFI').replace('/etc/windoesnot', tmp + '/etc'))
    assert subprocess.run(['sh', '-n', str(script)]).returncode == 0
    (Path(tmp) / 'EFI/Linux').mkdir(parents=True)
    (Path(tmp) / 'EFI/Linux/cachyos-recovery.efi').write_bytes(b'x')
    out = subprocess.run(['sh', str(script)], capture_output=True, text=True).stdout
    assert 'set default="windoesnot-recovery"' in out and '@TARGET@' not in out
    (Path(tmp) / 'EFI/Linux/cachyos-recovery.efi').unlink()
    assert subprocess.run(['sh', str(script)], capture_output=True, text=True, env={'PATH': '/usr/bin:/bin'}).stdout == ''  # no image, no LTS: inert
    (Path(tmp) / 'etc').mkdir()
    (Path(tmp) / 'etc').joinpath('boot-recovery.disabled').touch()
    (Path(tmp) / 'EFI/Linux/cachyos-recovery.efi').write_bytes(b'x')
    assert subprocess.run(['sh', str(script)], capture_output=True, text=True).stdout == '', 'opt-out file must silence the counter'

# configure(): only GRUB, only with the health service shipped, opt-out respected, idempotent
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    assert counter.configure('grub', 'bios', root) == [], 'no health service, no counter'
    (root / 'usr/bin').mkdir(parents=True)
    (root / 'usr/bin/windoesnot-boot-health').write_text('x')
    (root / 'usr/lib/systemd/system').mkdir(parents=True)
    (root / 'usr/lib/systemd/system/windoesnot-boot-health.service').write_text('x')
    assert counter.configure('grub', 'efi', root) == [], 'no grub.cfg: layout not recognised'
    (root / 'boot/grub').mkdir(parents=True)
    (root / 'boot/grub/grub.cfg').write_text('x')
    for other in ('systemd-boot', 'limine', 'refind'):
        assert counter.configure(other, 'efi', root) == []
    assert counter.configure('grub', 'weird', root) == []
    changed = counter.configure('grub', 'efi', root)
    path = root / counter.SCRIPT
    assert changed == [str(path)] and path.read_text() == GOLDEN_UEFI and path.stat().st_mode & 0o777 == 0o755
    assert counter.configure('grub', 'efi', root) == []
    assert counter.configure('grub', 'bios', root) == [str(path)] and path.read_text() == bios
    (root / counter.OPT_OUT).parent.mkdir(parents=True)
    (root / counter.OPT_OUT).touch()
    assert counter.configure('grub', 'efi', root) == []

# blessing in windoesnot-boot-health
assert health.grub_needs_bless('# GRUB Environment Block\nwindoesnot_boot_tries=2\nsaved_entry=x\n')
assert health.grub_needs_bless('windoesnot_boot_tries=3\n')
assert not health.grub_needs_bless('windoesnot_boot_tries=0\n')
assert not health.grub_needs_bless('saved_entry=x\n') and not health.grub_needs_bless('')
with tempfile.TemporaryDirectory() as tmp:
    env = Path(tmp) / 'grubenv'
    env.write_text('windoesnot_boot_tries=2\n')
    calls = []
    def runner(*args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0)
    assert health.bless_grub([str(env), str(Path(tmp) / 'missing')], runner) == [str(env)]
    assert calls == [('grub-editenv', str(env), 'set', 'windoesnot_boot_tries=0')]
    env.write_text('windoesnot_boot_tries=0\n')
    calls.clear()
    assert health.bless_grub([str(env)], runner) == [] and calls == []
    env.write_text('windoesnot_boot_tries=1\n')
    assert health.bless_grub([str(env)], lambda *a: subprocess.CompletedProcess(a, 1)) == []
unit = (ROOT / 'desktop/share/systemd/system/windoesnot-boot-health.service').read_text()
assert unit == health.UNIT, 'vendor unit and the built-in migration unit must stay identical'
assert 'ConditionPathExists=|/sys/firmware/efi' in unit and 'ConditionPathExists=|/etc/grub.d/08_windoesnot_bootcount' in unit
print('PASS: GRUB boot counter golden config, configure rules, opt-out, blessing')
