#!/usr/bin/env bash
# Install the portable command names without replacing host packages/configuration.
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if (( EUID != 0 )); then echo 'Run with sudo.' >&2; exit 1; fi
for command in windoesnot-hyprctl windoesnot-settings windoesnot-session windoesnot-initialize windoesnot-first-start windoesnot-layout windoesnot-restart-shell; do
    install -Dm755 "$project/desktop/bin/$command" "/usr/local/bin/$command"
done
if [[ -x "$project/build/components/bin/snappy-switcher" ]]; then
    install -Dm755 "$project/build/components/bin/snappy-switcher" /usr/local/bin/snappy-switcher
fi

# Read-only settings queries (including battery status) use the same path as
# packaged installations. Preserve an installed package's managed helper.
helper=/usr/lib/windoesnot/system_tools.py
if ! pacman -Qo "$helper" >/dev/null 2>&1; then
    install -Dm755 "$project/desktop/lib/windoesnot/system_tools.py" "$helper"
    # system_tools.py imports it; without it every Settings > System / Kernel call fails with ModuleNotFoundError
    install -Dm644 "$project/desktop/lib/windoesnot/update_channel.py" /usr/lib/windoesnot/update_channel.py
    install -Dm644 "$project/desktop/lib/windoesnot/hardening.py" /usr/lib/windoesnot/hardening.py
    install -Dm644 "$project/desktop/lib/windoesnot/hibernate.py" /usr/lib/windoesnot/hibernate.py
    install -Dm644 "$project/desktop/lib/windoesnot/airplane.py" /usr/lib/windoesnot/airplane.py
    install -Dm644 "$project/desktop/lib/windoesnot/connectivity.py" /usr/lib/windoesnot/connectivity.py
    install -Dm644 "$project/desktop/lib/windoesnot/hybrid_gpu.py" /usr/lib/windoesnot/hybrid_gpu.py
    install -Dm644 "$project/desktop/lib/windoesnot/rtc.py" /usr/lib/windoesnot/rtc.py
    install -Dm755 "$project/desktop/lib/windoesnot/boot_fallback.py" /usr/lib/windoesnot/boot_fallback.py
    install -Dm644 "$project/desktop/lib/windoesnot/rescue.py" /usr/lib/windoesnot/rescue.py
    install -Dm644 "$project/desktop/lib/windoesnot/timezone_geo.py" /usr/lib/windoesnot/timezone_geo.py
    install -Dm644 "$project/desktop/lib/windoesnot/secureboot.py" /usr/lib/windoesnot/secureboot.py
    for level in standard strict maximum; do
        install -Dm644 "$project/desktop/share/windoesnot/hardening/$level.conf" "/usr/share/windoesnot/hardening/$level.conf"
    done
    install -Dm644 "$project/desktop/share/polkit-1/actions/org.windoesnot.system.policy" /usr/share/polkit-1/actions/org.windoesnot.system.policy
fi

# Idle management helper library (windoesnot-idle) and the logind lid/power-button defaults.
if ! pacman -Qo /usr/lib/windoesnot/idle_config.py >/dev/null 2>&1; then
    install -Dm644 "$project/desktop/lib/windoesnot/idle_config.py" /usr/lib/windoesnot/idle_config.py
    install -Dm755 "$project/desktop/bin/windoesnot-idle" /usr/local/bin/windoesnot-idle
    install -Dm755 "$project/desktop/bin/windoesnot-power-key" /usr/local/bin/windoesnot-power-key
    install -Dm644 "$project/desktop/share/windoesnot/logind/50-windoesnot-lid.conf" /usr/share/windoesnot/logind/50-windoesnot-lid.conf
    install -Dm644 "$project/desktop/share/windoesnot/idle/hypridle.conf" /usr/share/windoesnot/idle/hypridle.conf
fi

# Display modes (Win+P) and laptop function keys: helper libraries and their commands.
if ! pacman -Qo /usr/lib/windoesnot/display_mode.py >/dev/null 2>&1; then
    install -Dm644 "$project/desktop/lib/windoesnot/display_mode.py" /usr/lib/windoesnot/display_mode.py
    install -Dm644 "$project/desktop/lib/windoesnot/fnkeys.py" /usr/lib/windoesnot/fnkeys.py
    install -Dm755 "$project/desktop/bin/windoesnot-display-mode" /usr/local/bin/windoesnot-display-mode
    install -Dm755 "$project/desktop/bin/windoesnot-fnkey" /usr/local/bin/windoesnot-fnkey
fi

# Local source installs need the same wallpaper assets as packaged installations.
for background in "$project"/desktop/share/backgrounds/windoesnot/*.jpg; do
    target="/usr/share/backgrounds/windoesnot/$(basename -- "$background")"
    if ! pacman -Qo "$target" >/dev/null 2>&1; then
        install -Dm644 "$background" "$target"
    fi
done
