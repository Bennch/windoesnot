#!/usr/bin/env bash
# Host test install of the gaming session (project files only, no packages touched).
#   sudo tools/install-gaming-session-host.sh           install (backs up replaced files)
#   sudo tools/install-gaming-session-host.sh --remove  take it out again, restore the backup
set -euo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
(( EUID == 0 )) || { echo 'Run with sudo.' >&2; exit 1; }

state=/var/lib/windoesnot/host-gaming-session
helper=/usr/lib/windoesnot/system_tools.py
policy=/usr/share/polkit-1/actions/org.windoesnot.system.policy
session=/usr/share/wayland-sessions/windoesnot-gaming.desktop
launcher=/usr/local/bin/windoesnot-gaming-session
next=/etc/sddm.conf.d/zz-windoesnot-next-session.conf

if [[ ${1:-} == --remove ]]; then
    rm -f "$session" "$launcher" "$next"
    for f in "$helper" "$policy"; do
        [[ -f $state/$(basename "$f") ]] && install -m "$(stat -c %a "$state/$(basename "$f")")" "$state/$(basename "$f")" "$f"
    done
    echo 'Gaming session removed, previous helper and policy restored.'
    exit 0
fi

for dep in gamescope steam pkexec; do command -v "$dep" >/dev/null || { echo "$dep is missing" >&2; exit 1; }; done
[[ $(readlink -f /etc/systemd/system/display-manager.service) == */sddm.service ]] || { echo 'SDDM is not the display manager' >&2; exit 1; }
for f in "$helper" "$policy"; do pacman -Qo "$f" >/dev/null 2>&1 && { echo "$f belongs to a package, not replacing" >&2; exit 1; }; done

install -d "$state"
for f in "$helper" "$policy"; do
    [[ -f $state/$(basename "$f") ]] || cp -p "$f" "$state/$(basename "$f")"
done
python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$project/desktop/lib/windoesnot/system_tools.py"
xmllint --noout "$project/desktop/share/polkit-1/actions/org.windoesnot.system.policy"
bash -n "$project/desktop/bin/windoesnot-gaming-session"

install -Dm755 "$project/desktop/lib/windoesnot/system_tools.py" "$helper"
install -Dm644 "$project/desktop/lib/windoesnot/update_channel.py" "$(dirname "$helper")/update_channel.py"  # imported by system_tools.py
install -Dm644 "$project/desktop/lib/windoesnot/hardening.py" "$(dirname "$helper")/hardening.py"  # imported by system_tools.py
install -Dm644 "$project/desktop/lib/windoesnot/hibernate.py" "$(dirname "$helper")/hibernate.py"  # imported by system_tools.py
install -Dm644 "$project/desktop/lib/windoesnot/airplane.py" "$(dirname "$helper")/airplane.py"
install -Dm644 "$project/desktop/lib/windoesnot/connectivity.py" "$(dirname "$helper")/connectivity.py"
install -Dm644 "$project/desktop/lib/windoesnot/hybrid_gpu.py" "$(dirname "$helper")/hybrid_gpu.py"
install -Dm644 "$project/desktop/lib/windoesnot/rtc.py" "$(dirname "$helper")/rtc.py"
install -Dm755 "$project/desktop/lib/windoesnot/boot_fallback.py" "$(dirname "$helper")/boot_fallback.py"
install -Dm644 "$project/desktop/lib/windoesnot/rescue.py" "$(dirname "$helper")/rescue.py"
install -Dm644 "$project/desktop/lib/windoesnot/timezone_geo.py" "$(dirname "$helper")/timezone_geo.py"
install -Dm644 "$project/desktop/lib/windoesnot/secureboot.py" "$(dirname "$helper")/secureboot.py"
install -Dm644 "$project/desktop/share/polkit-1/actions/org.windoesnot.system.policy" "$policy"
install -Dm755 "$project/desktop/bin/windoesnot-gaming-session" "$launcher"
install -Dm644 "$project/desktop/share/wayland-sessions/windoesnot-gaming.desktop" "$session"
echo "Installed. Backup of the replaced files: $state"
echo 'Remove again: sudo tools/install-gaming-session-host.sh --remove'
