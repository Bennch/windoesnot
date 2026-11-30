#!/bin/bash
# Show desktop (toggle): hide every window (move it to special:minimized), or bring the hidden ones back.
#   hide_windows.sh                          toggle all windows
#   hide_windows.sh minimize ADDRESS...      hide these windows
#   hide_windows.sh restore [--focus] ADDRESS[:WORKSPACE]...   bring these windows back (the workspace is only a hint; anything that is not a
#                                            real number, "undefined" included, means: where the window's monitor is now). --focus focuses the
#                                            first one and wakes the client with a 1 px resize (GTK4 windows restored from special:minimized
#                                            stop drawing until they get a configure event).
# The taskbar, the app and taskbar menus, and the store button all call this instead of chaining their own `&&` dispatches: one lost or
# rejected dispatch in such a chain skipped every window after it.
# windoesnot-hyprctl takes the dispatcher and its arguments as separate arguments (the Lua config of Hyprland 0.57 rejects plain hyprctl).
#
# Robust by checking, not by hoping: after the moves the script reads the window list again and repeats what did not arrive
# (parallel dispatches were lost on the host: Firefox stayed hidden on the second click). Windows are found by what they are, never by
# name or class. State file lines: address|workspace|monitor; the workspace is "-" when it has no number (the main monitor's workspace
# showed up as "undefined"); such a window returns to the workspace its monitor shows then.
# Every run is logged to $XDG_RUNTIME_DIR/hide-windows.log (what was found, what had to be repeated).
STATE_FILE="/tmp/hyprdesk_hidden_windows"
RUN_DIR="${XDG_RUNTIME_DIR:-/tmp}"
LOG="$RUN_DIR/hide-windows.log"
STAMP="$RUN_DIR/hide-windows.stamp"
ATTEMPTS=4
# A second call right after a run is ignored (a double click, or one click reaching the script twice, hid everything and
# brought it back 0.85 s later: "show desktop does nothing"). A deliberate toggle takes longer than this.
DEBOUNCE_MS="${HIDE_WINDOWS_DEBOUNCE_MS:-1000}"
log() { printf '%s %s\n' "$(date +%T.%3N)" "$*" >> "$LOG" 2>/dev/null; }
now_ms() { date +%s%3N; }

MODE=toggle
case "${1:-}" in minimize|restore) MODE=$1; shift ;; esac
exec 9>"$RUN_DIR/hide-windows.lock"
if [ "$MODE" = toggle ]; then
    flock -n 9 || { log "skipped: another run is active (caller: $(ps -o comm= -p "$PPID" 2>/dev/null))"; exit 0; }
    last=$(cat "$STAMP" 2>/dev/null || echo 0)
    if [ $(( $(now_ms) - last )) -lt "$DEBOUNCE_MS" ]; then
        log "skipped: repeated call within ${DEBOUNCE_MS} ms (caller: $(ps -o comm= -p "$PPID" 2>/dev/null))"
        exit 0
    fi
else
    flock -w 5 9 || { log "$MODE: lock not available"; exit 1; }
fi
trap 'now_ms > "$STAMP"' EXIT
log "$MODE (caller: $(ps -o comm= -p "$PPID" 2>/dev/null))"
[ "$(stat -c %s "$LOG" 2>/dev/null || echo 0)" -gt 200000 ] && : > "$LOG"
list() { timeout --kill-after=1 3 hyprctl clients -j 2>/dev/null; }
move() { windoesnot-hyprctl dispatch movetoworkspacesilent "$1,address:$2" >/dev/null 2>&1; }

# True when the window at $1 is where it should be ($test is a jq test on the client) or is gone (closed meanwhile).
arrived() {
    jq -e --arg a "$1" "(any(.[]; .address == \$a) | not) or any(.[]; .address == \$a and ($test))" <<<"$clients" >/dev/null 2>&1
}

# Move every "address|target" line of $1, then re-check (jq test $2). First round in parallel, repeated rounds one by one.
settle() {
    local plan=$1 attempt pending address target
    test=$2
    for attempt in $(seq 1 "$ATTEMPTS"); do
        if [ "$attempt" -eq 1 ]; then
            pending=$plan
        else
            clients=$(list)
            pending=$(while IFS='|' read -r address target; do
                [ -n "$address" ] || continue
                arrived "$address" || printf '%s|%s\n' "$address" "$target"
            done <<<"$plan")
            [ -z "$pending" ] && { log "settled after $((attempt - 1)) round(s)"; return 0; }
            log "round $attempt repeats: $(tr '\n' ' ' <<<"$pending")"
        fi
        if [ "$attempt" -eq 1 ]; then
            while IFS='|' read -r address target; do [ -n "$address" ] && move "$target" "$address" & done <<<"$pending"
            wait
        else
            while IFS='|' read -r address target; do [ -n "$address" ] && { move "$target" "$address"; sleep 0.05; }; done <<<"$pending"
        fi
        sleep 0.1
    done
    clients=$(list)
    pending=$(while IFS='|' read -r address target; do
        [ -n "$address" ] || continue
        arrived "$address" || printf '%s ' "$address"
    done <<<"$plan")
    [ -z "$pending" ] && { log "settled"; return 0; }
    log "GAVE UP on: $pending"; return 1
}

