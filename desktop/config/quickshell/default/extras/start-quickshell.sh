#!/bin/bash
# Start quickshell on the primary monitor (workspace 1's monitor)

export PATH="$HOME/.local/bin:$PATH"
LOGFILE="${XDG_RUNTIME_DIR:-/tmp}/start-quickshell.log"
echo "=== $(date) ===" > "$LOGFILE"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/default"

# Finish icon generation before loading QML. A failed refresh retains the last
# complete library (or the neutral bootstrap shipped with the desktop).
if ! bash "$CONFIG_DIR/generate-icon-map.sh" >> "$LOGFILE" 2>&1; then
    echo "Icon refresh failed; using the previous complete icon map" >> "$LOGFILE"
fi

# Wait for Hyprland to be fully initialized
for i in {1..10}; do
    if windoesnot-hyprctl monitors -j &>/dev/null; then
        echo "Hyprland ready after ${i} attempts" >> "$LOGFILE"
        break
    fi
    echo "Waiting for Hyprland... attempt $i" >> "$LOGFILE"
    sleep 0.5
done

# Get the monitor that workspace 1 is assigned to
PRIMARY_MONITOR=$(windoesnot-hyprctl workspaces -j 2>/dev/null | jq -r '.[] | select(.id == 1) | .monitor')
echo "Workspace 1 monitor: $PRIMARY_MONITOR" >> "$LOGFILE"

if [ -z "$PRIMARY_MONITOR" ] || [ "$PRIMARY_MONITOR" = "null" ]; then
    echo "Warning: Could not detect primary monitor from workspace 1, falling back to first monitor" >> "$LOGFILE"
    PRIMARY_MONITOR=$(windoesnot-hyprctl monitors -j 2>/dev/null | jq -r '.[0].name')
    echo "Fallback monitor: $PRIMARY_MONITOR" >> "$LOGFILE"
fi

# Get monitor geometry (x, y, width, height)
MONITOR_INFO=$(windoesnot-hyprctl monitors -j 2>/dev/null | jq -r ".[] | select(.name == \"$PRIMARY_MONITOR\")")
MONITOR_X=$(echo "$MONITOR_INFO" | jq -r '.x')
MONITOR_Y=$(echo "$MONITOR_INFO" | jq -r '.y')
MONITOR_WIDTH=$(echo "$MONITOR_INFO" | jq -r '((if (.transform % 2) == 1 then .height else .width end) / .scale) | round')
MONITOR_HEIGHT=$(echo "$MONITOR_INFO" | jq -r '((if (.transform % 2) == 1 then .width else .height end) / .scale) | round')

echo "Monitor geometry: x=$MONITOR_X y=$MONITOR_Y w=$MONITOR_WIDTH h=$MONITOR_HEIGHT" >> "$LOGFILE"

# Calculate center of the monitor
CENTER_X=$((MONITOR_X + MONITOR_WIDTH / 2))
CENTER_Y=$((MONITOR_Y + MONITOR_HEIGHT / 2))

echo "Moving cursor to: $CENTER_X, $CENTER_Y" >> "$LOGFILE"

# Move cursor to center of primary monitor
windoesnot-hyprctl dispatch movecursor $CENTER_X $CENTER_Y 2>&1 >> "$LOGFILE"

# Small delay to ensure cursor is moved before starting quickshell
sleep 0.2

# Qt's gtk3 platform theme reads the icon theme once at startup. Settings.qml
# applies it via gsettings only after loading, so a new user's first session
# would otherwise resolve themed icons from the fallback theme.
ICON_THEME=$(sed -n 's/^iconTheme=//p' "$CONFIG_DIR/settings.txt" 2>/dev/null | tail -n 1)
ICON_THEME=${ICON_THEME:-Win11}  # default of Settings.qml iconTheme
gsettings set org.gnome.desktop.interface icon-theme "$ICON_THEME" >> "$LOGFILE" 2>&1 || true

# GTK and libadwaita apps draw their own window buttons in the header bar, and our title bar adds another set (two close
# buttons). An empty button layout hides theirs everywhere; ours stay.
gsettings set org.gnome.desktop.wm.preferences button-layout ':' >> "$LOGFILE" 2>&1 || true

# Native QML modules (LocalTerminal): the packaged build first, so it always
# matches the installed Qt; a per-user copy covers non-packaged installs.
for dir in "$CONFIG_DIR/widgets/terminalmodule" /usr/lib/windoesnot; do
    [ -d "$dir/LocalTerminal" ] && QML_IMPORT_PATH="$dir${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"
done
export QML_IMPORT_PATH

# Tell the shell its primary monitor from the first frame (the saved setting, else workspace 1's monitor).
SAVED_PRIMARY=$(sed -n 's/^primaryMonitor=//p' "$CONFIG_DIR/settings.txt" 2>/dev/null | tail -n 1)
if [[ "$SAVED_PRIMARY" =~ ^[A-Za-z0-9_.:-]+$ ]]; then
    export WINDOESNOT_PRIMARY_MONITOR="$SAVED_PRIMARY"
else
    export WINDOESNOT_PRIMARY_MONITOR="$PRIMARY_MONITOR"
fi
echo "Primary monitor for the shell: $WINDOESNOT_PRIMARY_MONITOR" >> "$LOGFILE"

# The first-start step (resolution, zoom) restarts the interface through windoesnot-restart-shell, which runs a bare
# "quickshell"; if that one is already up, a second shell would put a second taskbar on the screen.
if pgrep -u "$(id -u)" -fx quickshell >/dev/null 2>&1; then
    echo "A shell is already running (started by the restart helper); not starting another" >> "$LOGFILE"
    exit 0
fi

echo "Starting quickshell..." >> "$LOGFILE"

# Start quickshell. A crash in the first seconds (seen once on a fresh first login) is retried
# up to three times, so a rare start-up race costs a flicker instead of a missing taskbar.
# A normal exit or a later crash is not restarted here.
for attempt in 1 2 3; do
    started=$SECONDS
    status=0
    # The lock (shared with windoesnot-restart-shell) keeps it to one shell; if another holds it, that one is the shell.
    env QT_QPA_PLATFORMTHEME=gtk3 flock -o -n -E 75 "${XDG_RUNTIME_DIR:-/tmp}/windoesnot-shell.lock" \
        quickshell --path "$CONFIG_DIR/shell.qml" >> "$LOGFILE" 2>&1 || status=$?
    if [ "$status" -eq 75 ]; then
        echo "Another shell holds the shell lock (restart helper); not starting a second one" >> "$LOGFILE"
        exit 0
    fi
    # 0 = normal exit; 129/130/143 = ended on purpose (HUP/INT/TERM); a late crash is left alone too.
    if [ "$status" -eq 0 ] || [ "$status" -eq 129 ] || [ "$status" -eq 130 ] || [ "$status" -eq 143 ] \
        || [ $((SECONDS - started)) -ge 20 ]; then
        exit "$status"
    fi
    echo "Quickshell exited with status $status after $((SECONDS - started)) s; retry $attempt of 3" >> "$LOGFILE"
    sleep 1
done
exit "$status"
