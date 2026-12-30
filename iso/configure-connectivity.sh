#!/usr/bin/env bash
# Installed systems only: NetworkManager checks connectivity so the desktop can open a captive portal's sign-in page.
# Never run for the live image. The drop-in is installed once, so rerunning never overwrites an administrator's edit or
# the choice made in Settings. Usage: configure-connectivity.sh [root]
set -euo pipefail

root=${1:-/}
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/config" && pwd)
target="$root/etc/NetworkManager/conf.d/92-windoesnot-connectivity.conf"
if [[ ! -e $target && ! -L $target ]]; then
    install -D -m 0644 "$source_dir/NetworkManager/conf.d/92-windoesnot-connectivity.conf" "$target"
fi