# Where a window returns to: the remembered workspace when it is a real number, else what its monitor shows now, else 1.
target_for() {
    local workspace=$1 monitor=$2 target
    if [[ $workspace =~ ^[0-9]+$ ]] && [ "$workspace" -gt 0 ]; then printf '%s' "$workspace"; return; fi
    target=$(jq -r --argjson m "${monitor:-0}" '[.[] | select(.id == $m) | .activeWorkspace.id | select(. != null and . > 0)] | first // 1' <<<"$monitors" 2>/dev/null)
    [[ $target =~ ^[0-9]+$ ]] || target=1
    printf '%s' "$target"
}
monitor_of() { jq -r --arg a "$1" '[.[] | select(.address == $a) | .monitor] | first // 0' <<<"$clients" 2>/dev/null; }

if [ "$MODE" = minimize ]; then
    clients=$(list)
    plan=$(for address in "$@"; do [[ $address =~ ^0x[0-9a-fA-F]+$ ]] && printf '%s|special:minimized\n' "$address"; done)
    [ -z "$plan" ] && exit 0
    log "minimize: $(tr '\n' ' ' <<<"$plan")"
    settle "$plan" '.workspace.name == "special:minimized"'
    exit $?
fi

if [ "$MODE" = restore ]; then
    focus=false
    [ "${1:-}" = "--focus" ] && { focus=true; shift; }
    clients=$(list)
    monitors=$(timeout --kill-after=1 3 hyprctl monitors -j 2>/dev/null || echo '[]')
    plan=''
    first=''
    for item in "$@"; do
        address=${item%%:*}; workspace=${item#*:}; [ "$workspace" = "$item" ] && workspace=''
        [[ $address =~ ^0x[0-9a-fA-F]+$ ]] || continue
        [ -z "$first" ] && first=$address
        plan+="$address|$(target_for "$workspace" "$(monitor_of "$address")")"$'\n'
    done
    plan=${plan%$'\n'}
    [ -z "$plan" ] && exit 0
    log "restore: $(tr '\n' ' ' <<<"$plan")"
    settle "$plan" '.workspace.name != "special:minimized"'; status=$?
    if $focus && [ -n "$first" ]; then
        sleep 0.15
        windoesnot-hyprctl dispatch focuswindow "address:$first" >/dev/null 2>&1
        windoesnot-hyprctl dispatch resizeactive 1 0 >/dev/null 2>&1
        windoesnot-hyprctl dispatch resizeactive -1 0 >/dev/null 2>&1
    fi
    exit $status
fi

clients=$(list)

# Restore when a remembered window is really in special:minimized. A leftover or empty state file must not swallow the click.
restore=false
if [ -s "$STATE_FILE" ]; then
    minimized=$(jq -r '.[] | select(.workspace.name == "special:minimized") | .address' <<<"$clients")
    while IFS='|' read -r address _; do
        grep -qx "$address" <<<"$minimized" && { restore=true; break; }
    done < "$STATE_FILE"
fi

if $restore; then
    log "restore: $(tr '\n' ' ' < "$STATE_FILE")"
    monitors=$(timeout --kill-after=1 3 hyprctl monitors -j 2>/dev/null || echo '[]')
    plan=$(while IFS='|' read -r address workspace monitor; do
        printf '%s|%s\n' "$address" "$(target_for "$workspace" "$monitor")"
    done < "$STATE_FILE")
    # Arrived = the window is no longer in special:minimized (windows that were closed meanwhile do not count as missing).
    settle "$plan" '.workspace.name != "special:minimized"' || { log "state file kept for the next click"; exit 1; }
    rm -f "$STATE_FILE"
else
    targets=$(jq -r '.[] | select(.mapped != false and .class != "quickshell" and (.workspace.name | startswith("special:") | not)) | "\(.address)|\(if (.workspace.id // 0) > 0 then .workspace.id else "-" end)|\(.monitor // 0)"' <<<"$clients")
    [ -z "$targets" ] && { log "hide: nothing visible"; exit 0; }
    printf '%s\n' "$targets" > "$STATE_FILE"
    log "hide: $(tr '\n' ' ' <<<"$targets")"
    plan=$(while IFS='|' read -r address _; do printf '%s|special:minimized\n' "$address"; done <<<"$targets")
    settle "$plan" '.workspace.name == "special:minimized"'
fi
