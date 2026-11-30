#!/bin/bash
# Show desktop (toggle): hide every window (move it to special:minimized), or bring the hidden ones back.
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

exec 9>"$RUN_DIR/hide-windows.lock"
flock -n 9 || { log "skipped: another run is active (caller: $(ps -o comm= -p "$PPID" 2>/dev/null))"; exit 0; }
last=$(cat "$STAMP" 2>/dev/null || echo 0)
if [ $(( $(now_ms) - last )) -lt "$DEBOUNCE_MS" ]; then
    log "skipped: repeated call within ${DEBOUNCE_MS} ms (caller: $(ps -o comm= -p "$PPID" 2>/dev/null))"
    exit 0
fi
trap 'now_ms > "$STAMP"' EXIT
log "start (caller: $(ps -o comm= -p "$PPID" 2>/dev/null))"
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
        target=$workspace
        if ! [[ $workspace =~ ^[0-9]+$ ]]; then
            target=$(jq -r --argjson m "${monitor:-0}" '[.[] | select(.id == $m) | .activeWorkspace.id | select(. != null and . > 0)] | first // 1' <<<"$monitors" 2>/dev/null)
            [[ $target =~ ^[0-9]+$ ]] || target=1
        fi
        printf '%s|%s\n' "$address" "$target"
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
