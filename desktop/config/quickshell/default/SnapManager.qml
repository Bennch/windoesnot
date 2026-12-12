import "DisplayGeometry.js" as DisplayGeometry
import "NewWindowCascade.js" as Cascade
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

// Snap Manager - handles window snapping logic and edge detection
Item {
    id: snapManager

    // External reference to settings
    property var settingsMenu: null

    signal previewChanged(string zone, rect rect, string screenName, int monX, int monY)
    signal hidePreview()
    signal layoutPickerRequested(string monitorName, int anchorX, int anchorY)

    property rect previewRect: Qt.rect(0, 0, 0, 0)

    property bool enabled: settingsMenu && settingsMenu.windowMode === "floating"
    property bool isDragging: false
    property string currentZone: "none"
    property string currentMonitorName: ""   // which monitor currently shows the preview
    property var draggedWindow: null
    property var activeWindowAddress: null
    property var dragStartMonitor: null
    property rect pendingSnapRect: Qt.rect(0, 0, 0, 0)
    property string pendingSnapZone: "none"
    property var currentSnapResult: null     // Full result from calculateSnapZone (zone+rect+displayRect+usable+monitorName)
    property var pendingSnapInfo: null       // Snap info passed to snapWindowProc for snap-group registration

    // Snap group tracking: addr (no 0x) → { zone, monitorName, usableX/Y/W/H, halfW/halfH, gapInner, lastX/Y/W/H }
    property var snapMembers: ({})

    // Cooldown after a snap: ignore hyprdrag-movestart for ~400ms so the cursor
    // pressing against the bottom edge/taskbar doesn't immediately re-grab the window.
    property bool snapCooldown: false

    Timer {
        id: snapCooldownTimer
        interval: 600
        running: false
        repeat: false
        onTriggered: snapManager.snapCooldown = false
    }

    // Latest snapshot of all floating clients — updated by snapGroupQueryProc every 300 ms.
    // Used by calculateSnapZone to detect manually-positioned adjacent windows.
    property var cachedClients: null

    // Edge detection thresholds (pixels from screen edge)
    property int edgeThreshold: 40       // left/right/bottom edges
    property int topEdgeThreshold: 80    // top edge: larger because notification bar is in the way
    property int cornerThreshold: 240
    // Once a zone is showing, the pointer may drift this much further out before it is dropped again: a slightly sticky
    // preview leaves time to let go of the window (hysteresis, not a longer trigger distance).
    property real stickyFactor: 1.6
    // Move animation speed (Hyprland units, lower = faster): normal windows vs. the jump into a snap slot after a drop.
    // The normal value mirrors the "windows" leaf in reference.lua.
    property real normalAnimationSpeed: 4.79
    property real snapAnimationSpeed: 2.2

    // Apps that draw their own title bar run without our bar (hyprbars:no_bar, see reference.lua "*-no-bar" rules), so
    // their snap rectangles must not reserve room for it. Keep this list in sync with those rules
    // (tests/test-snap-own-bar-list.py checks it).
    readonly property var ownBarClasses: ["steam", "discord", "vesktop", "legcord", "webcord", "armcord", "zoom"]
    // Windows apps (RemoteApp windows, see the "windows-app-no-bar" rule) are matched by pattern, as Hyprland does it.
    readonly property var ownBarPatterns: ["windows\\..*", ".+!App", "MSEdge"]
    function hasOurBar(windowInfo) {
        var raw = windowInfo && windowInfo.class ? ("" + windowInfo.class) : ""
        if (ownBarClasses.indexOf(raw.toLowerCase()) >= 0)
            return false
        for (var i = 0; i < ownBarPatterns.length; i++) {
            if (new RegExp("^(?:" + ownBarPatterns[i] + ")$").test(raw))
                return false
        }
        return true
    }

    // Cached data for processing
    property var cachedCursorPos: null
    property var cachedWindowInfo: null
    property var cachedMonitors: null    // kept current so movestop can check zone instantly
    property var lastWindowPos: null
    property var lastCursorPos: null
    property int unchangedCount: 0
    property int cursorUnchangedCount: 0
    property int zoneStableCount: 0  // Track how long zone has been stable
    property double lastPosEvent: 0  // Date.now() of the last hyprdrag-pos event
    // True once the hyprdrag plugin streams positions: movestart/movestop are then exact and the guessing fallbacks below
    // stay off. They ended drags early (a window pushed against a screen edge stops moving while the pointer still does,
    // which looked like a release exactly when dragging up to maximize or sideways to tile) and snapped from stale data.
    property bool eventDriven: false
    property string pendingNewWindowAddress: ""    // the window handled right now
    property var newWindowQueue: []                // addresses of windows that opened and wait for their place
    property var placementRounds: ({})             // address -> how many placement passes the window had (max 2)

    Timer {
        id: recheckTimer
        property var addresses: []
        interval: 900
        repeat: false
        onTriggered: {
            var queue = snapManager.newWindowQueue.slice()
            for (var i = 0; i < addresses.length; i++)
                if (queue.indexOf(addresses[i]) < 0 && addresses[i] !== snapManager.pendingNewWindowAddress) queue.push(addresses[i])
            addresses = []
            snapManager.newWindowQueue = queue
            newWindowPlacementTimer.restart()
        }
    }

    // In floating mode new clients are centred by the rule in Hyprland.  This
    // second pass corrects apps that announce an off-screen position or a size larger than the usable screen, and
    // cascades windows that would otherwise open exactly on top of each other.
    Timer {
        id: newWindowPlacementTimer
        interval: 180
        repeat: false
        onTriggered: {
            if (!snapManager.pendingNewWindowAddress && snapManager.newWindowQueue.length > 0) {
                var queue = snapManager.newWindowQueue.slice()
                snapManager.pendingNewWindowAddress = queue.shift()
                snapManager.newWindowQueue = queue
            }
            if (snapManager.pendingNewWindowAddress && !newWindowPlacementProc.running)
                newWindowPlacementProc.running = true
        }
    }

    // Safety timer: if a drag has been active for >8 s without movestop, force-reset.
    // This prevents isDragging from getting permanently stuck (which makes blockHover
    // stick at true, hiding the TopNotificationBar trigger zone indefinitely).
    Timer {
        id: dragSafetyTimer
        interval: 8000
        running: false
        repeat: false
        onTriggered: {
            if (snapManager.isDragging) {
                console.log("Drag safety timeout — resetting stuck isDragging")
                snapManager.isDragging = false
                dragPollTimer.running = false
                snapManager.hidePreview()
                snapManager.currentZone = "none"
                snapManager.currentMonitorName = ""
                snapManager.currentSnapResult = null
                snapManager.activeWindowAddress = null
                snapManager.lastCursorPos = null
                snapManager.lastWindowPos = null
                snapManager.cursorUnchangedCount = 0
                snapManager.unchangedCount = 0
            }
        }
    }

    // Delay timer for snap execution (allows Hyprland to clean up grab state)
    Timer {
        id: snapDelayTimer
        interval: 50  // 50ms delay
        running: false
        repeat: false
        onTriggered: {
            if (snapManager.pendingSnapZone !== "none") {
                console.log("Executing delayed snap to zone:", snapManager.pendingSnapZone);
                snapWindowProc.running = true;
            }
        }
    }

    // hyprdrag plugin events for TRUE mouse release detection
    Connections {
        target: Hyprland
        function onRawEvent(ev) {
            var name = "" + ev.name;
            var data = ("" + ev.data).trim();
            // Plugin events (hyprdrag-*) arrive as a "custom" event with "<name>>><payload>" since Hyprland 0.57. Matching the
            // plain name never fired, so the whole drag/snap logic silently ran on its polling fallbacks.
            if (name === "custom") {
                var sep = data.indexOf(">>")
                if (sep > 0) {
                    name = data.substring(0, sep)
                    data = data.substring(sep + 2).trim()
                }
            }

            // Only handle events if snapping is enabled (floating mode)
            if (!snapManager.enabled) {
                return;
            }

            if (name === "openwindow") {
                // Hyprland event data starts with the client address.
                // Several windows can open within the timer's interval: each gets its turn (one after the other, so
                // the cascade sees where the previous one went)
                var opened = data.split(",")[0].replace(/^0x/, "")
                if (opened && snapManager.newWindowQueue.indexOf(opened) < 0 && opened !== snapManager.pendingNewWindowAddress)
                    snapManager.newWindowQueue = snapManager.newWindowQueue.concat([opened])
                newWindowPlacementTimer.restart()
                return
            }

            if (name === "hyprdrag-movestart") {
                if (snapManager.snapCooldown) {
                    console.log("Drag start ignored (snap cooldown active)");
                    return;
                }
                console.log("Drag started:", data, "enabled:", snapManager.enabled);
                snapManager.isDragging = true;
                snapManager.activeWindowAddress = data;
                snapManager.dragStartMonitor = null;
                snapManager.unchangedCount = 0;
                snapManager.zoneStableCount = 0;
                snapManager.lastWindowPos = null;  // Reset position tracking
                dragPollTimer.running = true;  // Start polling for preview updates only
                dragSafetyTimer.restart();     // Safety: force-reset if movestop never fires
            } else if (name === "hyprdrag-pos") {
                // "x,y" of the pointer, streamed by the hyprdrag plugin while a window is being moved.
                if (!snapManager.isDragging) return
                var pp = data.split(",")
                var px = parseFloat(pp[0]), py = parseFloat(pp[1])
                if (isNaN(px) || isNaN(py)) return
                snapManager.lastPosEvent = Date.now()
                snapManager.eventDriven = true
                dragSafetyTimer.restart()   // a long drag is fine as long as the pointer keeps moving
                snapManager.cachedCursorPos = { x: px, y: py }
                if (snapManager.cachedMonitors) snapManager.updateZoneAt(px, py, snapManager.cachedMonitors)
                else if (!monitorQueryProc.running) monitorQueryProc.running = true
            } else if (name === "hyprdrag-geo") {
                // "addr,x,y,w,h" of a window being resized: a snapped neighbour follows the shared edge at once.
                var gp = data.split(",")
                var gaddr = gp[0].replace(/^0x/, "")
                var gx = parseFloat(gp[1]), gy = parseFloat(gp[2]), gw = parseFloat(gp[3]), gh = parseFloat(gp[4])
                if (snapManager.snapMembers[gaddr] && !isNaN(gx + gy + gw + gh)) {
                    var members2 = snapManager.snapMembers
                    var follow = snapManager.partnerFollow(members2, gaddr, gx, gy, gw, gh)
                    if (follow) snapManager.queueAdjust(follow)
                }
            } else if (name === "hyprdrag-movestop") {
                console.log("Drag stopped:", data);
                // Normalize addresses for comparison (remove 0x prefix)
                var normalizedData = data.replace(/^0x/, "")
                var normalizedActive = snapManager.activeWindowAddress ?
                    snapManager.activeWindowAddress.replace(/^0x/, "") : null

                if (normalizedActive && normalizedActive === normalizedData) {
                    snapManager.isDragging = false;
                    dragPollTimer.running = false;
                    dragSafetyTimer.stop();

                    // If no zone yet (poll may not have fired in time), do an immediate
                    // synchronous zone check using the last cached cursor + monitor data.
                    if (snapManager.currentZone === "none" &&
                            snapManager.cachedCursorPos && snapManager.cachedMonitors) {
                        var cx = snapManager.cachedCursorPos.x
                        var cy = snapManager.cachedCursorPos.y
                        for (var mi = 0; mi < snapManager.cachedMonitors.length; mi++) {
                            var m = snapManager.cachedMonitors[mi]
                            var mw = (m.transform === 1 || m.transform === 3) ? m.height : m.width
                            var mh = (m.transform === 1 || m.transform === 3) ? m.width  : m.height
                            if (cx >= m.x && cx < m.x + mw && cy >= m.y && cy < m.y + mh) {
                                var finalResult = snapManager.calculateSnapZone(cx, cy, m, snapManager.cachedMonitors)
                                if (finalResult.zone !== "none") {
                                    snapManager.currentZone = finalResult.zone
                                    snapManager.previewRect  = finalResult.rect
                                    snapManager.currentSnapResult = {
                                        zone: finalResult.zone,
                                        rect: finalResult.rect,
                                        displayRect: finalResult.displayRect,
                                        usable: finalResult.usable,
                                        monitorName: m.name
                                    }
                                    console.log("Final zone check on movestop:", finalResult.zone)
                                }
                                break
                            }
                        }
                    }

                    // Snap if we have an active zone (with small delay for Hyprland cleanup)
                    if (snapManager.currentZone !== "none") {
                        snapManager.pendingSnapZone = snapManager.currentZone;
                        snapManager.pendingSnapRect = snapManager.previewRect;
                        snapManager.pendingSnapInfo = snapManager.currentSnapResult;
                        snapManager.hidePreview();
                        snapManager.currentZone = "none";
                        console.log("Preparing snap to zone:", snapManager.pendingSnapZone);
                        // Start cooldown immediately — hyprdrag-movestart can fire before
                        // snapWindowProc finishes (cursor bounce at bottom edge / taskbar).
                        snapManager.snapCooldown = true;
                        snapCooldownTimer.restart();
                        snapDelayTimer.start();
                    } else {
                        snapManager.hidePreview();
                        snapManager.pendingSnapZone = "none";
                        snapManager.pendingSnapInfo = null;
                    }

                    // Clean up
                    snapManager.activeWindowAddress = null;
                    snapManager.dragStartMonitor = null;
                    snapManager.lastCursorPos = null;
                    snapManager.lastWindowPos = null;
                    snapManager.unchangedCount = 0;
                    snapManager.zoneStableCount = 0;
                    snapManager.currentMonitorName = "";
                    snapManager.currentSnapResult = null;
                }
            }
        }
    }

    property string pickerTarget: ""

    // Topmost floating window whose area (including the title bar / drag strip above it) holds the pointer.
    function floatingClientAt(clients, cursor) {
        var best = null
        for (var i = 0; i < clients.length; i++) {
            var c = clients[i]
            if (!c.floating || !c.mapped || c.hidden) continue
            if ((c.class || "").indexOf("quickshell") >= 0) continue
            if (cursor.x >= c.at[0] && cursor.x < c.at[0] + c.size[0] &&
                    cursor.y >= c.at[1] - 34 && cursor.y < c.at[1] + c.size[1]) {
                if (!best || c.focusHistoryID < best.focusHistoryID) best = c
            }
        }
        return best
    }

    function requestKeyboardLayouts(anchorAtCursor) {
        if (!enabled || keyboardSnapQueryProc.running)
            return
        keyboardSnapQueryProc.intent = anchorAtCursor ? "picker-hover" : "picker"
        keyboardSnapQueryProc.running = true
    }

    function applyKeyboardLayout(layout) {
        if (!enabled || keyboardSnapQueryProc.running)
            return
        keyboardSnapQueryProc.intent = layout
        keyboardSnapQueryProc.running = true
    }

    function monitorForClient(client, monitors) {
        // No focused window (empty activewindow answer): fall back to the focused monitor.
        if (!client || !client.at) {
            for (var f = 0; f < monitors.length; ++f) if (monitors[f].focused) return DisplayGeometry.normalize(monitors[f])
            return monitors.length ? DisplayGeometry.normalize(monitors[0]) : null
        }
        for (var i = 0; i < monitors.length; ++i) {
            var m = DisplayGeometry.normalize(monitors[i])
            if (client.at[0] >= m.x && client.at[0] < m.x + m.width &&
                    client.at[1] >= m.y && client.at[1] < m.y + m.height)
                return m
        }
        for (var j = 0; j < monitors.length; ++j) {
            if (monitors[j].id === client.monitor)
                return DisplayGeometry.normalize(monitors[j])
        }
        return monitors.length ? DisplayGeometry.normalize(monitors[0]) : null
    }

    // The picker and drag snapping share the same safe area.  Keeping this in
    // one place stops keyboard snapping from covering the taskbar on scaled or
    // rotated displays.
    function keyboardUsableArea(monitor) {
        var bar = settingsMenu && settingsMenu.hyprbarsHeight > 0 ? settingsMenu.hyprbarsHeight : 30
        return { x: monitor.x + 8, y: monitor.y + bar + 15,
                 w: Math.max(160, monitor.width - 16),
                 h: Math.max(120, monitor.height - bar - 15 - 53), gap: 8 }
    }

    // Layout flyout (Windows 11 style): columns as fractions of the width; a zone sits in column `c` and is row `r` of `n`
    // rows stacked in that column. Ids are "<layout>:<zone index>".
    readonly property var layoutSpecs: ({
        "halves":             { cols: [0.5, 0.5],           zones: [ {c: 0, r: 0, n: 1}, {c: 1, r: 0, n: 1} ] },
        "wide-narrow":        { cols: [2 / 3, 1 / 3],       zones: [ {c: 0, r: 0, n: 1}, {c: 1, r: 0, n: 1} ] },
        "thirds":             { cols: [1 / 3, 1 / 3, 1 / 3], zones: [ {c: 0, r: 0, n: 1}, {c: 1, r: 0, n: 1}, {c: 2, r: 0, n: 1} ] },
        "half-stack":         { cols: [0.5, 0.5],           zones: [ {c: 0, r: 0, n: 1}, {c: 1, r: 0, n: 2}, {c: 1, r: 1, n: 2} ] },
        "quarters":           { cols: [0.5, 0.5],           zones: [ {c: 0, r: 0, n: 2}, {c: 1, r: 0, n: 2}, {c: 0, r: 1, n: 2}, {c: 1, r: 1, n: 2} ] },
        "narrow-wide-narrow": { cols: [0.25, 0.5, 0.25],    zones: [ {c: 0, r: 0, n: 1}, {c: 1, r: 0, n: 1}, {c: 2, r: 0, n: 1} ] }
    })

    function layoutZoneRect(id, usable) {
        var parts = id.split(":")
        var spec = layoutSpecs[parts[0]]
        var zone = spec ? spec.zones[parseInt(parts[1])] : null
        if (!zone) return null
        var avail = usable.w - usable.gap * (spec.cols.length - 1)
        var x = usable.x
        for (var i = 0; i < zone.c; i++) x += avail * spec.cols[i] + usable.gap
        var rowH = (usable.h - usable.gap * (zone.n - 1)) / zone.n
        return { x: Math.round(x), y: Math.round(usable.y + zone.r * (rowH + usable.gap)),
                 w: Math.round(avail * spec.cols[zone.c]), h: Math.round(rowH) }
    }

    function keyboardLayoutRect(layout, usable) {
        if (layout.indexOf(":") > 0) return layoutZoneRect(layout, usable)
        var halfW = Math.floor((usable.w - usable.gap) / 2)
        var halfH = Math.floor((usable.h - usable.gap) / 2)
        var thirdW = Math.floor((usable.w - 2 * usable.gap) / 3)
        if (layout === "left") return { x: usable.x, y: usable.y, w: halfW, h: usable.h }
        if (layout === "right") return { x: usable.x + halfW + usable.gap, y: usable.y, w: usable.w - halfW - usable.gap, h: usable.h }
        if (layout === "third-left") return { x: usable.x, y: usable.y, w: thirdW, h: usable.h }
        if (layout === "third-right") return { x: usable.x + 2 * (thirdW + usable.gap), y: usable.y, w: usable.w - 2 * (thirdW + usable.gap), h: usable.h }
        if (layout === "top-left") return { x: usable.x, y: usable.y, w: halfW, h: halfH }
        if (layout === "top-right") return { x: usable.x + halfW + usable.gap, y: usable.y, w: usable.w - halfW - usable.gap, h: halfH }
        if (layout === "bottom-left") return { x: usable.x, y: usable.y + halfH + usable.gap, w: halfW, h: usable.h - halfH - usable.gap }
        return { x: usable.x + halfW + usable.gap, y: usable.y + halfH + usable.gap, w: usable.w - halfW - usable.gap, h: usable.h - halfH - usable.gap }
    }

    Process {
        id: keyboardSnapQueryProc
        property string intent: "picker"
        command: ["windoesnot-bounded", "8", "bash", "-c", "hyprctl -j activewindow; echo '---MONSEP---'; hyprctl -j monitors; echo '---CURSEP---'; hyprctl -j cursorpos; echo '---CLISEP---'; hyprctl -j clients"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var parts = this.text.split("---MONSEP---")
                    var client = JSON.parse(parts[0].trim())
                    var monitorText = parts[1].split("---CURSEP---")
                    var monitors = JSON.parse(monitorText[0].trim())
                    var cursorText = monitorText.length > 1 ? monitorText[1].split("---CLISEP---") : []
                    var cursor = cursorText.length > 0 ? JSON.parse(cursorText[0].trim()) : null
                    var clients = cursorText.length > 1 ? JSON.parse(cursorText[1].trim()) : []
                    var hover = keyboardSnapQueryProc.intent === "picker-hover"
                    var isPicker = keyboardSnapQueryProc.intent === "picker" || hover
                    if (isPicker) {
                        // Hovering a maximize button: the window under the pointer is the target, not necessarily the focused one.
                        var under = hover && cursor ? snapManager.floatingClientAt(clients, cursor) : null
                        snapManager.pickerTarget = under ? under.address : (client.address || "")
                    } else if (snapManager.pickerTarget) {
                        var chosen = clients.find(function(c) { return c.address === snapManager.pickerTarget })
                        if (chosen) client = chosen
                        snapManager.pickerTarget = ""
                    }
                    var monitor = snapManager.monitorForClient(client, monitors)
                    if (!monitor) return
                    if (isPicker) {
                        snapManager.layoutPickerRequested(monitor.name, hover && cursor ? cursor.x : -1, hover && cursor ? cursor.y : -1)
                        return
                    }
                    if (!client || !client.address) return   // nothing focused to arrange
                    var rect = snapManager.keyboardLayoutRect(keyboardSnapQueryProc.intent, snapManager.keyboardUsableArea(monitor))
                    if (!rect) return
                    // Windows with their own title bar have none of ours above them: use the bar's room as well.
                    if (!snapManager.hasOurBar(client)) {
                        var bar = settingsMenu && settingsMenu.hyprbarsHeight > 0 ? settingsMenu.hyprbarsHeight : 30
                        rect = { x: rect.x, y: rect.y - bar, w: rect.w, h: rect.h + bar }
                    }
                    keyboardSnapApplyProc.address = client.address
                    keyboardSnapApplyProc.rect = rect
                    keyboardSnapApplyProc.wasFloating = client.floating
                    keyboardSnapApplyProc.running = true
                } catch (error) { console.log("keyboard snap query failed:", error) }
            }
        }
    }

    Process {
        id: keyboardSnapApplyProc
        property string address: ""
        property var rect: null
        property bool wasFloating: false
        command: ["bash", "-c", buildCommand()]  // every hyprctl call inside runs under timeout 2
        function buildCommand() {
            if (!rect || !address) return "true"
            var prefix = wasFloating ? "" : "timeout 2 windoesnot-hyprctl dispatch togglefloating address:" + address + " && "
            var win = 'window="address:' + address + '"'
            var lua = "hl.dispatch(hl.dsp.window.resize({x=" + Math.round(rect.w) + ",y=" + Math.round(rect.h) + ",relative=false," + win + "})); " +
                      "hl.dispatch(hl.dsp.window.move({x=" + Math.round(rect.x) + ",y=" + Math.round(rect.y) + ",relative=false," + win + "}))"
            return prefix + "timeout 2 hyprctl eval '" + lua + "'"
        }
        running: false
    }

    Process {
        id: newWindowPlacementProc
        command: ["windoesnot-bounded", "8", "bash", "-c", "hyprctl -j clients; echo '---MONSEP---'; hyprctl -j monitors"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var parts = this.text.split("---MONSEP---")
                    var clients = JSON.parse(parts[0].trim())
                    var client = clients.find(function(c) { return c.address.replace(/^0x/, "") === snapManager.pendingNewWindowAddress })
                    var monitors = JSON.parse(parts[1].trim())
                    var handled = snapManager.pendingNewWindowAddress
                    snapManager.pendingNewWindowAddress = ""
                    // Apps that resize themselves after opening (Files, Firefox) can end up on the centre again: look once more
                    // a little later; the cascade is idempotent for a window that is already in its slot.
                    var rounds = snapManager.placementRounds[handled] || 0
                    if (handled && rounds < 2 && snapManager.settingsMenu && snapManager.settingsMenu.floatingAvoidOverlap) {
                        var counted = Object.assign({}, snapManager.placementRounds)
                        counted[handled] = rounds + 1
                        snapManager.placementRounds = counted
                        recheckTimer.addresses = recheckTimer.addresses.concat([handled])
                        recheckTimer.restart()
                    }
                    if (snapManager.newWindowQueue.length > 0) newWindowPlacementTimer.restart()
                    // Do not reposition shell surfaces, pinned/fullscreen windows or
                    // clients that stayed tiled despite the global floating rule.
                    if (!client || !client.floating || client.fullscreen || client.pinned ||
                            (client.class || "").indexOf("quickshell") >= 0) return
                    var monitor = snapManager.monitorForClient(client, monitors)
                    if (!monitor) return
                    var usable = snapManager.keyboardUsableArea(monitor)
                    var width = Math.min(client.size[0], usable.w)
                    var height = Math.min(client.size[1], usable.h)
                    newWindowPlacementApplyProc.address = client.address
                    // Centred when alone; further windows step down and to the right (NewWindowCascade.js)
                    // Only with the setting "avoid overlapping" (Settings > Appearance); otherwise the compositor rule's centre
                    var avoid = !!(snapManager.settingsMenu && snapManager.settingsMenu.floatingAvoidOverlap)
                    var place = avoid ? Cascade.placeWindow(usable, width, height, Cascade.neighbourRects(clients, client))
                                      : Cascade.cascadePosition(usable, width, height, [])
                    console.log("new window placement:", client.class, client.address, "at", client.at, "->", place.x, place.y,
                                "neighbours", Cascade.neighbourRects(clients, client).length)
                    newWindowPlacementApplyProc.x = place.x
                    newWindowPlacementApplyProc.y = place.y
                    newWindowPlacementApplyProc.w = Math.round(width)
                    newWindowPlacementApplyProc.h = Math.round(height)
                    newWindowPlacementApplyProc.resize = width !== client.size[0] || height !== client.size[1]
                    newWindowPlacementApplyProc.running = true
                } catch (error) {
                    console.log("new window placement failed:", error)
                    snapManager.pendingNewWindowAddress = ""
                    if (snapManager.newWindowQueue.length > 0) newWindowPlacementTimer.restart()
                }
            }
        }
    }

    Process {
        id: newWindowPlacementApplyProc
        property string address: ""
        property int x: 0; property int y: 0; property int w: 0; property int h: 0
        property bool resize: false
        command: ["windoesnot-bounded", "8", "bash", "-c", buildCommand()]
        function buildCommand() {
            if (resize)
                return "windoesnot-hyprctl --batch \"dispatch resizewindowpixel exact " + w + " " + h + ",address:" + address + "; dispatch movewindowpixel exact " + x + " " + y + ",address:" + address + "\""
            return "windoesnot-hyprctl dispatch movewindowpixel 'exact " + x + " " + y + ",address:" + address + "'"
        }
        running: false
    }

    // Poll mouse position and window state continuously for snap preview
    Timer {
        id: dragPollTimer
        interval: 100  // 10 FPS for preview (lighter on system)
        running: false
        repeat: true

        onTriggered: {
            snapManager.updateSnapPreview()
        }
    }

    // Hyprbars consumes titlebar pointer events before the standalone drag
    // plugin can observe them on some Hyprland builds. Detect that concrete
    // fallback by watching the active floating client's geometry instead.
    Timer {
        id: floatingMoveFallbackTimer
        interval: 100
        running: snapManager.enabled
        repeat: true
        onTriggered: {
            if (!snapManager.isDragging && !snapManager.snapCooldown && !activeWindowProc.running)
                activeWindowProc.running = true
        }
    }


    // Update snap preview based on cursor position
    function updateSnapPreview() {
        if (!activeWindowProc.running) activeWindowProc.running = true
    }

    Process {
        id: activeWindowProc
        command: ["windoesnot-bounded", "8", "bash", "-c", "hyprctl -j activewindow; echo '---SEPARATOR---'; hyprctl -j cursorpos"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var parts = this.text.trim().split("---SEPARATOR---")
                    if (parts.length < 2) return

                    var windowInfo = JSON.parse(parts[0].trim())
                    var cursorPos = JSON.parse(parts[1].trim())

                    snapManager.cachedWindowInfo = windowInfo
                    if (Date.now() - snapManager.lastPosEvent >= 250) snapManager.cachedCursorPos = cursorPos

                    // Check if window is floating
                    if (!windowInfo.floating) {
                        dragPollTimer.running = false
                        if (snapManager.currentZone !== "none") {
                            snapManager.hidePreview()
                            snapManager.currentZone = "none"
                            snapManager.zoneStableCount = 0
                        }
                        return
                    }

                    // Check if window position is changing (being dragged)
                    var currentPos = {x: windowInfo.at[0], y: windowInfo.at[1]}
                    var addr = windowInfo.address
                    var titleHeight = settingsMenu && settingsMenu.hyprbarsHeight > 0 ? settingsMenu.hyprbarsHeight : 30
                    // Exclude titlebar border handles. They resize floating
                    // windows and must never be mistaken for a window drag.
                    var resizeHandle = 12
                    var cursorOnTitlebar = cursorPos.x > windowInfo.at[0] + resizeHandle &&
                                             cursorPos.x < windowInfo.at[0] + windowInfo.size[0] - resizeHandle &&
                                             cursorPos.y > windowInfo.at[1] - titleHeight + resizeHandle &&
                                             cursorPos.y <= windowInfo.at[1]

                    // Normalize addresses: remove "0x" prefix for comparison
                    var normalizedAddr = addr.replace(/^0x/, "")
                    var normalizedActive = snapManager.activeWindowAddress ?
                        snapManager.activeWindowAddress.replace(/^0x/, "") : null

                    // Skip if not the active drag window (set by hyprdrag movestart)
                    if (normalizedActive && normalizedActive !== normalizedAddr) {
                        return
                    }

                    // Initialize position tracking if needed
                    if (!snapManager.lastWindowPos) {
                        snapManager.lastWindowPos = currentPos
                        snapManager.unchangedCount = 0
                    }

                    // Check cursor movement
                    if (!snapManager.lastCursorPos ||
                        snapManager.lastCursorPos.x !== cursorPos.x ||
                        snapManager.lastCursorPos.y !== cursorPos.y) {
                        snapManager.lastCursorPos = cursorPos
                        snapManager.cursorUnchangedCount = 0
                    } else {
                        snapManager.cursorUnchangedCount++
                    }

                    // Track window movement
                    var windowMoved = snapManager.lastWindowPos.x !== currentPos.x ||
                                      snapManager.lastWindowPos.y !== currentPos.y
                    if (windowMoved) {
                        // Event-free fallback for a titlebar drag. Start the
                        // same preview/drop flow used by hyprdrag events.
                        if (!snapManager.eventDriven && !snapManager.isDragging && !snapManager.snapCooldown && cursorOnTitlebar) {
                            console.log("Snap fallback: detected floating window movement")
                            snapManager.isDragging = true
                            snapManager.activeWindowAddress = addr
                            snapManager.currentZone = "none"
                            snapManager.currentSnapResult = null
                            snapManager.zoneStableCount = 0
                            dragPollTimer.running = true
                            dragSafetyTimer.restart()
                        }
                        snapManager.lastWindowPos = currentPos
                        snapManager.unchangedCount = 0
                    } else {
                        snapManager.unchangedCount++
                    }

                    // Fallback: hyprdrag-movestop sometimes requires cursor movement to fire.
                    // 400 ms keeps edge drops responsive while leaving time to look at the preview and let go.
                    // If cursor has been stationary for 200 ms while drag is active, treat
                    // it as a drop — the user almost certainly released the mouse button.
                    if (!snapManager.eventDriven && snapManager.isDragging && snapManager.cursorUnchangedCount >= 4) {
                        snapManager.isDragging = false
                        dragPollTimer.running = false

                        // Final zone check with cached data (same logic as movestop handler)
                        if (snapManager.currentZone === "none" &&
                                snapManager.cachedCursorPos && snapManager.cachedMonitors) {
                            var fx = snapManager.cachedCursorPos.x
                            var fy = snapManager.cachedCursorPos.y
                            for (var fi = 0; fi < snapManager.cachedMonitors.length; fi++) {
                                var fm = snapManager.cachedMonitors[fi]
                                var fmw = (fm.transform===1||fm.transform===3) ? fm.height : fm.width
                                var fmh = (fm.transform===1||fm.transform===3) ? fm.width  : fm.height
                                if (fx >= fm.x && fx < fm.x + fmw && fy >= fm.y && fy < fm.y + fmh) {
                                    var fr = snapManager.calculateSnapZone(fx, fy, fm, snapManager.cachedMonitors)
                                    if (fr.zone !== "none") {
                                        snapManager.currentZone = fr.zone
                                        snapManager.previewRect  = fr.rect
                                        snapManager.currentSnapResult = {
                                            zone: fr.zone,
                                            rect: fr.rect,
                                            displayRect: fr.displayRect,
                                            usable: fr.usable,
                                            monitorName: fm.name
                                        }
                                    }
                                    break
                                }
                            }
                        }

                        if (snapManager.currentZone !== "none") {
                            snapManager.pendingSnapZone = snapManager.currentZone
                            snapManager.pendingSnapRect = snapManager.previewRect
                            snapManager.pendingSnapInfo = snapManager.currentSnapResult
                            snapManager.hidePreview()
                            snapManager.currentZone = "none"
                            snapManager.currentMonitorName = ""
                            snapManager.snapCooldown = true
                            snapCooldownTimer.restart()
                            snapDelayTimer.start()
                        } else {
                            snapManager.hidePreview()
                            snapManager.pendingSnapZone = "none"
                            snapManager.pendingSnapInfo = null
                        }

                        snapManager.activeWindowAddress = null
                        snapManager.lastCursorPos = null
                        snapManager.lastWindowPos = null
                        snapManager.cursorUnchangedCount = 0
                        snapManager.unchangedCount = 0
                        snapManager.zoneStableCount = 0
                        snapManager.currentMonitorName = ""
                        snapManager.currentSnapResult = null
                        dragSafetyTimer.stop()
                        return
                    }

                    // Second fallback: window stopped moving but cursor IS moving.
                    // During a real drag, cursor movement always moves the window.
                    // If the window has been stationary for 200 ms while the cursor
                    // is actively moving, the user almost certainly released the mouse.
                    if (!snapManager.eventDriven && snapManager.isDragging &&
                            snapManager.unchangedCount >= 2 &&
                            snapManager.cursorUnchangedCount === 0) {
                        console.log("Window-stopped-but-cursor-moving fallback: ending drag")
                        snapManager.isDragging = false
                        dragPollTimer.running = false
                        dragSafetyTimer.stop()
                        // The visible preview is already the final target.
                        // Previously this alternate release path discarded it,
                        // which made the overlay appear correctly but never
                        // moved the window when the cursor kept moving.
                        if (snapManager.currentZone !== "none") {
                            snapManager.pendingSnapZone = snapManager.currentZone
                            snapManager.pendingSnapRect = snapManager.previewRect
                            snapManager.pendingSnapInfo = snapManager.currentSnapResult
                            snapManager.hidePreview()
                            snapManager.currentZone = "none"
                            snapManager.currentMonitorName = ""
                            snapManager.snapCooldown = true
                            snapCooldownTimer.restart()
                            snapDelayTimer.start()
                        } else {
                            snapManager.hidePreview()
                        }
                        snapManager.activeWindowAddress = null
                        snapManager.lastCursorPos = null
                        snapManager.lastWindowPos = null
                        snapManager.cursorUnchangedCount = 0
                        snapManager.unchangedCount = 0
                        snapManager.zoneStableCount = 0
                        return
                    }

                    // Normal poll: update zone preview while dragging
                    if (dragPollTimer.running && snapManager.isDragging) {
                        monitorQueryProc.running = true
                    }

                } catch (e) {
                    // Window might be closed or invalid
                    if (snapManager.currentZone !== "none") {
                        snapManager.hidePreview()
                        snapManager.currentZone = "none"
                        snapManager.zoneStableCount = 0
                    }
                }
            }
        }
    }

    Process {
        id: monitorQueryProc
        command: ["windoesnot-bounded", "8", "bash", "-c", "hyprctl -j monitors"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var monitors = JSON.parse(this.text).map(DisplayGeometry.normalize)
                    if (!snapManager.cachedCursorPos || monitors.length === 0) return
                    snapManager.cachedMonitors = monitors

                    // While the compositor streams pointer positions (hyprdrag-pos) they are newer than this poll.
                    if (Date.now() - snapManager.lastPosEvent < 250) return
                    snapManager.updateZoneAt(snapManager.cachedCursorPos.x, snapManager.cachedCursorPos.y, monitors)

                } catch (e) {
                    console.log("Error in monitorQueryProc:", e);
                    dragPollTimer.running = false
                    snapManager.isDragging = false
                    snapManager.hidePreview()
                    snapManager.currentZone = "none"
                    snapManager.activeWindowAddress = null
                    snapManager.dragStartMonitor = null
                    snapManager.zoneStableCount = 0
                }
            }
        }
    }

    // Decide the snap zone for a pointer position and update the preview. Called for every pointer position the
    // compositor streams during a drag (hyprdrag-pos) and, as a fallback, by the slower hyprctl poll.
    function updateZoneAt(cursorX, cursorY, monitors) {
                    // Determine monitor based on CURSOR position (allows multi-monitor snapping)
                    var targetMonitor = null

                    for (var i = 0; i < monitors.length; i++) {
                        var mon = monitors[i]
                        var monWidth = mon.width
                        var monHeight = mon.height

                        if (mon.transform === 1 || mon.transform === 3) {
                            monWidth = mon.height
                            monHeight = mon.width
                        }

                        if (cursorX >= mon.x && cursorX < mon.x + monWidth &&
                            cursorY >= mon.y && cursorY < mon.y + monHeight) {
                            targetMonitor = mon
                            break
                        }
                    }

                    if (!targetMonitor) return

                    // Abort if drag ended while this query was in flight (prevents phantom previews)
                    if (!snapManager.isDragging) {
                        snapManager.hidePreview()
                        return
                    }

                    // Calculate snap zone using cursor position
                    var result = snapManager.calculateSnapZone(cursorX, cursorY, targetMonitor, monitors)

                    var monitorChanged = targetMonitor.name !== snapManager.currentMonitorName
                    var zoneChanged    = result.zone !== snapManager.currentZone

                    if (!zoneChanged && !monitorChanged) {
                        if (result.zone !== "none") {
                            snapManager.zoneStableCount++
                        }
                    } else {
                        snapManager.zoneStableCount = (result.zone === "none") ? 0 : 1

                        if (result.zone === "none") {
                            snapManager.currentZone = "none"
                            snapManager.currentMonitorName = ""
                            snapManager.currentSnapResult = null
                            snapManager.hidePreview()
                            snapManager.previewRect = Qt.rect(0, 0, 0, 0)
                        } else {
                            // Hide old monitor's preview first to avoid two-monitor ghost
                            if (monitorChanged && snapManager.currentZone !== "none") {
                                snapManager.hidePreview()
                            }
                            snapManager.currentZone = result.zone
                            snapManager.currentMonitorName = targetMonitor.name
                            snapManager.previewRect = result.rect
                            snapManager.currentSnapResult = {
                                zone: result.zone,
                                rect: result.rect,
                                displayRect: result.displayRect,
                                usable: result.usable,
                                monitorName: targetMonitor.name
                            }
                            // Send displayRect so the preview starts at the title-bar position
                            snapManager.previewChanged(result.zone, result.displayRect, targetMonitor.name, targetMonitor.x, targetMonitor.y)
                        }
                    }


    }

    // Calculate snap zone based on cursor position and monitor
    function calculateSnapZone(cursorX, cursorY, monitor, allMonitors) {
        var x = monitor.x
        var y = monitor.y
        var w = monitor.width
        var h = monitor.height

        var transform = monitor.transform || 0
        if (transform === 1 || transform === 3) {
            var temp = w
            w = h
            h = temp
        }

        // Mirror hyprland.conf: gaps_out = 15, 8, 8, 8 (top, right, bottom, left)
        var gapOuter = 8
        var gapInner = 8
        var gapTop   = 15

        // hyprbars renders its title bar ABOVE the window's content area (above at.y),
        // so we must add this to usableY to keep the title bar on-screen.
        var hyprbarsHeight = (snapManager.settingsMenu && snapManager.settingsMenu.hyprbarsHeight > 0)
                             ? snapManager.settingsMenu.hyprbarsHeight : 30
        if (!snapManager.hasOurBar(snapManager.cachedWindowInfo))
            hyprbarsHeight = 0   // own title bar: the window itself starts at the top of the snap rectangle

        var sticky = snapManager.isDragging && snapManager.currentZone !== "none" ? snapManager.stickyFactor : 1
        var edgeT = edgeThreshold * sticky, topT = topEdgeThreshold * sticky, cornerT = cornerThreshold * sticky

        // Layer-shell reservations follow whichever monitor hosts the taskbar.
        var reserved = monitor.reserved || [0, 0, 0, 0]
        var taskbarHeight = reserved[3] || 0

        // usableY is the content position (at.y as reported by windoesnot-hyprctl).
        var usableX = x + reserved[0] + gapOuter
        var usableY = y + reserved[1] + gapTop + hyprbarsHeight
        var usableW = w - reserved[0] - reserved[2] - 2 * gapOuter
        var usableH = h - reserved[1] - gapTop - hyprbarsHeight - gapOuter - taskbarHeight

        var distLeft   = cursorX - x
        var distRight  = (x + w) - cursorX
        var distTop    = cursorY - y
        var distBottom = (y + h) - cursorY

        var isNearLeft   = distLeft   >= 0 && distLeft   < edgeT
        var isNearRight  = distRight  >= 0 && distRight  < edgeT
        var isNearTop    = distTop    >= 0 && distTop    < topT
        var isNearBottom = distBottom >= 0 && distBottom < edgeT

        var isInTopLeftCorner     = distLeft  < cornerT && distTop    < cornerT
        var isInTopRightCorner    = distRight < cornerT && distTop    < cornerT
        var isInBottomLeftCorner  = distLeft  < cornerT && distBottom < cornerT
        var isInBottomRightCorner = distRight < cornerT && distBottom < cornerT

        var halfW = (usableW - gapInner) / 2
        var halfH = (usableH - gapInner) / 2

        var usable = { x: usableX, y: usableY, w: usableW, h: usableH,
                       halfW: halfW, halfH: halfH, gapInner: gapInner }

        // Helper: build result with snap rect (content pos) + display rect (title-bar pos)
        function makeResult(zone, rx, ry, rw, rh) {
            return {
                zone: zone,
                rect: Qt.rect(rx, ry, rw, rh),
                displayRect: Qt.rect(rx, ry - hyprbarsHeight, rw, rh + hyprbarsHeight),
                usable: usable
            }
        }

        // Corners (quarter screen)
        if (isNearTop && isNearLeft && isInTopLeftCorner)
            return makeResult("top-left", usableX, usableY, halfW, halfH)
        if (isNearTop && isNearRight && isInTopRightCorner)
            return makeResult("top-right", usableX + halfW + gapInner, usableY, halfW, halfH)
        if (isNearBottom && isNearLeft && isInBottomLeftCorner)
            return makeResult("bottom-left", usableX, usableY + halfH + gapInner, halfW, halfH)
        if (isNearBottom && isNearRight && isInBottomRightCorner)
            return makeResult("bottom-right", usableX + halfW + gapInner, usableY + halfH + gapInner, halfW, halfH)

        // Edges (half/full screen)
        if (isNearTop)
            return makeResult("maximize", usableX, usableY, usableW, usableH)

        if (isNearLeft) {
            var leftW = halfW
            var dragAddr = snapManager.activeWindowAddress ?
                           snapManager.activeWindowAddress.replace(/^0x/, "") : null

            // 1. Prefer tracked snap-group partner
            var membs = snapManager.snapMembers
            if (membs) {
                for (var pa in membs) {
                    var pm = membs[pa]
                    if (pm.monitorName === monitor.name && pm.zone === "right" && pa !== dragAddr) {
                        var adj = pm.lastX - gapInner - usableX
                        if (adj > 150) { leftW = adj; break }
                    }
                }
            }

            // 2. Fallback: scan cachedClients for a manually-positioned right-side window.
            // Anchor on cursor position: any floating window whose left edge is to the
            // right of the cursor is a valid "right partner" for a left snap.
            if (leftW === halfW && snapManager.cachedClients) {
                var bestLeft = Infinity   // want the leftmost right-side window
                for (var ci2 = 0; ci2 < snapManager.cachedClients.length; ci2++) {
                    var cc = snapManager.cachedClients[ci2]
                    if (!cc.floating) continue
                    if (cc.address.replace(/^0x/, "") === dragAddr) continue
                    // Must be on this monitor
                    if (cc.at[0] < x || cc.at[0] >= x + w || cc.at[1] < y || cc.at[1] >= y + h) continue
                    // Left edge must be to the right of the cursor and window must have reasonable size
                    if (cc.at[0] > cursorX && cc.size[0] >= usableW * 0.1) {
                        if (cc.at[0] < bestLeft) bestLeft = cc.at[0]
                    }
                }
                if (bestLeft < Infinity) {
                    var adjFb = bestLeft - gapInner - usableX
                    if (adjFb > 150) leftW = adjFb
                }
            }
            return makeResult("left", usableX, usableY, leftW, usableH)
        }

        if (isNearRight) {
            var rightX = usableX + halfW + gapInner
            var rightW = halfW
            var dragAddr2 = snapManager.activeWindowAddress ?
                            snapManager.activeWindowAddress.replace(/^0x/, "") : null

            // 1. Prefer tracked snap-group partner
            var membs2 = snapManager.snapMembers
            if (membs2) {
                for (var pb in membs2) {
                    var pm2 = membs2[pb]
                    if (pm2.monitorName === monitor.name && pm2.zone === "left" && pb !== dragAddr2) {
                        var adjX = pm2.lastX + pm2.lastW + gapInner
                        var adjW = usableX + usableW - adjX
                        if (adjW > 150) { rightX = adjX; rightW = adjW; break }
                    }
                }
            }

            // 2. Fallback: scan cachedClients for a manually-positioned left-side window.
            // Anchor on cursor position: any floating window whose right edge is to the
            // left of the cursor is a valid "left partner" for a right snap.
            if (rightX === usableX + halfW + gapInner && snapManager.cachedClients) {
                var bestRight = -1   // want the rightmost left-side window
                for (var ci3 = 0; ci3 < snapManager.cachedClients.length; ci3++) {
                    var cc2 = snapManager.cachedClients[ci3]
                    if (!cc2.floating) continue
                    if (cc2.address.replace(/^0x/, "") === dragAddr2) continue
                    if (cc2.at[0] < x || cc2.at[0] >= x + w || cc2.at[1] < y || cc2.at[1] >= y + h) continue
                    var cc2Right = cc2.at[0] + cc2.size[0]
                    // Right edge must be to the left of the cursor and window must have reasonable size
                    if (cc2Right < cursorX && cc2.size[0] >= usableW * 0.1) {
                        if (cc2Right > bestRight) bestRight = cc2Right
                    }
                }
                if (bestRight > 0) {
                    var adjRx = bestRight + gapInner
                    var adjRw = usableX + usableW - adjRx
                    if (adjRw > 150) { rightX = adjRx; rightW = adjRw }
                }
            }
            return makeResult("right", rightX, usableY, rightW, usableH)
        }

        return { zone: "none", rect: Qt.rect(0, 0, 0, 0), displayRect: Qt.rect(0, 0, 0, 0), usable: usable }
    }


    // Snap window to the pending position/size
    Process {
        id: snapWindowProc
        command: ["bash", "-c", generateSnapCommand()]
        running: false

        function generateSnapCommand() {
            if (snapManager.pendingSnapZone === "none" || !snapManager.cachedWindowInfo) {
                return "echo 'no snap'";
            }

            var addr = snapManager.cachedWindowInfo.address;
            var r = snapManager.pendingSnapRect;

            var x = Math.round(r.x);
            var y = Math.round(r.y);
            var w = Math.round(r.width);
            var h = Math.round(r.height);

            var cmds = [];

            if (!snapManager.cachedWindowInfo.floating) {
                cmds.push("windoesnot-hyprctl dispatch togglefloating address:" + addr);
            }

            // Resize first, then move twice (corrects drift from center-anchored resize)
            cmds.push("windoesnot-hyprctl dispatch resizewindowpixel 'exact " + w + " " + h + ",address:" + addr + "'");
            cmds.push("windoesnot-hyprctl dispatch movewindowpixel 'exact " + x + " " + y + ",address:" + addr + "'");
            cmds.push("windoesnot-hyprctl dispatch movewindowpixel 'exact " + x + " " + y + ",address:" + addr + "'");

            // Auto-adjust any overlapping floating window on the same monitor.
            // This makes the "Mitte" snap useful: if a window is already present on
            // the other side, it gets resized to fill the remaining space automatically.
            var info = snapManager.pendingSnapInfo
            var zone = snapManager.pendingSnapZone
            if (info && info.usable && snapManager.cachedClients &&
                    (zone === "left" || zone === "right")) {
                var uX  = info.usable.x, uY  = info.usable.y
                var uW  = info.usable.w, uH  = info.usable.h
                var gap = info.usable.gapInner
                var normAddr = addr.replace(/^0x/, "")

                for (var ci = 0; ci < snapManager.cachedClients.length; ci++) {
                    var oc = snapManager.cachedClients[ci]
                    if (!oc.floating) continue
                    if (oc.address.replace(/^0x/, "") === normAddr) continue

                    var ox = oc.at[0], oy = oc.at[1], ow = oc.size[0], oh = oc.size[1]
                    var newOX, newOW, newOY, newOH

                    if (zone === "left") {
                        if (oc.at[0] < uX - 50 || oc.at[0] >= uX + uW + 50) continue
                        var snapRight = x + w + gap
                        if (ox < snapRight && ox + ow > x && ow >= uW * 0.1) {
                            newOX = snapRight; newOW = uX + uW - newOX
                        }
                    } else if (zone === "right") {
                        if (oc.at[0] < uX - 50 || oc.at[0] >= uX + uW + 50) continue
                        var snapLeft = x - gap
                        if (ox + ow > snapLeft && ox < x + w && ow >= uW * 0.1) {
                            newOX = uX; newOW = snapLeft - uX
                        }
                    }

                    if (newOX !== undefined && newOW > 150) {
                        cmds.push("windoesnot-hyprctl dispatch resizewindowpixel 'exact " +
                                  Math.round(newOW) + " " + Math.round(uH) +
                                  ",address:" + oc.address + "'")
                        cmds.push("windoesnot-hyprctl dispatch movewindowpixel 'exact " +
                                  Math.round(newOX) + " " + Math.round(uY) +
                                  ",address:" + oc.address + "'")
                    }
                }
            }

            // The window animation is calm while dragging around, but after a drop the window should reach its slot fast:
            // run the snap with a quicker move animation and restore the normal speed right after.
            var anim = function(speed) {
                return "hyprctl eval 'hl.animation({leaf=\"windowsMove\", enabled=true, speed=" + speed + ", bezier=\"easeOutQuint\"})' >/dev/null 2>&1"
            }
            var cmd = anim(snapManager.snapAnimationSpeed) + "; " + cmds.join(" && ") + "; ( sleep 0.6; " + anim(snapManager.normalAnimationSpeed) + " ) >/dev/null 2>&1 &";
            console.log("Snap CMD:", cmd);
            return cmd;
        }

        stdout: StdioCollector {
            onStreamFinished: {
                console.log("Snap result:", this.text.trim());

                // Register snapped window in snap-group tracker (left/right pairs)
                var zone = snapManager.pendingSnapZone
                var info = snapManager.pendingSnapInfo
                var cw   = snapManager.cachedWindowInfo

                if (cw) {
                    var normAddr = cw.address.replace(/^0x/, "")
                    var members  = snapManager.snapMembers

                    // Always remove old entry for this address (zone may have changed)
                    delete members[normAddr]

                    if (zone !== "none" && info && info.usable &&
                            (zone === "left" || zone === "right")) {
                        var r = info.rect   // snap rect = content position
                        members[normAddr] = {
                            zone:        zone,
                            monitorName: info.monitorName,
                            usableX:     info.usable.x,
                            usableY:     info.usable.y,
                            usableW:     info.usable.w,
                            usableH:     info.usable.h,
                            halfW:       info.usable.halfW,
                            halfH:       info.usable.halfH,
                            gapInner:    info.usable.gapInner,
                            lastX: r.x, lastY: r.y,
                            lastW: r.width, lastH: r.height
                        }
                        snapManager.snapMembers = members
                    } else {
                        snapManager.snapMembers = members
                    }
                }

                snapManager.pendingSnapZone = "none";
                snapManager.pendingSnapInfo = null;
            }
        }
    }

    // ── Snap Group Resize (Windows 11 style: drag shared border → both resize) ──

    Timer {
        id: snapGroupTimer
        // Fast enough to make a shared divider feel direct without issuing a
        // command for every pointer frame.
        // We run whenever snap is enabled (floating mode) so manually-positioned adjacent
        // windows are detected even before any snap has happened.
        interval: 250
        running: snapManager.enabled
        repeat: true
        onTriggered: {
            if (!snapGroupQueryProc.running) {
                snapGroupQueryProc.running = true
            }
        }
    }

    Process {
        id: snapGroupQueryProc
        command: ["windoesnot-bounded", "8", "bash", "-c", "hyprctl -j clients; echo '---MONSEP---'; hyprctl -j monitors"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var parts = this.text.split("---MONSEP---")
                    var clients  = JSON.parse(parts[0].trim())
                    var monitors = parts.length > 1 ? JSON.parse(parts[1].trim()).map(DisplayGeometry.normalize) : (snapManager.cachedMonitors || [])

                    // Keep client list fresh for calculateSnapZone adjacent-window detection
                    snapManager.cachedClients = clients

                    var members = snapManager.snapMembers

                    // ── Auto-detect manually-positioned adjacent pairs ─────────────────────
                    // Two floating windows on the same monitor whose horizontal edges are
                    // with the same top and bottom edge form a snap group.
                    // Loose matching previously coupled unrelated nearby windows.
                    var adjacencyTolerance = 16
                    var alignmentTolerance = 24
                    var hbHeight = (snapManager.settingsMenu && snapManager.settingsMenu.hyprbarsHeight > 0)
                                   ? snapManager.settingsMenu.hyprbarsHeight : 30

                    // Build monitor lookup (window at[0]/at[1] → monitor)
                    function monitorForWindow(wx, wy) {
                        for (var mi = 0; mi < monitors.length; mi++) {
                            var mon = monitors[mi]
                            var mw = (mon.transform===1||mon.transform===3) ? mon.height : mon.width
                            var mh = (mon.transform===1||mon.transform===3) ? mon.width  : mon.height
                            if (wx >= mon.x && wx < mon.x + mw && wy >= mon.y && wy < mon.y + mh)
                                return mon
                        }
                        return null
                    }

                    var floatingClients = clients.filter(function(c) { return c.floating })

                    for (var ai = 0; ai < floatingClients.length; ai++) {
                        var ca = floatingClients[ai]
                        var caAddr = ca.address.replace(/^0x/, "")
                        var caRight  = ca.at[0] + ca.size[0]
                        var caBottom = ca.at[1] + ca.size[1]

                        for (var bi = 0; bi < floatingClients.length; bi++) {
                            if (ai === bi) continue
                            var cb = floatingClients[bi]
                            var cbAddr = cb.address.replace(/^0x/, "")
                            var caMonitor = monitorForWindow(ca.at[0], ca.at[1])
                            var cbMonitor = monitorForWindow(cb.at[0], cb.at[1])

                            // Never construct a pair across a physical monitor
                            // boundary, even if two window edges happen to meet.
                            if (!caMonitor || !cbMonitor || caMonitor.name !== cbMonitor.name)
                                continue

                            // ── Horizontal pair (left / right) ────────────────────────────
                            if (Math.abs(caRight - cb.at[0]) <= adjacencyTolerance &&
                                    Math.abs(ca.at[1] - cb.at[1]) <= alignmentTolerance &&
                                    Math.abs(caBottom - (cb.at[1] + cb.size[1])) <= alignmentTolerance) {
                                if (!(members[caAddr] && members[caAddr].zone === "left" &&
                                      members[cbAddr] && members[cbAddr].zone === "right")) {
                                    var mon = caMonitor
                                    if (mon) {
                                        var reserved = mon.reserved || [0, 0, 0, 0]
                                        var taskH = reserved[3] || 0
                                        var uX = mon.x + reserved[0] + 8, uY = mon.y + reserved[1] + 15 + hbHeight
                                        var uW = mon.width - reserved[0] - reserved[2] - 16
                                        var uH = mon.height - reserved[1] - 15 - hbHeight - 8 - taskH
                                        if (ca.size[0] >= uW * 0.15 && cb.size[0] >= uW * 0.15) {
                                            members[caAddr] = { zone: "left",  monitorName: mon.name,
                                                usableX: uX, usableY: uY, usableW: uW, usableH: uH,
                                                halfW: (uW-8)/2, halfH: (uH-8)/2, gapInner: 8,
                                                lastX: ca.at[0], lastY: ca.at[1], lastW: ca.size[0], lastH: ca.size[1] }
                                            members[cbAddr] = { zone: "right", monitorName: mon.name,
                                                usableX: uX, usableY: uY, usableW: uW, usableH: uH,
                                                halfW: (uW-8)/2, halfH: (uH-8)/2, gapInner: 8,
                                                lastX: cb.at[0], lastY: cb.at[1], lastW: cb.size[0], lastH: cb.size[1] }
                                        }
                                    }
                                }
                            }

                        }
                    }
                    // ─────────────────────────────────────────────────────────────────────

                    // Build lookup: normalised address → client
                    var clientMap = {}
                    for (var ci = 0; ci < clients.length; ci++) {
                        var na = clients[ci].address.replace(/^0x/, "")
                        clientMap[na] = clients[ci]
                    }

                    var membersChanged = false
                    var adjustPairs    = []

                    for (var addr in members) {
                        var member = members[addr]
                        var client = clientMap[addr]

                        // Remove if window closed or no longer floating
                        if (!client || !client.floating) {
                            delete members[addr]
                            membersChanged = true
                            continue
                        }

                        var cx = client.at[0],   cy = client.at[1]
                        var cw = client.size[0],  ch = client.size[1]

                        // If window moved far from snap position, user repositioned it
                        if (Math.abs(cx - member.lastX) > 150 || Math.abs(cy - member.lastY) > 150) {
                            delete members[addr]
                            membersChanged = true
                            continue
                        }

                        // If width or height changed, let the partner follow (width changes move only the shared edge,
                        // height changes only the vertical extent)
                        if (cw !== member.lastW || ch !== member.lastH) {
                            var entry = snapManager.partnerFollow(members, addr, cx, cy, cw, ch)
                            if (entry) adjustPairs.push(entry)
                            membersChanged = true
                        }
                    }

                    if (membersChanged) {
                        snapManager.snapMembers = members
                    }

                    for (var qi = 0; qi < adjustPairs.length; qi++) snapManager.queueAdjust(adjustPairs[qi])

                } catch (e) {
                    console.log("snapGroupQuery error:", e)
                }
            }
        }
    }

    // Native `hyprctl eval` (one ~4 ms process) instead of two python bridge calls per window; requests that arrive while
    // one is running are merged (latest geometry per window wins) and sent right after.
    property var pendingAdjust: ({})
    function queueAdjust(entry) {
        pendingAdjust[entry.addr] = entry
        if (!snapGroupAdjustProc.running) flushAdjust()
    }
    function flushAdjust() {
        var lua = []
        for (var k in pendingAdjust) {
            var d = pendingAdjust[k]
            var win = 'window="address:' + d.addr + '"'
            lua.push("hl.dispatch(hl.dsp.window.resize({x=" + Math.round(d.w) + ",y=" + Math.round(d.h) + ",relative=false," + win + "}))")
            lua.push("hl.dispatch(hl.dsp.window.move({x=" + Math.round(d.x) + ",y=" + Math.round(d.y) + ",relative=false," + win + "}))")
        }
        pendingAdjust = ({})
        if (lua.length === 0) return
        snapGroupAdjustProc.script = lua.join("; ")
        snapGroupAdjustProc.running = true
    }

    // Partner of a snapped window (left <-> right on the same monitor) and the geometry it must take when `addr` changed.
    function partnerFollow(members, addr, cx, cy, cw, ch) {
        var member = members[addr]
        if (!member) return null
        var dw = cw !== member.lastW, dh = ch !== member.lastH
        var partnerAddr = null
        for (var pa in members) {
            if (pa === addr) continue
            var pm = members[pa]
            if (pm.monitorName === member.monitorName &&
                    ((member.zone === "left" && pm.zone === "right") || (member.zone === "right" && pm.zone === "left"))) {
                partnerAddr = pa
                break
            }
        }
        var partner = partnerAddr ? members[partnerAddr] : null
        var entry = null
        if (partner) {
            var nx = partner.lastX, nw = partner.lastW, ny = partner.lastY, nh = partner.lastH
            if (dw) {
                if (member.zone === "left") {
                    nx = cx + cw + member.gapInner
                    nw = member.usableX + member.usableW - nx
                } else {
                    nx = member.usableX
                    nw = cx - member.gapInner - member.usableX
                }
            }
            if (dh) { ny = cy; nh = ch }   // same top and bottom edge as the resized window
            if (nw > 100 && (nx !== partner.lastX || nw !== partner.lastW || ny !== partner.lastY || nh !== partner.lastH)) {
                entry = { addr: "0x" + partnerAddr, x: nx, y: ny, w: nw, h: nh }
                partner.lastX = nx; partner.lastW = nw; partner.lastY = ny; partner.lastH = nh
            }
        }
        member.lastX = cx; member.lastY = cy; member.lastW = cw; member.lastH = ch
        return entry
    }

    Process {
        id: snapGroupAdjustProc
        property string script: ""
        command: ["timeout", "2", "hyprctl", "eval", script]  // timeout 2: a stuck compositor must not pile up processes
        running: false
        onExited: if (Object.keys(snapManager.pendingAdjust).length > 0) snapManager.flushAdjust()
    }
}
