#!/usr/bin/env bash
# Installed systems only: NetworkManager passes DNS to systemd-resolved, which can speak DNS over TLS
# (Network app > DNS). Not run for the live image, whose resolver must stay as it is.
# The drop-in is installed once, so rerunning never overwrites local administrator edits.
# Usage: configure-dns.sh [root]; with a root other than / the service and the resolv.conf link are only prepared.
set -euo pipefail

root=${1:-/}
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/config" && pwd)
target="$root/etc/NetworkManager/conf.d/91-windoesnot-dns.conf"
if [[ ! -e $target && ! -L $target ]]; then
    install -D -m 0644 "$source_dir/NetworkManager/conf.d/91-windoesnot-dns.conf" "$target"
fi

stub=/run/systemd/resolve/stub-resolv.conf
resolv="$root/etc/resolv.conf"
# A symlink that already points at a resolved file is left alone; anything else (a copied live resolver, a file
# written by an earlier NetworkManager) is replaced, because with dns=systemd-resolved NetworkManager only updates
# resolved and the system must read resolved's stub.
case "$(readlink "$resolv" 2>/dev/null || true)" in
    */systemd/resolve/*|../run/systemd/resolve/*) ;;
    *) ln -sfn "$stub" "$resolv" ;;
esac

if [[ $root == / ]]; then
    timeout --kill-after=2 30 systemctl enable systemd-resolved.service 2>/dev/null \
        || echo 'systemd-resolved.service could not be enabled' >&2
else
    mkdir -p "$root/etc/systemd/system/multi-user.target.wants" "$root/etc/systemd/system/sysinit.target.wants"
    ln -sfn /usr/lib/systemd/system/systemd-resolved.service "$root/etc/systemd/system/sysinit.target.wants/systemd-resolved.service"
fi
