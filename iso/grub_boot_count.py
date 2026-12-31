#!/usr/bin/env python3
"""Boot counting for GRUB (UEFI and BIOS), the counterpart of the systemd-boot +3 entry counter.

GRUB cannot rename entry files, so the counter lives in grubenv (`windoesnot_boot_tries`):
  * /etc/grub.d/08_windoesnot_bootcount emits GRUB script that runs on EVERY boot: it counts 0 -> 1 -> 2 -> 3 and
    saves the value with save_env. When the menu is reached with the value 3 (three unblessed boots in a row), the
    default entry becomes the recovery entry (UEFI: our branded 'WinDoesNot Recovery') or the LTS kernel
    (BIOS, or UEFI without a recovery image), and the counter restarts at 0 so a later try is not forced again.
  * windoesnot-boot-health sets the value back to 0 after a stable graphical login ('blessing').
Every function is pure (inputs -> text); `configure()` is the only one that touches files and never raises.

Fail-safe by construction: if grubenv cannot be read or written (some RAID/compressed Btrfs setups), the counter
never reaches 3 and GRUB boots the normal default as before.

Opt-out: /etc/windoesnot/boot-recovery.disabled is read when grub.cfg is generated (GRUB cannot read /etc at boot);
without the script nothing is counted. The health service keeps resetting the value either way.
Not verified on real hardware: the LTS entry id (10_linux naming) and save_env on every filesystem.
"""
from pathlib import Path
import re
import sys

SCRIPT = 'etc/grub.d/08_windoesnot_bootcount'
VARIABLE = 'windoesnot_boot_tries'
LIMIT = 3
OPT_OUT = 'etc/windoesnot/boot-recovery.disabled'
RECOVERY_ID = 'windoesnot-recovery'
UKI = 'EFI/Linux/cachyos-recovery.efi'
LTS_KERNEL = 'vmlinuz-linux-cachyos-lts'


PLACEHOLDER = '@TARGET@'


def counter_body(target=PLACEHOLDER):
    """The GRUB script that runs at boot. `target` is the menu entry id/path used when the limit is reached."""
    if not re.fullmatch(r'[0-9A-Za-z>_.@-]+', target or ''):
        raise ValueError('Invalid fallback entry')
    var = '"${' + VARIABLE + '}"'
    return ('# WinDoesNot boot counter: ' + str(LIMIT) + ' boots without a stable login select the fallback entry.\n'
            'load_env ' + VARIABLE + '\n'
            'if [ ' + var + ' = "3" ]; then\n'
            '    set ' + VARIABLE + '=0\n'
            '    save_env ' + VARIABLE + '\n'
            '    set default="' + target + '"\n'
            'elif [ ' + var + ' = "2" ]; then\n'
            '    set ' + VARIABLE + '=3\n'
            '    save_env ' + VARIABLE + '\n'
            'elif [ ' + var + ' = "1" ]; then\n'
            '    set ' + VARIABLE + '=2\n'
            '    save_env ' + VARIABLE + '\n'
            'else\n'
            '    set ' + VARIABLE + '=1\n'
            '    save_env ' + VARIABLE + '\n'
            'fi\n')


def grub_script(uefi):
    """/etc/grub.d drop-in. Runs inside grub-mkconfig: picks the fallback entry from the files present."""
    lts = ('[ -f /boot/' + LTS_KERNEL + ' ] && [ -n "${GRUB_DEVICE_UUID}" ]')
    lts_target = '    target="gnulinux-advanced-${GRUB_DEVICE_UUID}>gnulinux-linux-cachyos-lts-advanced-${GRUB_DEVICE_UUID}"\n'
    if uefi:
        pick = ('if [ -f /boot/' + UKI + ' ] || [ -f /boot/efi/' + UKI + ' ]; then\n'
                '    target=' + RECOVERY_ID + '\n'
                'elif ' + lts + '; then\n' + lts_target + 'else\n    exit 0\nfi\n')
    else:
        pick = 'if ' + lts + '; then\n' + lts_target + 'else\n    exit 0\nfi\n'
    return ('#!/bin/sh\n# WinDoesNot: boot counter for GRUB. Written by installation.py.\n'
            '[ -e /' + OPT_OUT + ' ] && exit 0\n' + pick +
            "cat <<'EOF' | sed \"s|" + PLACEHOLDER + '|${target}|"\n' + counter_body() + 'EOF\n')


def needs_bless(grubenv_text):
    """True when grubenv holds a non-zero counter (nothing is written otherwise)."""
    match = re.search(r'(?m)^' + VARIABLE + r'=(\S*)$', grubenv_text)
    return bool(match) and match[1] != '0'


def bless_command(grubenv):
    return ['grub-editenv', str(grubenv), 'set', VARIABLE + '=0']


def grubenv_candidates(root):
    root = Path(root)
    return [root / 'boot/grub/grubenv', root / 'boot/grub2/grubenv']


def health_installed(root):
    """The blessing service ships with the package; finalize-install.sh enables it later in the same installation."""
    root = Path(root)
    return ((root / 'usr/bin/windoesnot-boot-health').is_file() and
            (root / 'usr/lib/systemd/system/windoesnot-boot-health.service').is_file())


def configure(bootloader, firmware, root=Path('/')):
    """Write the grub.d drop-in; returns the changed paths ([] when nothing applies or anything failed)."""
    root = Path(root)
    if bootloader != 'grub' or firmware not in ('efi', 'bios'):
        return []
    reason = ('opt-out file present' if (root / OPT_OUT).exists() else
              'blessing service not installed' if not health_installed(root) else
              'unrecognised GRUB layout (no /boot/grub/grub.cfg)' if not (root / 'boot/grub/grub.cfg').is_file() else None)
    if reason:
        print('GRUB boot counter not configured:', reason, file=sys.stderr)
        return []
    try:
        text = grub_script(firmware == 'efi')
        path = root / SCRIPT
        if path.is_file() and path.read_text() == text:
            return []
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)
        return [str(path)]
    except OSError as error:
        print('GRUB boot counter not configured:', error, file=sys.stderr)
        return []
