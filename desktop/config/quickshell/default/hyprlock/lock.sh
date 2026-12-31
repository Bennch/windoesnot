#!/usr/bin/env bash
set -euo pipefail

# Takes a screenshot of the focused monitor, blurs it, and launches Hyprlock.
# Tools needed (install yourself via sudo): hyprlock, grim, imagemagick, jq.

# One lock screen is enough.
pidof -q hyprlock && exit 0

if [ "${1:-}" = --sleep ]; then
    # Going to sleep there are only seconds: hyprlock takes and blurs the picture itself.
    tmp_png=screenshot
else
tmp_png="${XDG_RUNTIME_DIR:-/tmp}/hyprlock-bg.png"
output=""

if command -v windoesnot-hyprctl >/dev/null 2>&1 && command -v jq >/dev/null 2>&1; then
    output="$(timeout --kill-after=1 5 windoesnot-hyprctl -j monitors | jq -r '.[] | select(.focused) | .name' | head -n1 || true)"
fi

if command -v grim >/dev/null 2>&1; then
    if [ -n "$output" ]; then
        timeout --kill-after=1 8 grim -o "$output" "$tmp_png"
    else
        timeout --kill-after=1 8 grim "$tmp_png"
    fi
else
    echo "grim is required to take the lock-screen screenshot." >&2
    exit 1
fi

if command -v magick >/dev/null 2>&1; then
    magick "$tmp_png" -blur 0x18 "$tmp_png"
elif command -v convert >/dev/null 2>&1; then
    convert "$tmp_png" -blur 0x18 "$tmp_png"
else
    echo "ImageMagick (magick/convert) is required to blur the screenshot." >&2
    exit 1
fi
fi

# A personal hyprlock.conf wins; without one (every fresh install) use the one shipped next to this script.
conf="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hyprlock.conf"
[ -f "$conf" ] || conf="$(dirname -- "$0")/hyprlock.conf"
case ${LC_MESSAGES:-${LANG:-}} in
    de*) export WDN_LOCK_HINT="Passwort eingeben, um zu entsperren" WDN_LOCK_PLACEHOLDER="Passwort" ;;
    *) export WDN_LOCK_HINT="Type your password to unlock" WDN_LOCK_PLACEHOLDER="Password" ;;
esac
export WDN_LOCK_BG="$tmp_png"
# The idle service and the sleep lock can both ask at once; taking the picture above takes a moment.
pidof -q hyprlock && exit 0
exec hyprlock -c "$conf"
