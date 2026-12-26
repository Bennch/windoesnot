#!/bin/bash
# Checks on a freshly installed, logged-in test VM (run as root; ideas after Fedora openQA and openSUSE).
# Usage: post-install.sh [basic|apps|snapshot|restore-check|fill|unfill]
U=$(ls /home | head -1); N=$(id -u "$U"); sig=$(ls "/run/user/$N/hypr" 2>/dev/null | head -1)
H() { runuser -u "$U" -- env XDG_RUNTIME_DIR="/run/user/$N" WAYLAND_DISPLAY=wayland-1 HYPRLAND_INSTANCE_SIGNATURE="$sig" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$N/bus" "$@"; }
section() { echo; echo "== $*"; }

basic() {
    section system; uname -r; findmnt -n -o FSTYPE,OPTIONS /; df -h / | tail -1
    section "failed units"; systemctl --failed --no-legend; H systemctl --user --failed --no-legend
    section "journal errors (this boot)"; journalctl -b -p err --no-pager -o cat | sed -E 's/[0-9a-f]{8,}/X/g' | sort | uniq -c | sort -rn | head -40
    section coredumps; coredumpctl --no-pager --no-legend 2>/dev/null | head -10
    section "previous shutdown"; journalctl -b -1 --no-pager -o cat 2>/dev/null | grep -iE "failed unmounting|failed to unmount|timed out|job .* running|SIGKILL" | head -15
    section hyprland; H hyprctl configerrors; H hyprctl plugin list | grep -c Plugin
    section "shell warnings"; H qs log -c default 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' | grep -E "WARN|ERROR" | sort | uniq -c | head -25
    section services; for s in NetworkManager bluetooth cups.socket avahi-daemon firewalld ufw sddm snapper-timeline.timer grub-btrfsd fstrim.timer systemd-timesyncd; do
        echo "$s $(systemctl is-enabled "$s" 2>&1 | head -1) $(systemctl is-active "$s" 2>&1)"; done
    section boot; systemd-analyze 2>&1 | head -2
}

apps() {
    section "install and remove"; pacman -Sy --noconfirm >/dev/null 2>&1; echo "sync $?"
    pacman -S --noconfirm --needed htop >/dev/null 2>&1; echo "install $?"; pacman -Rns --noconfirm htop >/dev/null 2>&1; echo "remove $?"
    section "programs open"
    for app in ghostty firefox nautilus gnome-text-editor windoesnot-store; do
        command -v "$app" >/dev/null || { echo "$app: not found"; continue; }
        before=$(H hyprctl clients | grep -c '^Window')
        H hyprctl dispatch "hl.dsp.exec_cmd('$app')" >/dev/null 2>&1
        sleep 12
        echo "$app: windows $before -> $(H hyprctl clients | grep -c '^Window')"
    done
    H hyprctl clients | grep -E "^\s+class:" | sort | uniq -c
    section notification; H notify-send "Test" "post-install"; echo "exit $?"
    section "coredumps after apps"; coredumpctl --no-pager --no-legend 2>/dev/null | head -10
}

snapshot() {
    section snapshot
    echo before > /etc/wdn-restore-marker
    snapper --no-dbus -c root create --description wdn-test --print-number | tee /home/.wdn-snap
    echo after > /etc/wdn-restore-marker; touch /etc/wdn-added-later
    pacman -S --noconfirm --needed htop >/dev/null 2>&1; echo "htop installed $?"
    sleep 15
    section "boot menu knows it"; grep -c "snapshot" /boot/grub/grub-btrfs.cfg 2>/dev/null
    section restore; python3 /usr/lib/windoesnot/snapshots.py restore "{\"id\":\"$(cat /home/.wdn-snap)\"}" 2>&1
}

restore_check() {
    section "after restore"; cat /etc/wdn-restore-marker; ls /etc/wdn-added-later 2>&1; pacman -Q htop 2>&1; findmnt -n -o FSROOT /
    btrfs subvolume list / | awk '{print $NF}' | grep -v "^@/.snapshots/" | head -20; ls /var/lib/pacman/db.lck 2>&1
}

fill() {
    section "disk full"
    avail=$(df --output=avail -B1 / | tail -1)
    fallocate -l $((avail - 20000000)) /home/.wdn-fill 2>&1
    dd if=/dev/urandom of=/home/.wdn-fill2 bs=1M 2>&1 | tail -1
    df -h / | tail -1
    pacman -S --noconfirm htop 2>&1 | tail -4
    snapper --no-dbus -c root create --description full 2>&1 | tail -2
    H touch "/home/$U/full-test" 2>&1
}

unfill() { rm -f /home/.wdn-fill /home/.wdn-fill2 "/home/$U/full-test"; sync; df -h / | tail -1; ls /var/lib/pacman/db.lck 2>&1; pacman -Dk 2>&1 | tail -3; }

case ${1:-basic} in
    basic) basic;; apps) apps;; snapshot) snapshot;; restore-check) restore_check;; fill) fill;; unfill) unfill;;
    *) echo "unknown stage $1"; exit 2;;
esac
echo; echo "DONE ${1:-basic}"
