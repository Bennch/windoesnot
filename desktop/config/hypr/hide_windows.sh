#!/bin/bash
# Show desktop: hide every window (move it to special:minimized) or restore the ones hidden before.
# Dispatches go through windoesnot-hyprctl (plain hyprctl dispatch does not accept the Lua config syntax of Hyprland 0.57).
STATE_FILE="/tmp/hyprdesk_hidden_windows"
clients=$(timeout --kill-after=1 3 hyprctl clients -j)

# Restore only when a remembered window is really in special:minimized; a leftover state file must not swallow the click.
restore=false
if [ -f "$STATE_FILE" ]; then
    minimized=$(jq -r '.[] | select(.workspace.name == "special:minimized") | .address' <<<"$clients")
    while IFS='|' read -r address _; do
        grep -qx "$address" <<<"$minimized" && { restore=true; break; }
    done < "$STATE_FILE"
fi

if $restore; then
    while IFS='|' read -r address workspace; do
        windoesnot-hyprctl dispatch "movetoworkspacesilent ${workspace},address:${address}" >/dev/null 2>&1 &
    done < "$STATE_FILE"
    wait
    rm -f "$STATE_FILE"
else
    rm -f "$STATE_FILE"
    jq -r '.[] | select(.workspace.id > 0 and .class != "quickshell") | "\(.address)|\(.workspace.id)"' <<<"$clients" > "$STATE_FILE"
    while IFS='|' read -r address _; do
        windoesnot-hyprctl dispatch "movetoworkspacesilent special:minimized,address:${address}" >/dev/null 2>&1 &
    done < "$STATE_FILE"
    wait
fi
