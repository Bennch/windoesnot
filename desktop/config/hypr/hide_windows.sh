#!/bin/bash
# Show desktop: hide every window (move it to special:minimized) or restore the ones hidden before.
# windoesnot-hyprctl takes the dispatcher and its arguments as separate arguments (the Lua config of Hyprland 0.57 rejects plain hyprctl).
#
# State file lines: address|workspace|monitor. The workspace is "-" for a window whose workspace has no number: on the host the main
# monitor's workspace showed up as "undefined" (no id), and selecting by `.workspace.id > 0` left every window on that monitor open.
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
    monitors=$(timeout --kill-after=1 3 hyprctl monitors -j 2>/dev/null || echo '[]')
    while IFS='|' read -r address workspace monitor; do
        target=$workspace
        if ! [[ $workspace =~ ^[0-9]+$ ]]; then
            # No number remembered: the window goes to what its monitor shows now (that workspace is new after the hide), else 1.
            target=$(jq -r --argjson m "${monitor:-0}" '[.[] | select(.id == $m) | .activeWorkspace.id | select(. != null and . > 0)] | first // 1' <<<"$monitors" 2>/dev/null)
            [[ $target =~ ^[0-9]+$ ]] || target=1
        fi
        windoesnot-hyprctl dispatch movetoworkspacesilent "${target},address:${address}" >/dev/null 2>&1 &
    done < "$STATE_FILE"
    wait
    rm -f "$STATE_FILE"
else
    targets=$(jq -r '.[] | select(.mapped != false and .class != "quickshell" and (.workspace.name | startswith("special:") | not)) | "\(.address)|\(if (.workspace.id // 0) > 0 then .workspace.id else "-" end)|\(.monitor // 0)"' <<<"$clients")
    [ -z "$targets" ] && exit 0            # nothing visible to hide
    printf '%s\n' "$targets" > "$STATE_FILE"
    while IFS='|' read -r address _; do
        windoesnot-hyprctl dispatch movetoworkspacesilent "special:minimized,address:${address}" >/dev/null 2>&1 &
    done <<<"$targets"
    wait
fi
