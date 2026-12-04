#!/usr/bin/env bash
# This script runs only in the image chroot created by mkarchiso 91.
set -euo pipefail
[[ -f /etc/windoesnot-image-build ]] || { echo 'Image build marker missing; refusing.' >&2; exit 1; }
# A silent Hyprland bump once broke rendering (0.57's
# quirks.skip_non_kms_dmabuf_formats, see desktop/config/hypr/lua/init.lua,
# 2026-10-30): bars went black and Ghostty SIGSEGV'd, on virtio-gpu only.
# Not a build-blocking check — every ISO gets tested by hand regardless —
# just a loud, hard-to-miss flag in the build log when it's worth testing
# rendering and GTK apps extra carefully.
strip_rebuild_suffix() { local release=${1##*-}; printf '%s-%s\n' "${1%-*}" "${release%%.*}"; }
hyprland_installed=$(pacman -Q hyprland | awk '{print $2}')
hyprland_pinned=$(python3 -c "import json; print(json.load(open('/usr/share/windoesnot/sources.json'))['hyprland']['version'])")
if [[ $(strip_rebuild_suffix "$hyprland_installed") != $(strip_rebuild_suffix "$hyprland_pinned") ]]; then
    printf '\n================================================================\n'
    printf 'HYPRLAND VERSION CHANGED since the last tested build:\n'
    printf '  last confirmed-good (sources.json): %s\n' "$hyprland_pinned"
    printf '  installed in this build:            %s\n' "$hyprland_installed"
    printf 'Test bar/taskbar transparency and GTK apps (Ghostty) carefully.\n'
    printf 'Update sources.json once this build is confirmed good.\n'
    printf '================================================================\n\n'
fi
# archiso removes sync DBs during cleanup: retain their age and package origins
# before that cleanup, so the finished build can be checked without guessing.
python3 /usr/share/windoesnot/tools/check-iso-freshness.py --snapshot \
    /var/lib/pacman/sync /var/lib/pacman/local /usr/share/windoesnot/build-sync.json
python3 -c 'import sys; sys.path.insert(0,"/usr/share/windoesnot/iso"); from boot_splash import finish_theme; finish_theme("/")'
# Produce archiso initramfs for both boot-menu kernels, without changing host tools.
for kernel in linux-cachyos linux-cachyos-lts; do
    cat > "/etc/mkinitcpio.d/$kernel.preset" <<EOF
ALL_kver='/boot/vmlinuz-$kernel'
PRESETS=('archiso')
archiso_config='/etc/mkinitcpio.conf.d/archiso.conf'
archiso_image='/boot/initramfs-$kernel.img'
EOF
done
mkinitcpio -P
locale-gen
project=/usr/share/windoesnot
"$project/tools/build-image-boot-language.sh"
"$project/tools/build-image-device-manager.sh"
"$project/tools/build-image-connectivity.sh"
"$project/tools/build-image-nautilus.sh"
"$project/tools/build-image-quickshell.sh"
"$project/tools/build-image-packages.sh"
"$project/tools/build-calamares.sh"
# Configure the image after package hooks have created the resolver and
# NetworkManager defaults; Avahi remains the sole mDNS responder.
bash "$project/iso/configure-mdns.sh"
# This image deliberately excludes all ZFS packages. Drop the dangling
# modules-load entry they leave behind, but retain it if a ZFS provider exists.
if ! pacman -Qq | grep -Eq '^(zfs|zfs-dkms|zfs-linux|zfs-linux-lts|zfs-utils)$'; then
  rm -f /etc/modules-load.d/zfs.conf
fi
# The taskbar/Start menu spawn-and-disown a fresh ghostty process per click;
# GTK single-instance's D-Bus handoff can lose that race and the window
# flashes shut. extras/nautilus/windoesnot-terminal.py already avoids this
# the same way for its own launches.
sed -i 's/--gtk-single-instance=true/--gtk-single-instance=false/' /usr/share/applications/com.mitchellh.ghostty.desktop
# Ghostty's own GTK4/EGL context creation fails outright on virtio-gpu
# (BadMatch), independently of the Hyprland-level quirk above. Shadow the
# real binary via PATH so every launch path (desktop file, taskbar/Start
# menu, the power menu's hardcoded "ghostty" fallback) goes through the
# virtio check, not just one call site. See iso/ghostty-wrapper.sh.
install -Dm755 "$project/iso/ghostty-wrapper.sh" /usr/local/bin/ghostty
# Version-matched signed optional apps; no online access needed during installation.
python3 "$project/iso/software/prepare.py"
# Firefox defaults follow the system; per-profile choices still take precedence.
install -Dm644 "$project/iso/firefox-defaults.js" /usr/lib/firefox/defaults/pref/windoesnot.js
# Bootstrap both skel and the live account using the exact shared code/defaults.
HOME=/etc/skel XDG_CONFIG_HOME=/etc/skel/.config XDG_STATE_HOME=/etc/skel/.local/state /usr/bin/windoesnot-initialize
# Terminal greeting (wordmark, slogan, info boxes) in every shell offered by the
# installer. Fish overrides CachyOS's stock fastfetch greeting. Users opt out in
# Settings (writes ~/.config/windoesnot/no-greeting, checked by the script).
install -d /etc/skel/.config/fish
printf '\nfunction fish_greeting\n    command -sq windoesnot-greeting; and windoesnot-greeting\nend\n' >> /etc/skel/.config/fish/config.fish
printf '\ncommand -v windoesnot-greeting >/dev/null && windoesnot-greeting\n' >> /etc/skel/.zshrc
printf '\n[[ $- == *i* ]] && command -v windoesnot-greeting >/dev/null && windoesnot-greeting\n' >> /etc/skel/.bashrc
cp -a /etc/skel/. /home/liveuser/
chown -R liveuser:liveuser /home/liveuser
timeout --kill-after=2 30 systemctl disable sddm.service 2>/dev/null || true
timeout --kill-after=2 30 systemctl disable systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service 2>/dev/null || true
# Boot must never wait for or fail on NTP (offline, emulated VMs).
timeout --kill-after=2 30 systemctl disable systemd-time-wait-sync.service 2>/dev/null || true
timeout --kill-after=2 30 systemctl enable getty@tty1.service
timeout --kill-after=2 30 systemctl enable windoesnot-live-language.service
timeout --kill-after=2 30 systemctl enable windoesnot-old-gpu.service
ln -sfn /usr/lib/systemd/system/getty@.service /etc/systemd/system/autovt@.service
timeout --kill-after=2 30 systemctl enable windoesnot-super-tap@liveuser.service
timeout --kill-after=2 30 systemctl enable windoesnot-flathub-appstream.timer
# Gamepads (windoesnot-controller): daemon and D-Bus bridge run from the first boot, also in the installed system (it is
# a copy of this image); the dstx group owns the device nodes, the live account and installed users (users.conf) are members.
timeout --kill-after=2 30 systemctl enable dstx-daemon.service dstx-dbus.service
getent group dstx >/dev/null || groupadd --system dstx
usermod -aG dstx liveuser
# Windows mode: libvirt's modular daemons start on demand (sockets only); windoesnot-winmoded itself is started over D-Bus and never at boot.
timeout --kill-after=2 30 systemctl enable virtqemud.socket virtnetworkd.socket virtstoraged.socket virtnodedevd.socket virtlogd.socket 2>/dev/null || true
# VMware guest services for host<->guest clipboard (spice-vdagentd is started by udev). Gated by
# ConditionVirtualization, so they stay inert on real hardware.
timeout --kill-after=2 30 systemctl enable vmtoolsd.service vmware-vmblock-fuse.service 2>/dev/null || true
# A serial console makes VM boot failures inspectable without a working GPU.
timeout --kill-after=2 30 systemctl enable serial-getty@ttyS0.service
# The firewall stays off in the live session. finalize-install.sh turns it on for installed systems.
timeout --kill-after=2 30 systemctl disable ufw.service 2>/dev/null || true
sed -i 's/^ENABLED=.*/ENABLED=no/' /etc/ufw/ufw.conf 2>/dev/null || true
# nss-mdns: resolve *.local names (network printers) before DNS. Matches the avahi documentation.
if [[ -f /etc/nsswitch.conf ]] && grep -q '^hosts:' /etc/nsswitch.conf; then
  sed -i 's/^hosts:.*/hosts: mymachines mdns_minimal [NOTFOUND=return] resolve files myhostname dns/' /etc/nsswitch.conf
fi
# Re-establish our offline settings after distro package hooks have run.
mkdir -p /etc/windoesnot-calamares
cp -a /usr/share/windoesnot/iso/calamares/. /etc/windoesnot-calamares/
# Add the channel only after the image's package transactions are complete.
cat > /etc/pacman.d/windoesnot.conf <<'EOF'
[windoesnot]
SigLevel = Required DatabaseRequired TrustedOnly
Server = https://download.windoesnot.me/repo/x86_64
EOF
python3 - <<'PY'
from pathlib import Path
import re
config = Path('/etc/pacman.conf')
lines = config.read_text().splitlines(keepends=True)
include = 'Include = /etc/pacman.d/windoesnot.conf'
if include in ''.join(lines) or re.search(r'^\[windoesnot\]', ''.join(lines), re.M):
    raise SystemExit('WinDoesNot repository already present before final image setup')
position = next((i for i, line in enumerate(lines) if re.match(r'^\[(?!options\])', line)), len(lines))
lines.insert(position, include + '\n\n')
config.write_text(''.join(lines))
PY
python3 "$project/tools/check-image-installer.py"
printf 'WinDoesNot development image\n' > /etc/issue
pacman -Q > /usr/share/windoesnot/IMAGE-PACKAGES.txt
