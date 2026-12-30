#!/usr/bin/env bash
# Installed systems only, and only when Windows was found on this computer: keep the hardware clock in local time.
# Windows stores local time in the hardware clock (RTC), Linux stores UTC, so a dual-boot computer shows the wrong time
# after every switch. Without Windows nothing changes (the hardware clock stays UTC, which is what Linux wants).
#
# Windows signal (read only, nothing is mounted): the Windows boot manager file on the EFI system partition. On BIOS
# systems or when the ESP is not mounted in the target there is no safe signal, so nothing is done there; Settings >
# Input, language & time offers the same switch later. The switch itself is /etc/adjtime, whose third line `LOCAL`
# systemd reads as "RTC in local time" (what `timedatectl set-local-rtc 1` writes); timedatectl cannot run in the
# installer chroot.
# Usage: configure-rtc.sh [root]. Exits 0 in every case; the clock is never a reason to fail an installation.
set -uo pipefail

root=${1:-/}
found=
for dir in boot efi boot/efi; do
    for name in bootmgfw.efi bootmgr.efi; do
        for path in "$root/$dir/EFI/Microsoft/Boot/$name" "$root/$dir/EFI/microsoft/boot/$name"; do
            [[ -f $path ]] && found=$path
        done
    done
done
if [[ -z $found ]]; then
    echo 'No Windows boot manager on the EFI system partition: hardware clock stays in UTC'
    exit 0
fi

adjtime="$root/etc/adjtime"
if [[ -f $adjtime ]]; then
    # keep the drift data (lines 1 and 2), only the third line decides UTC or LOCAL
    { head -n 2 "$adjtime"; echo LOCAL; } > "$adjtime.new" 2>/dev/null && mv -f "$adjtime.new" "$adjtime"
else
    mkdir -p "$root/etc" && printf '0.0 0 0.0\n0\nLOCAL\n' > "$adjtime"
fi
echo "Windows found ($found): hardware clock set to local time (/etc/adjtime)"
# Write the right time into the clock now when the installer chroot can reach it (best effort).
if [[ $root == / ]] && command -v hwclock >/dev/null 2>&1; then
    timeout --kill-after=2 15 hwclock --systohc --localtime 2>/dev/null || true
fi
exit 0
