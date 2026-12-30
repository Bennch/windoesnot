#!/usr/bin/env python3
"""Hardware clock (RTC) and Windows: status for Settings > Input, language & time, plus the validator for the root action.

Windows keeps the hardware clock in local time, Linux in UTC. On a dual-boot computer one of them shows the wrong time
after every switch. Two fixes: tell Windows to use UTC (better, see WINDOWS_FIX) or tell Linux to use local time
(`timedatectl set-local-rtc 1`, the one-click fix in Settings; systemd documents local time in the RTC as second-class:
daylight-saving changes can be missed while the computer is off).

    python3 -I /usr/lib/windoesnot/rtc.py        JSON: {localRtc, windows, signals, showCard}

Windows signal at run time: an entry "Windows Boot Manager" in the firmware boot menu (`efibootmgr`, readable without
root). Nothing is mounted or scanned. No signal (BIOS boot, no efibootmgr): the card stays hidden unless the clock is
already in local time (then it offers the way back).
"""
import json
import re
import subprocess
import sys

# Windows side, exact text for the card: DWORD 1 = "the hardware clock is UTC". Run once in an administrator command prompt.
WINDOWS_FIX = r'reg add "HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\TimeZoneInformation" /v RealTimeIsUniversal /t REG_DWORD /d 1 /f'


def run(argv, timeout=8):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 127, ''
    return done.returncode, done.stdout


def parse_local_rtc(text):
    """`timedatectl show -p LocalRTC` -> True / False, None when unknown."""
    match = re.search(r'(?m)^LocalRTC=(yes|no)\s*$', text)
    return None if match is None else match.group(1) == 'yes'


def windows_in_boot_menu(efibootmgr_text):
    return bool(re.search(r'(?m)^Boot[0-9A-Fa-f]{4}\*?\s+Windows Boot Manager\b', efibootmgr_text))


def status(runner=run):
    code, out = runner(['timedatectl', 'show', '-p', 'LocalRTC'])
    local = parse_local_rtc(out) if code == 0 else None
    code, out = runner(['efibootmgr'])
    windows = windows_in_boot_menu(out) if code == 0 else False
    return {'localRtc': local, 'windows': windows,
            'showCard': local is not None and (windows or local),
            'windowsFix': WINDOWS_FIX}


def validate_payload(payload):
    """Payload of the root action `rtc-local-set`: exactly {'local': true|false}."""
    if type(payload) is not dict or set(payload) != {'local'} or type(payload['local']) is not bool:
        raise ValueError('Unsupported hardware clock choice')
    return payload['local']


def set_local_argv(local):
    # No --adjust-system-clock: the system clock is right (NTP), so the hardware clock is rewritten from it in the new
    # format. With the option the system clock would be re-read from the old hardware value and jump by the UTC offset.
    return ['/usr/bin/timedatectl', 'set-local-rtc', '1' if local else '0']


if __name__ == '__main__':
    if len(sys.argv) != 1:
        print('Usage: rtc.py', file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(status()))
