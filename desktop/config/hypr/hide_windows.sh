#!/bin/bash
STATE_FILE="/tmp/hyprdesk_hidden_windows"

# Restore only when a remembered window is really sitting in special:minimized. A leftover state file (its windows are already
# back, or closed) must not make the click do nothing: it is discarded and the windows are hidden as usual.
restore_needed=false
if [ -f "$STATE_FILE" ]; then
    minimized=$(timeout --kill-after=1 5 hyprctl clients -j | jq -r '.[] | select(.workspace.name == "special:minimized") | .address')
    while IFS='|' read -r address workspace; do
        if grep -qx "$address" <<<"$minimized"; then restore_needed=true; break; fi
    done < "$STATE_FILE"
fi

if $restore_needed; then
    # Restore: alle Fenster zurück auf ihre ursprünglichen Workspaces
    while IFS='|' read -r address workspace; do
        timeout --kill-after=1 5 windoesnot-hyprctl dispatch movetoworkspacesilent "${workspace},address:${address}"
    done < "$STATE_FILE"
    rm -f "$STATE_FILE"
else
    # Hide: alle sichtbaren Fenster (außer quickshell) nach special:minimized
    rm -f "$STATE_FILE"
    timeout --kill-after=1 5 hyprctl clients -j | jq -r '.[] | select(.workspace.id > 0 and .class != "quickshell") | "\(.address)|\(.workspace.id)"' > "$STATE_FILE"
    while IFS='|' read -r address workspace; do
        timeout --kill-after=1 5 windoesnot-hyprctl dispatch movetoworkspacesilent "special:minimized,address:${address}"
    done < "$STATE_FILE"
fi
