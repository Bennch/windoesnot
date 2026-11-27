#!/bin/bash
# Show desktop: hide every window (move it to special:minimized) or restore the ones hidden before.
# windoesnot-hyprctl takes the dispatcher and its arguments as separate arguments (the Lua config of Hyprland 0.57 rejects plain hyprctl).
STATE_FILE="/tmp/hyprdesk_hidden_windows"
clients=$(timeout --kill-after=1 3 hyprctl clients -j)

# Restore when a remembered window is really in special:minimized. A leftover or empty state file must not swallow the click.
restore=false
if [ -s "$STATE_FILE" ]; then
    minimized=$(jq -r '.[] | select(.workspace.name == "special:minimized") | .address' <<<"$clients")
    while IFS='|' read -r address _; do
        grep -qx "$address" <<<"$minimized" && { restore=true; break; }
    done < "$STATE_FILE"
fi

if $restore; then
    while IFS='|' read -r address workspace; do
        windoesnot-hyprctl dispatch movetoworkspacesilent "${workspace},address:${address}" >/dev/null 2>&1 &
    done < "$STATE_FILE"
    wait
    rm -f "$STATE_FILE"
else
    targets=$(jq -r '.[] | select(.workspace.id > 0 and .class != "quickshell") | "\(.address)|\(.workspace.id)"' <<<"$clients")
    [ -z "$targets" ] && exit 0            # nothing visible to hide
    printf '%s\n' "$targets" > "$STATE_FILE"
    while IFS='|' read -r address _; do
        windoesnot-hyprctl dispatch movetoworkspacesilent "special:minimized,address:${address}" >/dev/null 2>&1 &
    done <<<"$targets"
    wait
fi
