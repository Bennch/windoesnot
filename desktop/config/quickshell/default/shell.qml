//@ pragma UseQApplication

import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Hyprland
import Quickshell.Services.UPower
import Quickshell.Services.SystemTray
import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import Qt5Compat.GraphicalEffects
import QtQml.Models
import "widgets"
import "IconMap.js" as IconMap
import "i18n/Lang.js" as Lang
import "./i18n" as UiI

ShellRoot {
    id: desktopShell
    property int contextMenuRequestSerial: 0

    // Window hide / restore always go through hide_windows.sh: it resolves a workspace that has no number (Hyprland showed the main
    // monitor's as "undefined"), checks the result against the window list and repeats what did not arrive. The old chains of
    // `windoesnot-hyprctl dispatch ... && ...` built "movetoworkspace undefined,..." and stopped at the first lost dispatch.
    function windowScript(args) {
        return ["bash", "-c", '"$HOME/.config/hypr/hide_windows.sh" "$@"', "_"].concat(args)
    }
    function minimizeCommand(windows) {
        return windowScript(["minimize"].concat(windows.map(function(w) { return String(w.address) })))
    }
    function restoreCommand(windows) {
        return windowScript(["restore", "--focus"].concat(windows.map(function(w) {
            var ws = Number(w.restoreWorkspace)
            return String(w.address) + ":" + (ws > 0 ? ws : "")
        })))
    }

    function runCommand(command, owner) {
        var proc = Qt.createQmlObject('import Quickshell.Io; Process { }', owner)
        proc.command = command
        proc.running = true
    }

    function closeTaskbarContextMenus() {
        contextMenuRequestSerial++
        quickSettingsContextMenu.visible = false
        appContextMenu.visible = false
        taskbarBgMenu.visible = false
        trayMenuWindow.visible = false
    }

// Current Does window (null while it is being rebuilt).
property var copilotWindow: copilotWindowLoader.item

// App Override System
Loader {
    id: appReplaceLoader
    source: "replace.qml"
}

property var appReplace: appReplaceLoader.item

GlobalShortcut {
    name: "toggle-startmenu"
    description: "Toggle Start Menu"
    onPressed: {
        settingsMenu.visible = false
        audioWindow.visible = false
        bluetoothWindow.visible = false
        networkWindow.visible = false
        nearbyWindow.visible = false
        calendarWindow.visible = false
        startMenu.visible = !startMenu.visible
    }
}

GlobalShortcut {
    name: "toggle-settings"
    description: "Toggle Settings Menu"
    onPressed: {
        startMenu.visible = false
        audioWindow.visible = false
        bluetoothWindow.visible = false
        networkWindow.visible = false
        nearbyWindow.visible = false
        calendarWindow.visible = false
        settingsMenu.visible = !settingsMenu.visible
    }
}

Timer {
    id: traySettingsGuardTimer
    interval: 800
    running: false
    repeat: false
    onTriggered: settingsMenu.fileDialogOpen = false
}

Timer {
    id: settingsReopenTimer
    interval: 100  // Erhöht von 10ms auf 100ms für mehr Zuverlässigkeit
    running: false
    repeat: false
    onTriggered: {
        settingsMenu.visible = true
    }
}

// Sound effects (the audio app's service): started at login only when the user turned them on in the volume panel.
// The delay lets PipeWire finish starting; the call is a no-op when the service already runs.
Timer {
    interval: 8000
    running: true
    repeat: false
    onTriggered: audioEffectsAutostart.running = true
}
Process {
    id: audioEffectsAutostart
    command: ["/usr/bin/python3", "-I", Qt.resolvedUrl("widgets/audio_effects.py").toString().replace("file://", ""), "autostart"]
    running: false
}

GlobalShortcut {
    name: "show-settings"
    description: "Show Settings Menu (always open)"
    onPressed: {
        startMenu.visible = false
        audioWindow.visible = false
        bluetoothWindow.visible = false
        networkWindow.visible = false
        nearbyWindow.visible = false
        calendarWindow.visible = false
        // WICHTIG: Erst schließen, dann mit Timer wieder öffnen um FocusGrab neu zu triggern
        settingsMenu.visible = false
        settingsReopenTimer.start()
    }
}

GlobalShortcut {
    name: "show-settings-wallpaper"
    description: "Show Settings on the Background page (desktop context menu)"
    onPressed: {
        startMenu.visible = false
        audioWindow.visible = false
        bluetoothWindow.visible = false
        networkWindow.visible = false
        nearbyWindow.visible = false
        calendarWindow.visible = false
        settingsMenu.currentCategory = "background"
        // WICHTIG: Erst schließen, dann mit Timer wieder öffnen um FocusGrab neu zu triggern
        settingsMenu.visible = false
        settingsReopenTimer.start()
    }
}

GlobalShortcut {
    name: "toggle-shortcuts"
    description: "Toggle keyboard shortcuts"
    onPressed: {
        var opening = !shortcutsWindow.visible
        settingsMenu.visible = false
        startMenu.visible = false
        shortcutsWindow.visible = opening
    }
}

IpcHandler {
    target: "windoesnot-welcome"
    function shortcuts() { shortcutsWindow.visible = true }
    function closeShortcuts() { shortcutsWindow.visible = false }
    function network() { networkWindow.visible = true }
    function settings(category: string) {
        if (category === "updates" || category === "backups" || category === "winmode") {
            settingsMenu.currentCategory = category
            settingsMenu.visible = true
        }
    }
}

ShortcutOverlay {
    id: shortcutsWindow
    settingsMenu: settingsMenu
    panelWindow: panelWindow
}

IpcHandler {
    target: "windoesnot-dialogs"
    function askWindowsShutdown(id: string, action: string, payload: string) {
        // qs ipc keeps the quoted JSON argument as text; unwrap that one
        // layer before the dialog parses the document list.
        var docs = payload
        try {
            var decoded = JSON.parse(payload)
            if (typeof decoded === "string") docs = decoded
        } catch (e) { }
        windowsShutdownDialog.ask(id, action, docs)
    }
}
WindowsShutdownDialog { id: windowsShutdownDialog; settingsMenu: settingsMenu }

// Snap Preview Manager - Loaded from separate file
SnapManager {
    id: snapManager
    settingsMenu: settingsMenu
}

SnapLayouts {
    id: snapLayouts
    snapManager: snapManager
    settingsMenu: settingsMenu
}

// Win+P style display mode picker (XF86Display, Super+Shift+P) and the on-screen display of the laptop function keys.
DisplayModePicker {
    id: displayModePicker
    settingsMenu: settingsMenu
}

Osd {
    id: functionKeyOsd
    settingsMenu: settingsMenu
}

Connections {
    target: snapManager
    function onLayoutPickerRequested(monitorName, anchorX, anchorY) {
        snapLayouts.openOn(monitorName, anchorX, anchorY)
    }
}

// Windows-like maximize hover: do not query or create the picker until the
// pointer deliberately rests on the button. Leaving it cancels the pending
// opening completely.
Timer {
    id: maximizeHoverTimer
    interval: 480
    repeat: false
    onTriggered: {
        if (!snapLayouts.opened)
            snapManager.requestKeyboardLayouts(true)
    }
}

// Opens or closes the battery popup from the command line (used to test it without a click).
IpcHandler {
    target: "windoesnot-battery"
    function toggle() {
        if (batteryWindow.visible) batteryWindow.visible = false
        else batteryWindow.openBattery()
    }
}

// Folder sharing dialog (Samba usershare): created on first use only. `qs ipc call windoesnot-share open <folder>`.
LazyLoader {
    id: shareDialogLoader
    active: false
    ShareDialog { id: shareDialog; settingsMenu: settingsMenu }
}
IpcHandler {
    target: "windoesnot-share"
    function open(path: string): string {
        shareDialogLoader.active = true
        if (!shareDialogLoader.item) return "not ready"
        shareDialogLoader.item.openFor(path)
        return "open"
    }
}

// Opens or closes any taskbar panel from the command line (placement checks, screenshots).
IpcHandler {
    target: "windoesnot-panels"
    function state(): string {
        return JSON.stringify({calendar: calendarWindow.visible, audio: audioWindow.visible,
            bluetooth: bluetoothWindow.visible, graphics: graphicsWindow.visible, winmode: winmodeWindow.visible, controller: controllerWindow.visible, printer: printerWindow.visible,
            network: networkWindow.visible, docker: dockerWindow.visible, ollama: ollamaWindow.visible,
            start: startMenu.visible, power: powerMenu.visible, settings: settingsMenu.visible,
            search: searchWindow.visible, battery: batteryWindow.visible || batteryWindow.batteryPreload,
            nearby: nearbyWindow.visible || nearbyWindow.nearbyPreload, weather: weatherPopup.visible,
            shortcuts: shortcutsWindow.visible, volume: volumeOverlay.visible,
            snap: snapLayouts.opened})
    }
    function toggle(name: string): string {
        if (name === "battery") {
            if (batteryWindow.visible) batteryWindow.visible = false
            else batteryWindow.openBattery()
            return (batteryWindow.visible || batteryWindow.batteryPreload) ? "open" : "closed"
        }
        if (name === "nearby") {
            if (nearbyWindow.visible || nearbyWindow.nearbyPreload) nearbyWindow.closeNearby()
            else nearbyWindow.openAt()
            return (nearbyWindow.visible || nearbyWindow.nearbyPreload) ? "open" : "closed"
        }
        if (name === "weather") {
            if (weatherPopup.visible) weatherPopup.visible = false
            else panelWindow.openWeatherPopup(panelWindow.visibleWeatherSlot())
            return weatherPopup.visible ? "open" : "closed"
        }
        var w = null
        if (name === "calendar") w = calendarWindow
        else if (name === "audio") w = audioWindow
        else if (name === "bluetooth") w = bluetoothWindow
        else if (name === "graphics") w = graphicsWindow
        else if (name === "winmode") w = winmodeWindow
        else if (name === "controller") w = controllerWindow
        else if (name === "printer") w = printerWindow
        else if (name === "network") w = networkWindow
        else if (name === "docker") w = dockerWindow
        else if (name === "ollama") w = ollamaWindow
        else if (name === "start") w = startMenu
        else if (name === "power") w = powerMenu
        else if (name === "settings") w = settingsMenu
        else if (name === "search") w = searchWindow
        if (w === null) return "unknown"
        w.visible = !w.visible
        return w.visible ? "open" : "closed"
    }
    function closeAll() {
        calendarWindow.visible = false
        audioWindow.visible = false
        bluetoothWindow.visible = false
        graphicsWindow.visible = false
        winmodeWindow.visible = false
        controllerWindow.visible = false
        printerWindow.visible = false
        networkWindow.visible = false
        dockerWindow.visible = false
        ollamaWindow.visible = false
        startMenu.visible = false
        powerMenu.visible = false
        settingsMenu.visible = false
        searchWindow.visible = false
        batteryWindow.visible = false
        nearbyWindow.visible = false
        weatherPopup.visible = false
    }
}

// Opens or closes the weather popup from the command line (used to test it without a click).
IpcHandler {
    target: "windoesnot-weather"
    function toggle() {
        if (weatherPopup.visible) weatherPopup.visible = false
        else panelWindow.openWeatherPopup(panelWindow.visibleWeatherSlot())
    }
}

// Deterministic entry points for shell popups, including screenshot capture.
IpcHandler {
    target: "windoesnot-capture"
    function network() { networkWindow.visible = true }
    function volume() {
        // Show the current volume without changing its value.
        volumeOverlay.visible = true
    }
}

IpcHandler {
    target: "windoesnot-snap"
    function open() {
        if (!snapLayouts.opened)
            snapManager.requestKeyboardLayouts()
    }
    function hover() {
        if (!snapLayouts.opened)
            maximizeHoverTimer.restart()
    }
    function leave() {
        maximizeHoverTimer.stop()
        snapLayouts.scheduleClose()
    }
    function toggle() {
        if (snapLayouts.opened)
            snapLayouts.close()
        else
            snapManager.requestKeyboardLayouts()
    }
    // Snap the focused window into a flyout zone, e.g. `qs ipc call windoesnot-snap apply halves:0` (ids: SnapLayouts.qml)
    function apply(layout: string) {
        snapManager.applyKeyboardLayout(layout)
    }
}

PanelWindow {
    id: panelWindow
    property var controllerDevices: []
    property string controllerInventorySignature: ""

    // Slow safety poll; plugging and unplugging is noticed at once through udev (below)
    Timer {
        interval: 5000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: if (!controllerInventory.running) controllerInventory.running = true
    }

    // The kernel registers a joystick node when a pad is plugged in or removed: look again right away
    Timer {
        id: controllerHotplugDebounce
        interval: 300
        onTriggered: {
            if (controllerInventory.running) controllerHotplugDebounce.restart()
            else controllerInventory.running = true
        }
    }
    Timer {
        id: controllerHotplugRestart
        interval: 5000
        onTriggered: controllerHotplug.running = true
    }
    Process {
        id: controllerHotplug
        // pdeathsig: the monitor must not outlive the shell
        command: ["setpriv", "--pdeathsig", "SIGTERM", "udevadm", "monitor", "--udev", "--subsystem-match=input"]
        running: true
        stdout: SplitParser {
            onRead: line => { if (/\/js[0-9]+ /.test(line)) controllerHotplugDebounce.restart() }
        }
        onRunningChanged: if (!running) controllerHotplugRestart.start()
    }

    Process {
        id: controllerInventory
        command: ["python3", "-I", Qt.resolvedUrl("widgets/controller_inventory.py").toString().replace("file://", "")]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var result = JSON.parse(text)
                    panelWindow.controllerDevices = result.controllers || []
                    var signature = panelWindow.controllerDevices.map(function(device) { return device.node + ":" + device.name }).join(",")
                    if (signature !== panelWindow.controllerInventorySignature) {
                        console.info("Controller inventory:", signature || "none")
                        panelWindow.controllerInventorySignature = signature
                    }
                    var iconPresent = false
                    for (var i = 0; i < trayIconModel.count; i++)
                        if (trayIconModel.get(i).iconType === "controller") iconPresent = true
                    if (iconPresent !== (panelWindow.controllerDevices.length > 0))
                        panelWindow.rebuildTrayModel()
                    if (panelWindow.controllerDevices.length === 0) controllerWindow.visible = false
                } catch (error) { console.warn("Controller inventory:", error) }
            }
        }
    }
    // Print queue (widgets/printer_status.py watch): the printer icon is in the tray while a job waits
    // (or its panel is open), unless switched off in Settings > Apps.
    property var printerList: []
    property int printerJobCount: 0
    readonly property bool printerTrayWanted: settingsMenu.showPrinterTray && (printerJobCount > 0 || printerWindow.visible)
    onPrinterTrayWantedChanged: rebuildTrayModel()
    Timer {
        id: printerWatchRestart
        interval: 5000
        onTriggered: printerWatch.running = true
    }
    Process {
        id: printerWatch
        // pdeathsig: the watcher must not outlive the shell
        command: ["setpriv", "--pdeathsig", "SIGTERM", "python3", "-I", Qt.resolvedUrl("widgets/printer_status.py").toString().replace("file://", ""), "watch"]
        running: true
        stdout: SplitParser {
            onRead: line => {
                try {
                    var result = JSON.parse(line)
                    panelWindow.printerList = result.printers || []
                    panelWindow.printerJobCount = result.jobs || 0
                } catch (error) { console.warn("Printer status:", error) }
            }
        }
        onRunningChanged: if (!running) printerWatchRestart.start()
    }
    function openPrinterSettings() {
        printerWindow.visible = false
        // system-config-printer comes with "Printer Settings" in the installer; CUPS' own page otherwise
        Quickshell.execDetached(["setsid", "-f", "sh", "-c", "command -v system-config-printer >/dev/null && exec system-config-printer || exec xdg-open http://localhost:631/jobs"])
    }
    property var audioTrayItem: null
    // The file-sharing tray icon, so the taskbar drop area can tell whether a file drop hit it.
    property var nearbyTrayItem: null
    anchors { bottom: true; left: true; right: true }
    implicitHeight: 45
    // The taskbar follows the glass opacity (a little more body than the popups, which sit on top of it).
    color: settingsMenu.darkMode ? Qt.rgba(0.11, 0.11, 0.12, Math.min(1.0, UiI.Glass.alpha + 0.16)) : Qt.rgba(0.95, 0.95, 0.95, Math.min(1.0, UiI.Glass.light + 0.13))

    property bool menuVisible: false
    property var taskbarApps: []
    property string taskbarAlignment: "center"  // "center" oder "left"
    property var openWindows: ({})  // Map von app names zu window addresses
    property var storeWindows: []  // Store windows, shown on the fixed store button instead of as an app
    property var windowLastWorkspace: ({})  // Track last known workspace for each window address
    property string internalCopilotCmd: "__internal_copilot__"
    property bool _copilotJustOpened: false
    property var primaryScreen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }
    screen: primaryScreen
    property real weatherScaleRaw: primaryScreen ? (primaryScreen.height / 1080.0) : 1.0
    property real weatherScale: Math.max(1.0, Math.min(1.8, weatherScaleRaw))
    property int weatherInnerMargin: Math.round(4 * weatherScale)
    property int weatherInnerSpacing: Math.round(4 * weatherScale)
    property int weatherIconSize: Math.min(40, Math.round(32 * (1.0 + (weatherScale - 1.0) * 0.6)))
    property int weatherDescFontSize: Math.round(9 * weatherScale)
    property int weatherTempFontSize: Math.round(10 * weatherScale)
    property int weatherTextWidth: Math.round(54 * weatherScale)
    property int weatherSlotWidth: weatherIconSize + weatherTextWidth + (weatherInnerMargin * 2) + weatherInnerSpacing

    // Slots 3/4 are visually placed around the workspace button. That is
    // useful for a centred taskbar, but slot 4 falls left of the screen when
    // the taskbar starts at x=10. Keep a dragged weather widget in the normal
    // app row in that layout; the row owns its space and cannot overlap Orb,
    // settings or pinned applications.
    function normalizeWeatherPlacement() {
        if (taskbarAlignment !== "left" || settingsMenu.weatherLocation !== "taskbar"
                || settingsMenu.weatherStartAreaSlot < 3) return
        settingsMenu.weatherStartAreaSlot = -1
        settingsMenu.weatherTaskbarIndex = taskbarApps.length
        settingsMenu.saveSettings()
        rebuildTaskbarModel()
    }
    onTaskbarAlignmentChanged: Qt.callLater(normalizeWeatherPlacement)

    Timer {
        id: copilotOpenGuard
        interval: 400
        repeat: false
        onTriggered: panelWindow._copilotJustOpened = false
    }

    ListModel { id: taskbarAppsModel }
    ListModel { id: trayIconModel }

    // Refresh the taskbar after relevant Hyprland events instead of polling it.
    Timer {
        id: hyprlandWindowRefreshTimer
        interval: 100
        repeat: false
        onTriggered: if (!hyprlandWindowProc.running) hyprlandWindowProc.running = true
    }

    Connections {
        target: Hyprland
        function onRawEvent(ev) {
            var eventName = "" + ev.name
            if (eventName === "openwindow" || eventName === "closewindow" || eventName === "movewindow" ||
                    eventName === "movewindowv2" || eventName === "windowtitle" || eventName === "workspace" ||
                    eventName === "workspacev2" || eventName === "activewindow" || eventName === "activewindowv2" ||
                    eventName === "focusedmon" || eventName === "focusedmonv2")
                hyprlandWindowRefreshTimer.restart()
        }
    }

    Process {
        id: hyprlandWindowProc
        command: ["windoesnot-bounded", "8", "hyprctl", "-j", "clients"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var clients = JSON.parse(this.text)
                    var newOpenWindows = {}
                    var temporaryApps = []  // Apps that are open but not pinned
                    var newStoreWindows = []

                    // Helper function to normalize strings for matching (remove spaces, dashes, etc.)
                    function normalize(str) {
                        return str.toLowerCase().replace(/[\s\-_]/g, "")
                    }

                    // IconMap is generated at session start. Quickshell watches the
                    // application directories, so apps installed later still resolve.
                    function windowIcon(appClass) {
                        // System dialogs without a desktop entry
                        if (appClass.toLowerCase() === "polkit-gnome-authentication-agent-1") return "system-lock-screen"
                        // Device Manager is BigLinux's driver manager (br.com.biglinux.*): our icon
                        if (appClass.toLowerCase().indexOf("biglinux") >= 0) return "me.windoesnot.DeviceManager"
                        // Windows mode apps: the class Windows reports is the desktop file's
                        // StartupWMClass, so ask the entries first (IconMap would guess).
                        if (appClass.indexOf("!") >= 0 || appClass.indexOf("windows.") === 0 || appClass === "MSEdge") {
                            var winEntry = DesktopEntries.heuristicLookup(appClass)
                            if (winEntry && winEntry.icon) return winEntry.icon
                            return "windoesnot-windows-app"
                        }
                        var mapped = IconMap.smartFix(appClass)
                        if (mapped !== appClass && mapped !== appClass.toLowerCase()) return mapped
                        var entry = appClass.length > 0 ? DesktopEntries.heuristicLookup(appClass) : null
                        return entry && entry.icon ? entry.icon : mapped
                    }

                    // Workspaces with a fullscreen or maximised window: a window under
                    // it is not on screen, so its taskbar click brings it up.
                    var fullscreenOn = {}
                    for (var fi = 0; fi < clients.length; fi++) {
                        if ((clients[fi].fullscreen || 0) > 0 && clients[fi].workspace)
                            fullscreenOn[clients[fi].workspace.id] = clients[fi].address
                    }

                    for (var i = 0; i < clients.length; i++) {
                        var client = clients[i]
                        var clientClass = client.class ? client.class.toLowerCase() : ""
                        var clientInitialClass = client.initialClass ? client.initialClass.toLowerCase() : ""
                        var clientTitle = client.title ? client.title.toLowerCase() : ""
                        // Windows mode's connection window and the Windows sign-in
                        // screen it holds back are no apps (Hyprland rule
                        // windows-connecting-quiet keeps them out of sight).
                        if (clientClass.indexOf("windows.") === 0 &&
                                (clientTitle.indexOf("connecting to '") === 0 || clientTitle.indexOf("freerdp: ") === 0))
                            continue
                        // The store has its own fixed taskbar button (unless disabled).
                        var isStoreWindow = clientClass === "me.windoesnot.store" && settingsMenu.showStoreButton
                        if (isStoreWindow) {
                            newStoreWindows.push({
                                address: client.address,
                                focused: client.focusHistoryID === 0,
                                hidden: (client.workspace.name || "").includes("special:minimized")
                            })
                        }

                        // Map window class/title to taskbar app names
                        for (var j = 0; j < panelWindow.taskbarApps.length; j++) {
                            var app = panelWindow.taskbarApps[j]
                            if (app.isSeparator) continue
                            var appName = app.name.toLowerCase()
                            var appCmd = app.cmd.toLowerCase()

                            // Normalized versions for flexible matching
                            var appNameNorm = normalize(appName)
                            var clientClassNorm = normalize(clientClass)

                            // Extract executable name from command (e.g., "nautilus" from "/usr/bin/nautilus")
                            var cmdParts = appCmd.split(/[\s\/]/).filter(function(p) { return p.length > 0 })
                            var execName = ""
                            for (var k = cmdParts.length - 1; k >= 0; k--) {
                                if (cmdParts[k].length > 2 && !cmdParts[k].startsWith("-")) {
                                    execName = cmdParts[k]
                                    break
                                }
                            }
                            var execNameNorm = normalize(execName)

                            var matched = false
                            // Substring checks use only the last part of a dotted class: in
                            // "me.windoesnot.controller" the whole class contains "does" (win-does-not),
                            // which put every WinDoesNot app under the pinned Does button.
                            var classKey = clientClass.includes(".") ? clientClass.split(".").pop() : clientClass
                            var initialKey = clientInitialClass.includes(".") ? clientInitialClass.split(".").pop() : clientInitialClass
                            var longEnough = function(a) { return a.length >= 3 }

                            // Match strategies (in order of preference):
                            // 1. Exact class match
                            if (clientClass === appName || clientClass === execName) {
                                matched = true
                            }
                            // 2. Class contains app name or vice versa
                            else if ((longEnough(appName) && classKey.includes(appName)) || (longEnough(classKey) && appName.includes(classKey))) {
                                matched = true
                            }
                            // 3. Class contains executable name or vice versa
                            else if (execName && ((longEnough(execName) && classKey.includes(execName)) || (longEnough(classKey) && execName.includes(classKey)))) {
                                matched = true
                            }
                            // 4. Initial class match
                            else if (initialKey && ((longEnough(appName) && initialKey.includes(appName)) ||
                                     (longEnough(initialKey) && appName.includes(initialKey)) ||
                                     (execName && longEnough(execName) && initialKey.includes(execName)))) {
                                matched = true
                            }
                            // 5. Check if class parts match (e.g., "org.gnome.Nautilus" contains "nautilus")
                            else if (clientClass.includes(".")) {
                                var classParts = clientClass.split(".")
                                // Only check the last part (e.g., "Nautilus" from "org.gnome.Nautilus")
                                // This avoids false matches on generic parts like "gnome"
                                var lastPart = classParts[classParts.length - 1].toLowerCase()
                                var lastPartNorm = normalize(lastPart)

                                // Try exact and normalized matches
                                if (lastPart === appName || lastPart === execName ||
                                    appName.includes(lastPart) || lastPart.includes(appName) ||
                                    (execName && (execName.includes(lastPart) || lastPart.includes(execName))) ||
                                    lastPartNorm === appNameNorm || lastPartNorm === execNameNorm) {
                                    matched = true
                                }
                            }

                            if (matched) {
                                var isMinimized = (client.workspace.name || "").includes("special:minimized")

                                // Track last known workspace for restore
                                if (!isMinimized) {
                                    panelWindow.windowLastWorkspace[client.address] = client.workspace.id
                                }

                                // Get the workspace to restore to (either current or last known)
                                var restoreWorkspace = client.workspace.id
                                if (isMinimized && panelWindow.windowLastWorkspace[client.address] !== undefined) {
                                    restoreWorkspace = panelWindow.windowLastWorkspace[client.address]
                                }

                                var windowInfo = {
                                    address: client.address,
                                    title: client.title || "",
                                    workspace: client.workspace.id,
                                    workspaceName: client.workspace.name || "",
                                    restoreWorkspace: restoreWorkspace,
                                    monitor: client.monitor,
                                    focused: client.focusHistoryID === 0,
                                    zOrder: client.focusHistoryID !== undefined ? client.focusHistoryID : 9999,
                                    hidden: isMinimized,
                                    covered: !isMinimized && fullscreenOn[client.workspace.id] !== undefined
                                             && fullscreenOn[client.workspace.id] !== client.address,
                                    at: client.at || [0, 0],
                                    size: client.size || [0, 0]
                                }

                                // Store all windows for this app in an array
                                if (!newOpenWindows[app.name]) {
                                    newOpenWindows[app.name] = []
                                }
                                newOpenWindows[app.name].push(windowInfo)

                                break
                            }
                        }

                        // If no match found in taskbar, add as temporary app
                        // Filter out Quickshell's internal windows
                        var isQuickshellInternal = clientClass.toLowerCase() === "quickshell" ||
                                                   clientClass.toLowerCase().includes("quickshell")

                        if (!matched && !isStoreWindow && !isQuickshellInternal && clientClass.length > 0 && client.workspace.name !== "special:minimized") {
                            var appName = client.initialClass || client.class || client.title
                            // Only add if not already in temporary apps
                            var alreadyAdded = false
                            for (var t = 0; t < temporaryApps.length; t++) {
                                if (temporaryApps[t].name === appName) {
                                    alreadyAdded = true
                                    break
                                }
                            }
                            if (!alreadyAdded) {
                                // Try to find the correct icon from allAppsModel first (has icon from .desktop file)
                                var iconName = null
                                var clientClassLow = (client.class || "").toLowerCase()
                                var clientNorm2 = normalize(clientClassLow)
                                var lastSeg = clientClassLow.includes(".")
                                    ? clientClassLow.split(".").pop()
                                    : clientClassLow
                                var lastSegNorm = normalize(lastSeg)

                                for (var ai = 0; ai < allAppsModel.count; ai++) {
                                    var cand = allAppsModel.get(ai)
                                    if (cand.customIcon) continue
                                    var cNameNorm = normalize(cand.name.toLowerCase())
                                    var cCmdParts = cand.cmd.toLowerCase().split(/[\s\/]/).filter(function(p) { return p.length > 2 && !p.startsWith("-") })
                                    var cExec = cCmdParts.length > 0 ? cCmdParts[cCmdParts.length - 1] : ""
                                    var cExecNorm = normalize(cExec)
                                    if (clientNorm2 === cNameNorm || clientNorm2 === cExecNorm ||
                                        lastSegNorm === cNameNorm || lastSegNorm === cExecNorm) {
                                        iconName = cand.icon
                                        break
                                    }
                                }

                                // Fall back to IconMap heuristic if no match in allAppsModel
                                if (iconName === null) {
                                    iconName = windowIcon(client.class || "")
                                }

                                temporaryApps.push({
                                    name: appName,
                                    cmd: client.class,  // Use class as command placeholder
                                    icon: iconName,
                                    customIcon: false,
                                    temporary: true,
                                    pinned: false
                                })

                                var windowInfo = {
                                    address: client.address,
                                    title: client.title || "",
                                    workspace: client.workspace.id,
                                    workspaceName: client.workspace.name || "",
                                    focused: client.focusHistoryID === 0,
                                    zOrder: client.focusHistoryID !== undefined ? client.focusHistoryID : 9999,
                                    hidden: false,
                                    covered: fullscreenOn[client.workspace.id] !== undefined
                                             && fullscreenOn[client.workspace.id] !== client.address,
                                    at: client.at || [0, 0],
                                    size: client.size || [0, 0]
                                }

                                // Store all windows for this app in an array
                                if (!newOpenWindows[appName]) {
                                    newOpenWindows[appName] = []
                                }
                                newOpenWindows[appName].push(windowInfo)
                            }
                        }

                        // Track minimized temporary apps so they stay in the taskbar and can be restored
                        if (!matched && !isStoreWindow && !isQuickshellInternal && clientClass.length > 0 && (client.workspace.name || "").includes("special:minimized")) {
                            var tempMinName = client.initialClass || client.class || client.title
                            var alreadyAddedMin = false
                            for (var tMin = 0; tMin < temporaryApps.length; tMin++) {
                                if (temporaryApps[tMin].name === tempMinName) {
                                    alreadyAddedMin = true
                                    break
                                }
                            }
                            if (!alreadyAddedMin) {
                                var iconNameMin = windowIcon(client.class || "")
                                temporaryApps.push({
                                    name: tempMinName,
                                    cmd: client.class,
                                    icon: iconNameMin,
                                    customIcon: false,
                                    temporary: true,
                                    pinned: false
                                })
                            }
                            var tempMinRestoreWs = panelWindow.windowLastWorkspace[client.address] !== undefined
                                ? panelWindow.windowLastWorkspace[client.address]
                                : -1
                            if (!newOpenWindows[tempMinName]) {
                                newOpenWindows[tempMinName] = []
                            }
                            newOpenWindows[tempMinName].push({
                                address: client.address,
                                title: client.title || "",
                                workspace: client.workspace.id,
                                workspaceName: client.workspace.name || "",
                                restoreWorkspace: tempMinRestoreWs,
                                monitor: client.monitor,
                                focused: false,
                                hidden: true
                            })
                        }
                    }

                    // Add temporary apps to taskbar model
                    panelWindow.openWindows = newOpenWindows
                    panelWindow.storeWindows = newStoreWindows
                    panelWindow.addTemporaryApps(temporaryApps)
                } catch (e) {
                    console.log("Error parsing windoesnot-hyprctl output:", e)
                }
            }
        }
    }

    Timer { interval: 9000; repeat: false; running: hyprlandWindowProc.running; onTriggered: hyprlandWindowProc.running = false }

    function isAppOpen(appName) {
        return panelWindow.openWindows.hasOwnProperty(appName) &&
               panelWindow.openWindows[appName].length > 0
    }

    // Returns true if any other visible window overlaps with win's rect AND is higher in the
    // z-stack (lower focusHistoryID = more recently focused = drawn on top).
    function isWindowOccluded(win) {
        if (!win || !win.at || !win.size || win.size[0] === 0 || win.hidden) return false
        var wx1 = win.at[0], wy1 = win.at[1]
        var wx2 = wx1 + win.size[0], wy2 = wy1 + win.size[1]
        var myZ = win.zOrder !== undefined ? win.zOrder : 9999
        for (var appName in panelWindow.openWindows) {
            var appWins = panelWindow.openWindows[appName]
            for (var i = 0; i < appWins.length; i++) {
                var other = appWins[i]
                if (other.address === win.address || other.hidden) continue
                if (!other.at || !other.size || other.size[0] === 0) continue
                var otherZ = other.zOrder !== undefined ? other.zOrder : 9999
                if (otherZ >= myZ) continue  // other is below or same level — not occluding
                var ox1 = other.at[0], oy1 = other.at[1]
                var ox2 = ox1 + other.size[0], oy2 = oy1 + other.size[1]
                if (ox1 < wx2 && ox2 > wx1 && oy1 < wy2 && oy2 > wy1) return true
            }
        }
        return false
    }

    function addTemporaryApps(tempApps) {
        var hasChanges = false

        // Remove old temporary apps that are no longer open
        for (var i = panelWindow.taskbarApps.length - 1; i >= 0; i--) {
            if (!panelWindow.taskbarApps[i].isSeparator && panelWindow.taskbarApps[i].temporary && !panelWindow.isAppOpen(panelWindow.taskbarApps[i].name)) {
                panelWindow.taskbarApps.splice(i, 1)
                hasChanges = true
            }
        }

        // Add new temporary apps
        for (var j = 0; j < tempApps.length; j++) {
            var tempApp = tempApps[j]
            var alreadyExists = false
            for (var k = 0; k < panelWindow.taskbarApps.length; k++) {
                if (!panelWindow.taskbarApps[k].isSeparator && panelWindow.taskbarApps[k].name === tempApp.name) {
                    alreadyExists = true
                    break
                }
            }
            if (!alreadyExists) {
                panelWindow.taskbarApps.push(tempApp)
                hasChanges = true
            }
        }

        // Only rebuild if something actually changed
        if (hasChanges) {
            rebuildTaskbarModel()
        }
    }

    // === WEATHER ===
    property int weatherCode: -1
    property real weatherTemp: 0
    property real weatherFeelsLike: 0
    property int weatherHumidity: 0
    property real weatherWindSpeed: 0
    property bool weatherIsDay: true
    property var weatherForecast: []
    property var weatherHourlyToday: []
    property string weatherUpdateTime: ""
    property int weatherActiveTab: 0
    property int weatherHourlyItemWidth: 44
    property int weatherHourlyItemSpacing: 6

    function wmoToIcon(code, isDay) {
        if (code === 0)                        return isDay ? "sunny"            : "clear"
        if (code === 1)                        return isDay ? "mostly_sunny"     : "mostly_clear"
        if (code === 2)                        return isDay ? "partly_cloudy"    : "partly_clear"
        if (code === 3)                        return "cloudy"
        if (code === 45 || code === 48)        return "mist"
        if (code >= 51 && code <= 55)          return "drizzle"
        if (code >= 61 && code <= 65)          return "showers"
        if (code === 66 || code === 67)        return "icy"
        if (code >= 71 && code <= 73)          return "scattered_snow"
        if (code >= 74 && code <= 77)          return "heavy_snow"
        if (code >= 80 && code <= 82)          return "scattered_showers"
        if (code === 85 || code === 86)        return "snow_showers"
        if (code === 95)                       return "isolated_tstorms"
        if (code === 96 || code === 99)        return "strong_tstorms"
        return "cloudy"
    }

    function wmoToDesc(code) {
        var lang = settingsMenu.uiLanguage
        if (code === 0)                        return Lang.get("weather.clear", lang)
        if (code === 1)                        return Lang.get("weather.mainlyClear", lang)
        if (code === 2)                        return Lang.get("weather.partlyCloudy", lang)
        if (code === 3)                        return Lang.get("weather.cloudy", lang)
        if (code === 45 || code === 48)        return Lang.get("weather.fog", lang)
        if (code >= 51 && code <= 55)          return Lang.get("weather.drizzle", lang)
        if (code >= 61 && code <= 65)          return Lang.get("weather.rain", lang)
        if (code === 66 || code === 67)        return Lang.get("weather.freezingRain", lang)
        if (code >= 71 && code <= 77)          return Lang.get("weather.snow", lang)
        if (code >= 80 && code <= 82)          return Lang.get("weather.showers", lang)
        if (code === 85 || code === 86)        return Lang.get("weather.snowShowers", lang)
        if (code === 95)                       return Lang.get("weather.thunderstorm", lang)
        if (code === 96 || code === 99)        return Lang.get("weather.hailstorm", lang)
        return Lang.get("weather.unknown", lang)
    }

    function weatherIconPath(code, isDay) {
        var name = wmoToIcon(code, isDay)
        var theme = settingsMenu.darkMode ? "dark" : "light"
        return "widgets/weather/google-weather-icons-main/sets/set-3/" + theme + "/" + name + ".svg"
    }

    // Quickshell clears a HyprlandFocusGrab's `active` internally once it's
    // dismissed, which breaks a plain `active: someWindow.visible` binding
    // for good: every open after the first then leaves outside clicks
    // unable to close that window again — it just sits there looking stuck.
    // Every popup/context-menu window's onVisibleChanged calls this instead
    // of binding active directly.
    // Start menu and search: bring the app forward when it already runs, start it otherwise (windoesnot-open-app).
    function launchOrFocus(name, cmd, desktopPath) {
        var launcher = Qt.createQmlObject('import Quickshell.Io; Process {}', panelWindow)
        launcher.command = ["windoesnot-open-app", "--cmd", String(cmd), "--name", String(name || ""), "--desktop", String(desktopPath || "")]
        launcher.exited.connect(function() { launcher.destroy() })
        launcher.running = true
    }

    // The grab is armed one event-loop turn later. The wish is remembered per grab, so a close that follows
    // directly (the context menu hides first, then the Start menu) cancels the pending arming; otherwise the stale
    // callback re-armed the grab after the close and swallowed the next click anywhere (the Store's X).
    property var focusGrabWish: []
    function syncFocusGrab(grab, vis) {
        var entry = null
        for (var i = 0; i < focusGrabWish.length; i++) {
            if (focusGrabWish[i].grab === grab) { entry = focusGrabWish[i]; break }
        }
        if (!entry) { entry = { grab: grab, vis: false }; focusGrabWish.push(entry) }
        entry.vis = vis
        if (vis) Qt.callLater(function() { if (entry.vis) grab.active = true })
        else grab.active = false
    }

    property var weatherPopupIconItem: null

    // The taskbar weather icon that is currently shown (null when the widget is off).
    function visibleWeatherSlot() {
        var slots = [weatherSlot0Area, weatherSlot1Area, weatherSlot2Area, weatherSlot3Area, weatherSlot4Area]
        for (var i = 0; i < slots.length; i++) {
            if (slots[i] && slots[i].visible && slots[i].width > 0) return slots[i]
        }
        return null
    }

    // Separate from openWeatherPopup so it can also run later, when forecast/
    // hourly data finishes loading after the popup is already on screen and
    // weatherPopupCol grows taller than it was when first positioned (it
    // otherwise stayed anchored to the shorter pre-data height, landing too
    // far above the taskbar instead of flush against it).
    // Fit a floating popup to its content and park it flush above the taskbar: Hyprland keeps the
    // size the window was mapped with, so the size is set first, then the position.
    function popupFitCommand(title, w, h, x, y) {
        var sel = "title:^(" + title + ")$"
        // The window maps a moment after visible = true: wait for it (max ~1 s) before moving it.
        var wait = "i=0; while [ $i -lt 40 ] && ! hyprctl clients -j | grep -q '\"title\": \"" + title + "\"'; do sleep 0.025; i=$((i+1)); done; "
        return ["windoesnot-bounded", "8", "sh", "-c", wait +
                "windoesnot-hyprctl dispatch resizewindowpixel 'exact " + w + " " + h + "," + sel + "' >/dev/null; " +
                "windoesnot-hyprctl dispatch movewindowpixel 'exact " + x + " " + y + "," + sel + "' >/dev/null"]
    }

    // One long-lived process object: re-fitting on every weather update must not pile up QML objects.
    Process { id: weatherPosProc; running: false; onExited: weatherPopup.placed = true }

    function repositionWeatherPopup() {
        // Position comes from the static weather-popup-config rule (bottom right, flush above the
        // taskbar, evaluated when the window maps). A mapped window is only re-fitted when the
        // weather data changes its height.
        var primaryScreen = null
        for (var s = 0; s < Quickshell.screens.length; s++) {
            if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) { primaryScreen = Quickshell.screens[s]; break }
        }
        var scr = primaryScreen || panelWindow.screen
        if (!scr) return null
        var popupW = 380
        var popupH = Math.round(weatherPopupCol.height + 30)
        var taskbarH = 45
        // Bottom right like the other taskbar popups, exactly where the
        // weather-popup-config rule maps it: moving it over the icon afterwards
        // made it jump sideways when it opened (Benni 19.12.2026).
        var px = scr.x + scr.width - popupW - 8
        var posProc = weatherPosProc
        if (posProc.running) return posProc
        posProc.command = popupFitCommand("quickshell-weather", popupW, popupH, px, scr.y + scr.height - taskbarH - popupH)
        posProc.running = true
        return posProc
    }


    function openWeatherPopup(iconItem) {
        if (weatherPopup.visible) { weatherPopup.visible = false; weatherPopupIconItem = null; return }
        weatherPopupIconItem = iconItem
        // The generated weather-popup-config rule places it bottom-right at map time;
        // the timer only fits the height once the weather data is there.
        weatherPopup.placed = false
        weatherPopup.visible = true
        panelWindow.repositionWeatherPopup()
        if (panelWindow.weatherActiveTab === 0) Qt.callLater(function() { panelWindow.scrollWeatherHourlyToNow() })
    }

    function scrollWeatherHourlyToNow() {
        if (!weatherHourlyFlick) return
        if (!panelWindow.weatherHourlyToday || panelWindow.weatherHourlyToday.length === 0) return
        var now = new Date()
        var hour = now.getHours()
        var idx = 0
        for (var i = 0; i < panelWindow.weatherHourlyToday.length; i++) {
            var h = parseInt(panelWindow.weatherHourlyToday[i].time.slice(0, 2), 10)
            if (h <= hour) idx = i
        }
        var itemW = panelWindow.weatherHourlyItemWidth
        var itemGap = panelWindow.weatherHourlyItemSpacing
        var centerX = idx * (itemW + itemGap) + (itemW / 2) - (weatherHourlyFlick.width / 2)
        var maxX = Math.max(0, weatherHourlyFlick.contentWidth - weatherHourlyFlick.width)
        weatherHourlyFlick.contentX = Math.max(0, Math.min(maxX, centerX))
    }

    function openCopilotPopup(iconItem) {
        if (!copilotWindowLoader.active) copilotWindowLoader.active = true
        if (!copilotWindow) return
        console.log("[Copilot] openCopilotPopup called, currently visible:", copilotWindow.visible)
        var host = copilotWindow.host
        console.log("[Copilot] copilotPanelItem:", host, "isPinned:", host ? host.isPinned : "N/A")
        if (host) {
            console.log("[Copilot] host.terminalModuleAvailable:", host.terminalModuleAvailable,
                        "availabilityResolved:", host.availabilityResolved,
                        "_agentFailed:", host._agentFailed,
                        "loadedPanel:", host.loadedPanel)
        }
        if (copilotWindow.visible) {
            if (panelWindow._copilotJustOpened) return  // ignore race-condition re-call right after opening
            copilotWindow.visible = false
            return
        }

        var popupW = 1100
        var popupH = 760
        var primaryScreen = null
        for (var s = 0; s < Quickshell.screens.length; s++) {
            if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) { primaryScreen = Quickshell.screens[s]; break }
        }
        var monW = primaryScreen ? primaryScreen.width : (panelWindow.screen ? panelWindow.screen.width : 1280)
        var monH = primaryScreen ? primaryScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)

        var px, py

        if (iconItem) {
            // Pinned mode - position near icon
            var iconPos = iconItem.mapToItem(panelWindow.contentItem, 0, 0)
            px = Math.round(iconPos.x + iconItem.width / 2 - popupW / 2)
            px = Math.max(4, Math.min(monW - popupW - 4, px))
            // Same bottom anchor as display_geometry.py; never above the screen edge.
            py = Math.max(0, monH - 45 - Math.min(popupH, monH - 45 - 16))
        } else {
            // Unpinned mode - center of screen or use current workspace
            px = Math.round((monW - popupW) / 2)
            py = Math.round((monH - popupH) / 2)
        }

        // Only set position for pinned mode (iconItem exists)
        var host = copilotWindow.host
        var isPinned = host ? host.isPinned : true

        if (iconItem && isPinned) {
            // Pinned mode - set position BEFORE showing so Hyprland uses it at map time
            var posProc = Qt.createQmlObject('import Quickshell.Io; Process {}', panelWindow)
            posProc.command = ["windoesnot-bounded", "8", "windoesnot-hyprctl", "keyword", "windowrule[copilot-config-pinned]:move", px + " " + py]
            posProc.exited.connect(function() {
                console.log("[Copilot] posProc exited, setting visible=true")
                panelWindow._copilotJustOpened = true
                copilotOpenGuard.restart()
                copilotWindow.visible = true
                console.log("[Copilot] visible is now:", copilotWindow.visible)
            })
            posProc.running = true
            console.log("[Copilot] posProc started for PINNED mode, position:", px, py)
        } else {
            // Unpinned mode or no icon - just show, Hyprland will tile it or use default position
            console.log("[Copilot] Unpinned mode - showing without position")
            panelWindow._copilotJustOpened = true
            copilotOpenGuard.restart()
            copilotWindow.visible = true
            console.log("[Copilot] visible is now:", copilotWindow.visible)
        }
    }

    // Returns start area slot (0/1/2) from drop x in taskbarRow coords
    function getStartAreaDragSlot(rowDropX) {
        if (rowDropX < startButton.x + startButton.width / 2) return 0
        if (!settingsButton.visible || rowDropX < settingsButton.x + settingsButton.width / 2) return 1
        return 2
    }

    function fetchWeather() {
        if (!settingsMenu.weatherEnabled) return
        if (settingsMenu.weatherLatitude === 0 && settingsMenu.weatherLongitude === 0) return
        var lat = settingsMenu.weatherLatitude
        var lon = settingsMenu.weatherLongitude
        var url = "https://api.open-meteo.com/v1/forecast?latitude=" + lat + "&longitude=" + lon +
                  "&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,is_day" +
                  "&hourly=temperature_2m,weather_code,precipitation_probability,wind_speed_10m,is_day" +
                  "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max" +
                  "&timezone=auto&forecast_days=7"
        weatherFetchProc.command = ["windoesnot-bounded", "8", "bash", "-c", "curl -s --max-time 10 '" + url + "'"]
        weatherFetchProc.running = true
    }

    Process {
        id: weatherFetchProc
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var data = JSON.parse(this.text)
                    if (data.current) {
                        panelWindow.weatherCode      = data.current.weather_code
                        panelWindow.weatherTemp      = Math.round(data.current.temperature_2m * 10) / 10
                        panelWindow.weatherFeelsLike = Math.round(data.current.apparent_temperature * 10) / 10
                        panelWindow.weatherHumidity  = data.current.relative_humidity_2m
                        panelWindow.weatherWindSpeed = Math.round(data.current.wind_speed_10m * 10) / 10
                        panelWindow.weatherIsDay     = data.current.is_day === 1
                    }
                    if (data.daily) {
                        var fc = []
                        for (var i = 0; i < data.daily.time.length; i++) {
                            fc.push({
                                date:      data.daily.time[i],
                                code:      data.daily.weather_code[i],
                                tempMax:   Math.round(data.daily.temperature_2m_max[i]),
                                tempMin:   Math.round(data.daily.temperature_2m_min[i]),
                                precipProb: data.daily.precipitation_probability_max[i] || 0
                            })
                        }
                        panelWindow.weatherForecast = fc
                    }
                    if (data.hourly && data.hourly.time) {
                        var hourly = []
                        var todayStr = ""
                        if (data.daily && data.daily.time && data.daily.time.length > 0) {
                            todayStr = data.daily.time[0]
                        } else {
                            todayStr = new Date().toISOString().slice(0, 10)
                        }
                        for (var h = 0; h < data.hourly.time.length; h++) {
                            var ts = data.hourly.time[h]
                            if (ts.slice(0, 10) !== todayStr) continue
                            hourly.push({
                                time: ts.slice(11, 16),
                                code: data.hourly.weather_code[h],
                                temp: Math.round(data.hourly.temperature_2m[h]),
                                precipProb: data.hourly.precipitation_probability[h] || 0,
                                wind: Math.round(data.hourly.wind_speed_10m[h] || 0),
                                isDay: data.hourly.is_day ? (data.hourly.is_day[h] === 1) : true
                            })
                        }
                        panelWindow.weatherHourlyToday = hourly
                        Qt.callLater(function() { panelWindow.scrollWeatherHourlyToNow() })
                    }
                    var now = new Date()
                    panelWindow.weatherUpdateTime = now.getHours() + ":" + (now.getMinutes() < 10 ? "0" : "") + now.getMinutes()
                } catch(e) {
                    console.log("Weather parse error:", e)
                }
            }
        }
    }

    Timer {
        id: weatherTimer
        interval: 1800000  // 30 Minuten
        repeat: true
        running: settingsMenu.weatherEnabled && settingsMenu.weatherLatitude !== 0
        triggeredOnStart: true
        onTriggered: panelWindow.fetchWeather()
    }

    function focusOrMinimizeApp(appName) {
        if (panelWindow.openWindows.hasOwnProperty(appName)) {
            var win = panelWindow.openWindows[appName]
            var cmdStr = ""

            if (win.focused) {
                // Window is focused, minimize it
                desktopShell.runCommand(desktopShell.minimizeCommand([win]), panelWindow)
                return true
            } else {
                // Window exists but not focused, focus it
                cmdStr = "windoesnot-hyprctl dispatch focuswindow address:" + win.address
            }

            Qt.createQmlObject(
                'import Quickshell.Io; Process { ' +
                'command: ["bash", "-c", "' + cmdStr + '"]; ' +
                'running: true }',
                panelWindow
            )
            return true
        }
        return false
    }

    // Unified Tooltip Component
    Item {
        id: unifiedTooltip
        visible: false
        z: 9999
        anchors.fill: parent

        property string text: ""

        function show(item, message) {
            if (!item || !message || message.length === 0) {
                return
            }

            text = message

            // Map item position to panelWindow coordinates
            var pos = item.mapToItem(panelWindow.contentItem, 0, 0)

            // Position tooltip above item
            tooltipRect.x = pos.x + (item.width / 2) - (tooltipRect.width / 2)
            tooltipRect.y = pos.y - tooltipRect.height - 8

            visible = true
        }

        function hide() {
            visible = false
            text = ""
        }

        Rectangle {
            id: tooltipRect
            color: Qt.rgba(0.15, 0.15, 0.15, 0.95)
            border.color: "#3a3a3f"
            border.width: 1
            radius: 6
            width: tooltipText.implicitWidth + 16
            height: tooltipText.implicitHeight + 12

            Text {
                id: tooltipText
                text: unifiedTooltip.text
                color: "#ffffff"
                font.pixelSize: UiI.UiScale.px(12)
                anchors.centerIn: parent
            }
        }

        Behavior on opacity { NumberAnimation { duration: 150 } }
    }

    Component.onCompleted: {
        loadTaskbarApps()
        Qt.callLater(rebuildTrayModel)
        hyprlandWindowProc.running = true
    }

    function applyTaskbarOverrides(apps) {
        for (var i = 0; i < apps.length; i++) {
            if (apps[i].isSeparator) continue
            if (appReplace && appReplace.hasOverride(apps[i].name)) {
                apps[i] = appReplace.applyOverride(apps[i])
                console.log("Applied override to taskbar app:", apps[i].name)
            }
        }
        return apps
    }

    function ensureCopilotTaskbarApp() {
        for (var i = 0; i < panelWindow.taskbarApps.length; i++) {
            if (!panelWindow.taskbarApps[i].isSeparator && panelWindow.taskbarApps[i].cmd === panelWindow.internalCopilotCmd) {
                // Saved before the rename: always show the current name and icon.
                panelWindow.taskbarApps[i].name = "Does"
                panelWindow.taskbarApps[i].icon = "img/does.svg"
                panelWindow.taskbarApps[i].customIcon = true
                return
            }
        }

        panelWindow.taskbarApps.unshift({
            name: "Does",
            cmd: panelWindow.internalCopilotCmd,
            icon: "img/does.svg",
            customIcon: true,
            pinned: true,
            temporary: false
        })
    }

    function loadTaskbarApps() {
        var configPath = Qt.resolvedUrl("taskbar.txt").toString().replace("file://", "")
        console.log("Loading taskbar apps from:", configPath)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "if [ -f \'' + configPath + '\' ]; then cat \'' + configPath + '\'; fi"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { ' +
            'onStreamFinished: { ' +
            'var lines = this.text.trim().split("\\n"); ' +
            'panelWindow.taskbarApps = []; ' +
            'for (var i = 0; i < lines.length; i++) { ' +
            'if (lines[i].length > 0) { ' +
            'var parts = lines[i].split("|"); ' +
            'if (parts.length >= 3) { ' +
            'var isCustom = parts.length > 3 && parts[3] === "true"; ' +
            'panelWindow.taskbarApps.push({name: parts[0], cmd: parts[1], icon: parts[2], customIcon: isCustom, pinned: true, temporary: false, isSeparator: parts[0] === "__separator__"}); ' +
            '} } } ' +
            'panelWindow.ensureCopilotTaskbarApp(); ' +
            'panelWindow.taskbarApps = panelWindow.applyTaskbarOverrides(panelWindow.taskbarApps); ' +
            'panelWindow.rebuildTaskbarModel(); ' +
            'console.log("Loaded", panelWindow.taskbarApps.length, "taskbar apps"); ' +
            '} } }',
            panelWindow
        )
    }

    function saveTaskbarApps() {
        var configPath = Qt.resolvedUrl("taskbar.txt").toString().replace("file://", "")
        var lines = []
        for (var i = 0; i < panelWindow.taskbarApps.length; i++) {
            var app = panelWindow.taskbarApps[i]
            var customFlag = app.customIcon ? "true" : "false"
            lines.push(app.name + "|" + app.cmd + "|" + app.icon + "|" + customFlag)
        }
        var content = lines.join("\\n")

        console.log("Saving", panelWindow.taskbarApps.length, "taskbar apps")

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "echo \'' + content.replace(/'/g, "'\\''") + '\' > \'' + configPath + '\'"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { onStreamFinished: console.log("Taskbar apps saved") } }',
            panelWindow
        )
    }

    function taskbarAppIndex(appName, appCmd) {
        for (var i = 0; i < panelWindow.taskbarApps.length; i++) {
            var app = panelWindow.taskbarApps[i]
            if (app.isSeparator) continue
            if (app.name === appName || (appCmd && app.cmd === appCmd)) return i
        }
        return -1
    }

    function addToTaskbar(appName, appCmd, appIcon, isCustomIcon) {
        var existing = taskbarAppIndex(appName, appCmd)
        if (existing >= 0) {
            var app = panelWindow.taskbarApps[existing]
            if (!app.temporary && app.pinned) return
            app.pinned = true
            app.temporary = false
            saveTaskbarApps()
            rebuildTaskbarModel()
            return
        }

        panelWindow.taskbarApps.push({
            name: appName,
            cmd: appCmd,
            icon: appIcon,
            customIcon: isCustomIcon,
            pinned: true,
            temporary: false
        })
        saveTaskbarApps()
        rebuildTaskbarModel()
        console.log("Added to taskbar:", appName)
    }

    function removeFromTaskbar(appName) {
        for (var i = 0; i < panelWindow.taskbarApps.length; i++) {
            if (!panelWindow.taskbarApps[i].isSeparator && panelWindow.taskbarApps[i].name === appName) {
                panelWindow.taskbarApps.splice(i, 1)
                if (settingsMenu.weatherTaskbarIndex > i) {
                    settingsMenu.weatherTaskbarIndex--
                    settingsMenu.saveSettings()
                }
                saveTaskbarApps()
                rebuildTaskbarModel()
                console.log("Removed from taskbar:", appName)
                return
            }
        }
    }

    function addTaskbarSeparator() {
        panelWindow.taskbarApps.push({name: "__separator__", cmd: "", icon: "", customIcon: false, pinned: true, temporary: false, isSeparator: true})
        saveTaskbarApps()
        rebuildTaskbarModel()
    }

    function removeTaskbarSeparator(modelIndex) {
        var weatherInRow = settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot < 0
        var weatherIndex = settingsMenu.weatherTaskbarIndex
        if (weatherInRow && weatherIndex >= 0 && modelIndex > weatherIndex) modelIndex--
        if (modelIndex < 0 || modelIndex >= panelWindow.taskbarApps.length || !panelWindow.taskbarApps[modelIndex].isSeparator) return
        panelWindow.taskbarApps.splice(modelIndex, 1)
        if (weatherIndex > modelIndex) {
            settingsMenu.weatherTaskbarIndex--
            settingsMenu.saveSettings()
        }
        saveTaskbarApps()
        rebuildTaskbarModel()
    }

    function rebuildTaskbarModel() {
        taskbarAppsModel.clear()
        var hasWeather = settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot < 0
        var wIdx = hasWeather ? settingsMenu.weatherTaskbarIndex : -2
        if (hasWeather && wIdx < 0) wIdx = panelWindow.taskbarApps.length  // -1 = end
        var weatherInserted = false
        for (var i = 0; i < panelWindow.taskbarApps.length; i++) {
            if (!weatherInserted && hasWeather && i === wIdx) {
                taskbarAppsModel.append({isWeather: true, isSeparator: false, name: "__weather__", cmd: "", icon: "", customIcon: false, pinned: false, temporary: false})
                weatherInserted = true
            }
            taskbarAppsModel.append(Object.assign({isSeparator: false}, panelWindow.taskbarApps[i]))
        }
        if (!weatherInserted && hasWeather) {
            taskbarAppsModel.append({isWeather: true, isSeparator: false, name: "__weather__", cmd: "", icon: "", customIcon: false, pinned: false, temporary: false})
        }
    }

    function reorderTaskbarApps(fromIndex, toIndex) {
        if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return
        // Weather only affects reorder if in taskbar row (not start/overview area)
        var hasWeather = settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot < 0
        if (!hasWeather) {
            if (fromIndex < panelWindow.taskbarApps.length && toIndex < panelWindow.taskbarApps.length) {
                var item = panelWindow.taskbarApps.splice(fromIndex, 1)[0]
                panelWindow.taskbarApps.splice(toIndex, 0, item)
                saveTaskbarApps()
                rebuildTaskbarModel()
            }
            return
        }
        // Build combined array, reorder, extract new taskbarApps + weatherTaskbarIndex
        var wIdx = settingsMenu.weatherTaskbarIndex
        if (wIdx < 0 || wIdx > panelWindow.taskbarApps.length) wIdx = panelWindow.taskbarApps.length
        var combined = []
        for (var i = 0; i <= panelWindow.taskbarApps.length; i++) {
            if (i === wIdx) combined.push({isWeather: true})
            if (i < panelWindow.taskbarApps.length) combined.push(panelWindow.taskbarApps[i])
        }
        if (fromIndex >= combined.length || toIndex >= combined.length) return
        var moved = combined.splice(fromIndex, 1)[0]
        combined.splice(toIndex, 0, moved)
        var newApps = [], newWIdx = combined.length
        for (var j = 0; j < combined.length; j++) {
            if (combined[j].isWeather) newWIdx = j
            else newApps.push(combined[j])
        }
        panelWindow.taskbarApps = newApps
        settingsMenu.weatherTaskbarIndex = newWIdx
        settingsMenu.saveSettings()
        saveTaskbarApps()
        rebuildTaskbarModel()
    }

    function addTraySeparator() {
        var order = settingsMenu.trayOrder.split(",")
        var next = settingsMenu.traySeparatorNextId
        // Also handle older settings files whose order already has separator tokens.
        for (var i = 0; i < order.length; i++) {
            var match = /^separator:([1-9][0-9]*)$/.exec(order[i].trim())
            if (match) next = Math.max(next, Number(match[1]) + 1)
        }
        settingsMenu.traySeparatorNextId = next + 1
        order.push("separator:" + next)
        settingsMenu.trayOrder = order.join(",")
        settingsMenu.saveSettings()
    }

    function removeTraySeparator(token) {
        if (!/^separator:[1-9][0-9]*$/.test(token)) return
        var order = settingsMenu.trayOrder.split(",").map(function(s) { return s.trim() })
        var index = order.indexOf(token)
        if (index < 0) return
        order.splice(index, 1)
        settingsMenu.trayOrder = order.join(",")
        settingsMenu.saveSettings()
    }

    function appendTrayItem(iconType) {
        // ListModel roles are fixed by the first appended item.
        trayIconModel.append({iconType: iconType, isSeparator: /^separator:[1-9][0-9]*$/.test(iconType)})
    }

    function rebuildTrayModel() {
        trayIconModel.clear()
        var order = settingsMenu.trayOrder.split(",")
        if (order.indexOf("controller") < 0) order.splice(Math.max(0, order.indexOf("network") + 1), 0, "controller")
        if (order.indexOf("printer") < 0) order.splice(Math.max(0, order.indexOf("network") + 1), 0, "printer")
        if (order.indexOf("nearby") < 0) order.splice(Math.max(0, order.indexOf("network") + 1), 0, "nearby")
        if (order.indexOf("battery") < 0) order.splice(Math.max(0, order.indexOf("network") + 1), 0, "battery")
        if (order.indexOf("graphics") < 0) order.splice(Math.max(0, order.indexOf("network") + 1), 0, "graphics")
        if (order.indexOf("winmode") < 0) order.splice(Math.max(0, order.indexOf("network") + 1), 0, "winmode")
        for (var i = 0; i < order.length; i++) {
            var t = order[i].trim()
            if (t === "controller") {
                if (panelWindow.controllerDevices.length > 0) appendTrayItem("controller")
            } else if (t === "printer") {
                if (panelWindow.printerTrayWanted) appendTrayItem("printer")
            } else if (t === "weather") {
                if (settingsMenu.weatherEnabled && settingsMenu.weatherLocation !== "taskbar") {
                    appendTrayItem("weather")
                }
            } else if (t === "docker") {
                if (settingsMenu.showDockerTray) appendTrayItem("docker")
            } else if (t === "ollama") {
                if (settingsMenu.showOllamaTray) appendTrayItem("ollama")
            } else if (t === "nearby") {
                if (settingsMenu.showNearbyTray) appendTrayItem("nearby")
            } else if (t === "battery") {
                if (settingsMenu.showBatteryTray) appendTrayItem("battery")
            } else if (t === "graphics") {
                if (settingsMenu.showGraphicsTray) appendTrayItem("graphics")
            } else if (t === "winmode") {
                // Windows mode: only once the backend reports it enabled (Settings probes it)
                if (settingsMenu.winmodeEnabled && settingsMenu.showWinmodeTray) appendTrayItem("winmode")
            } else {
                if (t !== "") appendTrayItem(t)
            }
        }
    }

    // Opens the graphics settings (the WinDoesNot Graphics app, "lact gui").
    function openGraphics() {
        Quickshell.execDetached(["setsid", "-f", "lact", "gui"])   // detached: an app window must not depend on the panel object
    }

    function reorderTrayIcons(fromIndex, toIndex) {
        if (fromIndex < 0 || toIndex < 0 || fromIndex >= trayIconModel.count || toIndex >= trayIconModel.count || fromIndex === toIndex) return
        // Get currently displayed types
        var displayed = []
        for (var i = 0; i < trayIconModel.count; i++) {
            displayed.push(trayIconModel.get(i).iconType)
        }
        var moved = displayed.splice(fromIndex, 1)[0]
        displayed.splice(toIndex, 0, moved)
        // Build new trayOrder: displayed items + any hidden items at end
        var fullOrder = settingsMenu.trayOrder.split(",").map(function(s) { return s.trim() })
        var hidden = []
        for (var j = 0; j < fullOrder.length; j++) {
            var t = fullOrder[j]
            if (displayed.indexOf(t) < 0) hidden.push(t)
        }
        settingsMenu.trayOrder = displayed.concat(hidden).join(",")
        settingsMenu.saveSettings()
        rebuildTrayModel()
    }

    Connections {
        target: settingsMenu
        function onWeatherLocationChanged() { panelWindow.normalizeWeatherPlacement(); panelWindow.rebuildTaskbarModel(); panelWindow.rebuildTrayModel() }
        function onWeatherEnabledChanged() { panelWindow.rebuildTaskbarModel(); panelWindow.rebuildTrayModel() }
        function onWeatherStartAreaSlotChanged() { panelWindow.normalizeWeatherPlacement(); panelWindow.rebuildTaskbarModel() }
        function onTrayOrderChanged() { panelWindow.rebuildTrayModel() }
        function onUiLanguageChanged() { if (!settingsMenu.isLoadingSettings) desktopFilesProc.running = true }
        function onShowOllamaTrayChanged() { panelWindow.rebuildTrayModel() }
        function onShowNearbyTrayChanged() { panelWindow.rebuildTrayModel() }
        function onShowBatteryTrayChanged() { panelWindow.rebuildTrayModel() }
        function onShowGraphicsTrayChanged() { panelWindow.rebuildTrayModel() }
        function onWinmodeEnabledChanged() { panelWindow.rebuildTrayModel() }
        function onShowWinmodeTrayChanged() { panelWindow.rebuildTrayModel() }
    }

    // Workspace Toggle Button - Position depends on alignment
    Rectangle {
        id: workspaceContainer
        width: 40
        height: 40
        radius: 18
        anchors.verticalCenter: parent.verticalCenter
        // Dynamic positioning based on taskbar alignment
        x: {
            var base = panelWindow.taskbarAlignment === "left" ? taskbarRow.x + 40 + 10 : 8
            var slot4Active = settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot === 4
            return slot4Active ? base + (panelWindow.weatherSlotWidth + 8) : base
        }
        color: "transparent"
        property bool hovered: false

        Image {
            anchors.centerIn: parent
            source: "img/spaces.svg"
            width: 40
            height: 40
            sourceSize.width: 40
            sourceSize.height: 40
            fillMode: Image.PreserveAspectFit
            smooth: true
            antialiasing: true
            mipmap: true
            opacity: workspaceContainer.hovered ? 0.75 : 1.0

            layer.enabled: !settingsMenu.darkMode
            layer.effect: MultiEffect {
                colorization: 1.0
                colorizationColor: "#333333"
            }
        }

        Process {
            id: overviewProc
            command: ["bash", "-c", "qs ipc -c overview call overview toggle"]
            running: false
        }

        MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            onEntered: workspaceContainer.hovered = true
            onExited: workspaceContainer.hovered = false
            onClicked: overviewProc.running = true
        }
    }

    // Weather Start Area Slot 3 (next to overview/workspace button)
    Item {
        id: weatherSlot3Container
        width: panelWindow.weatherSlotWidth; height: 40
        visible: settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot === 3
        x: workspaceContainer.x + workspaceContainer.width + 8
        anchors.verticalCenter: parent.verticalCenter
        property bool isBeingDragged: false

        Rectangle {
            id: weatherSlot3
            anchors.fill: parent; radius: 8; color: "transparent"
            property bool hovered: false
            scale: weatherSlot3Container.isBeingDragged ? 0.9 : 1.0
            opacity: weatherSlot3Container.isBeingDragged ? 0.5 : 1.0
            Behavior on scale { NumberAnimation { duration: 100 } }
            Behavior on opacity { NumberAnimation { duration: 100 } }
            Rectangle { anchors.fill: parent; radius: 8; color: parent.hovered ? Qt.rgba(1,1,1,0.1) : "transparent"; Behavior on color { ColorAnimation { duration: 150 } } }
            Row {
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: panelWindow.weatherInnerMargin
                spacing: panelWindow.weatherInnerSpacing
                Image { width: panelWindow.weatherIconSize; height: panelWindow.weatherIconSize; source: panelWindow.weatherCode >= 0 ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay) : ""; sourceSize.width: panelWindow.weatherIconSize * 2; sourceSize.height: panelWindow.weatherIconSize * 2; fillMode: Image.PreserveAspectFit; smooth: true; antialiasing: true; mipmap: true }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: -1
                    Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? panelWindow.wmoToDesc(panelWindow.weatherCode) : Lang.get("weather.label", settingsMenu.uiLanguage); elide: Text.ElideRight; font.pixelSize: panelWindow.weatherDescFontSize; font.bold: true; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124" }
                    Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? (Math.round(panelWindow.weatherTemp) + "°") : "--°"; elide: Text.ElideRight; font.pixelSize: panelWindow.weatherTempFontSize; font.bold: true; color: settingsMenu.darkMode ? "#ffffff" : "#111111" }
                }
            }
            MouseArea {
                id: weatherSlot3Area; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                property bool dragActive: false; property point dragStartPos; property int dragThreshold: 10
                drag.target: dragActive ? weatherSlot3Container : null; drag.axis: Drag.XAxis
                onEntered: weatherSlot3.hovered = true; onExited: weatherSlot3.hovered = false
                onPressed: function(mouse) { if (mouse.button === Qt.LeftButton) { dragStartPos = Qt.point(mouse.x, mouse.y); dragActive = false; weatherSlot3Container.isBeingDragged = false; mouse.accepted = true } }
                onPositionChanged: function(mouse) { if (!dragActive && mouse.buttons === Qt.LeftButton) { if (Math.abs(mouse.x - dragStartPos.x) > dragThreshold || Math.abs(mouse.y - dragStartPos.y) > dragThreshold) { dragActive = true; weatherSlot3Container.isBeingDragged = true } } }
                onReleased: function(mouse) {
                    if (mouse.button === Qt.RightButton) { dragActive = false; quickSettingsContextMenu.openFor("weather", weatherSlot3Area); return }
                    var wasDragging = dragActive; dragActive = false; weatherSlot3Container.isBeingDragged = false
                    if (wasDragging) {
                        var cDropX = weatherSlot3Area.mapToItem(taskbarContainer, mouse.x, mouse.y).x
                        weatherSlot3Container.x = Qt.binding(function() { return workspaceContainer.x + workspaceContainer.width + 8 })
                        var ovCX3 = workspaceContainer.x + workspaceContainer.width / 2
                        var rowLeft = taskbarRow.x
                        var firstAppX_abs = taskbarRepeater.count > 0 && taskbarRepeater.itemAt(0) ? taskbarRow.x + taskbarRepeater.itemAt(0).x : taskbarRow.x + taskbarRow.width
                        if (Math.abs(cDropX - ovCX3) < workspaceContainer.width + 10) {
                            settingsMenu.weatherStartAreaSlot = cDropX < ovCX3 ? 4 : 3; settingsMenu.saveSettings()
                        } else if (cDropX >= firstAppX_abs - 10) {
                            var idx = Math.max(0, Math.round((cDropX - firstAppX_abs) / 50))
                            settingsMenu.weatherStartAreaSlot = -1; settingsMenu.weatherTaskbarIndex = Math.min(idx, panelWindow.taskbarApps.length); settingsMenu.saveSettings(); panelWindow.rebuildTaskbarModel()
                        } else if (cDropX >= rowLeft - 10) {
                            var rowDropX3 = cDropX - rowLeft
                            var ns3 = panelWindow.getStartAreaDragSlot(rowDropX3); settingsMenu.weatherStartAreaSlot = ns3; settingsMenu.saveSettings()
                        }
                    } else { panelWindow.openWeatherPopup(weatherSlot3Area) }
                }
            }
        }
    }

    // Weather Start Area Slot 4 (links vom overview/workspace button)
    Item {
        id: weatherSlot4Container
        width: panelWindow.weatherSlotWidth; height: 40
        visible: settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot === 4
        x: workspaceContainer.x - 8 - panelWindow.weatherSlotWidth
        anchors.verticalCenter: parent.verticalCenter
        property bool isBeingDragged: false

        Rectangle {
            id: weatherSlot4
            anchors.fill: parent; radius: 8; color: "transparent"
            property bool hovered: false
            scale: weatherSlot4Container.isBeingDragged ? 0.9 : 1.0
            opacity: weatherSlot4Container.isBeingDragged ? 0.5 : 1.0
            Behavior on scale { NumberAnimation { duration: 100 } }
            Behavior on opacity { NumberAnimation { duration: 100 } }
            Rectangle { anchors.fill: parent; radius: 8; color: parent.hovered ? Qt.rgba(1,1,1,0.1) : "transparent"; Behavior on color { ColorAnimation { duration: 150 } } }
            Row {
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: panelWindow.weatherInnerMargin
                spacing: panelWindow.weatherInnerSpacing
                Image { width: panelWindow.weatherIconSize; height: panelWindow.weatherIconSize; source: panelWindow.weatherCode >= 0 ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay) : ""; sourceSize.width: panelWindow.weatherIconSize * 2; sourceSize.height: panelWindow.weatherIconSize * 2; fillMode: Image.PreserveAspectFit; smooth: true; antialiasing: true; mipmap: true }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: -1
                    Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? panelWindow.wmoToDesc(panelWindow.weatherCode) : Lang.get("weather.label", settingsMenu.uiLanguage); elide: Text.ElideRight; font.pixelSize: panelWindow.weatherDescFontSize; font.bold: true; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124" }
                    Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? (Math.round(panelWindow.weatherTemp) + "°") : "--°"; elide: Text.ElideRight; font.pixelSize: panelWindow.weatherTempFontSize; font.bold: true; color: settingsMenu.darkMode ? "#ffffff" : "#111111" }
                }
            }
            MouseArea {
                id: weatherSlot4Area; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                property bool dragActive: false; property point dragStartPos; property int dragThreshold: 10
                drag.target: dragActive ? weatherSlot4Container : null; drag.axis: Drag.XAxis
                onEntered: weatherSlot4.hovered = true; onExited: weatherSlot4.hovered = false
                onPressed: function(mouse) { if (mouse.button === Qt.LeftButton) { dragStartPos = Qt.point(mouse.x, mouse.y); dragActive = false; weatherSlot4Container.isBeingDragged = false; mouse.accepted = true } }
                onPositionChanged: function(mouse) { if (!dragActive && mouse.buttons === Qt.LeftButton) { if (Math.abs(mouse.x - dragStartPos.x) > dragThreshold || Math.abs(mouse.y - dragStartPos.y) > dragThreshold) { dragActive = true; weatherSlot4Container.isBeingDragged = true } } }
                onReleased: function(mouse) {
                    if (mouse.button === Qt.RightButton) { dragActive = false; quickSettingsContextMenu.openFor("weather", weatherSlot4Area); return }
                    var wasDragging = dragActive; dragActive = false; weatherSlot4Container.isBeingDragged = false
                    if (wasDragging) {
                        var cDropX = weatherSlot4Area.mapToItem(taskbarContainer, mouse.x, mouse.y).x
                        weatherSlot4Container.x = Qt.binding(function() { return workspaceContainer.x - 8 - panelWindow.weatherSlotWidth })
                        var ovCX4 = workspaceContainer.x + workspaceContainer.width / 2
                        var rowLeft = taskbarRow.x
                        var firstAppX_abs = taskbarRepeater.count > 0 && taskbarRepeater.itemAt(0) ? taskbarRow.x + taskbarRepeater.itemAt(0).x : taskbarRow.x + taskbarRow.width
                        if (Math.abs(cDropX - ovCX4) < workspaceContainer.width + 10) {
                            settingsMenu.weatherStartAreaSlot = cDropX < ovCX4 ? 4 : 3; settingsMenu.saveSettings()
                        } else if (cDropX >= firstAppX_abs - 10) {
                            var idx = Math.max(0, Math.round((cDropX - firstAppX_abs) / 50))
                            settingsMenu.weatherStartAreaSlot = -1; settingsMenu.weatherTaskbarIndex = Math.min(idx, panelWindow.taskbarApps.length); settingsMenu.saveSettings(); panelWindow.rebuildTaskbarModel()
                        } else if (cDropX >= rowLeft - 10) {
                            var rowDropX4 = cDropX - rowLeft
                            var ns4 = panelWindow.getStartAreaDragSlot(rowDropX4); settingsMenu.weatherStartAreaSlot = ns4; settingsMenu.saveSettings()
                        }
                    } else { panelWindow.openWeatherPopup(weatherSlot4Area) }
                }
            }
        }
    }

    // System Tray Area
    Rectangle {
        id: systemTrayArea
        width: systemTrayRow.width + 16
        height: 40
        radius: 8
        anchors.right: clockContainer.left
        anchors.verticalCenter: parent.verticalCenter
        anchors.rightMargin: 8
        color: "transparent"

        property bool trayExpanded: false
        // Apps from other vendors in the system tray (our own audio tray entry is shown elsewhere). The fold-out arrow
        // only exists while there is at least one; without apps it would open nothing.
        readonly property int trayAppCount: {
            var items = SystemTray.items.values
            var n = 0
            for (var i = 0; i < items.length; i++) {
                var id = String(items[i].id).toLowerCase()
                if (id.indexOf("windoesnot.audio") < 0 && id.indexOf("easyeffects") < 0) n++
            }
            return n
        }
        onTrayAppCountChanged: if (trayAppCount === 0) trayExpanded = false

        // Right-click on the free space of the tray: same menu (icons have their own areas on top).
        MouseArea {
            anchors.fill: parent
            z: -1
            acceptedButtons: Qt.RightButton
            onClicked: {
                startMenu.visible = false
                settingsMenu.visible = false
                audioWindow.visible = false
                networkWindow.visible = false
                bluetoothWindow.visible = false
                quickSettingsContextMenu.openFor("tray", systemTrayArea)
            }
        }

        Row {
            id: systemTrayRow
            anchors.centerIn: parent
            spacing: 8

            // Expand/Collapse Button
            Rectangle {
                width: 32
                height: 32
                radius: 6
                color: trayToggleMouseArea.containsMouse ? Qt.rgba(1, 1, 1, 0.15) : "transparent"
                visible: systemTrayArea.trayAppCount > 0

                Behavior on color { ColorAnimation { duration: 150 } }

                Image {
                    anchors.centerIn: parent
                    source: "img/project/chevron-up.svg"
                    width: 16
                    height: 16
                    sourceSize.width: 16
                    sourceSize.height: 16
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    antialiasing: true
                    mipmap: true
                    rotation: systemTrayArea.trayExpanded ? 180 : 0

                    layer.enabled: !settingsMenu.darkMode
                    layer.effect: MultiEffect {
                        colorization: 1.0
                        colorizationColor: "#333333"
                    }
                }

                MouseArea {
                    id: trayToggleMouseArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: systemTrayArea.trayExpanded = !systemTrayArea.trayExpanded
                }
            }

            // Tray Icons (expandable) - Real system tray items
            Row {
                spacing: 4
                visible: systemTrayArea.trayExpanded
                opacity: systemTrayArea.trayExpanded ? 1 : 0

                Behavior on opacity { NumberAnimation { duration: 150 } }

                Repeater {
                    model: SystemTray.items
                    delegate: Rectangle {
                        id: trayItemDelegate
                        property bool isAudioTrayItem: modelData &&
                            (String(modelData.id).toLowerCase().indexOf("windoesnot.audio") >= 0 ||
                             String(modelData.id).toLowerCase().indexOf("easyeffects") >= 0)
                        visible: !isAudioTrayItem
                        width: isAudioTrayItem ? 0 : 32
                        height: 32
                        radius: 6
                        color: trayIconMouseArea.containsMouse ? Qt.rgba(1, 1, 1, 0.15) : Qt.rgba(1, 1, 1, 0.05)

                        Component.onCompleted: {
                            if (isAudioTrayItem) panelWindow.audioTrayItem = modelData
                        }
                        onIsAudioTrayItemChanged: {
                            if (isAudioTrayItem) panelWindow.audioTrayItem = modelData
                            else if (panelWindow.audioTrayItem === modelData) panelWindow.audioTrayItem = null
                        }
                        Component.onDestruction: {
                            if (panelWindow.audioTrayItem === modelData) panelWindow.audioTrayItem = null
                        }

                        Behavior on color { ColorAnimation { duration: 150 } }

                        // Icons that would vanish on the bar (near-black on dark, white on light) are lifted or lowered
                        TrayIconImage {
                            anchors.centerIn: parent
                            source: modelData.icon
                            iconSize: 20
                            darkBar: settingsMenu.darkMode
                        }

                        Timer {
                            id: trayTooltipTimer
                            interval: 500
                            running: false
                            repeat: false
                            onTriggered: {
                                unifiedTooltip.show(trayItemDelegate, modelData.tooltipTitle || modelData.title || modelData.id)
                            }
                        }

                        QsMenuAnchor {
                            id: trayMenuAnchor
                            menu: modelData.menu
                            anchor.window: panelWindow
                            anchor.edges: Edges.Top
                            anchor.gravity: Edges.Top
                            anchor.adjustment: PopupAdjustment.None
                        }

                        MouseArea {
                            id: trayIconMouseArea
                            anchors.fill: parent
                            property real lastActivate: 0
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                            onEntered: trayTooltipTimer.start()
                            onExited: {
                                trayTooltipTimer.stop()
                                unifiedTooltip.hide()
                            }
                            onClicked: function(mouse) {
                                trayTooltipTimer.stop()
                                unifiedTooltip.hide()
                                if (mouse.button === Qt.LeftButton) {
                                    // A double click sends two Activate calls. Apps like Steam toggle their window on
                                    // every Activate, so the second one hid it again: only the first counts.
                                    var now = Date.now()
                                    if (now - trayIconMouseArea.lastActivate < 700) return
                                    trayIconMouseArea.lastActivate = now
                                    // Steam's tray item (old Ayatana flavour) has no Activate method at all, so a click
                                    // never did anything; its own URL scheme opens the main window.
                                    if ((modelData.id || "").toLowerCase() === "steam")
                                        Quickshell.execDetached(["steam", "steam://open/main"])
                                    else
                                        modelData.activate()
                                } else if (mouse.button === Qt.MiddleButton) {
                                    modelData.secondaryActivate()
                                } else if (mouse.button === Qt.RightButton) {
                                    if (modelData.hasMenu && modelData.menu) {
                                        // Our own styled menu (same look as the other taskbar menus).
                                        trayMenuWindow.openFor(modelData.menu, trayItemDelegate)
                                    } else if (modelData.hasMenu) {
                                        desktopShell.closeTaskbarContextMenus()
                                        // Anchor to this icon so the menu opens directly above it.
                                        var pos = trayItemDelegate.mapToItem(panelWindow.contentItem, 0, 0)
                                        trayMenuAnchor.anchor.rect.x = pos.x
                                        trayMenuAnchor.anchor.rect.y = pos.y
                                        trayMenuAnchor.anchor.rect.width = trayItemDelegate.width
                                        trayMenuAnchor.anchor.rect.height = trayItemDelegate.height
                                        trayMenuAnchor.open()
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // Quick Settings Icons
            Row {
                id: quickSettingsIconsRow
                spacing: 4

                Repeater {
                    id: trayIconRepeater
                    model: trayIconModel

                    delegate: Item {
                        id: trayIconDelegate
                        width: model.isSeparator ? UiI.UiScale.px(10) : 32
                        height: 32
                        Component.onCompleted: if (model.iconType === "nearby") panelWindow.nearbyTrayItem = trayIconDelegate
                        Component.onDestruction: if (panelWindow.nearbyTrayItem === trayIconDelegate) panelWindow.nearbyTrayItem = null

                        property int visualIndex: index
                        property bool isBeingDragged: false

                        QsMenuAnchor {
                            id: audioMenuAnchor
                            menu: model.iconType === "audio" && panelWindow.audioTrayItem
                                  ? panelWindow.audioTrayItem.menu : null
                            anchor.window: panelWindow
                            anchor.edges: Edges.Top
                            anchor.gravity: Edges.Top
                            anchor.adjustment: PopupAdjustment.None
                        }

                        // Hover background (all icon types)
                        Rectangle {
                            anchors.fill: parent
                            radius: 8
                            color: !model.isSeparator && trayDragArea.containsMouse ? Qt.rgba(1,1,1,0.15) : "transparent"
                            Behavior on color { ColorAnimation { duration: 150 } }
                        }

                        Rectangle {
                            id: traySeparatorLine
                            visible: model.isSeparator
                            anchors.centerIn: parent
                            property real lineAlpha: trayDragArea.containsMouse ? 0.5 : 0.26
                            property color tint: settingsMenu.darkMode ? "#ffffff" : "#000000"
                            width: Math.max(1, UiI.UiScale.px(1))
                            height: UiI.UiScale.px(trayDragArea.containsMouse ? 18 : 16)
                            color: "transparent"
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: Qt.rgba(traySeparatorLine.tint.r, traySeparatorLine.tint.g, traySeparatorLine.tint.b, 0) }
                                GradientStop { position: 0.28; color: Qt.rgba(traySeparatorLine.tint.r, traySeparatorLine.tint.g, traySeparatorLine.tint.b, traySeparatorLine.lineAlpha) }
                                GradientStop { position: 0.72; color: Qt.rgba(traySeparatorLine.tint.r, traySeparatorLine.tint.g, traySeparatorLine.tint.b, traySeparatorLine.lineAlpha) }
                                GradientStop { position: 1.0; color: Qt.rgba(traySeparatorLine.tint.r, traySeparatorLine.tint.g, traySeparatorLine.tint.b, 0) }
                            }
                            Behavior on height { NumberAnimation { duration: 120 } }
                            Behavior on lineAlpha { NumberAnimation { duration: 120 } }
                        }

                        // Weather icon content
                        Image {
                            visible: model.iconType === "weather"
                            anchors.centerIn: parent
                            source: panelWindow.weatherCode >= 0
                                ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay)
                                : ""
                            width: 20; height: 20
                            sourceSize.width: 40; sourceSize.height: 40
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        Image {
                            visible: model.iconType === "controller"
                            anchors.centerIn: parent
                            source: "img/controller-symbolic.svg"
                            width: 20; height: 20
                            sourceSize.width: 40; sourceSize.height: 40
                            fillMode: Image.PreserveAspectFit
                            smooth: true; mipmap: true
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                        }

                        Image {
                            visible: model.iconType === "printer"
                            anchors.centerIn: parent
                            source: "img/printer-symbolic.svg"
                            width: 20; height: 20
                            sourceSize.width: 40; sourceSize.height: 40
                            fillMode: Image.PreserveAspectFit
                            smooth: true; mipmap: true
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                        }

                        // Windows mode icon content
                        Image {
                            visible: model.iconType === "winmode"
                            anchors.centerIn: parent
                            source: "img/windows-mode-symbolic.svg"
                            width: 22; height: 22
                            sourceSize.width: 44; sourceSize.height: 44
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        // Graphics icon content
                        Image {
                            visible: model.iconType === "graphics"
                            anchors.centerIn: parent
                            source: "img/graphics-monitor-symbolic.svg"
                            width: 18; height: 18
                            sourceSize.width: 36; sourceSize.height: 36
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        // Audio icon content
                        Image {
                            visible: model.iconType === "audio"
                            anchors.centerIn: parent
                            // The sound waves follow the volume: none when muted or at 0,
                            // then one, two and three waves (same steps as the volume overlay).
                            source: {
                                var vol = volumeOverlay.lastVolume
                                if (volumeOverlay.lastMuted || vol === 0)
                                    return "img/Win11-dark/status/symbolic/audio-volume-muted-symbolic.svg"
                                if (vol >= 0 && vol < 0.33)
                                    return "img/Win11-dark/status/symbolic/audio-volume-low-symbolic.svg"
                                if (vol >= 0 && vol < 0.66)
                                    return "img/Win11-dark/status/symbolic/audio-volume-medium-symbolic.svg"
                                return "img/Win11-dark/status/symbolic/audio-volume-high-symbolic.svg"
                            }
                            width: 18; height: 18
                            sourceSize.width: 36; sourceSize.height: 36
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        // Bluetooth icon content
                        Image {
                            visible: model.iconType === "bluetooth"
                            anchors.centerIn: parent
                            source: "img/Win11-dark/status/symbolic/_blueberry-tray-active-symbolic.svg"
                            width: 18; height: 18
                            sourceSize.width: 36; sourceSize.height: 36
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        // Battery icon content
                        BatteryTrayIcon {
                            visible: model.iconType === "battery"
                            anchors.centerIn: parent
                            width: 22; height: 18
                            available: UPower.displayDevice.ready && UPower.displayDevice.isPresent
                            percentage: UPower.displayDevice.percentage * 100
                            pluggedIn: !UPower.onBattery
                            darkMode: settingsMenu.darkMode
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        // Ollama icon content
                        Image {
                            visible: model.iconType === "ollama"
                            anchors.centerIn: parent
                            source: "img/simple-icons--ollama.svg"
                            width: 20; height: 20
                            sourceSize.width: 40; sourceSize.height: 40
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        // Docker icon content
                        Image {
                            visible: model.iconType === "docker"
                            anchors.centerIn: parent
                            source: "img/Win11-dark/places/24/folder-docker.svg"
                            width: 22; height: 22
                            sourceSize.width: 44; sourceSize.height: 44
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            // the icon is light grey; on the light taskbar it needs a dark tint. It is a filled shape, so a lighter
                            // tint and a smaller size keep it as light as the line icons next to it.
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#5a5a5a" }
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        Item {
                            visible: model.iconType === "nearby"
                            anchors.centerIn: parent; width: 20; height: 20
                            Image {
                                anchors.fill: parent
                                source: "img/Win11-dark/actions/symbolic/document-send-symbolic.svg"
                                // Same colour as the other tray icons (receiving is shown by the green dot)
                                opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                                layer.enabled: !settingsMenu.darkMode
                                layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                            }
                            Rectangle {
                                visible: nearbyService.state.receiving
                                anchors.right: parent.right; anchors.bottom: parent.bottom
                                width: 6; height: 6; radius: 3; color: "#4caf50"
                            }
                        }

                        // Network icon content
                        Image {
                            visible: model.iconType === "network"
                            anchors.centerIn: parent
                            source: {
                                if (networkWindow.connectionType === "wifi")
                                    return "img/Win11-dark/status/symbolic/network-wireless-connected-symbolic.svg"
                                else if (networkWindow.connectionType === "ethernet")
                                    return "img/Win11-dark/status/symbolic/network-wired-symbolic.svg"
                                else
                                    return "img/Win11-dark/status/symbolic/network-offline-symbolic.svg"
                            }
                            width: 18; height: 18
                            sourceSize.width: 36; sourceSize.height: 36
                            fillMode: Image.PreserveAspectFit
                            smooth: true; antialiasing: true; mipmap: true
                            opacity: trayDragArea.containsMouse ? 0.7 : 1.0
                            layer.enabled: !settingsMenu.darkMode
                            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                            Behavior on opacity { NumberAnimation { duration: 150 } }
                        }

                        scale: trayIconDelegate.isBeingDragged ? 0.9 : 1.0
                        opacity: trayIconDelegate.isBeingDragged ? 0.5 : 1.0
                        Behavior on scale { NumberAnimation { duration: 100 } }
                        Behavior on opacity { NumberAnimation { duration: 100 } }

                        MouseArea {
                            id: trayDragArea

                            // Graphics: a single click is held back for the
                            // double-click interval so a double-click can open
                            // LACT instead of toggling the popup twice.
                            property bool graphicsDoubleClicked: false
                            Timer {
                                id: graphicsClickTimer
                                interval: Qt.styleHints.mouseDoubleClickInterval
                                onTriggered: {
                                    audioWindow.visible = false
                                    bluetoothWindow.visible = false
                                    networkWindow.visible = false
                                    nearbyWindow.visible = false
                                    calendarWindow.visible = false
                                    batteryWindow.visible = false
                                    graphicsWindow.visible = !graphicsWindow.visible
                                }
                            }
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: model.isSeparator ? Qt.ArrowCursor : Qt.PointingHandCursor
                            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton

                            property bool dragActive: false
                            property point dragStartPos
                            property int dragThreshold: 10

                            onEntered: {
                                if (model.isSeparator) return
                                var tipText = ""
                                if (model.iconType === "weather") tipText = (panelWindow.weatherCode >= 0 ? Math.round(panelWindow.weatherTemp) : "--") + "°C · " + panelWindow.wmoToDesc(panelWindow.weatherCode)
                                else if (model.iconType === "audio") tipText = "Audio"
                                else if (model.iconType === "bluetooth") tipText = "Bluetooth"
                else if (model.iconType === "network") tipText = Lang.get("shell.network", settingsMenu.uiLanguage)
                                else if (model.iconType === "battery") tipText = Lang.get("power.battery", settingsMenu.uiLanguage)
                                    + (UPower.displayDevice.ready && UPower.displayDevice.isPresent ? " · " + Math.round(UPower.displayDevice.percentage * 100) + "%" : "")
                                    + (!UPower.onBattery ? (settingsMenu.uiLanguage === "de" ? " · Netzbetrieb" : " · Plugged in") : "")
                                else if (model.iconType === "nearby") tipText = Lang.get("nearby.title", settingsMenu.uiLanguage)
                                    + " · " + Lang.get(nearbyService.state.receiving ? "nearby.receivingOn" : "nearby.receivingOff", settingsMenu.uiLanguage)
                                else if (model.iconType === "ollama") tipText = "Ollama"
                                else if (model.iconType === "docker") tipText = "Docker"
                                else if (model.iconType === "graphics") tipText = Lang.get("graphics.title", settingsMenu.uiLanguage) + " · " + Lang.get("graphics.hint", settingsMenu.uiLanguage)
                                else if (model.iconType === "winmode") tipText = Lang.get("winmode.panel.tooltip", settingsMenu.uiLanguage)
                                else if (model.iconType === "controller") tipText = Lang.get("controller.tooltip", settingsMenu.uiLanguage)
                                else if (model.iconType === "printer") tipText = Lang.get("printer.tooltip", settingsMenu.uiLanguage) + " · "
                                    + (panelWindow.printerJobCount === 1 ? Lang.get("printer.oneJob", settingsMenu.uiLanguage)
                                        : Lang.get("printer.jobs", settingsMenu.uiLanguage).replace("%1", panelWindow.printerJobCount))
                                if (tipText.length > 0) unifiedTooltip.show(trayIconDelegate, tipText)
                            }
                            onExited: {
                                unifiedTooltip.hide()
                                // Keep the mouse grab's drag state when the narrow separator is pulled sideways.
                                if (!pressed) {
                                    dragActive = false
                                    trayIconDelegate.isBeingDragged = false
                                }
                            }

                            onPressed: function(mouse) {
                                dragStartPos = Qt.point(mouse.x, mouse.y)
                                dragActive = false
                                trayIconDelegate.isBeingDragged = false
                            }

                            onPositionChanged: function(mouse) {
                                if (!dragActive && mouse.buttons === Qt.LeftButton) {
                                    var dx = Math.abs(mouse.x - dragStartPos.x)
                                    var dy = Math.abs(mouse.y - dragStartPos.y)
                                    if (dx > dragThreshold || dy > dragThreshold) {
                                        dragActive = true
                                        trayIconDelegate.isBeingDragged = true
                                    }
                                }
                            }

                            onDoubleClicked: function(mouse) {
                                if (model.isSeparator) return
                                if (model.iconType === "graphics") {
                                    unifiedTooltip.hide()
                                    graphicsClickTimer.stop()
                                    trayDragArea.graphicsDoubleClicked = true
                                    graphicsWindow.visible = false
                                    panelWindow.openGraphics()
                                }
                            }

                            onReleased: function(mouse) {
                                if (dragActive) {
                                    var dropX = trayDragArea.mapToItem(quickSettingsIconsRow, mouse.x, mouse.y).x
                                    var targetIndex = trayIconModel.count - 1
                                    for (var i = 0; i < trayIconModel.count; i++) {
                                        var target = trayIconRepeater.itemAt(i)
                                        if (target && dropX < target.x + target.width / 2) { targetIndex = i; break }
                                    }
                                    if (targetIndex !== visualIndex) {
                                        panelWindow.reorderTrayIcons(visualIndex, targetIndex)
                                    }
                                } else {
                                    unifiedTooltip.hide()
                                    if (mouse.button === Qt.RightButton) {
                                        startMenu.visible = false
                                        settingsMenu.visible = false
                                        audioWindow.visible = false
                                        networkWindow.visible = false
                                        bluetoothWindow.visible = false
                                        // Audio too uses the shared context menu now (entry: open the audio app)
                                        quickSettingsContextMenu.openFor(model.iconType, trayIconDelegate)
                                        dragActive = false
                                        trayIconDelegate.isBeingDragged = false
                                        return
                                    }
                                    if (model.isSeparator) return
                                    startMenu.visible = false
                                    settingsMenu.visible = false
                                    if (model.iconType !== "controller") controllerWindow.visible = false
                                    if (model.iconType !== "printer") printerWindow.visible = false
                                    if (model.iconType === "printer") {
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        graphicsWindow.visible = false
                                        printerWindow.visible = !printerWindow.visible
                                    } else if (model.iconType === "controller") {
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        graphicsWindow.visible = false
                                        controllerWindow.visible = !controllerWindow.visible
                                    } else if (model.iconType === "weather") {
                                        panelWindow.openWeatherPopup(trayIconDelegate)
                                    } else if (model.iconType === "audio") {
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        audioWindow.visible = !audioWindow.visible
                                    } else if (model.iconType === "bluetooth") {
                                        audioWindow.visible = false
                                        networkWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        bluetoothWindow.visible = !bluetoothWindow.visible
                                    } else if (model.iconType === "network") {
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        networkWindow.visible = !networkWindow.visible
                                    } else if (model.iconType === "winmode") {
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        batteryWindow.visible = false
                                        graphicsWindow.visible = false
                                        winmodeWindow.visible = !winmodeWindow.visible
                                    } else if (model.iconType === "battery") {
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        if (batteryWindow.visible) batteryWindow.visible = false
                                        else batteryWindow.openBattery()
                                    } else if (model.iconType === "nearby") {
                                        if (nearbyWindow.visible) nearbyWindow.visible = false
                                        else desktopShell.openNearby()
                                    } else if (model.iconType === "ollama") {
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        dockerWindow.visible = false
                                        ollamaWindow.visible = !ollamaWindow.visible
                                    } else if (model.iconType === "graphics") {
                                        // Single click: live readings popup. Double-click and the
                                        // popup's button open LACT; right-click has "Open Graphics".
                                        if (trayDragArea.graphicsDoubleClicked) trayDragArea.graphicsDoubleClicked = false
                                        else graphicsClickTimer.restart()
                                    } else if (model.iconType === "docker") {
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        ollamaWindow.visible = false
                                        dockerWindow.visible = !dockerWindow.visible
                                    }
                                }
                                dragActive = false
                                trayIconDelegate.isBeingDragged = false
                            }

                            onWheel: function(wheel) {
                                if (model.isSeparator) return
                                if (model.iconType === "audio") {
                                    var delta = wheel.angleDelta.y / 120
                                    var changeCmd = delta > 0 ? "5%+" : "5%-"
                                    Qt.createQmlObject(
                                        'import Quickshell.Io; Process { ' +
                                        'command: ["windoesnot-bounded", "8", "bash", "-c", "wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ ' + changeCmd + '"]; ' +
                                        'running: true }',
                                        trayIconDelegate
                                    )
                                    if (!audioWindow.visible) volumeOverlay.showOverlay()
                                }
                            }
                        }
                    }
                }
            }
        }

        Behavior on width { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    Rectangle {
        id: clockContainer
        width: clock.width + 16
        height: 40
        radius: 8
        anchors.right: showDesktopButton.left
        anchors.verticalCenter: parent.verticalCenter
        anchors.rightMargin: 8
        color: clockMouseArea.containsMouse ? Qt.rgba(1, 1, 1, 0.1) : "transparent"

        Behavior on color { ColorAnimation { duration: 150 } }

        Text {
            id: clock
            color: settingsMenu.darkMode ? "#ffffff" : "#000000"
            font.pixelSize: UiI.UiScale.px(14)
            anchors.centerIn: parent
            horizontalAlignment: Text.AlignRight
            text: "00:00\n01.01.1970"
            lineHeight: 0.9

            Process {
                id: dateProc
                command: ["date", "+%H:%M\n%d.%m.%Y"]
                running: true
                stdout: StdioCollector { onStreamFinished: clock.text = this.text.trim() }
            }

            Timer {
                interval: 60000
                running: true
                repeat: true
                onTriggered: dateProc.running = true
            }
        }

        MouseArea {
            id: clockMouseArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onClicked: function(mouse) {
                if (mouse.button === Qt.RightButton) {
                    calendarWindow.visible = false
                    quickSettingsContextMenu.openFor("clock", clockMouseArea)
                    return
                }
                startMenu.visible = false
                settingsMenu.visible = false
                audioWindow.visible = false
                bluetoothWindow.visible = false
                networkWindow.visible = false
                nearbyWindow.visible = false
                calendarWindow.visible = !calendarWindow.visible
            }
        }
    }

    // Show Desktop Button (Trenner) - ganz rechts
    Rectangle {
        id: showDesktopButton
        width: 3
        height: 40
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.rightMargin: 5
        color: settingsMenu.darkMode
            ? (showDesktopMouseArea.containsMouse ? Qt.rgba(1, 1, 1, 0.4) : Qt.rgba(1, 1, 1, 0.2))
            : (showDesktopMouseArea.containsMouse ? Qt.rgba(0, 0, 0, 0.4) : Qt.rgba(0, 0, 0, 0.2))

        Behavior on color { ColorAnimation { duration: 150 } }

        MouseArea {
            id: showDesktopMouseArea
            anchors.fill: parent
            anchors.leftMargin: -5
            anchors.rightMargin: -5
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                Qt.createQmlObject(
                    'import Quickshell.Io; Process { command: ["bash", "-c", "~/.config/hypr/hide_windows.sh"]; running: true }',
                    showDesktopButton
                )
            }
        }
    }

    // Taskbar Drop Area
    DropArea {
        id: taskbarDropArea
        anchors.fill: parent

        property bool isHovered: false
        property bool nearbyHoverOpened: false

        // True when the pointer of a file drag is over the file-sharing tray icon.
        function overNearbyIcon(x, y) {
            var icon = panelWindow.nearbyTrayItem
            if (!icon) return false
            var spot = icon.mapFromItem(taskbarDropArea, x, y)
            return spot.x >= 0 && spot.x <= icon.width && spot.y >= 0 && spot.y <= icon.height
        }

        onEntered: {
            isHovered = true
        }

        // Dragging files over the icon opens the panel, so they can be dropped on its drop zone.
        onPositionChanged: function(drag) {
            if (drag.hasUrls && !nearbyHoverOpened && overNearbyIcon(drag.x, drag.y)) {
                nearbyHoverOpened = true
                desktopShell.openNearby()
            }
        }

        onExited: {
            isHovered = false
            nearbyHoverOpened = false
        }

        // A drop on the icon itself opens the panel after the release, so that the release
        // on the taskbar does not count as a click outside and close it again.
        Timer {
            id: nearbyOpenAfterDrop
            interval: 250
            onTriggered: if (!nearbyWindow.visible) desktopShell.openNearby()
        }

        onDropped: function(drop) {
            // Files dropped on the file-sharing tray icon are selected there and the panel opens.
            if (drop.hasUrls && overNearbyIcon(drop.x, drop.y)) {
                nearbyService.command({action:"select", files: drop.urls.map(url => url.toString())})
                nearbyOpenAfterDrop.restart()
                isHovered = false
                nearbyHoverOpened = false
                return
            }
            if (drop.hasText) {
                var data = drop.text.split("|")
                if (data.length >= 3) {
                    var appName = data[0]
                    var appCmd = data[1]
                    var appIcon = data[2]
                    var isCustomIcon = data.length > 3 ? data[3] === "true" : false
                    panelWindow.addToTaskbar(appName, appCmd, appIcon, isCustomIcon)
                }
            }
            isHovered = false
        }

        // Visuelles Feedback wenn über Taskbar gedraggt wird
        Rectangle {
            anchors.fill: parent
            color: Qt.rgba(1, 1, 1, 0.05)
            visible: parent.isHovered
            radius: 0

            Behavior on opacity { NumberAnimation { duration: 150 } }
        }
    }

    Item {
        id: taskbarContainer
        anchors.fill: parent

        Row {
            id: taskbarRow
            x: {
                if (panelWindow.taskbarAlignment === "left") {
                    // Left-aligned: start from the left (workspace toggle will be after start button)
                    return 10
                } else {
                    // Centered, but on a narrow screen it moves left so that it keeps a gap to the tray
                    var centered = (parent.width - width) / 2
                    var limit = systemTrayArea.x - 16 - width
                    return Math.max(10, Math.min(centered, limit))
                }
            }
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10

            // Weather Start Area Slot 0 (before start button)
            Item {
                id: weatherSlot0Container
                width: panelWindow.weatherSlotWidth; height: 40
                visible: settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot === 0
                property bool isBeingDragged: false
                z: isBeingDragged ? 100 : 0

                Rectangle {
                    id: weatherSlot0
                    width: parent.width; height: parent.height; x: 0; y: 0; radius: 8; color: "transparent"
                    property bool hovered: false
                    scale: weatherSlot0Container.isBeingDragged ? 0.9 : 1.0
                    opacity: weatherSlot0Container.isBeingDragged ? 0.5 : 1.0
                    Behavior on scale { NumberAnimation { duration: 100 } }
                    Behavior on opacity { NumberAnimation { duration: 100 } }
                    Rectangle { anchors.fill: parent; radius: 8; color: parent.hovered ? Qt.rgba(1,1,1,0.1) : "transparent"; Behavior on color { ColorAnimation { duration: 150 } } }
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.leftMargin: panelWindow.weatherInnerMargin
                        spacing: panelWindow.weatherInnerSpacing
                        Image { width: panelWindow.weatherIconSize; height: panelWindow.weatherIconSize; source: panelWindow.weatherCode >= 0 ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay) : ""; sourceSize.width: panelWindow.weatherIconSize * 2; sourceSize.height: panelWindow.weatherIconSize * 2; fillMode: Image.PreserveAspectFit; smooth: true; antialiasing: true; mipmap: true }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: -1
                            Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? panelWindow.wmoToDesc(panelWindow.weatherCode) : Lang.get("weather.label", settingsMenu.uiLanguage); elide: Text.ElideRight; font.pixelSize: panelWindow.weatherDescFontSize; font.bold: true; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124" }
                            Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? (Math.round(panelWindow.weatherTemp) + "°") : "--°"; elide: Text.ElideRight; font.pixelSize: panelWindow.weatherTempFontSize; font.bold: true; color: settingsMenu.darkMode ? "#ffffff" : "#111111" }
                        }
                    }
                    MouseArea {
                        id: weatherSlot0Area; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        property bool dragActive: false; property point dragStartPos; property int dragThreshold: 10
                        drag.target: dragActive ? weatherSlot0 : null; drag.axis: Drag.XAxis
                        onEntered: weatherSlot0.hovered = true; onExited: weatherSlot0.hovered = false
                        onPressed: function(mouse) { if (mouse.button === Qt.LeftButton) { dragStartPos = Qt.point(mouse.x, mouse.y); dragActive = false; weatherSlot0Container.isBeingDragged = false; mouse.accepted = true } }
                        onPositionChanged: function(mouse) { if (!dragActive && mouse.buttons === Qt.LeftButton) { if (Math.abs(mouse.x - dragStartPos.x) > dragThreshold || Math.abs(mouse.y - dragStartPos.y) > dragThreshold) { dragActive = true; weatherSlot0Container.isBeingDragged = true } } }
                        onReleased: function(mouse) {
                    if (mouse.button === Qt.RightButton) { dragActive = false; quickSettingsContextMenu.openFor("weather", weatherSlot0Area); return }
                            var wasDragging = dragActive; dragActive = false; weatherSlot0Container.isBeingDragged = false
                            if (wasDragging) {
                                var cDrop0 = weatherSlot0Area.mapToItem(taskbarContainer, mouse.x, mouse.y).x
                                weatherSlot0.x = 0; weatherSlot0.y = 0
                                var ovCX0 = workspaceContainer.x + workspaceContainer.width / 2
                                if (Math.abs(cDrop0 - ovCX0) < workspaceContainer.width + 10) {
                                    settingsMenu.weatherStartAreaSlot = cDrop0 < ovCX0 ? 4 : 3; settingsMenu.saveSettings()
                                } else {
                                    var rowDropX = cDrop0 - taskbarRow.x
                                    var firstAppX = taskbarRepeater.count > 0 && taskbarRepeater.itemAt(0) ? taskbarRepeater.itemAt(0).x : taskbarRow.width
                                    if (rowDropX >= firstAppX - 10) {
                                        var idx = Math.max(0, Math.round((rowDropX - firstAppX) / 50))
                                        settingsMenu.weatherStartAreaSlot = -1; settingsMenu.weatherTaskbarIndex = Math.min(idx, panelWindow.taskbarApps.length); settingsMenu.saveSettings(); panelWindow.rebuildTaskbarModel()
                                    } else {
                                        var ns = panelWindow.getStartAreaDragSlot(rowDropX); if (ns !== 0) { settingsMenu.weatherStartAreaSlot = ns; settingsMenu.saveSettings() }
                                    }
                                }
                            } else { panelWindow.openWeatherPopup(weatherSlot0Area) }
                        }
                    }
                }
            }

            // Start Button
            Rectangle {
                id: startButton
                width: 40; height: 40; radius: 18
                color: "transparent"
                property bool hovered: false

                StartOrb {
                    anchors.centerIn: parent
                    style: settingsMenu.startOrbStyle
                    customSource: settingsMenu.startOrbCustomSource
                    width: 40
                    height: 40
                    layer.enabled: true
                    layer.smooth: true
                    opacity: startButton.hovered ? 0.75 : 1.0
                }

                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onEntered: startButton.hovered = true
                    onExited: startButton.hovered = false
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton) {
                            settingsMenu.visible = false
                            audioWindow.visible = false
                            bluetoothWindow.visible = false
                            networkWindow.visible = false
                            nearbyWindow.visible = false
                            calendarWindow.visible = false
                            startMenu.visible = false
                            appContextMenu.visible = false
                            // Position power menu above the start button
                            var sbPos = startButton.mapToItem(panelWindow.contentItem, 0, 0)
                            var pmW = 220, pmH = 484
                            var primaryScreen = null
                            for (var s = 0; s < Quickshell.screens.length; s++) {
                                if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) {
                                    primaryScreen = Quickshell.screens[s]; break
                                }
                            }
                            var monH = primaryScreen ? primaryScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)
                            var monW = primaryScreen ? primaryScreen.width : (panelWindow.screen ? panelWindow.screen.width : 1280)
                            var pmX = Math.max(0, Math.min(monW - pmW, Math.round(sbPos.x + startButton.width / 2 - pmW / 2)))
                            var pmY = monH - 45 - powerMenu.implicitHeight
                            var pmPosProc = Qt.createQmlObject('import Quickshell.Io; Process { }', panelWindow)
                            pmPosProc.command = ["windoesnot-bounded", "8", "windoesnot-hyprctl", "keyword", "windowrule[powermenu-config]:move", pmX + " " + pmY]
                            powerMenu.menuX = pmX; powerMenu.menuY = pmY
                            pmPosProc.exited.connect(function() { powerMenu.visible = true })
                            pmPosProc.running = true
                        } else {
                            settingsMenu.visible = false
                            audioWindow.visible = false
                            bluetoothWindow.visible = false
                            networkWindow.visible = false
                            nearbyWindow.visible = false
                            calendarWindow.visible = false
                            powerMenu.visible = false
                            startMenu.visible = !startMenu.visible
                        }
                    }
                }
            }

            // Spacer for workspace toggle when left-aligned
            Item {
                width: (panelWindow.taskbarAlignment === "left" && workspaceContainer.visible) ? 50 : 0
                height: 40
                visible: width > 0
            }

            // Weather Start Area Slot 1 (after start button / workspace spacer, before settings)
            Item {
                id: weatherSlot1Container
                width: panelWindow.weatherSlotWidth; height: 40
                visible: settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot === 1
                property bool isBeingDragged: false
                z: isBeingDragged ? 100 : 0

                Rectangle {
                    id: weatherSlot1
                    width: parent.width; height: parent.height; x: 0; y: 0; radius: 8; color: "transparent"
                    property bool hovered: false
                    scale: weatherSlot1Container.isBeingDragged ? 0.9 : 1.0
                    opacity: weatherSlot1Container.isBeingDragged ? 0.5 : 1.0
                    Behavior on scale { NumberAnimation { duration: 100 } }
                    Behavior on opacity { NumberAnimation { duration: 100 } }
                    Rectangle { anchors.fill: parent; radius: 8; color: parent.hovered ? Qt.rgba(1,1,1,0.1) : "transparent"; Behavior on color { ColorAnimation { duration: 150 } } }
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.leftMargin: panelWindow.weatherInnerMargin
                        spacing: panelWindow.weatherInnerSpacing
                        Image { width: panelWindow.weatherIconSize; height: panelWindow.weatherIconSize; source: panelWindow.weatherCode >= 0 ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay) : ""; sourceSize.width: panelWindow.weatherIconSize * 2; sourceSize.height: panelWindow.weatherIconSize * 2; fillMode: Image.PreserveAspectFit; smooth: true; antialiasing: true; mipmap: true }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: -1
                            Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? panelWindow.wmoToDesc(panelWindow.weatherCode) : Lang.get("weather.label", settingsMenu.uiLanguage); elide: Text.ElideRight; font.pixelSize: panelWindow.weatherDescFontSize; font.bold: true; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124" }
                            Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? (Math.round(panelWindow.weatherTemp) + "°") : "--°"; elide: Text.ElideRight; font.pixelSize: panelWindow.weatherTempFontSize; font.bold: true; color: settingsMenu.darkMode ? "#ffffff" : "#111111" }
                        }
                    }
                    MouseArea {
                        id: weatherSlot1Area; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        property bool dragActive: false; property point dragStartPos; property int dragThreshold: 10
                        drag.target: dragActive ? weatherSlot1 : null; drag.axis: Drag.XAxis
                        onEntered: weatherSlot1.hovered = true; onExited: weatherSlot1.hovered = false
                        onPressed: function(mouse) { if (mouse.button === Qt.LeftButton) { dragStartPos = Qt.point(mouse.x, mouse.y); dragActive = false; weatherSlot1Container.isBeingDragged = false; mouse.accepted = true } }
                        onPositionChanged: function(mouse) { if (!dragActive && mouse.buttons === Qt.LeftButton) { if (Math.abs(mouse.x - dragStartPos.x) > dragThreshold || Math.abs(mouse.y - dragStartPos.y) > dragThreshold) { dragActive = true; weatherSlot1Container.isBeingDragged = true } } }
                        onReleased: function(mouse) {
                    if (mouse.button === Qt.RightButton) { dragActive = false; quickSettingsContextMenu.openFor("weather", weatherSlot1Area); return }
                            var wasDragging = dragActive; dragActive = false; weatherSlot1Container.isBeingDragged = false
                            if (wasDragging) {
                                var cDrop1 = weatherSlot1Area.mapToItem(taskbarContainer, mouse.x, mouse.y).x
                                weatherSlot1.x = 0; weatherSlot1.y = 0
                                var ovCX1 = workspaceContainer.x + workspaceContainer.width / 2
                                if (Math.abs(cDrop1 - ovCX1) < workspaceContainer.width + 10) {
                                    settingsMenu.weatherStartAreaSlot = cDrop1 < ovCX1 ? 4 : 3; settingsMenu.saveSettings()
                                } else {
                                    var rowDropX = cDrop1 - taskbarRow.x
                                    var firstAppX = taskbarRepeater.count > 0 && taskbarRepeater.itemAt(0) ? taskbarRepeater.itemAt(0).x : taskbarRow.width
                                    if (rowDropX >= firstAppX - 10) {
                                        var idx = Math.max(0, Math.round((rowDropX - firstAppX) / 50))
                                        settingsMenu.weatherStartAreaSlot = -1; settingsMenu.weatherTaskbarIndex = Math.min(idx, panelWindow.taskbarApps.length); settingsMenu.saveSettings(); panelWindow.rebuildTaskbarModel()
                                    } else {
                                        var ns = panelWindow.getStartAreaDragSlot(rowDropX); if (ns !== 1) { settingsMenu.weatherStartAreaSlot = ns; settingsMenu.saveSettings() }
                                    }
                                }
                            } else { panelWindow.openWeatherPopup(weatherSlot1Area) }
                        }
                    }
                }
            }

            // Settings Button
            Rectangle {
                id: settingsButton
                width: 40; height: 40; radius: 18
                color: "transparent"
                property bool hovered: false
                visible: settingsMenu.showSettingsButton

                Image {
                    anchors.centerIn: parent
                    source: "img/settings.svg"
                    width: 32
                    height: 32
                    sourceSize.width: 32
                    sourceSize.height: 32
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    antialiasing: true
                    mipmap: true
                    layer.enabled: true
                    layer.smooth: true
                    opacity: settingsButton.hovered ? 0.75 : 1.0
                }

                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onEntered: settingsButton.hovered = true
                    onExited: settingsButton.hovered = false
                    onClicked: {
                        startMenu.visible = false
                        audioWindow.visible = false
                        bluetoothWindow.visible = false
                        networkWindow.visible = false
                        nearbyWindow.visible = false
                        calendarWindow.visible = false
                        settingsMenu.visible = !settingsMenu.visible
                    }
                }
            }

            // Weather Start Area Slot 2 (after settings button, before search)
            Item {
                id: weatherSlot2Container
                width: panelWindow.weatherSlotWidth; height: 40
                visible: settingsMenu.weatherEnabled && settingsMenu.weatherLocation === "taskbar" && settingsMenu.weatherStartAreaSlot === 2
                property bool isBeingDragged: false
                z: isBeingDragged ? 100 : 0

                Rectangle {
                    id: weatherSlot2
                    width: parent.width; height: parent.height; x: 0; y: 0; radius: 8; color: "transparent"
                    property bool hovered: false
                    scale: weatherSlot2Container.isBeingDragged ? 0.9 : 1.0
                    opacity: weatherSlot2Container.isBeingDragged ? 0.5 : 1.0
                    Behavior on scale { NumberAnimation { duration: 100 } }
                    Behavior on opacity { NumberAnimation { duration: 100 } }
                    Rectangle { anchors.fill: parent; radius: 8; color: parent.hovered ? Qt.rgba(1,1,1,0.1) : "transparent"; Behavior on color { ColorAnimation { duration: 150 } } }
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.leftMargin: panelWindow.weatherInnerMargin
                        spacing: panelWindow.weatherInnerSpacing
                        Image { width: panelWindow.weatherIconSize; height: panelWindow.weatherIconSize; source: panelWindow.weatherCode >= 0 ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay) : ""; sourceSize.width: panelWindow.weatherIconSize * 2; sourceSize.height: panelWindow.weatherIconSize * 2; fillMode: Image.PreserveAspectFit; smooth: true; antialiasing: true; mipmap: true }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: -1
                            Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? panelWindow.wmoToDesc(panelWindow.weatherCode) : Lang.get("weather.label", settingsMenu.uiLanguage); elide: Text.ElideRight; font.pixelSize: panelWindow.weatherDescFontSize; font.bold: true; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124" }
                            Text { width: panelWindow.weatherTextWidth; text: panelWindow.weatherCode >= 0 ? (Math.round(panelWindow.weatherTemp) + "°") : "--°"; elide: Text.ElideRight; font.pixelSize: panelWindow.weatherTempFontSize; font.bold: true; color: settingsMenu.darkMode ? "#ffffff" : "#111111" }
                        }
                    }
                    MouseArea {
                        id: weatherSlot2Area; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        property bool dragActive: false; property point dragStartPos; property int dragThreshold: 10
                        drag.target: dragActive ? weatherSlot2 : null; drag.axis: Drag.XAxis
                        onEntered: weatherSlot2.hovered = true; onExited: weatherSlot2.hovered = false
                        onPressed: function(mouse) { if (mouse.button === Qt.LeftButton) { dragStartPos = Qt.point(mouse.x, mouse.y); dragActive = false; weatherSlot2Container.isBeingDragged = false; mouse.accepted = true } }
                        onPositionChanged: function(mouse) { if (!dragActive && mouse.buttons === Qt.LeftButton) { if (Math.abs(mouse.x - dragStartPos.x) > dragThreshold || Math.abs(mouse.y - dragStartPos.y) > dragThreshold) { dragActive = true; weatherSlot2Container.isBeingDragged = true } } }
                        onReleased: function(mouse) {
                    if (mouse.button === Qt.RightButton) { dragActive = false; quickSettingsContextMenu.openFor("weather", weatherSlot2Area); return }
                            var wasDragging = dragActive; dragActive = false; weatherSlot2Container.isBeingDragged = false
                            if (wasDragging) {
                                var cDrop2 = weatherSlot2Area.mapToItem(taskbarContainer, mouse.x, mouse.y).x
                                weatherSlot2.x = 0; weatherSlot2.y = 0
                                var ovCX2 = workspaceContainer.x + workspaceContainer.width / 2
                                if (Math.abs(cDrop2 - ovCX2) < workspaceContainer.width + 10) {
                                    settingsMenu.weatherStartAreaSlot = cDrop2 < ovCX2 ? 4 : 3; settingsMenu.saveSettings()
                                } else {
                                    var rowDropX = cDrop2 - taskbarRow.x
                                    var firstAppX = taskbarRepeater.count > 0 && taskbarRepeater.itemAt(0) ? taskbarRepeater.itemAt(0).x : taskbarRow.width
                                    if (rowDropX >= firstAppX - 10) {
                                        var idx = Math.max(0, Math.round((rowDropX - firstAppX) / 50))
                                        settingsMenu.weatherStartAreaSlot = -1; settingsMenu.weatherTaskbarIndex = Math.min(idx, panelWindow.taskbarApps.length); settingsMenu.saveSettings(); panelWindow.rebuildTaskbarModel()
                                    } else {
                                        var ns = panelWindow.getStartAreaDragSlot(rowDropX); if (ns !== 2) { settingsMenu.weatherStartAreaSlot = ns; settingsMenu.saveSettings() }
                                    }
                                }
                            } else { panelWindow.openWeatherPopup(weatherSlot2Area) }
                        }
                    }
                }
            }

            // Search Button
            Rectangle {
                id: searchTaskbarButton
                width: 40; height: 40; radius: 18
                color: "transparent"
                property bool hovered: false
                visible: settingsMenu.showSearchButton

                Image {
                    anchors.centerIn: parent
                    source: "img/search.svg"
                    width: 28; height: 28
                    sourceSize.width: 28; sourceSize.height: 28
                    fillMode: Image.PreserveAspectFit
                    smooth: true; antialiasing: true; mipmap: true
                    layer.enabled: !settingsMenu.darkMode; layer.smooth: true
                    layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                    opacity: searchTaskbarButton.hovered ? 0.75 : 1.0
                }

                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onEntered: searchTaskbarButton.hovered = true
                    onExited:  searchTaskbarButton.hovered = false
                    onClicked: {
                        startMenu.visible = false
                        settingsMenu.visible = false
                        powerMenu.visible = false
                        powerSubMenu.visible = false
                        searchWindow.openSearch()
                    }
                }
            }

            // Store Button: opens the WinDoesNot Store or brings its window back
            Rectangle {
                id: storeTaskbarButton
                width: 40; height: 40; radius: 18
                color: "transparent"
                property bool hovered: false
                property var storeWindow: panelWindow.storeWindows.length > 0 ? panelWindow.storeWindows[0] : null
                visible: settingsMenu.showStoreButton

                Image {
                    anchors.centerIn: parent
                    source: Qt.resolvedUrl("img/scalable/system-software-install.svg")  // our own bag, not whatever the icon theme calls this name
                    width: 28; height: 28
                    sourceSize.width: 28; sourceSize.height: 28
                    fillMode: Image.PreserveAspectFit
                    smooth: true; antialiasing: true; mipmap: true
                    opacity: storeTaskbarButton.hovered ? 0.75 : 1.0
                }

                // Running indicator, as for taskbar apps
                Rectangle {
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: storeTaskbarButton.storeWindow ? 20 : 0
                    height: 3; radius: 1.5
                    visible: storeTaskbarButton.storeWindow !== null
                    color: storeTaskbarButton.storeWindow && !storeTaskbarButton.storeWindow.hidden
                        ? settingsMenu.accentColor : Qt.rgba(0.5, 0.5, 0.5, 0.6)
                    Behavior on width { NumberAnimation { duration: 150 } }
                }

                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onEntered: storeTaskbarButton.hovered = true
                    onExited:  storeTaskbarButton.hovered = false
                    onClicked: {
                        startMenu.visible = false
                        settingsMenu.visible = false
                        powerMenu.visible = false
                        powerSubMenu.visible = false
                        var win = storeTaskbarButton.storeWindow
                        var cmd = "windoesnot-store"
                        if (win && win.hidden) {
                            desktopShell.runCommand(desktopShell.restoreCommand([win]), panelWindow)
                            return
                        } else if (win && win.focused) {
                            desktopShell.runCommand(desktopShell.minimizeCommand([win]), panelWindow)
                            return
                        } else if (win) {
                            cmd = "windoesnot-hyprctl dispatch focuswindow address:" + win.address
                        }
                        Qt.createQmlObject(
                            'import Quickshell.Io; Process { command: ["bash", "-c", "' + cmd + '"]; running: true }',
                            panelWindow
                        )
                    }
                }
            }

            // Dynamische Taskbar Apps
            Repeater {
                id: taskbarRepeater
                model: taskbarAppsModel

                delegate: Item {
                    id: taskbarItemDelegate
                    width: (model.isWeather !== undefined && model.isWeather) ? panelWindow.weatherSlotWidth : ((model.isSeparator !== undefined && model.isSeparator) ? UiI.UiScale.px(16) : (model.cmd === panelWindow.internalCopilotCmd ? 46 : 40))
                    height: 40

                    property int visualIndex: index
                    property bool isBeingDragged: false

                    // Raise z-order when dragging (like weather widget)
                    z: isBeingDragged ? 100 : 0

                    Rectangle {
                        id: taskbarAppItem
                        width: parent.width
                        height: parent.height
                        x: 0
                        y: 0
                        radius: 8
                        color: "transparent"
                        property bool hovered: false
                        property bool isCustomIcon: model.customIcon !== undefined ? model.customIcon : false
                        property bool isWeatherItem: model.isWeather !== undefined ? model.isWeather : false
                        property bool isSeparatorItem: model.isSeparator !== undefined ? model.isSeparator : false
                        property bool isInternalCopilotApp: model.cmd === panelWindow.internalCopilotCmd
                        property bool isOpen: (isWeatherItem || isSeparatorItem) ? false : (isInternalCopilotApp ? (copilotWindow ? copilotWindow.visible : false) : panelWindow.isAppOpen(model.name))

                        scale: taskbarItemDelegate.isBeingDragged ? 0.9 : 1.0
                        opacity: taskbarItemDelegate.isBeingDragged ? 0.5 : 1.0

                        Behavior on scale { NumberAnimation { duration: 100 } }
                        Behavior on opacity { NumberAnimation { duration: 100 } }

                        // Drag.active enables Qt visual drag (like weather widget)
                        Drag.active: taskbarDragArea.drag.active
                        Drag.hotSpot.x: width / 2
                        Drag.hotSpot.y: height / 2

                        Rectangle {
                            anchors.fill: parent
                            radius: 8
                            color: taskbarAppItem.hovered && !taskbarAppItem.isSeparatorItem ? Qt.rgba(1, 1, 1, 0.1) : "transparent"

                            Behavior on color { ColorAnimation { duration: 150 } }
                        }

                        // Normal app icon
                        Loader {
                            active: !taskbarAppItem.isWeatherItem && !taskbarAppItem.isSeparatorItem
                            anchors.centerIn: parent
                            width: taskbarAppItem.isInternalCopilotApp ? 36 : 32
                            height: taskbarAppItem.isInternalCopilotApp ? 36 : 32
                            sourceComponent: AppIcon {
                                iconName: model.icon
                                isCustomIcon: taskbarAppItem.isCustomIcon
                                width: parent.width
                                height: parent.height
                                opacity: taskbarAppItem.hovered ? 0.75 : 1.0
                            }
                        }

                        Rectangle {
                            id: separatorLine
                            visible: taskbarAppItem.isSeparatorItem
                            anchors.centerIn: parent
                            // A hairline that fades out at both ends instead of a hard bar: it divides the taskbar
                            // without competing with the icons. Brighter and a little longer under the pointer.
                            property real lineAlpha: taskbarAppItem.hovered ? 0.5 : 0.26
                            property color tint: settingsMenu.darkMode ? "#ffffff" : "#000000"
                            width: Math.max(1, UiI.UiScale.px(1))
                            height: UiI.UiScale.px(taskbarAppItem.hovered ? 30 : 26)
                            color: "transparent"
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: Qt.rgba(separatorLine.tint.r, separatorLine.tint.g, separatorLine.tint.b, 0) }
                                GradientStop { position: 0.28; color: Qt.rgba(separatorLine.tint.r, separatorLine.tint.g, separatorLine.tint.b, separatorLine.lineAlpha) }
                                GradientStop { position: 0.72; color: Qt.rgba(separatorLine.tint.r, separatorLine.tint.g, separatorLine.tint.b, separatorLine.lineAlpha) }
                                GradientStop { position: 1.0; color: Qt.rgba(separatorLine.tint.r, separatorLine.tint.g, separatorLine.tint.b, 0) }
                            }
                            Behavior on height { NumberAnimation { duration: 120 } }
                            Behavior on lineAlpha { NumberAnimation { duration: 120 } }
                        }

                        // Weather icon with description + temperature
                        Item {
                            visible: taskbarAppItem.isWeatherItem
                            anchors.fill: parent
                            Row {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.leftMargin: panelWindow.weatherInnerMargin
                                spacing: panelWindow.weatherInnerSpacing
                                Image {
                                    width: panelWindow.weatherIconSize; height: panelWindow.weatherIconSize
                                    source: panelWindow.weatherCode >= 0
                                        ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay)
                                        : ""
                                    sourceSize.width: panelWindow.weatherIconSize * 2; sourceSize.height: panelWindow.weatherIconSize * 2
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true; antialiasing: true; mipmap: true
                                }
                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: -1
                                    Text {
                                        width: panelWindow.weatherTextWidth
                                        text: panelWindow.weatherCode >= 0 ? panelWindow.wmoToDesc(panelWindow.weatherCode) : Lang.get("weather.label", settingsMenu.uiLanguage)
                                        elide: Text.ElideRight
                                        font.pixelSize: panelWindow.weatherDescFontSize; font.bold: true
                                        color: settingsMenu.darkMode ? "#f2f2f2" : "#202124"
                                    }
                                    Text {
                                        width: panelWindow.weatherTextWidth
                                        text: panelWindow.weatherCode >= 0 ? (Math.round(panelWindow.weatherTemp) + "°") : "--°"
                                        elide: Text.ElideRight
                                        font.pixelSize: panelWindow.weatherTempFontSize; font.bold: true
                                        color: settingsMenu.darkMode ? "#ffffff" : "#111111"
                                    }
                                }
                            }
                        }

                        // Windows 11-style indicator for open apps
                        Rectangle {
                            anchors {
                                bottom: parent.bottom
                                horizontalCenter: parent.horizontalCenter
                                bottomMargin: -3
                            }
                            width: taskbarAppItem.isOpen ? 20 : 0
                            height: 3
                            radius: 1.5
                            // Accent color if any window visible, gray if all hidden
                            color: {
                                if (!taskbarAppItem.isOpen) return "transparent"
                                if (taskbarAppItem.isInternalCopilotApp) return settingsMenu.accentColor

                                var windows = panelWindow.openWindows[model.name]
                                if (!windows || windows.length === 0) return "transparent"

                                // Check if at least one window is visible (not hidden)
                                var hasVisibleWindow = false
                                for (var i = 0; i < windows.length; i++) {
                                    if (!windows[i].hidden) {
                                        hasVisibleWindow = true
                                        break
                                    }
                                }

                                return hasVisibleWindow ? settingsMenu.accentColor : Qt.rgba(0.5, 0.5, 0.5, 0.6)
                            }
                            visible: taskbarAppItem.isOpen

                            Behavior on width { NumberAnimation { duration: 150 } }
                            Behavior on color { ColorAnimation { duration: 150 } }
                        }

                        MouseArea {
                            id: taskbarDragArea
                            anchors.fill: parent
                            hoverEnabled: true
                            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                            cursorShape: taskbarAppItem.isSeparatorItem ? Qt.ArrowCursor : Qt.PointingHandCursor

                            property bool dragActive: false
                            property bool shiftClick: false
                            property bool newInstanceStarted: false
                            property point dragStartPos
                            property int dragThreshold: 10  // Wie beim Startmenü-Drag

                            // Enable visual dragging when active
                            drag.target: dragActive ? taskbarAppItem : null
                            drag.axis: Drag.XAxis

                            onEntered: {
                                taskbarAppItem.hovered = true
                                if (taskbarAppItem.isSeparatorItem) return
                                if (taskbarAppItem.isInternalCopilotApp) {
                                    taskbarPreview.iconHovering = false
                                    taskbarPreview.cancelShow()
                                    taskbarPreview.startHide()
                                    return
                                }
                                var wins = panelWindow.openWindows[model.name] || []
                                var showPreview = wins.length > 1 ||
                                    (settingsMenu.windowMode === "floating" && wins.length === 1)
                                if (showPreview) {
                                    taskbarPreview.iconHovering = true
                                    taskbarPreview.cancelHide()
                                    // Skip re-capture if already showing this app — avoids black flash
                                    if (taskbarPreview.visible && taskbarPreview.appName === model.name) {
                                        // nothing — keep existing preview as-is
                                    } else {
                                    var itemPos = taskbarDragArea.mapToItem(panelWindow.contentItem, 0, 0)
                                    var iconCenterX = Math.round(itemPos.x + taskbarDragArea.width / 2)
                                    var pScreen = null
                                    for (var s = 0; s < Quickshell.screens.length; s++) {
                                        if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) {
                                            pScreen = Quickshell.screens[s]; break
                                        }
                                    }
                                    var monW = pScreen ? pScreen.width  : (panelWindow.screen ? panelWindow.screen.width : 1280)
                                    var monH = pScreen ? pScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)
                                    taskbarPreview.prepareFor(model.name, wins, iconCenterX, monW, monH, model.icon, model.customIcon)
                                    }
                                } else {
                                    taskbarPreview.iconHovering = false
                                    taskbarPreview.cancelShow()
                                    taskbarPreview.startHide()
                                }
                            }
                            onExited: {
                                taskbarAppItem.hovered = false
                                taskbarPreview.iconHovering = false
                                taskbarPreview.cancelShow()
                                // No startHide() here — iconLeaveTimer in TaskbarPreview
                                // handles the bounce guard for Hyprland surface-map events
                            }

                            onPressed: function(mouse) {
                                if (mouse.button === Qt.LeftButton) {
                                    dragStartPos = Qt.point(mouse.x, mouse.y)
                                    // Some Wayland compositors expose the active modifier mask
                                    // differently on panel surfaces. Any modifier is an explicit
                                    // "new instance" gesture; Shift remains the documented one.
                                    shiftClick = mouse.modifiers !== Qt.NoModifier
                                    newInstanceStarted = false
                                    if (shiftClick && !taskbarAppItem.isSeparatorItem && !taskbarAppItem.isWeatherItem
                                            && !taskbarAppItem.isInternalCopilotApp && model.cmd !== "") {
                                        var shiftInstanceProc = Qt.createQmlObject('import Quickshell.Io; Process { }', panelWindow)
                                        shiftInstanceProc.command = ["windoesnot-open-app", "--new", "--cmd", String(model.cmd), "--name", String(model.name || "")]
                                        shiftInstanceProc.running = true
                                        newInstanceStarted = true
                                    }
                                    dragActive = false
                                    taskbarItemDelegate.isBeingDragged = false
                                    mouse.accepted = true
                                }
                            }

                            onPositionChanged: function(mouse) {
                                if (!dragActive && mouse.buttons === Qt.LeftButton) {
                                    // Check if moved beyond threshold
                                    var dx = Math.abs(mouse.x - dragStartPos.x)
                                    var dy = Math.abs(mouse.y - dragStartPos.y)
                                    if (dx > dragThreshold || dy > dragThreshold) {
                                        dragActive = true
                                        taskbarItemDelegate.isBeingDragged = true
                                        // Close preview to unblock mouse
                                        taskbarPreview.iconHovering = false
                                        taskbarPreview.cancelShow()
                                        taskbarPreview.startHide()
                                    }
                                } else if (dragActive) {
                                    taskbarItemDelegate.isBeingDragged = true
                                }
                            }

                            onReleased: function(mouse) {
                                var wasDragging = dragActive

                                // Shift+left-click has already launched on press. Do not
                                // let its release fall through to the normal toggle action.
                                if (newInstanceStarted) {
                                    newInstanceStarted = false
                                    shiftClick = false
                                    dragActive = false
                                    taskbarItemDelegate.isBeingDragged = false
                                    return
                                }

                                if (wasDragging) {
                                    // Calculate drop position in taskbar
                                    var dropX = taskbarDragArea.mapToItem(taskbarRow, mouse.x, mouse.y).x

                                    // Check if weather item dragged to start area or overview area
                                    if (taskbarAppItem.isWeatherItem) {
                                        // Check overview area (slot 3) using taskbarContainer coords
                                        var cDropX = taskbarDragArea.mapToItem(taskbarContainer, mouse.x, mouse.y).x
                                        var ovCenterX = workspaceContainer.x + workspaceContainer.width / 2
                                        if (Math.abs(cDropX - ovCenterX) < workspaceContainer.width + 10) {
                                            settingsMenu.weatherStartAreaSlot = cDropX < ovCenterX ? 4 : 3
                                            settingsMenu.saveSettings()
                                            panelWindow.rebuildTaskbarModel()
                                            taskbarItemDelegate.isBeingDragged = false
                                            dragActive = false
                                            return
                                        }
                                        // Check start area (slots 0-2) in taskbarRow coords
                                        var firstAppX = taskbarRepeater.count > 0 && taskbarRepeater.itemAt(0) ? taskbarRepeater.itemAt(0).x : -1
                                        if (firstAppX > 0 && dropX < firstAppX - 10) {
                                            settingsMenu.weatherStartAreaSlot = panelWindow.getStartAreaDragSlot(dropX)
                                            settingsMenu.saveSettings()
                                            panelWindow.rebuildTaskbarModel()
                                            taskbarItemDelegate.isBeingDragged = false
                                            dragActive = false
                                            return
                                        }
                                    }

                                    // Find insertion point: check each item boundary
                                    var targetIndex = 0

                                    for (var i = 0; i < taskbarRepeater.count; i++) {
                                        var item = taskbarRepeater.itemAt(i)
                                        if (!item) continue

                                        var itemMid = item.x + item.width / 2

                                        // If drop left of midpoint, insert here
                                        // Otherwise, try next position
                                        if (dropX <= itemMid) {
                                            targetIndex = i
                                            break
                                        } else {
                                            targetIndex = i + 1
                                        }
                                    }

                                    // Adjust when moving right (array shrinks before reinsertion)
                                    if (targetIndex > visualIndex) {
                                        targetIndex--
                                    }

                                    // Clamp
                                    if (targetIndex < 0) targetIndex = 0
                                    var maxIndex = taskbarRepeater.count - 1
                                    if (targetIndex > maxIndex) targetIndex = maxIndex

                                    if (targetIndex !== visualIndex) {
                                        console.log("Taskbar drag from", visualIndex, "to", targetIndex, "(repeater indices)")
                                        // Note: reorderTaskbarApps expects indices that include weather widget
                                        // visualIndex and targetIndex are already from taskbarRepeater which includes weather
                                        panelWindow.reorderTaskbarApps(visualIndex, targetIndex)
                                    }

                                    // Cleanup after drag
                                    dragActive = false
                                    taskbarItemDelegate.isBeingDragged = false
                                    taskbarAppItem.x = 0
                                    taskbarAppItem.y = 0
                                } else {
                                    // Not dragging - just click
                                    dragActive = false
                                    taskbarItemDelegate.isBeingDragged = false
                                    // Normal click (released before hold delay or without movement)
                                    if ((mouse.button === Qt.MiddleButton || (mouse.button === Qt.LeftButton && shiftClick))
                                            && !taskbarAppItem.isSeparatorItem && !taskbarAppItem.isWeatherItem && !taskbarAppItem.isInternalCopilotApp && model.cmd !== "") {
                                        var newInstanceProc = Qt.createQmlObject('import Quickshell.Io; Process { }', panelWindow)
                                        newInstanceProc.command = ["windoesnot-open-app", "--new", "--cmd", String(model.cmd), "--name", String(model.name || "")]
                                        newInstanceProc.running = true
                                    } else if (mouse.button === Qt.RightButton && (taskbarAppItem.isSeparatorItem || (!taskbarAppItem.isWeatherItem && !taskbarAppItem.isInternalCopilotApp))) {
                                        // Right click: open context menu
                                        desktopShell.closeTaskbarContextMenus()
                                        startMenu.visible = false
                                        settingsMenu.visible = false
                                        audioWindow.visible = false
                                        bluetoothWindow.visible = false
                                        networkWindow.visible = false
                                        nearbyWindow.visible = false
                                        calendarWindow.visible = false
                                        powerMenu.visible = false
                                        // Set context data
                                        appContextMenu.ctxAppName = model.name
                                        appContextMenu.ctxIsSeparator = taskbarAppItem.isSeparatorItem
                                        appContextMenu.ctxModelIndex = visualIndex
                                        appContextMenu.ctxAppCmd = model.cmd
                                        appContextMenu.ctxAppPinned = model.pinned !== undefined ? model.pinned : false
                                        appContextMenu.ctxAppTemporary = model.temporary !== undefined ? model.temporary : false
                                        appContextMenu.ctxAppWindows = taskbarAppItem.isSeparatorItem ? [] : (panelWindow.openWindows[model.name] || [])
                                        // Centred above the clicked icon (placement rule, then show)
                                        appContextMenu.openAbove(taskbarDragArea)
                                    } else {
                                        // Left click: weather opens popup, others toggle/launch
                                        settingsMenu.visible = false
                                        if (taskbarAppItem.isSeparatorItem) {
                                            // A separator has no click action.
                                        } else if (taskbarAppItem.isWeatherItem) {
                                            panelWindow.openWeatherPopup(taskbarDragArea)
                                        } else if (taskbarAppItem.isInternalCopilotApp) {
                                            startMenu.visible = false
                                            settingsMenu.visible = false
                                            audioWindow.visible = false
                                            bluetoothWindow.visible = false
                                            networkWindow.visible = false
                                            nearbyWindow.visible = false
                                            calendarWindow.visible = false
                                            dockerWindow.visible = false
                                            panelWindow.openCopilotPopup(taskbarDragArea)
                                        } else if (taskbarAppItem.isOpen) {
                                            var windows = panelWindow.openWindows[model.name]
                                            var clickProc = Qt.createQmlObject(
                                                'import Quickshell.Io; Process { }',
                                                panelWindow
                                            )

                                            // Collect all visible and hidden windows
                                            var visibleWindows = []
                                            var hiddenWindows = []

                                            for (var i = 0; i < windows.length; i++) {
                                                if (windows[i].hidden) {
                                                    hiddenWindows.push(windows[i])
                                                } else {
                                                    visibleWindows.push(windows[i])
                                                }
                                            }

                                            if (settingsMenu.windowMode === "floating" &&
                                                    (visibleWindows.length > 0 || hiddenWindows.length > 0)) {
                                                // Floating mode: show preview popup.
                                                // Visible windows: click card to raise to front.
                                                // Hidden windows: click card to restore. Minimize via right-click context menu.
                                                var fWins = panelWindow.openWindows[model.name] || []
                                                var fItemPos = taskbarDragArea.mapToItem(panelWindow.contentItem, 0, 0)
                                                var fIconCX = Math.round(fItemPos.x + taskbarDragArea.width / 2)
                                                var fScreen = null
                                                for (var fs = 0; fs < Quickshell.screens.length; fs++) {
                                                    if (Quickshell.screens[fs].name === settingsMenu.primaryMonitor) {
                                                        fScreen = Quickshell.screens[fs]; break
                                                    }
                                                }
                                                var fMonW = fScreen ? fScreen.width  : (panelWindow.screen ? panelWindow.screen.width : 1280)
                                                var fMonH = fScreen ? fScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)
                                                taskbarPreview.prepareFor(model.name, fWins, fIconCX, fMonW, fMonH, model.icon, model.customIcon)
                                                taskbarPreview.iconHovering = true
                                                taskbarPreview.cancelHide()
                                            } else if (visibleWindows.length > 0 && !visibleWindows.some(function(w) { return w.focused })
                                                       && visibleWindows.some(function(w) { return w.covered })) {
                                                // Under a fullscreen or maximised window: not on screen, so it is
                                                // brought up (Hyprland takes the other one out of fullscreen).
                                                var coveredWin = visibleWindows.filter(function(w) { return w.covered })[0]
                                                console.log("Bringing up covered window:", model.name)
                                                clickProc.command = ["windoesnot-bounded", "8", "windoesnot-hyprctl", "dispatch", "focuswindow", "address:" + coveredWin.address]
                                                clickProc.running = true
                                            } else if (visibleWindows.length > 0) {
                                                // Minimize visible windows (tiling mode, or floating single non-occluded window)
                                                console.log("Minimizing", visibleWindows.length, "visible window(s):", model.name)
                                                clickProc.command = desktopShell.minimizeCommand(visibleWindows)
                                                clickProc.running = true
                                            } else if (hiddenWindows.length > 0) {
                                                // Tiling mode: restore ALL hidden windows and focus the first one
                                                console.log("Restoring", hiddenWindows.length, "hidden window(s):", model.name)
                                                // Restores every window of the app and focuses the first (hide_windows.sh restore --focus)
                                                clickProc.command = desktopShell.restoreCommand(hiddenWindows)
                                                clickProc.running = true
                                            }
                                        } else {
                                            // App is not open, launch it
                                            console.log("Launching app:", model.name, "with command:", model.cmd)
                                            var launchProc = Qt.createQmlObject(
                                                'import Quickshell.Io; Process { }',
                                                panelWindow
                                            )
                                            if (model.cmd === panelWindow.internalCopilotCmd) {
                                                panelWindow.openCopilotPopup(taskbarDragArea)
                                            } else {
                                                launchProc.command = ["windoesnot-open-app", "--new", "--cmd", String(model.cmd), "--name", String(model.name || "")]
                                                launchProc.running = true
                                            }
                                        }
                                    }
                                }
                                dragActive = false
                                shiftClick = false
                                newInstanceStarted = false
                                taskbarItemDelegate.isBeingDragged = false
                            }

                            onCanceled: {
                                dragActive = false
                                shiftClick = false
                                newInstanceStarted = false
                                taskbarItemDelegate.isBeingDragged = false
                            }
                        }
                    }
                }
            }

        }
    }


    // Right-click on empty taskbar area → show hidden windows menu
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        z: -1
        onClicked: function(mouse) {
            desktopShell.closeTaskbarContextMenus()
            var requestSerial = desktopShell.contextMenuRequestSerial
            // Collect all hidden windows across all apps
            var hiddenList = []
            for (var appName in panelWindow.openWindows) {
                var wins = panelWindow.openWindows[appName]
                for (var i = 0; i < wins.length; i++) {
                    if (wins[i].hidden) {
                        // Find icon for this app
                        var icon = "application-x-executable"
                        var customIcon = false
                        for (var j = 0; j < taskbarAppsModel.count; j++) {
                            var a = taskbarAppsModel.get(j)
                            if (!a.isSeparator && !a.isWeather && a.name === appName) { icon = a.icon; customIcon = a.customIcon; break }
                        }
                        hiddenList.push({
                            appName: appName,
                            title: wins[i].title || appName,
                            address: wins[i].address,
                            restoreWorkspace: wins[i].restoreWorkspace,
                            icon: icon,
                            customIcon: customIcon
                        })
                    }
                }
            }
            taskbarBgMenu.hiddenWindows = hiddenList

            // Position above click point
            var pScreen = null
            for (var s = 0; s < Quickshell.screens.length; s++) {
                if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) { pScreen = Quickshell.screens[s]; break }
            }
            var monW = pScreen ? pScreen.width  : (panelWindow.screen ? panelWindow.screen.width : 1280)
            var monH = pScreen ? pScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)
            var menuH = taskbarBgMenu.implicitHeight
            var menuW = taskbarBgMenu.implicitWidth
            var mx = Math.min(mouse.x, monW - menuW - 4)
            var proc = Qt.createQmlObject('import Quickshell.Io; Process {}', panelWindow)
            proc.command = ["windoesnot-bounded", "8", "bash", "-c",
                "windoesnot-hyprctl keyword 'windowrule[tbgmenu]:move " + Math.round(mx) + " " + (monH - 45 - menuH) + "'"]
            proc.exited.connect(function() {
                if (requestSerial === desktopShell.contextMenuRequestSerial)
                    taskbarBgMenu.visible = true
            })
            proc.running = true
        }
    }

}

// Context menu of the tray icons (right-click): actions of the icon, and always
// a direct way to the tray settings (Settings > Apps).
FloatingWindow {
    id: quickSettingsContextMenu
    visible: false
    // Same window kind and Hyprland rule (title) as the taskbar menu: a PopupWindow was
    // dismissed by the compositor the moment it opened.
    title: "quickshell-tbgmenu"
    BackgroundEffect.blurRegion: GlassRegion { window: quickSettingsContextMenu; radius: settingsMenu.borderRadius }
    color: "transparent"
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }
    implicitWidth: 240
    implicitHeight: 12 + menuItems.length * 36 + Math.max(0, menuItems.length - 1)

    property string contextType: "network"
    property var contextIconItem: null   // the taskbar icon the menu was opened for (the weather popup opens at it)
    // [{ kind, label }]; built per icon in openFor().
    property var menuItems: []

    HyprlandFocusGrab {
        id: quickSettingsContextMenuGrab
        windows: [quickSettingsContextMenu]
        onCleared: quickSettingsContextMenu.visible = false
    }

    // Quickshell clears a grab's `active` when it is dismissed; set it again on every open
    // (same as the taskbar menu and Settings).
    onVisibleChanged: {
        if (visible) Qt.callLater(function() { quickSettingsContextMenuGrab.active = true })
        else quickSettingsContextMenuGrab.active = false
    }

    function itemsFor(kind) {
        var en = settingsMenu.uiLanguage === "en"
        var items = []
        if (kind === "bluetooth") {
            items.push({ kind: "toggleBluetooth", label: en ? "Toggle Bluetooth" : "Bluetooth umschalten" })
            items.push({ kind: "openBluetooth", label: en ? "Open Bluetooth" : "Bluetooth öffnen" })
        } else if (kind === "network") {
            items.push({ kind: "toggleWifi", label: en ? "Toggle Wi-Fi" : "WLAN umschalten" })
            items.push({ kind: "openNetwork", label: en ? "Open Network" : "Netzwerk öffnen" })
            items.push({ kind: "openFirewall", label: en ? "Open Firewall" : "Firewall öffnen" })
        } else if (kind === "winmode") {
            items.push({ kind: "openWinmodeSettings", label: en ? "Windows mode settings" : "Windows-Modus-Einstellungen" })
        } else if (kind === "controller") {
            items.push({ kind: "openController", label: en ? "Open Controller" : "Controller öffnen" })
        } else if (kind === "printer") {
            items.push({ kind: "openPrinterSettings", label: en ? "Open Printer Settings" : "Druckereinstellungen öffnen" })
        } else if (kind === "graphics") {
            items.push({ kind: "openGraphics", label: en ? "Open Graphics" : "Grafik öffnen" })
        } else if (kind === "audio") {
            items.push({ kind: "openAudio", label: en ? "Open Audio" : "Audio öffnen" })
        } else if (kind === "weather") {
            items.push({ kind: "weatherSettings", label: en ? "Weather settings" : "Wettereinstellungen" })
        } else if (kind === "tray") {
            // Cinema mode (dims every monitor) without going to the desktop menu: windoesnot-kino toggle
            items.push({ kind: "cinemaMode", label: en ? "Cinema mode" : "Kinomodus" })
        } else if (kind === "clock") {
            // Right click on the clock: straight to the calendar settings (no tray entry here)
            items.push({ kind: "calendarSettings", label: en ? "Calendar settings" : "Kalendereinstellungen" })
            return items
        }
        if (/^separator:[1-9][0-9]*$/.test(kind))
            items.push({ kind: "removeTraySeparator", label: Lang.get("taskbar.removeSeparator", settingsMenu.uiLanguage) })
        else
            items.push({ kind: "addTraySeparator", label: Lang.get("taskbar.addSeparator", settingsMenu.uiLanguage) })
        items.push({ kind: "traySettings", label: en ? "Tray settings" : "Tray-Einstellungen" })
        return items
    }

    function openFor(kind, iconItem) {
        desktopShell.closeTaskbarContextMenus()
        var requestSerial = desktopShell.contextMenuRequestSerial
        contextType = kind
        contextIconItem = iconItem
        menuItems = itemsFor(kind)

        // Above the taskbar, centred on the icon, kept inside the screen.
        var pScreen = null
        for (var s = 0; s < Quickshell.screens.length; s++) {
            if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) { pScreen = Quickshell.screens[s]; break }
        }
        var monW = pScreen ? pScreen.width  : (panelWindow.screen ? panelWindow.screen.width : 1280)
        var monH = pScreen ? pScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)
        var iconPos = iconItem.mapToItem(panelWindow.contentItem, 0, 0)
        var menuW = implicitWidth
        var menuH = implicitHeight
        var mx = Math.max(4, Math.min(iconPos.x + iconItem.width / 2 - menuW / 2, monW - menuW - 4))
        var proc = Qt.createQmlObject('import Quickshell.Io; Process {}', panelWindow)
        proc.command = ["windoesnot-bounded", "8", "bash", "-c",
            "windoesnot-hyprctl keyword 'windowrule[tbgmenu]:move " + Math.round(mx) + " " + (monH - 45 - menuH) + "'"]
        proc.exited.connect(function() {
            if (requestSerial === desktopShell.contextMenuRequestSerial)
                quickSettingsContextMenu.visible = true
        })
        proc.running = true
    }

    // Opens a program that stays open (an app window): detached and without a time limit. run() below has an
    // 8 second deadline that kills the whole process group, which closed the Bluetooth and Network apps after 8 s.
    function openApp(command) {
        visible = false
        Quickshell.execDetached(["setsid", "-f", "bash", "-c", command])
    }

    function run(command) {
        var proc = Qt.createQmlObject('import Quickshell.Io; Process { }', quickSettingsContextMenu)
        proc.command = ["windoesnot-bounded", "8", "bash", "-c", command]
        proc.running = true
        visible = false
    }

    function activate(kind) {
        if (kind === "addTraySeparator") {
            visible = false
            panelWindow.addTraySeparator()
        } else if (kind === "removeTraySeparator") {
            visible = false
            panelWindow.removeTraySeparator(contextType)
        } else if (kind === "toggleBluetooth") {
            run("test -d /sys/class/bluetooth || exit 0; state=$(bluetoothctl show 2>/dev/null | awk '/Powered:/ {print $2}'); bluetoothctl power $([ \"$state\" = yes ] && echo off || echo on)")
        } else if (kind === "toggleWifi") {
            run("state=$(nmcli radio wifi); nmcli radio wifi $([ \"$state\" = enabled ] && echo off || echo on)")
        } else if (kind === "openBluetooth") {
            // The Bluetooth app itself (like Network), not the quick panel.
            openApp("windoesnot-open-bluetooth")
        } else if (kind === "openController") {
            openApp("windoesnot-controller")
        } else if (kind === "openPrinterSettings") {
            visible = false
            panelWindow.openPrinterSettings()
        } else if (kind === "openFirewall") {
            // Network app, directly on its Firewall page.
            openApp("windoesnot-open-network --page firewall")
        } else if (kind === "openNetwork") {
            // Opens the Network app itself, not the quick panel.
            openApp("windoesnot-open-network")
        } else if (kind === "weatherSettings") {
            // Settings > Apps, scrolled to the weather switch; same hand-over as the calendar settings
            visible = false
            settingsMenu.openSearchResult({ page: "apps", text: Lang.get("weather.label", settingsMenu.uiLanguage), isCategory: false, quiet: true })
            settingsMenu.fileDialogOpen = true
            settingsMenu.visible = false
            settingsReopenTimer.start()
            traySettingsGuardTimer.restart()
        } else if (kind === "cinemaMode") {
            visible = false
            run("windoesnot-kino toggle")
        } else if (kind === "openAudio") {
            // The WinDoesNot audio app (the EasyEffects fork, binary "easyeffects"), the same one the audio panel opens
            visible = false
            openApp("exec easyeffects")
        } else if (kind === "openGraphics") {
            visible = false
            panelWindow.openGraphics()
        } else if (kind === "calendarSettings") {
            // Settings > Input, language & time, scrolled to the calendar section; same hand-over as the tray settings
            visible = false
            settingsMenu.openSearchResult({ page: "input", text: Lang.get("calendar.title", settingsMenu.uiLanguage), isCategory: false, quiet: true })
            settingsMenu.fileDialogOpen = true
            settingsMenu.visible = false
            settingsReopenTimer.start()
            traySettingsGuardTimer.restart()
        } else if (kind === "openWinmodeSettings") {
            visible = false
            settingsMenu.currentCategory = "winmode"
            settingsMenu.fileDialogOpen = true
            settingsMenu.visible = false
            settingsReopenTimer.start()
            traySettingsGuardTimer.restart()
        } else if (kind === "traySettings") {
            visible = false
            settingsMenu.showOptionalTools()
            // Same as the settings shortcut: the menu's focus grab is still being released
            // right now and would take the new window's focus away again, so the window
            // opens a moment later through the timer.
            // While it takes focus the window must not close itself again: for a short
            // moment its focus grab is switched off (the same switch the file dialog uses).
            settingsMenu.fileDialogOpen = true
            settingsMenu.visible = false
            settingsReopenTimer.start()
            traySettingsGuardTimer.restart()
        }
    }

    Item {
        anchors.fill: parent
        clip: true

        Rectangle {
            anchors.fill: parent
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdQuickMenu; title: "quickshell-tbgmenu"; active: quickSettingsContextMenu.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdQuickMenu.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdQuickMenu.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }

        Column {
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 6 }
            spacing: 1

            Repeater {
                model: quickSettingsContextMenu.menuItems

                delegate: Rectangle {
                    required property var modelData
                    width: parent.width
                    height: 36
                    radius: 6
                    property bool hovered: false
                    color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                    Text {
                        anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                        text: modelData.label
                        color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                        font.pixelSize: UiI.UiScale.px(13)
                    }
                    MouseArea {
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onEntered: parent.hovered = true
                        onExited: parent.hovered = false
                        onClicked: quickSettingsContextMenu.activate(modelData.kind)
                    }
                }
            }
        }
    }
}

// Menu of the system tray icons (right click), drawn in the desktop's own style instead of Qt's native menu.
// The entries come from the app (DBusMenu through QsMenuOpener). A sub menu opens by itself as a second
// window next to the row (like the sub menu of the power menu); both windows share one focus grab.
FloatingWindow {
    id: trayMenuWindow
    visible: false
    // Same window kind and Hyprland rule (title) as the taskbar menu: a PopupWindow was
    // dismissed by the compositor the moment it opened.
    title: "quickshell-tbgmenu"
    BackgroundEffect.blurRegion: GlassRegion { window: trayMenuWindow; radius: settingsMenu.borderRadius }
    color: "transparent"
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    property var rootMenu: null
    property var iconItemRef: null
    property int contentHeight: 0
    property real menuX: 0
    property real menuTop: 0
    property int requestSerialAtOpen: 0
    readonly property int itemH: 32
    readonly property int sepH: 9
    readonly property int menuW: 260
    implicitWidth: menuW
    implicitHeight: Math.max(44, Math.min(contentHeight + 12, maxHeight()))

    function maxHeight() {
        var h = 600
        for (var s = 0; s < Quickshell.screens.length; s++)
            if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) h = Quickshell.screens[s].height - 120
        return h
    }

    // The root opener stays alive for as long as the menu is open: sub menus are loaded through it.
    QsMenuOpener { id: trayMenuOpener; menu: trayMenuWindow.rootMenu }

    HyprlandFocusGrab {
        id: trayMenuGrab
        windows: [trayMenuWindow, trayMenuFlyout]
        onCleared: { trayMenuWindow.visible = false; trayMenuFlyout.visible = false }
    }

    onVisibleChanged: {
        if (visible) Qt.callLater(function() { trayMenuGrab.active = true })
        else { trayMenuGrab.active = false; trayMenuFlyout.visible = false; trayMenuFlyout.entry = null }
    }

    function listOf(opener) {
        return opener && opener.children ? opener.children.values : []
    }

    function heightOf(list) {
        var total = 0
        for (var i = 0; i < list.length; i++) total += list[i].isSeparator ? sepH : itemH
        return total
    }

    function recompute() {
        contentHeight = heightOf(listOf(trayMenuOpener))
    }

    function monitorGeometry() {
        var w = 1280, h = 800, x = 0, y = 0
        for (var s = 0; s < Quickshell.screens.length; s++) {
            if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) {
                w = Quickshell.screens[s].width; h = Quickshell.screens[s].height
                x = Quickshell.screens[s].x; y = Quickshell.screens[s].y
            }
        }
        return { w: w, h: h, x: x, y: y }
    }

    function openFor(handle, iconItem) {
        desktopShell.closeTaskbarContextMenus()
        requestSerialAtOpen = desktopShell.contextMenuRequestSerial
        trayMenuFlyout.visible = false
        trayMenuFlyout.entry = null
        rootMenu = handle
        iconItemRef = iconItem
        // The entries arrive asynchronously from the app: give them a moment, then size and show.
        openTimer.restart()
    }

    Timer {
        id: openTimer
        interval: 140
        repeat: false
        onTriggered: {
            trayMenuWindow.recompute()
            if (trayMenuWindow.contentHeight === 0) { settleTimer.count = 0; settleTimer.restart(); return }
            trayMenuWindow.place()
        }
    }
    // Slow apps answer late: look again a few times before giving up.
    Timer {
        id: settleTimer
        property int count: 0
        interval: 200
        repeat: true
        onTriggered: {
            trayMenuWindow.recompute()
            count++
            if (trayMenuWindow.contentHeight > 0) { stop(); trayMenuWindow.place() }
            else if (count >= 8) stop()
        }
    }

    function place() {
        var serial = requestSerialAtOpen
        var mon = monitorGeometry()
        var iconPos = iconItemRef.mapToItem(panelWindow.contentItem, 0, 0)
        var menuH = Math.max(44, Math.min(contentHeight + 12, maxHeight()))
        menuX = Math.max(4, Math.min(iconPos.x + iconItemRef.width / 2 - menuW / 2, mon.w - menuW - 4))
        menuTop = mon.h - 45 - menuH
        var proc = Qt.createQmlObject('import Quickshell.Io; Process {}', panelWindow)
        proc.command = ["windoesnot-bounded", "8", "bash", "-c",
            "windoesnot-hyprctl keyword 'windowrule[tbgmenu]:move " + Math.round(menuX) + " " + menuTop + "'"]
        proc.exited.connect(function() {
            if (serial === desktopShell.contextMenuRequestSerial) trayMenuWindow.visible = true
        })
        proc.running = true
    }

    // Opens the sub menu of `entry` beside the menu, level with its row (never below the taskbar).
    function showFlyout(entry, rowTop) {
        if (!entry || !entry.hasChildren) { trayMenuFlyout.visible = false; trayMenuFlyout.entry = null; return }
        if (trayMenuFlyout.entry === entry && trayMenuFlyout.visible) return
        trayMenuFlyout.entry = entry
        trayMenuFlyout.rowTop = rowTop
        flyoutTimer.restart()
    }
    Timer {
        id: flyoutTimer
        interval: 120
        repeat: false
        onTriggered: trayMenuFlyout.place()
    }

    function cleanLabel(text) {
        // DBusMenu marks mnemonics with an underscore.
        return (text || "").replace(/_([^_])/g, "$1").replace(/__/g, "_")
    }

    Item {
        anchors.fill: parent
        clip: true
        focus: true
        Keys.onEscapePressed: { trayMenuWindow.visible = false }

        Rectangle {
            anchors.fill: parent
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdTrayMenu; title: "quickshell-tbgmenu"; active: trayMenuWindow.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdTrayMenu.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdTrayMenu.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }

        Flickable {
            id: menuFlick
            anchors { fill: parent; margins: 6 }
            contentWidth: width
            contentHeight: menuColumn.height
            boundsBehavior: Flickable.StopAtBounds
            clip: true

            Column {
                id: menuColumn
                width: parent.width
                spacing: 0

                Repeater {
                    model: trayMenuOpener.children

                    delegate: Item {
                        id: entryRow
                        required property var modelData
                        width: menuColumn.width
                        height: modelData.isSeparator ? trayMenuWindow.sepH : trayMenuWindow.itemH

                        // Top of this row in monitor coordinates (6 px menu padding included).
                        function rowTop() { return trayMenuWindow.menuTop + 6 + entryRow.y - menuFlick.contentY }

                        Rectangle {
                            visible: entryRow.modelData.isSeparator
                            anchors { left: parent.left; right: parent.right; leftMargin: 8; rightMargin: 8; verticalCenter: parent.verticalCenter }
                            height: 1
                            color: settingsMenu.darkMode ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(0, 0, 0, 0.12)
                        }

                        Rectangle {
                            visible: !entryRow.modelData.isSeparator
                            anchors.fill: parent
                            radius: 6
                            readonly property bool open: entryRow.modelData.hasChildren && trayMenuFlyout.entry === entryRow.modelData && trayMenuFlyout.visible
                            color: (rowArea.containsMouse || open) && entryRow.modelData.enabled ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                            opacity: entryRow.modelData.enabled ? 1.0 : 0.45

                            Text {
                                id: markText
                                anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                                width: 16
                                text: entryRow.modelData.buttonType === QsMenuButtonType.CheckBox
                                      ? (entryRow.modelData.checkState === Qt.Checked ? "✓" : "")
                                      : (entryRow.modelData.buttonType === QsMenuButtonType.RadioButton
                                         ? (entryRow.modelData.checkState === Qt.Checked ? "●" : "") : "")
                                color: settingsMenu.accentColor
                                font.pixelSize: UiI.UiScale.px(13)
                                font.bold: true
                            }
                            Image {
                                id: entryIcon
                                anchors { left: markText.right; leftMargin: 4; verticalCenter: parent.verticalCenter }
                                visible: source != ""
                                source: entryRow.modelData.icon
                                width: visible ? 16 : 0
                                height: 16
                                sourceSize.width: 32
                                sourceSize.height: 32
                                fillMode: Image.PreserveAspectFit
                            }
                            Text {
                                anchors {
                                    left: entryIcon.right; leftMargin: entryIcon.visible ? 8 : 4
                                    right: arrow.left; rightMargin: 6
                                    verticalCenter: parent.verticalCenter
                                }
                                text: trayMenuWindow.cleanLabel(entryRow.modelData.text)
                                color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                                font.pixelSize: UiI.UiScale.px(13)
                                elide: Text.ElideRight
                            }
                            Text {
                                id: arrow
                                anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                                visible: entryRow.modelData.hasChildren
                                text: "›"
                                color: settingsMenu.darkMode ? "#aaaaaa" : "#666666"
                                font.pixelSize: UiI.UiScale.px(16)
                            }
                            MouseArea {
                                id: rowArea
                                anchors.fill: parent
                                hoverEnabled: true
                                enabled: entryRow.modelData.enabled
                                cursorShape: Qt.PointingHandCursor
                                // Hovering a row with a sub menu opens it; any other row closes it again.
                                onEntered: trayMenuWindow.showFlyout(entryRow.modelData.hasChildren ? entryRow.modelData : null, entryRow.rowTop())
                                onClicked: {
                                    if (entryRow.modelData.hasChildren) {
                                        trayMenuWindow.showFlyout(entryRow.modelData, entryRow.rowTop())
                                    } else {
                                        entryRow.modelData.triggered()
                                        trayMenuWindow.visible = false
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

// Sub menu window of the tray menu (opens beside the row that has a sub menu).
FloatingWindow {
    id: trayMenuFlyout
    visible: false
    // Same window kind and Hyprland rule as the sub menu of the power menu.
    title: "quickshell-powersubmenu"
    BackgroundEffect.blurRegion: GlassRegion { window: trayMenuFlyout; radius: settingsMenu.borderRadius }
    color: "transparent"
    screen: trayMenuWindow.screen

    property var entry: null
    property real rowTop: 0
    readonly property int menuW: 240
    property int contentHeight: 0
    implicitWidth: menuW
    implicitHeight: Math.max(44, Math.min(contentHeight + 12, trayMenuWindow.maxHeight()))

    // A separate opener for the sub menu; the root opener keeps the tree loaded.
    QsMenuOpener { id: trayFlyoutOpener; menu: trayMenuFlyout.entry }

    function recompute() { contentHeight = trayMenuWindow.heightOf(trayMenuWindow.listOf(trayFlyoutOpener)) }

    function place() {
        if (!entry) return
        recompute()
        if (contentHeight === 0) { flyoutSettle.count = 0; flyoutSettle.restart(); return }
        var mon = trayMenuWindow.monitorGeometry()
        var h = Math.max(44, Math.min(contentHeight + 12, trayMenuWindow.maxHeight()))
        var x = trayMenuWindow.menuX + trayMenuWindow.menuW
        if (x + menuW > mon.w) x = trayMenuWindow.menuX - menuW
        var y = Math.min(rowTop - 6, mon.h - 45 - h)
        var proc = Qt.createQmlObject('import Quickshell.Io; Process {}', trayMenuWindow)
        proc.command = ["windoesnot-bounded", "8", "bash", "-c",
            "windoesnot-hyprctl keyword 'windowrule[powersubmenu-config]:size " + menuW + " " + h + "' ; " +
            "windoesnot-hyprctl keyword 'windowrule[powersubmenu-config]:move " + Math.round(x) + " " + Math.round(y) + "'"]
        var shown = entry
        proc.exited.connect(function() { if (trayMenuFlyout.entry === shown && trayMenuWindow.visible) trayMenuFlyout.visible = true })
        proc.running = true
    }

    Timer {
        id: flyoutSettle
        property int count: 0
        interval: 150
        repeat: true
        onTriggered: {
            trayMenuFlyout.recompute()
            count++
            if (trayMenuFlyout.contentHeight > 0) { stop(); trayMenuFlyout.place() }
            else if (count >= 8) stop()
        }
    }

    Item {
        anchors.fill: parent
        clip: true

        Rectangle {
            anchors.fill: parent
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdTrayFlyout; title: "quickshell-powersubmenu"; active: trayMenuFlyout.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdTrayFlyout.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdTrayFlyout.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }

        Flickable {
            anchors { fill: parent; margins: 6 }
            contentWidth: width
            contentHeight: flyoutColumn.height
            boundsBehavior: Flickable.StopAtBounds
            clip: true

            Column {
                id: flyoutColumn
                width: parent.width
                spacing: 0

                Repeater {
                    model: trayFlyoutOpener.children

                    delegate: Item {
                        id: subRow
                        required property var modelData
                        width: flyoutColumn.width
                        height: modelData.isSeparator ? trayMenuWindow.sepH : trayMenuWindow.itemH

                        Rectangle {
                            visible: subRow.modelData.isSeparator
                            anchors { left: parent.left; right: parent.right; leftMargin: 8; rightMargin: 8; verticalCenter: parent.verticalCenter }
                            height: 1
                            color: settingsMenu.darkMode ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(0, 0, 0, 0.12)
                        }

                        Rectangle {
                            visible: !subRow.modelData.isSeparator
                            anchors.fill: parent
                            radius: 6
                            color: subArea.containsMouse && subRow.modelData.enabled ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                            opacity: subRow.modelData.enabled ? 1.0 : 0.45

                            Text {
                                id: subMark
                                anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                                width: 16
                                text: subRow.modelData.buttonType === QsMenuButtonType.CheckBox
                                      ? (subRow.modelData.checkState === Qt.Checked ? "✓" : "")
                                      : (subRow.modelData.buttonType === QsMenuButtonType.RadioButton
                                         ? (subRow.modelData.checkState === Qt.Checked ? "●" : "") : "")
                                color: settingsMenu.accentColor
                                font.pixelSize: UiI.UiScale.px(13)
                                font.bold: true
                            }
                            Text {
                                anchors { left: subMark.right; leftMargin: 4; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                                text: trayMenuWindow.cleanLabel(subRow.modelData.text)
                                color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                                font.pixelSize: UiI.UiScale.px(13)
                                elide: Text.ElideRight
                            }
                            MouseArea {
                                id: subArea
                                anchors.fill: parent
                                hoverEnabled: true
                                enabled: subRow.modelData.enabled && !subRow.modelData.hasChildren
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    subRow.modelData.triggered()
                                    trayMenuFlyout.visible = false
                                    trayMenuWindow.visible = false
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

// Debug/automation hook for the tray menu (no mouse needed): open, open a sub menu, read the state.
IpcHandler {
    target: "windoesnot-traymenu"
    function open(index: int): string {
        var items = SystemTray.items.values
        var n = 0
        for (var i = 0; i < items.length; i++) {
            if (items[i].hasMenu && items[i].menu) {
                if (n === index) { trayMenuWindow.openFor(items[i].menu, panelWindow.contentItem); return "opening " + (items[i].title || items[i].id) }
                n++
            }
        }
        return "no such menu"
    }
    function flyout(index: int): string {
        var list = trayMenuWindow.listOf(trayMenuOpener)
        if (index < 0 || index >= list.length) return "bad index " + list.length
        trayMenuWindow.showFlyout(list[index], trayMenuWindow.menuTop + 6 + index * trayMenuWindow.itemH)
        return "flyout " + list[index].text
    }
    function close() { trayMenuWindow.visible = false }
    function state(): string {
        var names = []
        var list = trayMenuWindow.listOf(trayMenuOpener)
        for (var i = 0; i < list.length; i++) names.push((list[i].isSeparator ? "-" : list[i].text) + (list[i].hasChildren ? " >" : ""))
        var sub = []
        var sl = trayMenuWindow.listOf(trayFlyoutOpener)
        for (var j = 0; j < sl.length; j++) sub.push(sl[j].isSeparator ? "-" : sl[j].text)
        return JSON.stringify({visible: trayMenuWindow.visible, flyoutVisible: trayMenuFlyout.visible, entries: names, flyoutEntries: sub})
    }
}

// Top Notification Bar
TopNotificationBar {
    id: topBar
    accentColor: settingsMenu.accentColor
    borderRadius: settingsMenu.borderRadius
    darkMode: settingsMenu.darkMode
    uiLanguage: settingsMenu.uiLanguage
    mediaPlayerVisible: mediaPlayer.visible
    primaryMonitorName: settingsMenu.primaryMonitor
    blockHover: snapManager.isDragging   // Bar deaktivieren während Fenster gezogen wird

    onOpenMediaPlayer: {
        mediaPlayer.player = topBar.activePlayer
        mediaPlayer.visible = true
    }
    onSystemVolumeScrolled: { if (!audioWindow.visible) volumeOverlay.showOverlay() }
}

// Media Player Window
MediaPlayerWindow {
    id: mediaPlayer
    accentColor: settingsMenu.accentColor
    borderRadius: settingsMenu.borderRadius
    darkMode: settingsMenu.darkMode
    primaryMonitorName: settingsMenu.primaryMonitor
    uiLanguage: settingsMenu.uiLanguage
    onPlayerVolumeShown: (volume, name) => { if (!audioWindow.visible) volumeOverlay.showPlayerLevel(volume, name) }
    onSystemVolumeScrolled: { if (!audioWindow.visible) volumeOverlay.showOverlay() }
}

FloatingWindow {
    id: startMenu
    visible: false
    implicitWidth: settingsMenu.startMenuSidebarPosition === "hidden" ? 605 : 820
    implicitHeight: 720
    color: "transparent"
    title: "quickshell-startmenu"
    BackgroundEffect.blurRegion: GlassRegion { window: startMenu; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) {
                return Quickshell.screens[i]
            }
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    HyprlandFocusGrab {
        id: startMenuGrab
        windows: [startMenu, startAppContextMenu, startSidebarContextMenu]
        onCleared: {
            startAppContextMenu.visible = false
            startSidebarContextMenu.visible = false
            startMenu.visible = false
        }
    }

    property string searchText: ""
    property string currentUser: ""
    property string userAvatar: ""
    property int selectedAppIndex: 0
    property var filteredApps: []
    property bool keyboardNavigation: true
    property var pinnedAppNames: []  // Liste der gepinnten App-Namen
    property bool pinnedAppsLoaded: false
    property bool showTechnicalApps: false
    property string currentSection: "allApps"  // "allApps" | "personalized"

    function loadPinnedApps() {
        var configPath = Qt.resolvedUrl("pinned.txt").toString().replace("file://", "")
        console.log("Loading pinned apps from:", configPath)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "if [ -f \'' + configPath + '\' ]; then cat \'' + configPath + '\'; fi"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { ' +
            'onStreamFinished: { ' +
            'var lines = this.text.trim().split("\\n"); ' +
            'startMenu.pinnedAppNames = lines.filter(function(l) { return l.length > 0 }); ' +
            'startMenu.pinnedAppsLoaded = true; ' +
            'console.log("Loaded", startMenu.pinnedAppNames.length, "pinned apps:", JSON.stringify(startMenu.pinnedAppNames)); ' +
            '} } }',
            startMenu
        )
    }

    function savePinnedApps() {
        var configPath = Qt.resolvedUrl("pinned.txt").toString().replace("file://", "")
        var content = pinnedAppNames.join("\n")

        console.log("Saving", pinnedAppNames.length, "pinned apps to:", configPath)
        console.log("Content:", JSON.stringify(pinnedAppNames))

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "echo \'' + content.replace(/'/g, "'\\''") + '\' > \'' + configPath + '\'"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { onStreamFinished: console.log("Pinned apps saved successfully") } }',
            startMenu
        )
    }

    function pinIndex(appName, aliases) {
        var names = aliases || [appName]
        for (var i = 0; i < pinnedAppNames.length; i++) {
            if (pinnedAppNames[i] === appName || names.indexOf(pinnedAppNames[i]) >= 0) return i
        }
        return -1
    }

    function togglePin(appName) {
        var aliases = [appName]
        for (var a = 0; a < allAppsModel.count; a++) {
            var candidate = allAppsModel.get(a)
            if (candidate.name === appName) { aliases = JSON.parse(candidate.pinAliases || "[]"); break }
        }
        var idx = pinIndex(appName, aliases)
        if (idx >= 0) {
            // Entpinnen
            pinnedAppNames.splice(idx, 1)
            console.log("Unpinned:", appName)
        } else {
            // Anpinnen
            pinnedAppNames.push(appName)
            console.log("Pinned:", appName)
        }
        pinnedAppNames = pinnedAppNames.slice()  // Array aktualisieren
        savePinnedApps()
        // Apps neu laden um Änderungen anzuzeigen
        desktopFilesProc.running = true
    }

    function reorderPinnedApps(fromIndex, toIndex) {
        // Hole nur die gepinnten Apps in der aktuellen Reihenfolge
        var currentPinned = []
        var currentPinnedData = []

        for (var i = 0; i < allAppsModel.count; i++) {
            var app = allAppsModel.get(i)
            if (app.pinned) {
                currentPinned.push(app.name)
                currentPinnedData.push({
                    name: app.name,
                    cmd: app.cmd,
                    icon: app.icon,
                    customIcon: app.customIcon,
                    desktopPath: app.desktopPath || "",
                    pinAliases: app.pinAliases || "[]",
                    terms: app.terms || ""
                })
            }
        }

        // Verschiebe das Element
        if (fromIndex >= 0 && fromIndex < currentPinned.length &&
            toIndex >= 0 && toIndex < currentPinned.length && fromIndex !== toIndex) {

            var movedName = currentPinned.splice(fromIndex, 1)[0]
            currentPinned.splice(toIndex, 0, movedName)

            var movedData = currentPinnedData.splice(fromIndex, 1)[0]
            currentPinnedData.splice(toIndex, 0, movedData)

            pinnedAppNames = currentPinned
            savePinnedApps()

            console.log("Reordered:", fromIndex, "->", toIndex, "New order:", JSON.stringify(pinnedAppNames))

            // Model direkt aktualisieren statt neu zu laden
            rebuildModel(currentPinnedData)
        }
    }

    function rebuildModel(pinnedData) {
        // Sammle alle ungepinnten Apps
        var unpinnedApps = []
        for (var i = 0; i < allAppsModel.count; i++) {
            var app = allAppsModel.get(i)
            if (!app.pinned) {
                unpinnedApps.push({
                    name: app.name,
                    cmd: app.cmd,
                    icon: app.icon,
                    customIcon: app.customIcon,
                    desktopPath: app.desktopPath || "",
                    pinAliases: app.pinAliases || "[]",
                    terms: app.terms || "",
                    pinned: false
                })
            }
        }

        // Model neu aufbauen
        allAppsModel.clear()

        // Erst gepinnte Apps (in neuer Reihenfolge)
        for (var j = 0; j < pinnedData.length; j++) {
            allAppsModel.append({
                name: pinnedData[j].name,
                cmd: pinnedData[j].cmd,
                icon: pinnedData[j].icon,
                customIcon: pinnedData[j].customIcon,
                desktopPath: pinnedData[j].desktopPath || "",
                pinAliases: pinnedData[j].pinAliases || "[]",
                terms: pinnedData[j].terms || "",
                technical: pinnedData[j].technical === true,
                pinned: true
            })
        }

        // Dann ungepinnte Apps
        for (var k = 0; k < unpinnedApps.length; k++) {
            allAppsModel.append(unpinnedApps[k])
        }

        updateFilteredApps()
    }

    // A search matches the name or the keywords (German and English names, "screenshot" finds Bildschirmfoto).
    function searchMatches(name, terms) {
        var query = searchText.toLowerCase()
        return ("" + name).toLowerCase().indexOf(query) >= 0 || ("" + (terms || "")).toLowerCase().indexOf(query) >= 0
    }

    function updateFilteredApps() {
        filteredApps = []

        if (searchText.length > 0) {
            // Bei Suche: Erst ungepinnte, dann gepinnte Apps. Treffer im Namen zuerst, danach Treffer in den Stichwörtern
            // (deutsche und englische Namen, Schlagwörter: "screenshot" findet Bildschirmfoto).
            var query = searchText.toLowerCase()
            var rankOf = function(entry) {
                var name = ("" + entry.name).toLowerCase()
                if (name.indexOf(query) === 0) return 0
                if (name.indexOf(query) >= 0) return 1
                if (("" + (entry.terms || "")).toLowerCase().indexOf(query) >= 0) return 2
                return -1
            }
            var collect = function(pinnedFlag) {
                var hits = []
                for (var j = 0; j < allAppsModel.count; j++) {
                    var entry = allAppsModel.get(j)
                    if (!!entry.pinned !== pinnedFlag) continue
                    var rank = rankOf(entry)
                    if (rank >= 0) hits.push({ index: j, rank: rank })
                }
                hits.sort(function(a, b) { return a.rank - b.rank || a.index - b.index })
                return hits.map(function(h) { return h.index })
            }
            filteredApps = collect(false).concat(collect(true))
        } else {
            // Ohne Suche: Erst gepinnte, dann alle anderen Apps
            for (var k = 0; k < allAppsModel.count; k++) {
                var app3 = allAppsModel.get(k)
                if (app3.pinned) {
                    filteredApps.push(k)
                }
            }
            for (var l = 0; l < allAppsModel.count; l++) {
                var app4 = allAppsModel.get(l)
                if (!app4.pinned && (showTechnicalApps || !app4.technical)) {
                    filteredApps.push(l)
                }
            }
        }

        // Index auf erste sichtbare App setzen und Keyboard-Navigation aktivieren
        if (filteredApps.length > 0) {
            selectedAppIndex = filteredApps[0]
            if (searchText.length > 0) {
                // The grids show hits in list order, unpinned section first: highlight the first one that is actually shown first.
                var shownFirst = -1
                for (var s = 0; s < filteredApps.length && shownFirst < 0; s++)
                    if (!allAppsModel.get(filteredApps[s]).pinned) shownFirst = Math.min(...filteredApps.filter(function(i) { return !allAppsModel.get(i).pinned }))
                if (shownFirst < 0) shownFirst = Math.min(...filteredApps)
                selectedAppIndex = shownFirst
            }
            keyboardNavigation = true
        } else {
            selectedAppIndex = 0
        }

        console.log("FilteredApps updated, count:", filteredApps.length, "selectedIndex:", selectedAppIndex)
    }

    function scrollToSelected() {
        if (selectedAppIndex < 0 || selectedAppIndex >= allAppsModel.count) return

        var app = allAppsModel.get(selectedAppIndex)
        if (!app) return

        var itemHeight = 90
        var rowSpacing = 10
        var headerHeight = 30  // Approximation für Text Header + Spacing
        var columns = 6

        var targetY = 0
        var visualIndex = 0

        // Bei Suche: Alle sichtbaren Apps durchgehen
        if (searchText.length > 0) {
            for (var i = 0; i < selectedAppIndex; i++) {
                var a = allAppsModel.get(i)
                if (a && (searchText.length > 0 || showTechnicalApps || !a.technical || a.pinned) && searchMatches(a.name, a.terms)) {
                    visualIndex++
                }
            }

            // Berechne Y-Position im Suchergebnisse-Grid
            var row = Math.floor(visualIndex / columns)
            targetY = headerHeight + row * (itemHeight + rowSpacing)
        } else {
            // Ohne Suche: Prüfe ob gepinned oder nicht
            if (app.pinned) {
                // Zähle gepinnte Apps vor diesem Index
                for (var i = 0; i < selectedAppIndex; i++) {
                    var a = allAppsModel.get(i)
                    if (a && a.pinned) visualIndex++
                }

                // Berechne Y-Position im Pinned-Grid
                var row = Math.floor(visualIndex / columns)
                targetY = headerHeight + row * (itemHeight + rowSpacing)
            } else {
                // Unpinned: Berechne Position im "Alle Apps" Grid
                // Zuerst: Höhe des gesamten Pinned-Bereichs
                var pinnedCount = 0
                for (var i = 0; i < allAppsModel.count; i++) {
                    var a = allAppsModel.get(i)
                    if (a && a.pinned) pinnedCount++
                }

                var pinnedRows = Math.ceil(pinnedCount / columns)
                var pinnedHeight = headerHeight + pinnedRows * (itemHeight + rowSpacing)

                // Dann: Position im Alle Apps Grid
                visualIndex = 0
                for (var i = 0; i < selectedAppIndex; i++) {
                    var a = allAppsModel.get(i)
                    if (a && !a.pinned) visualIndex++
                }

                var row = Math.floor(visualIndex / columns)
                targetY = pinnedHeight + headerHeight + row * (itemHeight + rowSpacing)
            }
        }

        // Scroll so dass das Element sichtbar ist
        var viewportTop = appsFlickable.contentY
        var viewportBottom = viewportTop + appsFlickable.height
        var itemTop = targetY
        var itemBottom = targetY + itemHeight

        if (itemBottom > viewportBottom) {
            // Element ist unten außerhalb - scroll nach unten
            appsFlickable.contentY = itemBottom - appsFlickable.height + rowSpacing
        } else if (itemTop < viewportTop) {
            // Element ist oben außerhalb - scroll nach oben
            appsFlickable.contentY = Math.max(0, itemTop - rowSpacing)
        }
    }

    onVisibleChanged: {
        panelWindow.syncFocusGrab(startMenuGrab, visible || startAppContextMenu.visible || startSidebarContextMenu.visible)
        if (visible) {
            if (!desktopFilesProc.running) desktopFilesProc.running = true
            console.log("=== START MENU OPENED ===")
            // Reset beim Öffnen
            searchText = ""
            searchInput.text = ""
            currentSection = "allApps"
            updateFilteredApps()
            // selectedAppIndex wird in updateFilteredApps() gesetzt
            appsFlickable.contentY = 0
            keyboardNavigation = true
            // Focus auf keyHandler setzen, damit Keyboard-Navigation sofort funktioniert
            Qt.callLater(function() {
                console.log("=== Setting focus to keyHandler")
                keyHandler.forceActiveFocus()
                console.log("=== keyHandler.activeFocus:", keyHandler.activeFocus)
                console.log("=== searchInput.activeFocus:", searchInput.activeFocus)
            })
        } else {
            startAppContextMenu.visible = false
            startSidebarContextMenu.visible = false
            console.log("=== START MENU CLOSED ===")
            // Reset beim Schließen
            searchText = ""
            searchInput.text = ""
            selectedAppIndex = 0
            appsFlickable.contentY = 0
        }
    }

    onSearchTextChanged: updateFilteredApps()
    onShowTechnicalAppsChanged: updateFilteredApps()

    Item {
        id: keyHandler
        focus: true

        onActiveFocusChanged: {
            console.log("=== keyHandler focus changed:", activeFocus)
        }

        Keys.onPressed: function(event) {
            console.log("=== keyHandler received key:", event.key, "focus:", activeFocus)

            if (event.key === Qt.Key_Escape) { startMenu.visible = false; event.accepted = true; return }
            if (startMenu.currentSection !== "allApps") return
            if (allAppsModel.count === 0) return

            // Finde alle sichtbaren Indizes
            var visibleIndices = []
            for (var i = 0; i < allAppsModel.count; i++) {
                var app = allAppsModel.get(i)
                if ((startMenu.searchText.length > 0 || startMenu.showTechnicalApps || !app.technical || app.pinned) && (startMenu.searchText.length === 0 || startMenu.searchMatches(app.name, app.terms))) {
                    visibleIndices.push(i)
                }
            }

            if (visibleIndices.length === 0) return

            // Finde aktuelle Position in sichtbaren Items
            var currentPos = visibleIndices.indexOf(startMenu.selectedAppIndex)
            if (currentPos === -1) currentPos = 0

            if (event.key === Qt.Key_Down) {
                startMenu.keyboardNavigation = true
                var newPos = currentPos + 6
                if (newPos < visibleIndices.length) {
                    startMenu.selectedAppIndex = visibleIndices[newPos]
                    startMenu.scrollToSelected()
                }
                event.accepted = true
            } else if (event.key === Qt.Key_Up) {
                startMenu.keyboardNavigation = true
                var newPos = currentPos - 6
                if (newPos >= 0) {
                    startMenu.selectedAppIndex = visibleIndices[newPos]
                    startMenu.scrollToSelected()
                }
                event.accepted = true
            } else if (event.key === Qt.Key_Right) {
                startMenu.keyboardNavigation = true
                var newPos = currentPos + 1
                if (newPos < visibleIndices.length) {
                    startMenu.selectedAppIndex = visibleIndices[newPos]
                    startMenu.scrollToSelected()
                }
                event.accepted = true
            } else if (event.key === Qt.Key_Left) {
                startMenu.keyboardNavigation = true
                var newPos = currentPos - 1
                if (newPos >= 0) {
                    startMenu.selectedAppIndex = visibleIndices[newPos]
                    startMenu.scrollToSelected()
                }
                event.accepted = true
            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                console.log("=== ENTER in keyHandler! selectedAppIndex:", startMenu.selectedAppIndex)
                // Enter startet die APP am selectedAppIndex (der ist schon der echte Model-Index)
                var app = allAppsModel.get(startMenu.selectedAppIndex)
                if (app) {
                    console.log("=== Starting app:", app.name, "cmd:", app.cmd)
                    panelWindow.launchOrFocus(app.name, app.cmd, app.desktopPath)
                    startMenu.visible = false
                } else {
                    console.log("=== ERROR: No app found at index:", startMenu.selectedAppIndex)
                }
                event.accepted = true
            } else if (event.key === Qt.Key_Tab) {
                searchInput.forceActiveFocus()
                event.accepted = true
            } else if (event.text.length > 0 && !event.modifiers) {
                searchInput.forceActiveFocus()
                searchInput.text = event.text
                event.accepted = true
            }
        }
    }

    ListModel { id: allAppsModel }

    Component.onCompleted: {
        loadPinnedApps()
        // Warte kurz, dann lade Desktop-Apps
        Qt.callLater(function() {
            desktopFilesProc.running = true
        })
    }

    Process {
        id: desktopFilesProc
        command: ["windoesnot-list-apps", settingsMenu.uiLanguage, "--json", "--technical-list", Qt.resolvedUrl("technical-apps-hidden.txt").toString().replace("file://", "")]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                var entries
                try { entries = JSON.parse(this.text) } catch (error) { console.warn("Application list could not be read"); return }
                allAppsModel.clear()

                // Custom Apps (können gepinnt/entpinnt werden)
                var customApps = [
                    {name: Lang.get("shell.calculator", settingsMenu.uiLanguage), icon: "img/calc.svg", cmd: "gnome-calculator", pinNames: ["Taschenrechner", "Calculator"], terms: "calc rechnen"},
                    {name: Lang.get("shell.colorPicker", settingsMenu.uiLanguage), icon: "img/colorgrab.svg", cmd: "hyprpicker -a -f hex", pinNames: ["Color Picker", "Farbauswahl"], terms: "Farbwähler Pipette Colour Picker Eyedropper"},
                    {name: Lang.get("shell.screenshot", settingsMenu.uiLanguage), icon: "img/screenshot.svg", cmd: "windoesnot-screenshot region-menu", pinNames: ["Screenshot", "Bildschirmfoto"], terms: "Bildschirmaufnahme Screen Capture Snipping Schnappschuss"}
                ]

                // Desktop-Apps laden
                var pinnedApps = []
                var unpinnedApps = []
                var usedNames = ({})
                var customByCommand = ({})

                // Custom Apps verarbeiten
                for (var k = 0; k < customApps.length; k++) {
                    var customApp = customApps[k]
                    customByCommand[customApp.cmd] = customApp
                    // Prefer the real desktop launcher: it carries the path
                    // needed by the Store and can still use our custom icon.
                    var hasDesktopLauncher = false
                    for (var existing = 0; existing < entries.length; existing++) {
                        if (entries[existing].cmd === customApp.cmd) {
                            hasDesktopLauncher = true
                            break
                        }
                    }
                    if (hasDesktopLauncher) continue
                    var isCustomPinned = startMenu.pinIndex(customApp.name, customApp.pinNames) >= 0

                    var customAppData = {
                        name: customApp.name,
                        cmd: customApp.cmd,
                        icon: customApp.icon,
                        pinned: isCustomPinned,
                        customIcon: true,
                        desktopPath: "",
                        technical: false,
                        pinAliases: JSON.stringify(customApp.pinNames),
                        terms: customApp.pinNames.join(" ") + " " + (customApp.terms || "")
                    }

                    if (isCustomPinned) {
                        pinnedApps.push(customAppData)
                    } else {
                        unpinnedApps.push(customAppData)
                    }
                    usedNames["$" + customApp.name.toLowerCase()] = true
                    for (var customAlias = 0; customAlias < customApp.pinNames.length; customAlias++)
                        usedNames["$" + customApp.pinNames[customAlias].toLowerCase()] = true
                }

                // Desktop-Apps verarbeiten
                for (var i = 0; i < entries.length; i++) {
                    var entry = entries[i]
                    if (entry.name && entry.cmd) {
                        var aliases = entry.names && entry.names.length ? entry.names : [entry.name]
                        var collides = false
                        for (var alias = 0; alias < aliases.length; alias++) {
                            if (usedNames["$" + aliases[alias].toLowerCase()]) {
                                collides = true
                                break
                            }
                        }
                        var suffix = (entry.id || entry.cmd).replace(/\.desktop$/i, "")
                        suffix = suffix.indexOf("wine-") === 0 ? "Wine" : suffix.split(".").pop()
                        var appName = collides ? entry.name + " (" + suffix + ")" : entry.name
                        var pinAliases = collides ? aliases.map(function(a) { return a + " (" + suffix + ")" }) : aliases
                        var isPinned = startMenu.pinIndex(appName, pinAliases) >= 0

                        var appData = {
                            name: appName,
                            cmd: entry.cmd,
                            icon: entry.icon,
                            pinned: isPinned,
                            technical: entry.technical === true,
                            customIcon: false
                        }

                        // Existing name-based overrides also work after a language switch.
                        var originalName = appData.name
                        if (!appReplace.hasOverride(originalName)) {
                            for (var aliasIndex = 0; aliasIndex < aliases.length; aliasIndex++) {
                                if (appReplace.hasOverride(aliases[aliasIndex])) { appData.name = aliases[aliasIndex]; break }
                            }
                        }
                        appData = appReplace.applyOverride(appData)
                        appData.name = originalName
                        if (customByCommand[entry.cmd]) {
                            appData.icon = customByCommand[entry.cmd].icon
                            appData.customIcon = true
                        }
                        appData.desktopPath = entry.desktopPath || ""
                        appData.pinAliases = JSON.stringify(pinAliases)
                        appData.terms = aliases.concat(entry.terms || []).join(" ")

                        usedNames["$" + appName.toLowerCase()] = true
                        for (var usedAlias = 0; usedAlias < pinAliases.length; usedAlias++)
                            usedNames["$" + pinAliases[usedAlias].toLowerCase()] = true

                        if (isPinned) {
                            pinnedApps.push(appData)
                        } else {
                            unpinnedApps.push(appData)
                        }
                    }
                }

                // Preserve the saved pin order independently of translated labels.
                pinnedApps.sort(function(a, b) {
                    return startMenu.pinIndex(a.name, JSON.parse(a.pinAliases)) - startMenu.pinIndex(b.name, JSON.parse(b.pinAliases))
                })
                // Erst gepinnte, dann ungepinnte Apps hinzufügen
                for (var j = 0; j < pinnedApps.length; j++) {
                    allAppsModel.append(pinnedApps[j])
                }
                for (var m = 0; m < unpinnedApps.length; m++) {
                    allAppsModel.append(unpinnedApps[m])
                }

                console.log("Loaded", allAppsModel.count, "apps (" + pinnedApps.length + " pinned)")
                startMenu.updateFilteredApps()
            }
        }
    }

    Process {
        id: userProc
        command: ["whoami"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: startMenu.currentUser = this.text.trim()
        }
    }

    Process {
        id: avatarProc
        command: ["bash", "-c", `
            for path in ~/.face ~/.face.icon /var/lib/AccountsService/icons/$USER; do
                if [ -f "$path" ]; then echo "$path"; exit 0; fi
            done
            echo ""
        `]
        running: true
        stdout: StdioCollector {
            onStreamFinished: {
                var path = this.text.trim()
                if (path.length > 0) startMenu.userAvatar = "file://" + path
            }
        }
    }

    Item {
        anchors.fill: parent
        clip: true

        MouseArea {
            anchors.fill: parent
            z: 1000
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onPressed: {
                startAppContextMenu.visible = false
                startSidebarContextMenu.visible = false
                mouse.accepted = false
            }
        }

        Rectangle {
            anchors.fill: parent
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdStartMenu; title: "quickshell-startmenu"; active: startMenu.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdStartMenu.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdStartMenu.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
        }

        Column {
            anchors.fill: parent
            spacing: 0

            // Content area: Sidebar + Inhaltsbereich
            Row {
                width: parent.width
                height: parent.height - 70  // 70 für Footer
                layoutDirection: settingsMenu.startMenuSidebarPosition === "right" ? Qt.RightToLeft : Qt.LeftToRight

                // === SIDEBAR ===
                Item {
                    width: settingsMenu.startMenuSidebarPosition === "hidden" ? 0 : 215
                    height: parent.height
                    visible: settingsMenu.startMenuSidebarPosition !== "hidden"

                    Rectangle {
                        anchors.fill: parent
                        color: settingsMenu.darkMode ? Qt.rgba(0.09, 0.09, 0.09, 1) : Qt.rgba(0.88, 0.88, 0.88, 1)
                    }
                    Rectangle {
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: 1
                        color: settingsMenu.darkMode ? "#2a2a2a" : "#c8c8c8"
                    }
                    // Right click on the bar itself (not on its entries, which swallow the right button): hide or move it
                    MouseArea {
                        id: sidebarBarArea
                        anchors.fill: parent
                        acceptedButtons: Qt.RightButton
                        onClicked: function(mouse) { startSidebarContextMenu.openFor(sidebarBarArea, mouse.x, mouse.y) }
                    }

                    Column {
                        anchors.fill: parent
                        anchors.topMargin: 20
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        spacing: 4

                        // Nav-Items
                        Repeater {
                            model: ListModel {
                                ListElement { sectionId: "allApps";      icon: "img/Win11-dark/actions/symbolic/view-app-grid-symbolic.svg" }
                                ListElement { sectionId: "personalized"; icon: "img/Win11-dark/actions/symbolic/ephy-starred-symbolic.svg" }
                            }
                            delegate: Rectangle {
                                id: sideNavRect
                                width: parent.width
                                height: 44
                                radius: 6
                                visible: sectionId === "allApps" ? settingsMenu.startMenuShowAllApps : settingsMenu.startMenuShowPersonalized
                                property bool isActive: startMenu.currentSection === sectionId
                                color: isActive ? (settingsMenu.darkMode ? "#2a2a2a" : "#d0d0d0")
                                               : sideNavMouse.containsMouse ? (settingsMenu.darkMode ? "#1e1e1e" : "#dedede") : "transparent"

                                Rectangle {
                                    visible: sideNavRect.isActive
                                    width: 3; height: 22; radius: 2
                                    color: settingsMenu.accentColor
                                    anchors.left: parent.left
                                    anchors.leftMargin: 4
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                                Row {
                                    anchors.fill: parent
                                    anchors.leftMargin: 14
                                    spacing: 10
                                    Image {
                                        source: icon
                                        width: 18; height: 18
                                        sourceSize.width: 18; sourceSize.height: 18
                                        fillMode: Image.PreserveAspectFit
                                        anchors.verticalCenter: parent.verticalCenter
                                        smooth: true; antialiasing: true; mipmap: true
                                        layer.enabled: !settingsMenu.darkMode
                                        layer.smooth: true
                                        layer.effect: ColorOverlay { color: "#000000" }
                                    }
                                    Text {
                                        text: Lang.get("shell." + sectionId, settingsMenu.uiLanguage)
                                        font.pixelSize: UiI.UiScale.px(13)
                                        color: settingsMenu.darkMode ? "#ccc" : "#333"
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                                MouseArea {
                                    id: sideNavMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: function(mouse) { if (mouse.button === Qt.LeftButton) startMenu.currentSection = sectionId }
                                }
                            }
                        }

                        // Trennlinie
                        Rectangle {
                            width: parent.width
                            height: 1
                            color: settingsMenu.darkMode ? "#2a2a2a" : "#c8c8c8"
                        }

                        // Ordner-Links
                        Repeater {
                            model: ListModel {
                                ListElement { icon: "img/Win11-dark/places/symbolic/user-desktop-symbolic.svg";      xdgKey: "DESKTOP" }
                                ListElement { icon: "img/Win11-dark/places/symbolic/folder-documents-symbolic.svg";  xdgKey: "DOCUMENTS" }
                                ListElement { icon: "img/Win11-dark/places/symbolic/folder-download-symbolic.svg";   xdgKey: "DOWNLOAD" }
                                ListElement { icon: "img/Win11-dark/places/symbolic/folder-pictures-symbolic.svg";   xdgKey: "PICTURES" }
                                ListElement { icon: "img/Win11-dark/places/symbolic/folder-music-symbolic.svg";      xdgKey: "MUSIC" }
                                ListElement { icon: "img/Win11-dark/places/symbolic/folder-videos-symbolic.svg";     xdgKey: "VIDEOS" }
                            }
                            delegate: Rectangle {
                                width: parent.width
                                height: 42
                                radius: 6
                                visible: {
                                    if (xdgKey === "DESKTOP")   return settingsMenu.startMenuShowDesktop
                                    if (xdgKey === "DOCUMENTS") return settingsMenu.startMenuShowDocuments
                                    if (xdgKey === "DOWNLOAD")  return settingsMenu.startMenuShowDownloads
                                    if (xdgKey === "PICTURES")  return settingsMenu.startMenuShowPictures
                                    if (xdgKey === "MUSIC")     return settingsMenu.startMenuShowMusic
                                    if (xdgKey === "VIDEOS")    return settingsMenu.startMenuShowVideos
                                    return true
                                }
                                color: folderMouse.containsMouse ? (settingsMenu.darkMode ? "#1e1e1e" : "#dedede") : "transparent"

                                Row {
                                    anchors.fill: parent
                                    anchors.leftMargin: 14
                                    spacing: 10
                                    Image {
                                        source: icon
                                        width: 18; height: 18
                                        sourceSize.width: 18; sourceSize.height: 18
                                        fillMode: Image.PreserveAspectFit
                                        anchors.verticalCenter: parent.verticalCenter
                                        smooth: true; antialiasing: true; mipmap: true
                                        layer.enabled: !settingsMenu.darkMode
                                        layer.smooth: true
                                        layer.effect: ColorOverlay { color: "#000000" }
                                    }
                                    Text {
                                        text: Lang.get("shell.folder." + xdgKey, settingsMenu.uiLanguage)
                                        font.pixelSize: UiI.UiScale.px(13)
                                        color: settingsMenu.darkMode ? "#aaa" : "#555"
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                                MouseArea {
                                    id: folderMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: function(mouse) {
                                        if (mouse.button !== Qt.LeftButton) return
                                        var key = xdgKey
                                        Qt.createQmlObject(
                                            'import Quickshell.Io; Process { command: ["bash", "-c", "xdg-open \\"$(xdg-user-dir ' + key + ')\\" & disown"]; running: true }',
                                            startMenu
                                        )
                                        startMenu.visible = false
                                    }
                                }
                            }
                        }
                    }

                }  // Ende Sidebar

                // === RECHTER INHALTSBEREICH ===
                Item {
                    width: settingsMenu.startMenuSidebarPosition === "hidden" ? parent.width : parent.width - 215
                    height: parent.height

                    // "Alle Apps" Ansicht
                    Item {
                        anchors.fill: parent
                        visible: startMenu.currentSection === "allApps"

                        Column {
                            anchors.fill: parent
                            anchors.leftMargin: 20
                            anchors.rightMargin: 20
                            anchors.topMargin: 20
                            anchors.bottomMargin: 0
                            spacing: 10

            Rectangle {
                width: parent.width
                height: 40
                radius: 6
                color: settingsMenu.darkMode ? "#2a2a2a" : "#f0f0f0"

                Text {
                    // Right of the search field, next to the app count (the left side is the search input).
                    id: techAppsLabel
                    anchors.right: appCountLabel.left
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.rightMargin: 14
                    z: 2
                    text: Lang.get("shell.showTechnicalApps", settingsMenu.uiLanguage) + (startMenu.showTechnicalApps ? " ✓" : "")
                    color: settingsMenu.darkMode ? "#bbb" : "#555"
                    font.pixelSize: UiI.UiScale.px(10)
                    MouseArea {
                        anchors.fill: parent
                        onClicked: startMenu.showTechnicalApps = !startMenu.showTechnicalApps
                    }
                }

                Text {
                    id: appCountLabel
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.rightMargin: 10
                    text: {
                        var visible = 0
                        for (var i = 0; i < allAppsModel.count; i++) {
                            var app = allAppsModel.get(i)
                            if ((startMenu.searchText.length > 0 || startMenu.showTechnicalApps || !app.technical || app.pinned) && (startMenu.searchText.length === 0 || startMenu.searchMatches(app.name, app.terms))) {
                                visible++
                            }
                        }
                        return visible + " Apps"
                    }
                    color: settingsMenu.darkMode ? "#999" : "#666"
                    font.pixelSize: UiI.UiScale.px(10)
                }

                Rectangle {
                    width: parent.width
                    height: 2
                    anchors.bottom: parent.bottom
                    color: settingsMenu.accentColor
                }

                Row {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 10

                    Image {
                        anchors.verticalCenter: parent.verticalCenter
                        source: "img/Win11-dark/actions/symbolic/edit-find-symbolic.svg"
                        width: 18
                        height: 18
                        sourceSize.width: 18
                        sourceSize.height: 18
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                        antialiasing: true
                        mipmap: true
                        layer.enabled: !settingsMenu.darkMode
                        layer.smooth: true
                        layer.effect: ColorOverlay { color: "#000000" }
                    }

                    TextInput {
                        id: searchInput
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 40
                        font.pixelSize: UiI.UiScale.px(14)
                        color: settingsMenu.darkMode ? "#ccc" : "#1a1a1a"
                        text: startMenu.searchText
                        onTextChanged: startMenu.searchText = text

                        onActiveFocusChanged: {
                            console.log("=== searchInput focus changed:", activeFocus)
                        }

                        Keys.onPressed: function(event) {
                            console.log("=== searchInput received key:", event.key, "focus:", activeFocus, "text:", event.text)

                            // ENTER behandeln (muss VOR der text.length Prüfung kommen!)
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                console.log("=== ENTER in searchInput! selectedAppIndex:", startMenu.selectedAppIndex)
                                // Starte die App am selectedAppIndex direkt
                                if (startMenu.selectedAppIndex >= 0 && startMenu.selectedAppIndex < allAppsModel.count) {
                                    var app = allAppsModel.get(startMenu.selectedAppIndex)
                                    if (app) {
                                        console.log("=== Starting app:", app.name, "cmd:", app.cmd)
                                        panelWindow.launchOrFocus(app.name, app.cmd, app.desktopPath)
                                        startMenu.visible = false
                                    } else {
                                        console.log("=== ERROR: No app at index:", startMenu.selectedAppIndex)
                                    }
                                } else {
                                    console.log("=== ERROR: Invalid selectedAppIndex:", startMenu.selectedAppIndex)
                                }
                                event.accepted = true
                                return
                            }

                            // Escape behandeln
                            if (event.key === Qt.Key_Escape) {
                                startMenu.visible = false
                                event.accepted = true
                                return
                            }

                            // Tab behandeln
                            if (event.key === Qt.Key_Tab) {
                                keyHandler.forceActiveFocus()
                                event.accepted = true
                                return
                            }

                            // Pfeiltasten behandeln - Navigation SOFORT ausführen
                            if (event.key === Qt.Key_Down || event.key === Qt.Key_Up ||
                                event.key === Qt.Key_Left || event.key === Qt.Key_Right) {
                                console.log("=== Arrow key pressed in searchInput, executing navigation immediately")
                                startMenu.keyboardNavigation = true

                                // Finde alle sichtbaren Indizes
                                var visibleIndices = []
                                for (var i = 0; i < allAppsModel.count; i++) {
                                    var app = allAppsModel.get(i)
                                    if ((startMenu.searchText.length > 0 || startMenu.showTechnicalApps || !app.technical || app.pinned) && (startMenu.searchText.length === 0 || startMenu.searchMatches(app.name, app.terms))) {
                                        visibleIndices.push(i)
                                    }
                                }

                                if (visibleIndices.length > 0) {
                                    // Finde aktuelle Position
                                    var currentPos = visibleIndices.indexOf(startMenu.selectedAppIndex)
                                    if (currentPos === -1) currentPos = 0

                                    // Navigation ausführen
                                    var newPos = currentPos
                                    if (event.key === Qt.Key_Down) {
                                        newPos = currentPos + 6
                                    } else if (event.key === Qt.Key_Up) {
                                        newPos = currentPos - 6
                                    } else if (event.key === Qt.Key_Right) {
                                        newPos = currentPos + 1
                                    } else if (event.key === Qt.Key_Left) {
                                        newPos = currentPos - 1
                                    }

                                    // Prüfe ob neue Position gültig ist
                                    if (newPos >= 0 && newPos < visibleIndices.length) {
                                        startMenu.selectedAppIndex = visibleIndices[newPos]
                                    }
                                }

                                // Jetzt Fokus wechseln für weitere Navigation
                                keyHandler.forceActiveFocus()
                                event.accepted = true
                                return
                            }

                            // Normale Buchstaben/Zahlen - bleiben im Suchfeld
                            // (wird automatisch vom TextInput behandelt)
                        }

                        Text {
                            visible: parent.text.length === 0
                            text: Lang.get("shell.searchPlaceholder", settingsMenu.uiLanguage)
                            // Leave room for the technical-apps switch and the app count on the right (they grow with the text size).
                            width: Math.max(60, parent.width - techAppsLabel.width - appCountLabel.width - 70)
                            elide: Text.ElideRight
                            font.pixelSize: UiI.UiScale.px(14)
                            color: settingsMenu.darkMode ? "#999" : "#666"
                        }
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: parent.height - 50  // Dynamisch: alles außer Suchfeld
                color: "transparent"
                clip: true

                Flickable {
                    id: appsFlickable
                    anchors.fill: parent
                    contentHeight: appsColumn.height
                    boundsBehavior: Flickable.StopAtBounds

                    Column {
                        id: appsColumn
                        width: parent.width
                        spacing: 15
                        bottomPadding: 0  // Kein Padding unten

                        Text {
                            text: {
                                if (startMenu.searchText.length > 0) return Lang.get("shell.searchResults", settingsMenu.uiLanguage)
                                return Lang.get("shell.pinned", settingsMenu.uiLanguage)
                            }
                            font.pixelSize: UiI.UiScale.px(12)
                            font.bold: true
                            color: settingsMenu.darkMode ? "#ccc" : "#333"
                            visible: {
                                // Zeige Header wenn es sichtbare pinned Apps gibt ODER bei Suche
                                if (startMenu.searchText.length > 0) return true
                                for (var i = 0; i < allAppsModel.count; i++) {
                                    var app = allAppsModel.get(i)
                                    if (app.pinned) return true
                                }
                                return false
                            }
                        }

                        Item {
                            width: parent.width
                            height: startMenu.searchText.length === 0 ? pinnedGridLayout.height : 0
                            visible: startMenu.searchText.length === 0

                            property int draggedIndex: -1
                            property int dropTargetIndex: -1

                            Grid {
                                id: pinnedGridLayout
                                width: parent.width
                                columns: 6
                                rowSpacing: 10
                                columnSpacing: 10

                                Repeater {
                                    model: allAppsModel

                                    delegate: Item {
                                        width: 80
                                        height: 90
                                        visible: pinned

                                        property int visualIndex: {
                                            // Berechne den visuellen Index nur für gepinnte Items
                                            var count = 0
                                            for (var i = 0; i < index; i++) {
                                                if (allAppsModel.get(i).pinned) count++
                                            }
                                            return count
                                        }

                                        property var gridParent: pinnedGridLayout.parent
                                        property bool isBeingDragged: gridParent.draggedIndex === visualIndex
                                        property bool isDropTarget: gridParent.dropTargetIndex === visualIndex && !isBeingDragged

                                    Rectangle {
                                        id: appItem
                                        anchors.fill: parent
                                        radius: settingsMenu.borderRadius

                                        property bool hovered: false

                                        color: {
                                            if (isDropTarget) return settingsMenu.darkMode ? "#3a3a3a" : "#e0e0e0"
                                            // Zeige Highlight wenn gehovered ODER wenn selektiert (egal ob Keyboard oder Maus)
                                            if (hovered || index === startMenu.selectedAppIndex) return settingsMenu.darkMode ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.05)
                                            return "transparent"
                                        }

                                        Behavior on color { ColorAnimation { duration: 150 } }

                                        opacity: isBeingDragged ? 0.3 : 1.0
                                        scale: {
                                            if (isBeingDragged) return 0.9
                                            if (dragArea.draggedToTaskbar) return 0.8
                                            return 1.0
                                        }

                                        Behavior on opacity { NumberAnimation { duration: 100 } }
                                        Behavior on scale { NumberAnimation { duration: 100 } }

                                        // Drag support for taskbar
                                        Drag.active: dragArea.drag.active
                                        Drag.dragType: Drag.Automatic
                                        Drag.supportedActions: Qt.CopyAction
                                        Drag.mimeData: {
                                            "text/plain": name + "|" + cmd + "|" + icon + "|" + (customIcon ? "true" : "false")
                                        }

                                        // Drop indicator
                                        Rectangle {
                                            anchors.fill: parent
                                            radius: settingsMenu.borderRadius
                                            color: "transparent"
                                            border.color: settingsMenu.accentColor
                                            border.width: 2
                                            visible: isDropTarget
                                        }

                                        Column {
                                            anchors.centerIn: parent
                                            spacing: 8

                                            Rectangle {
                                                width: 48
                                                height: 48
                                                radius: 10
                                                color: settingsMenu.darkMode ? "#3a3a3a" : "#d0d0d0"
                                                anchors.horizontalCenter: parent.horizontalCenter

                                                AppIcon {
                                                    anchors.centerIn: parent
                                                    iconName: icon
                                                    isCustomIcon: customIcon
                                                    windowsApp: (cmd || "").indexOf("windoesnot-winmode launch") === 0
                                                    width: 32
                                                    height: 32
                                                }
                                            }

                                            Text {
                                                id: pinnedGridLabel
                                                text: name
                                                font.pixelSize: UiI.UiScale.px(11)
                                                color: settingsMenu.darkMode ? "#ccc" : "#333"
                                                anchors.horizontalCenter: parent.horizontalCenter
                                                elide: Text.ElideRight
                                                width: 70
                                                horizontalAlignment: Text.AlignHCenter
                                            }
                                        }

                                        MouseArea {
                                            id: dragArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            ToolTip {
                                                id: pinnedGridTip
                                                visible: dragArea.containsMouse && !dragArea.pressed && pinnedGridLabel.truncated
                                                delay: 650
                                                timeout: -1
                                                text: name
                                                contentItem: Text { text: pinnedGridTip.text; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124"; font.pixelSize: UiI.UiScale.px(12) }
                                                background: Rectangle {
                                                    color: settingsMenu.darkMode ? "#2a2a2a" : "#f0f0f0"
                                                    border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
                                                    radius: 6
                                                }
                                            }
                                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                                            preventStealing: true

                                            property bool dragActive: false
                                            property point dragStartPos
                                            property int dragThreshold: 15
                                            property var grid: pinnedGridLayout.parent
                                            property int myVisualIndex: visualIndex
                                            property string myName: name
                                            property string myCmd: cmd
                                            property string myIcon: icon
                                            property bool myCustomIcon: customIcon
                                            property bool draggedToTaskbar: false
                                            property point lastMousePos

                                            onEntered: {
                                                // Setze ERST selectedIndex, DANN hovered - so gibt's keinen Flash
                                                startMenu.selectedAppIndex = index
                                                appItem.hovered = true
                                                startMenu.keyboardNavigation = false
                                            }
                                            onExited: {
                                                appItem.hovered = false
                                            }

                                            onPressed: function(mouse) {
                                                if (mouse.button === Qt.LeftButton) {
                                                    dragStartPos = Qt.point(mouse.x, mouse.y)
                                                    lastMousePos = Qt.point(mouse.x, mouse.y)
                                                    dragActive = false
                                                    draggedToTaskbar = false
                                                    myVisualIndex = visualIndex
                                                    myName = name
                                                    myCmd = cmd
                                                    myIcon = icon
                                                    myCustomIcon = customIcon
                                                    mouse.accepted = true
                                                }
                                            }

                                            onPositionChanged: function(mouse) {
                                                if (mouse.buttons & Qt.LeftButton) {
                                                    lastMousePos = Qt.point(mouse.x, mouse.y)
                                                    var dx = mouse.x - dragStartPos.x
                                                    var dy = mouse.y - dragStartPos.y
                                                    var distance = Math.sqrt(dx * dx + dy * dy)

                                                    if (!dragActive && distance > dragThreshold) {
                                                        dragActive = true
                                                        if (pinned) {
                                                            grid.draggedIndex = myVisualIndex
                                                        }
                                                    }

                                                    if (dragActive) {
                                                        // Check if dragging towards taskbar (nach unten)
                                                        if (dy > 100) {  // Mehr als 100px nach unten
                                                            draggedToTaskbar = true
                                                            grid.dropTargetIndex = -1  // Kein Reorder-Target
                                                        } else {
                                                            draggedToTaskbar = false
                                                            if (pinned) {
                                                                // Reordering innerhalb Grid
                                                                var globalPos = mapToItem(pinnedGridLayout, mouse.x, mouse.y)
                                                                var col = Math.max(0, Math.min(5, Math.floor(globalPos.x / 90)))
                                                                var row = Math.max(0, Math.floor(globalPos.y / 100))
                                                                var targetIdx = row * 6 + col

                                                                var pinnedCount = 0
                                                                for (var i = 0; i < allAppsModel.count; i++) {
                                                                    if (allAppsModel.get(i).pinned) pinnedCount++
                                                                }

                                                                if (targetIdx >= pinnedCount) {
                                                                    targetIdx = pinnedCount - 1
                                                                }
                                                                if (targetIdx < 0) {
                                                                    targetIdx = 0
                                                                }

                                                                if (targetIdx !== grid.dropTargetIndex && targetIdx !== myVisualIndex) {
                                                                    grid.dropTargetIndex = targetIdx
                                                                }
                                                            }
                                                        }
                                                    }
                                                }
                                            }

                                            onReleased: function(mouse) {
                                                var wasActive = dragActive
                                                var droppedOnTaskbar = draggedToTaskbar

                                                if (wasActive && droppedOnTaskbar) {
                                                    // Dropped on taskbar
                                                    console.log("Dropped on taskbar:", myName)
                                                    panelWindow.addToTaskbar(myName, myCmd, myIcon, myCustomIcon)
                                                } else if (wasActive && pinned && grid.dropTargetIndex !== -1 && grid.dropTargetIndex !== myVisualIndex) {
                                                    // Reordering
                                                    console.log("Reordering from", myVisualIndex, "to", grid.dropTargetIndex)
                                                    startMenu.reorderPinnedApps(myVisualIndex, grid.dropTargetIndex)
                                                } else if (!wasActive) {
                                                    // Normaler Klick
                                                    if (mouse.button === Qt.RightButton) {
                                                        startAppContextMenu.openFor(myName, pinned, desktopPath, myCmd, myIcon, myCustomIcon, dragArea)
                                                    } else if (mouse.button === Qt.LeftButton) {
                                                        startAppContextMenu.visible = false
                                                        panelWindow.launchOrFocus(myName, myCmd, desktopPath)
                                                        startMenu.visible = false
                                                    }
                                                }
                                                dragActive = false
                                                draggedToTaskbar = false
                                                grid.draggedIndex = -1
                                                grid.dropTargetIndex = -1
                                            }

                                            onCanceled: {
                                                dragActive = false
                                                draggedToTaskbar = false
                                                grid.draggedIndex = -1
                                                grid.dropTargetIndex = -1
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        }

                        Text {
                            text: startMenu.searchText.length > 0 ? Lang.get("shell.pinned", settingsMenu.uiLanguage) : Lang.get("shell.allApps", settingsMenu.uiLanguage)
                            font.pixelSize: UiI.UiScale.px(12)
                            font.bold: true
                            color: settingsMenu.darkMode ? "#ccc" : "#333"
                            visible: {
                                // Bei Suche: Zeige "Angeheftet" nur wenn es gefilterte pinned Apps gibt
                                if (startMenu.searchText.length > 0) {
                                    for (var i = 0; i < allAppsModel.count; i++) {
                                        var app = allAppsModel.get(i)
                                        if (app.pinned && startMenu.searchMatches(app.name, app.terms)) {
                                            return true
                                        }
                                    }
                                    return false
                                }
                                // Ohne Suche: Zeige "Alle Apps"
                                return true
                            }
                        }

                        Grid {
                            width: parent.width
                            columns: 6
                            rowSpacing: 10
                            columnSpacing: 10

                            Repeater {
                                model: allAppsModel

                                delegate: Item {
                                    width: 80
                                    height: 90

                                    // Bei Suche: Alle matchenden, ohne Suche: Nur unpinned
                                    visible: {
                                        if (startMenu.searchText.length > 0) {
                                            return startMenu.searchMatches(name, model.terms)
                                        }
                                        return !pinned && (startMenu.showTechnicalApps || model.technical !== true)
                                    }

                                    Rectangle {
                                        id: allAppItem
                                        anchors.fill: parent
                                        radius: settingsMenu.borderRadius

                                        property bool hovered: false

                                        color: {
                                            // Zeige Highlight wenn gehovered ODER wenn selektiert (egal ob Keyboard oder Maus)
                                            if (hovered || index === startMenu.selectedAppIndex) return settingsMenu.darkMode ? Qt.rgba(1, 1, 1, 0.05) : Qt.rgba(0, 0, 0, 0.05)
                                            return "transparent"
                                        }

                                        scale: allAppDragArea.draggedToTaskbar ? 0.8 : 1.0

                                        Behavior on scale { NumberAnimation { duration: 100 } }
                                        Behavior on color { ColorAnimation { duration: 150 } }

                                        Column {
                                            anchors.centerIn: parent
                                            spacing: 8

                                            Rectangle {
                                                width: 48
                                                height: 48
                                                radius: 10
                                                color: allAppItem.hovered ? (settingsMenu.darkMode ? "#4a4a4a" : "#d0d0d0") : (settingsMenu.darkMode ? "#3a3a3a" : "#e0e0e0")
                                                anchors.horizontalCenter: parent.horizontalCenter

                                                Behavior on color { ColorAnimation { duration: 150 } }

                                                AppIcon {
                                                    anchors.centerIn: parent
                                                    iconName: icon
                                                    isCustomIcon: customIcon
                                                    windowsApp: (cmd || "").indexOf("windoesnot-winmode launch") === 0
                                                    width: 32
                                                    height: 32
                                                }
                                            }

                                            Text {
                                                id: allAppLabel
                                                text: name
                                                font.pixelSize: UiI.UiScale.px(11)
                                                color: settingsMenu.darkMode ? "#ccc" : "#333"
                                                anchors.horizontalCenter: parent.horizontalCenter
                                                elide: Text.ElideRight
                                                width: 70
                                                horizontalAlignment: Text.AlignHCenter
                                            }
                                        }

                                        MouseArea {
                                            id: allAppDragArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            ToolTip {
                                                id: allAppTip
                                                visible: allAppDragArea.containsMouse && !allAppDragArea.pressed && allAppLabel.truncated
                                                delay: 650
                                                timeout: -1
                                                text: name
                                                contentItem: Text { text: allAppTip.text; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124"; font.pixelSize: UiI.UiScale.px(12) }
                                                background: Rectangle {
                                                    color: settingsMenu.darkMode ? "#2a2a2a" : "#f0f0f0"
                                                    border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
                                                    radius: 6
                                                }
                                            }
                                            acceptedButtons: Qt.LeftButton | Qt.RightButton

                                            property bool dragActive: false
                                            property point dragStartPos
                                            property int dragThreshold: 15
                                            property string myName: name
                                            property string myCmd: cmd
                                            property string myIcon: icon
                                            property bool myCustomIcon: customIcon
                                            property bool draggedToTaskbar: false

                                            onEntered: {
                                                // Setze ERST selectedIndex, DANN hovered - so gibt's keinen Flash
                                                startMenu.selectedAppIndex = index
                                                allAppItem.hovered = true
                                                startMenu.keyboardNavigation = false
                                            }
                                            onExited: {
                                                allAppItem.hovered = false
                                            }

                                            onPressed: function(mouse) {
                                                if (mouse.button === Qt.LeftButton) {
                                                    dragStartPos = Qt.point(mouse.x, mouse.y)
                                                    dragActive = false
                                                    draggedToTaskbar = false
                                                    myName = name
                                                    myCmd = cmd
                                                    myIcon = icon
                                                    myCustomIcon = customIcon
                                                    mouse.accepted = true
                                                }
                                            }

                                            onPositionChanged: function(mouse) {
                                                if (mouse.buttons & Qt.LeftButton) {
                                                    var dx = mouse.x - dragStartPos.x
                                                    var dy = mouse.y - dragStartPos.y
                                                    var distance = Math.sqrt(dx * dx + dy * dy)

                                                    if (!dragActive && distance > dragThreshold) {
                                                        dragActive = true
                                                    }

                                                    if (dragActive) {
                                                        // Check if dragging down (towards taskbar)
                                                        // Wenn Y stark positiv ist, wird nach unten gedraggt
                                                        if (dy > 100) {  // Mehr als 100px nach unten
                                                            draggedToTaskbar = true
                                                        } else {
                                                            draggedToTaskbar = false
                                                        }
                                                    }
                                                }
                                            }

                                            onReleased: function(mouse) {
                                                var wasActive = dragActive
                                                var droppedOnTaskbar = draggedToTaskbar

                                                if (wasActive && droppedOnTaskbar) {
                                                    // Dropped on taskbar
                                                    console.log("Dropped on taskbar:", myName)
                                                    panelWindow.addToTaskbar(myName, myCmd, myIcon, myCustomIcon)
                                                } else if (!wasActive) {
                                                    // Normaler Klick
                                                    if (mouse.button === Qt.RightButton) {
                                                        startAppContextMenu.openFor(myName, pinned, desktopPath, myCmd, myIcon, myCustomIcon, allAppDragArea)
                                                    } else {
                                                        startAppContextMenu.visible = false
                                                        panelWindow.launchOrFocus(myName, myCmd, desktopPath)
                                                        startMenu.visible = false
                                                    }
                                                }
                                                dragActive = false
                                                draggedToTaskbar = false
                                            }

                                            onCanceled: {
                                                dragActive = false
                                                draggedToTaskbar = false
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Custom Scrollbar Indicator - nur wenn nötig
                Rectangle {
                    id: appsScrollIndicator
                    anchors.right: parent.right
                    anchors.rightMargin: 0
                    y: {
                        if (appsScrollIndicatorArea.drag.active) {
                            return appsScrollIndicatorArea.drag.target.y
                        } else {
                            var scrollRange = appsFlickable.height - height - 4
                            var maxScroll = 1 - appsFlickable.visibleArea.heightRatio
                            if (maxScroll <= 0) return 2
                            var normalizedPosition = appsFlickable.visibleArea.yPosition / maxScroll
                            return normalizedPosition * scrollRange + 2
                        }
                    }
                    width: 6
                    height: Math.max(30, appsFlickable.visibleArea.heightRatio * (appsFlickable.height - 4))
                    radius: 3
                    color: settingsMenu.accentColor
                    opacity: appsFlickable.moving || appsScrollIndicatorArea.containsMouse || appsScrollIndicatorArea.drag.active ? 0.8 : 0.4
                    visible: appsFlickable.contentHeight > appsFlickable.height

                    Behavior on opacity {
                        NumberAnimation { duration: 150 }
                    }

                    MouseArea {
                        id: appsScrollIndicatorArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor

                        drag.target: appsScrollIndicator
                        drag.axis: Drag.YAxis
                        drag.minimumY: 2
                        drag.maximumY: appsFlickable.height - appsScrollIndicator.height - 2

                        onPositionChanged: {
                            if (drag.active) {
                                var availableHeight = appsFlickable.height - appsScrollIndicator.height - 4
                                var scrollRatio = (appsScrollIndicator.y - 2) / availableHeight
                                var maxContentY = appsFlickable.contentHeight - appsFlickable.height
                                appsFlickable.contentY = scrollRatio * maxContentY
                            }
                        }
                    }
                }
            }
                        }  // Ende Column (allApps)
                    }  // Ende Item (allApps Ansicht)

                    // "Personalisiert" Ansicht
                    Item {
                        anchors.fill: parent
                        visible: startMenu.currentSection === "personalized"

                        Flickable {
                            anchors.fill: parent
                            contentHeight: personalizedColumn.height
                            boundsBehavior: Flickable.StopAtBounds
                            clip: true

                            Column {
                                id: personalizedColumn
                                width: parent.width
                                topPadding: 20
                                spacing: 15

                                Text {
                                    text: Lang.get("shell.pinned", settingsMenu.uiLanguage)
                                    font.pixelSize: UiI.UiScale.px(12)
                                    font.bold: true
                                    color: settingsMenu.darkMode ? "#ccc" : "#333"
                                    leftPadding: 20
                                    visible: {
                                        for (var i = 0; i < allAppsModel.count; i++) {
                                            if (allAppsModel.get(i).pinned) return true
                                        }
                                        return false
                                    }
                                }

                                Grid {
                                    x: 20
                                    columns: 6
                                    rowSpacing: 10
                                    columnSpacing: 10
                                    visible: {
                                        for (var i = 0; i < allAppsModel.count; i++) {
                                            if (allAppsModel.get(i).pinned) return true
                                        }
                                        return false
                                    }

                                    Repeater {
                                        model: allAppsModel
                                        delegate: Item {
                                            width: 80
                                            height: 90
                                            visible: pinned

                                            Rectangle {
                                                id: persAppItem
                                                anchors.fill: parent
                                                radius: settingsMenu.borderRadius
                                                property bool hovered: false
                                                color: hovered ? (settingsMenu.darkMode ? Qt.rgba(1,1,1,0.07) : Qt.rgba(0,0,0,0.07)) : "transparent"
                                                Behavior on color { ColorAnimation { duration: 150 } }

                                                Column {
                                                    anchors.centerIn: parent
                                                    spacing: 8
                                                    Rectangle {
                                                        width: 48; height: 48; radius: 10
                                                        color: persAppItem.hovered ? (settingsMenu.darkMode ? "#4a4a4a" : "#d0d0d0") : (settingsMenu.darkMode ? "#3a3a3a" : "#e0e0e0")
                                                        anchors.horizontalCenter: parent.horizontalCenter
                                                        Behavior on color { ColorAnimation { duration: 150 } }
                                                        AppIcon {
                                                            anchors.centerIn: parent
                                                            iconName: icon
                                                            isCustomIcon: customIcon
                                                            windowsApp: (cmd || "").indexOf("windoesnot-winmode launch") === 0
                                                            width: 32; height: 32
                                                        }
                                                    }
                                                    Text {
                                                        id: pinnedAppLabel
                                                        text: name
                                                        font.pixelSize: UiI.UiScale.px(11)
                                                        color: settingsMenu.darkMode ? "#ccc" : "#333"
                                                        anchors.horizontalCenter: parent.horizontalCenter
                                                        elide: Text.ElideRight
                                                        width: 70
                                                        horizontalAlignment: Text.AlignHCenter
                                                    }
                                                }
                                                MouseArea {
                                                    id: pinnedAppMouseArea
                                                    anchors.fill: parent
                                                    hoverEnabled: true
                                                    ToolTip {
                                                        id: pinnedAppTip
                                                        visible: pinnedAppMouseArea.containsMouse && !pinnedAppMouseArea.pressed && pinnedAppLabel.truncated
                                                        delay: 650
                                                        timeout: -1
                                                        text: name
                                                        contentItem: Text { text: pinnedAppTip.text; color: settingsMenu.darkMode ? "#f2f2f2" : "#202124"; font.pixelSize: UiI.UiScale.px(12) }
                                                        background: Rectangle {
                                                            color: settingsMenu.darkMode ? "#2a2a2a" : "#f0f0f0"
                                                            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
                                                            radius: 6
                                                        }
                                                    }
                                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                                    onEntered: persAppItem.hovered = true
                                                    onExited: persAppItem.hovered = false
                                                    onClicked: function(mouse) {
                                                        if (mouse.button === Qt.RightButton) {
                                                            startAppContextMenu.openFor(name, pinned, desktopPath, cmd, icon, customIcon, this)
                                                        } else {
                                                            startAppContextMenu.visible = false
                                                            panelWindow.launchOrFocus(name, cmd, desktopPath)
                                                            startMenu.visible = false
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }

                                Rectangle {
                                    x: 20
                                    width: parent.width - 40
                                    height: 1
                                    color: settingsMenu.darkMode ? "#2a2a2a" : "#d0d0d0"
                                }

                                Text {
                                    text: Lang.get("shell.frequent", settingsMenu.uiLanguage)
                                    font.pixelSize: UiI.UiScale.px(12)
                                    font.bold: true
                                    color: settingsMenu.darkMode ? "#ccc" : "#333"
                                    leftPadding: 20
                                }

                                Text {
                                    text: Lang.get("shell.comingLater", settingsMenu.uiLanguage)
                                    font.pixelSize: UiI.UiScale.px(12)
                                    color: settingsMenu.darkMode ? "#555" : "#6e6e6e"
                                    font.italic: true
                                    leftPadding: 20
                                    bottomPadding: 20
                                }
                            }
                        }
                    }  // Ende Item (personalized)

                }  // Ende Item (rechter Bereich)
            }  // Ende Row (Content area)

            // Footer - volle Breite mit Border oben
            Rectangle {
                width: parent.width
                height: 70
                color: settingsMenu.darkMode ? "#2a2a2a" : "#f0f0f0"

                // Right click on the footer's free space (also beside the user name), but not on the avatar and the buttons,
                // which swallow the right button: the same sidebar menu as on the sidebar itself
                MouseArea {
                    id: footerBarArea
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: function(mouse) { startSidebarContextMenu.openFor(footerBarArea, mouse.x, mouse.y) }
                }

                // Border oben
                Rectangle {
                    width: parent.width
                    height: 1
                    anchors.top: parent.top
                    color: settingsMenu.darkMode ? "#3a3a3f" : "#d0d0d0"
                }

                Row {
                    anchors.fill: parent
                    anchors.leftMargin: 20
                    anchors.rightMargin: 20
                    anchors.topMargin: 15
                    anchors.bottomMargin: 15
                    spacing: 10

                    Row {
                        id: userRow
                        spacing: 10
                        anchors.verticalCenter: parent.verticalCenter

                        Rectangle {
                            width: 40
                            height: 40
                            radius: 20
                            color: settingsMenu.accentColor
                            anchors.verticalCenter: parent.verticalCenter

                            layer.enabled: true
                            layer.samples: 8

                            Image {
                                id: avatarImage
                                anchors.fill: parent
                                source: startMenu.userAvatar
                                fillMode: Image.PreserveAspectCrop
                                smooth: true
                                visible: status === Image.Ready
                            }

                            Text {
                                visible: avatarImage.status !== Image.Ready
                                anchors.centerIn: parent
                                text: startMenu.currentUser ? startMenu.currentUser.substring(0, 1).toUpperCase() : "U"
                                font.pixelSize: UiI.UiScale.px(16)
                                font.bold: true
                                color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                            }
                            // no sidebar menu on the avatar
                            MouseArea { anchors.fill: parent; acceptedButtons: Qt.RightButton }
                        }

                        Text {
                            text: startMenu.currentUser || "User"
                            font.pixelSize: UiI.UiScale.px(13)
                            color: settingsMenu.darkMode ? "#ccc" : "#333"
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    Item {
                        width: parent.width - userRow.width - powerRow.width - 30
                        height: 1
                    }

                    Row {
                        id: powerRow
                        spacing: 8
                        anchors.verticalCenter: parent.verticalCenter

                        Rectangle {
                            width: 40; height: 40; radius: 6
                            color: lockMouseArea.containsMouse ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"

                            Image {
                                anchors.centerIn: parent
                                source: "img/Win11-dark/status/symbolic/changes-prevent-symbolic.svg"
                                width: 20
                                height: 20
                                sourceSize.width: 20
                                sourceSize.height: 20
                                fillMode: Image.PreserveAspectFit
                                smooth: true
                                antialiasing: true
                                mipmap: true
                                layer.enabled: !settingsMenu.darkMode
                                layer.smooth: true
                                layer.effect: ColorOverlay { color: "#000000" }
                            }

                            Process {
                                id: lockProc
                                command: ["sh", "-c", "exec \"$HOME/.config/quickshell/default/hyprlock/lock.sh\""]
                                running: false
                            }

                            MouseArea {
                                id: lockMouseArea
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: function(mouse) {
                                    if (mouse.button !== Qt.LeftButton) return
                                    lockProc.running = true
                                    startMenu.visible = false
                                }
                            }
                        }

                        Rectangle {
                            width: 40; height: 40; radius: 6
                            color: rebootMouseArea.containsMouse ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"

                            Image {
                                anchors.centerIn: parent
                                source: "img/Win11-dark/status/symbolic/rotation-allowed-symbolic.svg"
                                width: 20
                                height: 20
                                sourceSize.width: 20
                                sourceSize.height: 20
                                fillMode: Image.PreserveAspectFit
                                smooth: true
                                antialiasing: true
                                mipmap: true
                                layer.enabled: !settingsMenu.darkMode
                                layer.smooth: true
                                layer.effect: ColorOverlay { color: "#000000" }
                            }

                            Process {
                                id: rebootProc
                                command: ["windoesnot-leave", "restart"]
                                running: false
                            }

                            MouseArea {
                                id: rebootMouseArea
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: function(mouse) { if (mouse.button === Qt.LeftButton) rebootProc.running = true }
                            }
                        }

                        Rectangle {
                            width: 40; height: 40; radius: 6
                            color: powerMouseArea.containsMouse ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"

                            Image {
                                anchors.centerIn: parent
                                source: "img/Win11-dark/status/symbolic/system-shutdown-symbolic.svg"
                                width: 20
                                height: 20
                                sourceSize.width: 20
                                sourceSize.height: 20
                                fillMode: Image.PreserveAspectFit
                                smooth: true
                                antialiasing: true
                                mipmap: true
                                layer.enabled: !settingsMenu.darkMode
                                layer.smooth: true
                                layer.effect: ColorOverlay { color: "#000000" }
                            }

                            Process {
                                id: poweroffProc
                                command: ["windoesnot-leave", "shutdown"]
                                running: false
                            }

                            MouseArea {
                                id: powerMouseArea
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: function(mouse) { if (mouse.button === Qt.LeftButton) powerConfirm.visible = true }
                            }
                        }
                    }
                }
            }
        }  // Ende Column (Main)
    }  // Ende Item (Clip Container)

    // The power button sits right beside the other footer icons: ask first.
    Rectangle {
        id: powerConfirm
        visible: false
        anchors.fill: parent
        z: 100
        radius: settingsMenu.borderRadius
        color: "#99000000"
        focus: visible
        Keys.onEscapePressed: visible = false
        Connections { target: startMenu; function onVisibleChanged() { powerConfirm.visible = false } }
        MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onClicked: powerConfirm.visible = false }
        Rectangle {
            anchors.centerIn: parent
            width: 340; height: 140; radius: settingsMenu.borderRadius
            color: settingsMenu.darkMode ? "#2b2b2b" : "#f3f3f3"
            MouseArea { anchors.fill: parent }
            Text {
                anchors { top: parent.top; topMargin: 26; horizontalCenter: parent.horizontalCenter }
                text: Lang.get("power.confirmShutdown", settingsMenu.uiLanguage)
                color: settingsMenu.darkMode ? "#ffffff" : "#000000"
                font.pixelSize: 17
            }
            Row {
                anchors { bottom: parent.bottom; bottomMargin: 20; horizontalCenter: parent.horizontalCenter }
                spacing: 12
                Repeater {
                    model: ["power.cancel", "power.shutdown"]
                    Rectangle {
                        width: 140; height: 38; radius: 6
                        color: index === 1 ? settingsMenu.accentColor : (settingsMenu.darkMode ? "#404040" : "#dddddd")
                        opacity: answer.containsMouse ? 0.85 : 1
                        Text {
                            anchors.centerIn: parent
                            text: Lang.get(modelData, settingsMenu.uiLanguage)
                            color: index === 1 || settingsMenu.darkMode ? "#ffffff" : "#000000"
                        }
                        MouseArea {
                            id: answer
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: { powerConfirm.visible = false; if (index === 1) poweroffProc.running = true }
                        }
                    }
                }
            }
        }
    }
}

// Start menu app actions. The menu stays anchored to the clicked tile while
// the Start menu remains visible behind it.
PopupWindow {
    id: startAppContextMenu
    visible: false
    implicitWidth: 210
    implicitHeight: 132
    color: "transparent"
    // startMenuGrab handles dismissal for both windows. A second popup grab
    // treats the click on the app tile as outside and closes the Start menu.
    grabFocus: false
    onVisibleChanged: panelWindow.syncFocusGrab(startMenuGrab, startMenu.visible || visible)

    property string appName: ""
    property string desktopPath: ""
    property bool appPinned: false
    property string appCmd: ""
    property string appIcon: ""
    property bool appUsesCustomIcon: false
    property bool taskbarPinned: false

    anchor {
        window: startMenu
        edges: Edges.Top | Edges.Left
        gravity: Edges.Bottom | Edges.Right
        adjustment: PopupAdjustment.None
    }

    function openFor(name, pinned, path, cmd, icon, usesCustomIcon, tile) {
        visible = false
        appName = name
        appPinned = pinned
        desktopPath = path
        appCmd = cmd
        appIcon = icon
        appUsesCustomIcon = usesCustomIcon
        var existing = panelWindow.taskbarAppIndex(name, cmd)
        taskbarPinned = existing >= 0 && panelWindow.taskbarApps[existing].pinned && !panelWindow.taskbarApps[existing].temporary
        var pos = tile.mapToItem(startMenu.contentItem, 0, 0)
        anchor.rect.x = Math.max(8, Math.min(pos.x + tile.width, startMenu.width - implicitWidth - 8))
        anchor.rect.y = Math.max(8, Math.min(pos.y, startMenu.height - implicitHeight - 8))
        anchor.rect.width = 1
        anchor.rect.height = 1
        // Let the right-button release finish before mapping the popup.
        Qt.callLater(function() {
            if (startMenu.visible)
                startAppContextMenu.visible = true
        })
    }

    Item {
        anchors.fill: parent
        clip: true
        Rectangle {
            anchors.fill: parent
            radius: settingsMenu.borderRadius
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, UiI.Glass.alpha) : Qt.rgba(0.95, 0.95, 0.95, UiI.Glass.light)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }
        Column {
            anchors { fill: parent; margins: 6 }
            spacing: 0
            Rectangle {
                width: parent.width; height: 40; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                    text: startAppContextMenu.appPinned
                        ? (settingsMenu.uiLanguage === "en" ? "Unpin" : "Lösen")
                        : (settingsMenu.uiLanguage === "en" ? "Pin to Start" : "An Start anheften")
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        startAppContextMenu.visible = false
                        startMenu.togglePin(startAppContextMenu.appName)
                    }
                }
            }
            Rectangle {
                width: parent.width; height: 40; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                opacity: startAppContextMenu.taskbarPinned ? 0.45 : 1
                Text {
                    anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                    text: startAppContextMenu.taskbarPinned
                        ? (settingsMenu.uiLanguage === "en" ? "Already on taskbar" : "Bereits an Taskleiste")
                        : (settingsMenu.uiLanguage === "en" ? "Pin to taskbar" : "An Taskleiste anheften")
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true
                    enabled: !startAppContextMenu.taskbarPinned
                    cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        panelWindow.addToTaskbar(startAppContextMenu.appName, startAppContextMenu.appCmd,
                            startAppContextMenu.appIcon, startAppContextMenu.appUsesCustomIcon)
                        startAppContextMenu.visible = false
                    }
                }
            }
            Rectangle {
                width: parent.width; height: 40; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                opacity: startAppContextMenu.desktopPath ? 1 : 0.45
                Text {
                    anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                    text: settingsMenu.uiLanguage === "en" ? "Uninstall…" : "Deinstallieren…"
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true
                    enabled: startAppContextMenu.desktopPath !== ""
                    cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        var proc = Qt.createQmlObject('import Quickshell.Io; Process {}', startAppContextMenu)
                        proc.command = ["windoesnot-store", "--open-desktop", startAppContextMenu.desktopPath]
                        proc.running = true
                        // Close the context menu too: while it stays visible it keeps the focus grab, and the first click
                        // on the Store window (for example its close button) would only release the grab.
                        startAppContextMenu.visible = false
                        startMenu.visible = false
                    }
                }
            }
        }
    }
}


// Start menu sidebar menu (right click on the bar): move it to the other side or hide it. Same look and behaviour as the
// app menu above; the sidebar can be brought back in Settings > Taskbar & Start menu.
PopupWindow {
    id: startSidebarContextMenu
    visible: false
    // Sidebar already hidden: no "hide" entry, the first entry brings it back instead
    readonly property bool sidebarHidden: settingsMenu.startMenuSidebarPosition === "hidden"
    implicitWidth: 230
    implicitHeight: sidebarHidden ? 52 : 92
    color: "transparent"
    grabFocus: false
    onVisibleChanged: panelWindow.syncFocusGrab(startMenuGrab, startMenu.visible || visible)

    anchor {
        window: startMenu
        edges: Edges.Top | Edges.Left
        gravity: Edges.Bottom | Edges.Right
        adjustment: PopupAdjustment.None
    }

    function openFor(area, x, y) {
        visible = false
        var pos = area.mapToItem(startMenu.contentItem, x, y)
        anchor.rect.x = Math.max(8, Math.min(pos.x, startMenu.width - implicitWidth - 8))
        anchor.rect.y = Math.max(8, Math.min(pos.y, startMenu.height - implicitHeight - 8))
        anchor.rect.width = 1
        anchor.rect.height = 1
        // Let the right-button release finish before mapping the popup.
        Qt.callLater(function() {
            if (startMenu.visible)
                startSidebarContextMenu.visible = true
        })
    }

    Item {
        anchors.fill: parent
        clip: true
        Rectangle {
            anchors.fill: parent
            radius: settingsMenu.borderRadius
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, UiI.Glass.alpha) : Qt.rgba(0.95, 0.95, 0.95, UiI.Glass.light)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }
        Column {
            anchors { fill: parent; margins: 6 }
            spacing: 0
            Rectangle {
                width: parent.width; height: 40; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                    text: startSidebarContextMenu.sidebarHidden
                        ? (settingsMenu.uiLanguage === "en" ? "Show sidebar" : "Seitenleiste einblenden")
                        : settingsMenu.startMenuSidebarPosition === "right"
                        ? (settingsMenu.uiLanguage === "en" ? "Move to the left" : "Nach links verschieben")
                        : (settingsMenu.uiLanguage === "en" ? "Move to the right" : "Nach rechts verschieben")
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        startSidebarContextMenu.visible = false
                        settingsMenu.startMenuSidebarPosition = startSidebarContextMenu.sidebarHidden ? "left"
                            : settingsMenu.startMenuSidebarPosition === "right" ? "left" : "right"
                    }
                }
            }
            Rectangle {
                visible: !startSidebarContextMenu.sidebarHidden
                width: parent.width; height: visible ? 40 : 0; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                    text: settingsMenu.uiLanguage === "en" ? "Hide sidebar" : "Seitenleiste ausblenden"
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        startSidebarContextMenu.visible = false
                        settingsMenu.startMenuSidebarPosition = "hidden"
                    }
                }
            }
        }
    }
}

SystemAuthentication {
    id: systemAuthentication
    settingsMenu: settingsMenu
}

Settings {
    id: settingsMenu
    authentication: systemAuthentication
    workspaceContainer: workspaceContainer
    panelWindow: panelWindow
    appReplace: appReplaceLoader.item
    appReplaceLoader: appReplaceLoader
}

// Color Palette Picker Dialog
FloatingWindow {
    id: colorPaletteDialog
    visible: settingsMenu.colorPaletteVisible
    implicitWidth: 400
    implicitHeight: 480
    color: "transparent"
    title: "quickshell-colorpalette"
    BackgroundEffect.blurRegion: GlassRegion { window: colorPaletteDialog; radius: settingsMenu.borderRadius; bottomRadius: settingsMenu.borderRadius }
    onVisibleChanged: panelWindow.syncFocusGrab(colorPaletteFocusGrab, visible)

    HyprlandFocusGrab {
        id: colorPaletteFocusGrab
        windows: [colorPaletteDialog]
        onCleared: settingsMenu.colorPaletteVisible = false
    }

    Item {
        anchors.fill: parent
        clip: true

        Rectangle {
            anchors.fill: parent
            radius: settingsMenu.borderRadius
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdColorPalette; title: "quickshell-colorpalette"; active: colorPaletteDialog.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdColorPalette.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdColorPalette.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3a" : "#c0c0c0"
            border.width: 1
        }

        Column {
            anchors.fill: parent
            anchors.margins: 20
            spacing: 0

            // Header
            Text {
                text: Lang.get("shell.colorPicker", settingsMenu.uiLanguage)
                font.pixelSize: UiI.UiScale.px(20)
                font.bold: true
                color: settingsMenu.darkMode ? "#fff" : "#1a1a1a"
            }

            Item { width: 1; height: 20 }  // Spacer

            // Scrollable Color Palette
            Flickable {
                width: parent.width
                height: parent.height - 100
                contentHeight: colorGrid.height
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                // Comprehensive Color Palette (organized by hue)
                Grid {
                    id: colorGrid
                    columns: 8
                    spacing: 10
                    width: parent.width

                Repeater {
                    model: [
                        // Reds
                        "#ff0000", "#ff1a1a", "#ff3333", "#ff4d4d", "#ff6666", "#ff8080", "#ff9999", "#ffb3b3",
                        "#cc0000", "#e60000", "#ff0033", "#ff0066", "#ff0099", "#ff00cc", "#ff00ff", "#cc00ff",
                        // Pinks & Magentas
                        "#ff69b4", "#ff1493", "#c71585", "#db7093", "#ff6eb4", "#ff85d0", "#ffa0e0", "#ffb3eb",
                        // Purples
                        "#9900ff", "#9933ff", "#9966ff", "#9999ff", "#8b5cf6", "#a78bfa", "#c4b5fd", "#ddd6fe",
                        // Blues
                        "#0000ff", "#1a1aff", "#3333ff", "#4d4dff", "#0078d4", "#0084ff", "#0099ff", "#00b3ff",
                        "#0066cc", "#0080ff", "#0099cc", "#00aaff", "#00bfff", "#00d4ff", "#33d4ff", "#66d4ff",
                        // Cyans & Teals
                        "#00ffff", "#00e6e6", "#00cccc", "#00b3b3", "#009999", "#008080", "#006666", "#004d4d",
                        "#06b6d4", "#22d3ee", "#67e8f9", "#a5f3fc", "#14b8a6", "#2dd4bf", "#5eead4", "#99f6e4",
                        // Greens
                        "#00ff00", "#1aff1a", "#33ff33", "#4dff4d", "#10b981", "#34d399", "#6ee7b7", "#a7f3d0",
                        "#00cc00", "#00e600", "#00ff33", "#00ff66", "#00ff99", "#00ffcc", "#22c55e", "#4ade80",
                        // Yellows
                        "#ffff00", "#ffff1a", "#ffff33", "#ffff4d", "#eab308", "#fbbf24", "#fcd34d", "#fde68a",
                        "#f59e0b", "#fbbf24", "#fcd34d", "#fde047", "#facc15", "#fde047", "#fef08a", "#fef9c3",
                        // Oranges
                        "#ff8800", "#ff9500", "#ffa500", "#ffb300", "#fb923c", "#fdba74", "#fed7aa", "#ffedd5",
                        "#FE6F2D", "#ff6600", "#ff7700", "#ff8800", "#ff9900", "#ffaa00", "#ffbb00", "#ffcc00",
                        // Browns
                        "#8b4513", "#a0522d", "#b8860b", "#cd853f", "#d2691e", "#daa520", "#bc8f8f", "#c19a6b",
                        // Grays
                        "#1a1a1a", "#2a2a2a", "#3a3a3a", "#4a4a4a", "#595959", "#6a6a6a", "#808080", "#999999",
                        "#b3b3b3", "#cccccc", "#d9d9d9", "#e6e6e6", "#f0f0f0", "#f5f5f5", "#fafafa", "#ffffff"
                    ]

                    delegate: Rectangle {
                        width: 35
                        height: 35
                        radius: 4
                        color: modelData
                        border.width: {
                            if (settingsMenu.colorPaletteTarget === "accent") {
                                return settingsMenu.accentColor === modelData ? 3 : 1
                            } else {
                                return settingsMenu.inactiveBorderColor === modelData ? 3 : 1
                            }
                        }
                        border.color: {
                            if (settingsMenu.colorPaletteTarget === "accent") {
                                return settingsMenu.accentColor === modelData ? "#fff" : "#555"
                            } else {
                                return settingsMenu.inactiveBorderColor === modelData ? "#fff" : "#555"
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            hoverEnabled: true
                            onClicked: {
                                if (settingsMenu.colorPaletteTarget === "accent") {
                                    settingsMenu.accentColor = modelData
                                } else {
                                    settingsMenu.inactiveBorderColor = modelData
                                }
                                settingsMenu.colorPaletteVisible = false
                            }

                            property bool hovered: false
                            onEntered: hovered = true
                            onExited: hovered = false
                        }

                        // Hover effect
                        Rectangle {
                            anchors.fill: parent
                            radius: 4
                            color: "transparent"
                            border.width: 2
                            border.color: settingsMenu.darkMode ? "#fff" : "#1a1a1a"
                            opacity: parent.children[0].hovered ? 0.5 : 0
                            Behavior on opacity { NumberAnimation { duration: 100 } }
                        }
                    }
                }
                }  // Ende Grid
            }  // Ende Flickable

            Item { width: 1; height: 20 }  // Spacer

            // Close button
            Rectangle {
                width: parent.width
                height: 40
                radius: 6
                color: closeMouseArea.containsMouse ? (settingsMenu.darkMode ? "#3a3a3a" : "#d0d0d0") : (settingsMenu.darkMode ? "#2a2a2a" : "#e0e0e0")
                border.width: 1
                border.color: settingsMenu.darkMode ? "#3a3a3a" : "#c0c0c0"

                Behavior on color { ColorAnimation { duration: 150 } }

                Text {
                    anchors.centerIn: parent
                    text: Lang.get("shell.close", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "#fff" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(14)
                }

                MouseArea {
                    id: closeMouseArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: settingsMenu.colorPaletteVisible = false
                }
            }
        }
    }  // Ende Item (Clip Container)
}

FloatingWindow {
    id: calendarWindow
    visible: false
    implicitWidth: 320
    implicitHeight: 360
    color: "transparent"
    title: "quickshell-calendar"
    BackgroundEffect.blurRegion: GlassRegion { window: calendarWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    HyprlandFocusGrab {
        id: calendarFocusGrab
        windows: [calendarWindow]
        onCleared: calendarWindow.visible = false
    }

    onVisibleChanged: {
        panelWindow.syncFocusGrab(calendarFocusGrab, visible)
        if (visible) {
        }
    }

    Loader {
        id: batteryPanelLoader
        active: calendarWindow.visible || item !== null
        anchors.fill: parent
        source: "calendar/SimpleCalendarWidget.qml"

        onLoaded: {
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
            item.holidaysEnabled = Qt.binding(function() { return settingsMenu.calendarHolidays })
            item.regionSetting = Qt.binding(function() { return settingsMenu.calendarRegion })
            item.holidayState = Qt.binding(function() { return settingsMenu.calendarState })
            item.showRegional = Qt.binding(function() { return settingsMenu.calendarRegional })
            item.showObservances = Qt.binding(function() { return settingsMenu.calendarObservances })
            item.showWeekNumbers = Qt.binding(function() { return settingsMenu.calendarWeekNumbers })
            item.firstDaySetting = Qt.binding(function() { return settingsMenu.calendarFirstDay })
        }
    }
}

FloatingWindow {
    id: audioWindow
    visible: false
    implicitWidth: 320
    implicitHeight: 440
    color: "transparent"
    title: "quickshell-audio"
    BackgroundEffect.blurRegion: GlassRegion { window: audioWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    HyprlandFocusGrab {
        id: audioFocusGrab
        windows: [audioWindow]
        onCleared: audioWindow.visible = false
    }

    onVisibleChanged: {
        panelWindow.syncFocusGrab(audioFocusGrab, visible)
        if (visible) {
        }
    }

    Loader {
        id: audioLoader
        // The large mixer panel is built in the background a little after the
        // shell starts (the desktop's own start goes first), or at once when
        // opened before that. A synchronous first load held the IPC toggle
        // until the popup timed out (fresh install, 17.12.2026).
        property bool preload: false
        active: preload || audioWindow.visible || item !== null
        anchors.fill: parent
        source: "widgets/AudioPanel.qml"
        asynchronous: true
        Timer { interval: 20000; running: true; onTriggered: audioLoader.preload = true }

        onLoaded: {
            item.closeRequested.connect(function() { audioWindow.visible = false })
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.windowVisible = Qt.binding(function() { return audioWindow.visible })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })

            // Force initial data load
            if (item.updateAudioState) {
                item.updateAudioState()
            }
        }
    }

    Component.onCompleted: {
        // Pre-load audio data at startup (before warmup opens the window)
        if (audioLoader.item && audioLoader.item.updateAudioState) {
            audioLoader.item.updateAudioState()
        }
    }

    // Startup timer to ensure audio data is loaded after shell initialization
    Timer {
        id: audioStartupTimer
        interval: 500
        running: true
        repeat: false
        onTriggered: {
            if (audioLoader.item && audioLoader.item.updateAudioState) {
                audioLoader.item.updateAudioState()
            }
        }
    }
}

FloatingWindow {
    id: bluetoothWindow
    visible: false
    implicitWidth: 320
    implicitHeight: 500
    color: "transparent"
    title: "quickshell-bluetooth"
    BackgroundEffect.blurRegion: GlassRegion { window: bluetoothWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    HyprlandFocusGrab {
        id: bluetoothFocusGrab
        windows: [bluetoothWindow]
        onCleared: bluetoothWindow.visible = false
    }

    onVisibleChanged: {
        panelWindow.syncFocusGrab(bluetoothFocusGrab, visible)
        if (visible) {
        }
    }

    Loader {
        active: bluetoothWindow.visible || item !== null
        anchors.fill: parent
        source: "widgets/BluetoothPanel.qml"

        onLoaded: {
            item.closeRequested.connect(function() { bluetoothWindow.visible = false })
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.windowVisible = Qt.binding(function() { return bluetoothWindow.visible })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
        }
    }
}

FloatingWindow {
    id: batteryWindow
    visible: false
    implicitWidth: 320
    // Follows BatteryPanel's real content height: compact on desktops, taller on laptops.
    implicitHeight: batteryLoader.height
    color: "transparent"
    title: "quickshell-battery"
    BackgroundEffect.blurRegion: GlassRegion { window: batteryWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    HyprlandFocusGrab {
        id: batteryFocusGrab
        windows: [batteryWindow]
        onCleared: batteryWindow.visible = false
    }

    // Bottom-right above the taskbar (45 px), like the weather and power popups:
    // the rule is set before the window maps, from the real content height.
    function bottomRightX() { return screen ? screen.x + screen.width - implicitWidth - 8 : 0 }
    function bottomRightY() { return screen ? screen.y + screen.height - 45 - implicitHeight : 0 }

    // The panel loads its rows one after another. Showing the window while it grows would be
    // visible as a resize, so it is loaded hidden first and mapped once its height is stable.
    property bool batteryPreload: false
    property int batteryLastHeight: -1
    property int batteryTries: 0
    function openBattery() {
        // Position comes from the static battery-config rule (size independent expression).
        batteryPreload = true
        batteryLastHeight = -1
        batteryTries = 0
        batteryShowTimer.restart()
    }
    Timer {
        id: batteryShowTimer
        interval: 90
        repeat: false
        onTriggered: {
            var h = batteryLoader.item ? Math.round(batteryLoader.height) : 0
            batteryWindow.batteryTries++
            var ready = batteryLoader.item && batteryLoader.item.settled
            if ((ready && h > 0 && h === batteryWindow.batteryLastHeight) || batteryWindow.batteryTries >= 40) {
                batteryWindow.visible = true
            } else {
                batteryWindow.batteryLastHeight = h
                batteryShowTimer.restart()
            }
        }
    }

    // Content height arrives after the window is shown (power data loads): move the live window.
    Process { id: placeProc; running: false }
    onImplicitHeightChanged: if (visible) {
        placeProc.command = panelWindow.popupFitCommand("quickshell-battery", implicitWidth, implicitHeight, Math.round(bottomRightX()), Math.round(bottomRightY()))
        placeProc.running = true
    }

    onVisibleChanged: { panelWindow.syncFocusGrab(batteryFocusGrab, visible); if (!visible) batteryPreload = false }

    // Not anchored to the window: anchors.fill would force the panel to the window's
    // height, while the window height follows the panel (a loop that froze the size).
    Loader {
        id: batteryLoader
        // Hyprland may keep the window taller than the panel while it loads: pin the panel to
        // the window's bottom edge (the placement rule puts that edge on the taskbar).
        anchors.bottom: parent.bottom
        // Hardware status and DDC probes are only needed after the popup is first opened.
        // Keep the loaded component alive afterwards so repeat opens stay immediate.
        active: batteryWindow.batteryPreload || batteryWindow.visible || item !== null
        source: "widgets/BatteryPanel.qml"

        onLoaded: {
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.windowVisible = Qt.binding(function() { return batteryWindow.visible || batteryWindow.batteryPreload })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
        }
    }
}

FloatingWindow {
    id: controllerWindow
    visible: false
    implicitWidth: 320
    implicitHeight: 370
    color: "transparent"
    title: "quickshell-controller"
    BackgroundEffect.blurRegion: GlassRegion { window: controllerWindow; radius: settingsMenu.borderRadius }
    Shortcut { sequence: "Escape"; onActivated: controllerWindow.visible = false }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++)
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }
    HyprlandFocusGrab {
        id: controllerFocusGrab
        windows: [controllerWindow]
        onCleared: controllerWindow.visible = false
    }
    onVisibleChanged: panelWindow.syncFocusGrab(controllerFocusGrab, visible)
    Loader {
        anchors.fill: parent
        active: controllerWindow.visible
        source: "widgets/ControllerPanel.qml"
        onLoaded: {
            item.controllers = Qt.binding(function() { return panelWindow.controllerDevices })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
            item.rumbleRequested.connect(function(node) {
                Quickshell.execDetached(["timeout", "--signal=TERM", "--kill-after=1s", "2s", "python3", "-I", Qt.resolvedUrl("widgets/controller_actions.py").toString().replace("file://", ""), "rumble", node])
            })
            item.disconnectRequested.connect(function(node) {
                Quickshell.execDetached(["python3", "-I", Qt.resolvedUrl("widgets/controller_actions.py").toString().replace("file://", ""), "disconnect", node])
            })
            item.openAppRequested.connect(function() {
                controllerWindow.visible = false
                Quickshell.execDetached(["setsid", "-f", "windoesnot-controller"])
            })
        }
    }
}

FloatingWindow {
    id: printerWindow
    visible: false
    implicitWidth: 340
    implicitHeight: 420
    color: "transparent"
    title: "quickshell-printer"
    BackgroundEffect.blurRegion: GlassRegion { window: printerWindow; radius: settingsMenu.borderRadius }
    Shortcut { sequence: "Escape"; onActivated: printerWindow.visible = false }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++)
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }
    HyprlandFocusGrab {
        id: printerFocusGrab
        windows: [printerWindow]
        onCleared: printerWindow.visible = false
    }
    onVisibleChanged: panelWindow.syncFocusGrab(printerFocusGrab, visible)
    Loader {
        anchors.fill: parent
        active: printerWindow.visible
        source: "widgets/PrinterPanel.qml"
        onLoaded: {
            item.printers = Qt.binding(function() { return panelWindow.printerList })
            item.jobCount = Qt.binding(function() { return panelWindow.printerJobCount })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
            item.cancelRequested.connect(function(jobId) {
                Quickshell.execDetached(["python3", "-I", Qt.resolvedUrl("widgets/printer_status.py").toString().replace("file://", ""), "cancel", String(jobId)])
            })
            item.openAppRequested.connect(function() { panelWindow.openPrinterSettings() })
        }
    }
}

FloatingWindow {
    id: graphicsWindow
    visible: false
    implicitWidth: 340
    implicitHeight: 410
    color: "transparent"
    title: "quickshell-graphics"
    BackgroundEffect.blurRegion: GlassRegion { window: graphicsWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    HyprlandFocusGrab {
        id: graphicsFocusGrab
        windows: [graphicsWindow]
        onCleared: graphicsWindow.visible = false
    }

    onVisibleChanged: panelWindow.syncFocusGrab(graphicsFocusGrab, visible)

    Loader {
        active: graphicsWindow.visible || item !== null
        anchors.fill: parent
        source: "widgets/GraphicsPanel.qml"

        onLoaded: {
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.windowVisible = Qt.binding(function() { return graphicsWindow.visible })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
            item.openLact.connect(function() {
                graphicsWindow.visible = false
                panelWindow.openGraphics()
            })
        }
    }
}

FloatingWindow {
    id: winmodeWindow
    visible: false
    implicitWidth: 340
    implicitHeight: 510
    color: "transparent"
    title: "quickshell-winmode"
    BackgroundEffect.blurRegion: GlassRegion { window: winmodeWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    HyprlandFocusGrab {
        id: winmodeFocusGrab
        windows: [winmodeWindow]
        onCleared: winmodeWindow.visible = false
    }

    onVisibleChanged: panelWindow.syncFocusGrab(winmodeFocusGrab, visible)

    Loader {
        active: winmodeWindow.visible || item !== null
        anchors.fill: parent
        source: "widgets/WinModePanel.qml"

        onLoaded: {
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.windowVisible = Qt.binding(function() { return winmodeWindow.visible })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
            item.closeRequested.connect(function() { winmodeWindow.visible = false })
            item.openSettings.connect(function() {
                winmodeWindow.visible = false
                settingsMenu.currentCategory = "winmode"
                settingsMenu.fileDialogOpen = true
                settingsMenu.visible = false
                settingsReopenTimer.start()
                traySettingsGuardTimer.restart()
            })
        }
    }
}

FloatingWindow {
    id: networkWindow
    visible: false
    implicitWidth: 320
    implicitHeight: 500
    color: "transparent"
    title: "quickshell-network"
    BackgroundEffect.blurRegion: GlassRegion { window: networkWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    // The taskbar icon must be right from the start and after the panel was closed, so the connection type is
    // tracked here, independent of the lazily created panel: one check at start, one per network event
    // (nmcli monitor prints only on changes) and a slow safety check.
    property string connectionType: "none"
    Process {
        id: trayNetworkProbe
        command: ["windoesnot-bounded", "6", "bash", "-c", "systemctl is-active --quiet NetworkManager.service && { nmcli -t -f NAME,TYPE,DEVICE connection show --active | awk -F: '$2 == \"802-3-ethernet\" { print; found = 1; exit } END { if (!found) exit 1 }' || { dev=$(ip -4 route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == \"dev\") { print $(i + 1); exit }}'); nmcli -t -f NAME,TYPE,DEVICE connection show --active | awk -F: -v d=\"$dev\" 'd != \"\" && $NF == d { print; found = 1; exit } END { if (!found) exit 1 }' || nmcli -t -f NAME,TYPE,DEVICE connection show --active | head -1; }; }"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                var line = this.text.trim()
                if (line.length === 0) { networkWindow.connectionType = "none"; return }
                var parts = line.split(":")
                var type = parts.length >= 2 ? parts[1] : ""
                networkWindow.connectionType = (type === "802-11-wireless" || type === "wifi") ? "wifi"
                    : (type === "802-3-ethernet" || type === "ethernet") ? "ethernet" : "other"
            }
        }
    }
    Timer {
        id: trayNetworkDebounce
        interval: 600; repeat: false; running: false
        onTriggered: if (!trayNetworkProbe.running) trayNetworkProbe.running = true
    }
    Timer { interval: 60000; repeat: true; running: true; triggeredOnStart: true; onTriggered: trayNetworkDebounce.restart() }
    Process {
        id: trayNetworkMonitor
        // pdeathsig: the monitor must not outlive the shell (a restart used to leave the old one running)
        command: ["setpriv", "--pdeathsig", "SIGTERM", "nmcli", "monitor"]
        running: true
        stdout: SplitParser { onRead: trayNetworkDebounce.restart() }
    }

    HyprlandFocusGrab {
        id: networkFocusGrab
        windows: [networkWindow]
        onCleared: networkWindow.visible = false
    }

    onVisibleChanged: {
        panelWindow.syncFocusGrab(networkFocusGrab, visible)
        if (visible) {
        }
    }

    Loader {
        id: networkLoader
        active: networkWindow.visible || item !== null
        anchors.fill: parent
        source: "widgets/NetworkPanel.qml"

        onLoaded: {
            item.closeRequested.connect(function() { networkWindow.visible = false })
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.windowVisible = Qt.binding(function() { return networkWindow.visible })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
        }
    }
}

function openNearby() {
    audioWindow.visible = false
    bluetoothWindow.visible = false
    networkWindow.visible = false
    calendarWindow.visible = false
    startMenu.visible = false
    dockerWindow.visible = false
    ollamaWindow.visible = false
    nearbyWindow.openAt()
}

NearbyService {
    id: nearbyService
    onIncomingRequest: desktopShell.openNearby()
}

IpcHandler {
    target: "windoesnot-nearby"
    function share(files: string): string {
        try {
            // One path per line (windoesnot-nearby share), a single path, or a JSON array. The IPC command line can strip
            // the brackets of an array and leave quotes around the paths, so every entry is cleaned.
            const raw = files.charAt(0) === "[" ? JSON.parse(files) : files.split("\n")
            const values = raw.map(v => String(v).trim().replace(/^"(.*)"$/, "$1")).filter(v => v.length > 0)
            if (!values.length || values.length > 1000) return "invalid"
            nearbyService.command({action:"select", files:values})
            desktopShell.openNearby()
            return "opened"
        } catch (error) { return "invalid" }
    }
}

FloatingWindow {
    id: nearbyWindow
    visible: false
    implicitWidth: 400
    // Follows the panel's real height (short when idle, up to 680 with transfers and history).
    implicitHeight: nearbyLoader.height
    color: "transparent"
    title: "quickshell-nearby"
    BackgroundEffect.blurRegion: GlassRegion { window: nearbyWindow; radius: settingsMenu.borderRadius }
    screen: networkWindow.screen

    // Bottom-right above the taskbar (45 px). Like the battery popup: the rule is set
    // before the window maps, and a live window is moved when its height changes.
    function bottomRightX() { return screen ? screen.x + screen.width - implicitWidth - 8 : 0 }
    // The wanted height (implicitHeight) drives size and position: the window's own height only follows
    // once Hyprland has applied a resize, so using it here would keep a window that must grow at its old size
    // (the panel then ran out of the top of the window when the firewall note appeared after mapping).
    function bottomRightY() { return screen ? screen.y + screen.height - 45 - implicitHeight : 0 }
    // The panel gets its final height a moment after loading (the firewall note, history rows). Showing the window
    // while it grows would be visible as a jump, so it is loaded hidden and mapped once the height has stayed
    // the same for three checks (like the battery popup).
    property bool nearbyPreload: false
    property int nearbyLastHeight: -1
    property int nearbySteady: 0
    property int nearbyTries: 0
    function closeNearby() {
        nearbyShowTimer.stop()
        nearbyPreload = false
        visible = false
    }
    function openAt() {
        if (visible || nearbyPreload) return
        // Position comes from the static nearby-config rule; placeLive() corrects it once the height is known.
        nearbyPreload = true
        nearbyService.command({action:"active", value:true})   // the data that sizes the panel (firewall note) loads while it is hidden
        nearbyLastHeight = -1
        nearbySteady = 0
        nearbyTries = 0
        nearbyShowTimer.restart()
    }
    Timer {
        id: nearbyShowTimer
        interval: 90
        repeat: false
        onTriggered: {
            var h = nearbyLoader.item ? Math.round(nearbyLoader.height) : 0
            nearbyWindow.nearbyTries++
            nearbyWindow.nearbySteady = (h > 0 && h === nearbyWindow.nearbyLastHeight) ? nearbyWindow.nearbySteady + 1 : 0
            nearbyWindow.nearbyLastHeight = h
            if (nearbyWindow.nearbySteady >= 3 || nearbyWindow.nearbyTries >= 40) {
                nearbyWindow.visible = true
                nearbyPlaceTimer.restart()
            } else {
                nearbyShowTimer.restart()
            }
        }
    }
    // Moves the mapped window to its final position once the panel has its real height.
    function placeLive() {
        nearbyPlaceProc.command = panelWindow.popupFitCommand("quickshell-nearby", implicitWidth, Math.round(implicitHeight), Math.round(bottomRightX()), Math.round(bottomRightY()))
        nearbyPlaceProc.running = true
    }
    Timer { id: nearbyPlaceTimer; interval: 150; repeat: false; onTriggered: nearbyWindow.placeLive() }
    Process { id: nearbyPlaceProc; running: false }
    onImplicitHeightChanged: if (visible) nearbyPlaceTimer.restart()
    onHeightChanged: if (visible) nearbyPlaceTimer.restart()

    function syncNearbyGrab() {
        panelWindow.syncFocusGrab(nearbyFocusGrab, visible && !(nearbyLoader.item && nearbyLoader.item.dialogOpen))
    }
    onVisibleChanged: {
        nearbyService.command({action:"active", value:visible})
        syncNearbyGrab()
        if (!visible) nearbyPreload = false
    }

    HyprlandFocusGrab {
        id: nearbyFocusGrab
        windows: [nearbyWindow]
        onCleared: nearbyWindow.visible = false
    }

    // Not anchored to the window (see the battery popup): anchors would force the panel
    // to the window height, which is itself derived from the panel.
    Loader {
        id: nearbyLoader
        active: nearbyWindow.nearbyPreload || nearbyWindow.visible || item !== null
        // Hyprland can keep the window taller than the panel; pin the panel to the
        // window's bottom edge so it always sits on the taskbar. Only the bottom is
        // anchored, so the height still comes from the panel (no binding loop).
        anchors.bottom: parent.bottom
        source: "widgets/NearbyPanel.qml"

        onLoaded: {
            item.service = nearbyService
            item.dialogOpenChanged.connect(nearbyWindow.syncNearbyGrab)
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
        }
    }
}

// Volume Overlay
FloatingWindow {
    id: volumeOverlay
    visible: false
    implicitWidth: 200
    implicitHeight: 80
    color: "transparent"
    title: "quickshell-volume-osd"

    property real currentVolume: 0
    property bool isMuted: false
    property real lastVolume: -1
    property bool lastMuted: false

    // Always show on primary monitor
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) {
                return Quickshell.screens[i]
            }
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    // Function to manually show overlay
    function showOverlay() {
        playerName = ""
        if (!volumeCheckProc.running) volumeCheckProc.running = true
        visible = true
        hideTimer.restart()
    }

    // A player's own volume (top bar or media player wheel): shown with
    // the player's name, the system volume stays as it is.
    property string playerName: ""
    function showPlayerLevel(volume, name) {
        playerName = name || "Player"
        currentVolume = volume
        isMuted = false
        visible = true
        hideTimer.restart()
    }

    // Timer to hide overlay after 1.5 seconds
    Timer {
        id: hideTimer
        interval: 1500
        running: false
        repeat: false
        onTriggered: {
            volumeOverlay.visible = false
        }
    }

    // Initial state plus event driven updates from PipeWire/PulseAudio.
    Component.onCompleted: volumeCheckProc.running = true

    Timer {
        id: volumeEventDebounce
        interval: 120
        running: false
        repeat: false
        onTriggered: if (!volumeCheckProc.running) volumeCheckProc.running = true
    }

    Process {
        id: volumeSubscriptionProc
        command: ["pactl", "subscribe"]
        running: true
        stdout: SplitParser {
            onRead: line => {
                if (/ on (sink|server) /.test(line)) volumeEventDebounce.restart()
            }

        }
    }

    Process {
        id: volumeCheckProc
        command: ["windoesnot-bounded", "8", "wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                var output = this.text.trim()
                // Output format: "Volume: 0.35" or "Volume: 0.35 [MUTED]"
                var parts = output.split(" ")

                if (parts.length >= 2) {
                    var vol = parseFloat(parts[1])
                    var muted = output.includes("[MUTED]")

                    // Check if volume or mute state changed
                    if (volumeOverlay.lastVolume !== vol || volumeOverlay.lastMuted !== muted) {
                        if (volumeOverlay.lastVolume !== -1 && !audioWindow.visible) {
                            // Not the first check, and audio panel is closed, so show overlay
                            volumeOverlay.playerName = ""
                            volumeOverlay.currentVolume = vol
                            volumeOverlay.isMuted = muted
                            volumeOverlay.visible = true
                            hideTimer.restart()
                        }
                        volumeOverlay.lastVolume = vol
                        volumeOverlay.lastMuted = muted
                    }
                }
            }
        }
    }

    Timer { interval: 9000; repeat: false; running: volumeCheckProc.running; onTriggered: volumeCheckProc.running = false }

    Rectangle {
        anchors.centerIn: parent
        width: parent.width - 20
        height: parent.height - 20
        color: Qt.rgba(0.11, 0.11, 0.12, 0.95)
        radius: settingsMenu.borderRadius
        border.color: Qt.rgba(1, 1, 1, 0.1)
        border.width: 1

        Column {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8

            // Icon, Volume text and percentage in one row
            Row {
                spacing: 8
                anchors.horizontalCenter: parent.horizontalCenter

                // Volume icon
                Image {
                    id: volumeIcon
                    width: 20
                    height: 20
                    anchors.verticalCenter: parent.verticalCenter
                    source: volumeOverlay.isMuted ? "img/Win11-dark/status/symbolic/audio-volume-muted-symbolic.svg" :
                            volumeOverlay.currentVolume < 0.33 ? "img/Win11-dark/status/symbolic/audio-volume-low-symbolic.svg" :
                            volumeOverlay.currentVolume < 0.66 ? "img/Win11-dark/status/symbolic/audio-volume-medium-symbolic.svg" :
                            "img/Win11-dark/status/symbolic/audio-volume-high-symbolic.svg"
                    sourceSize.width: 40
                    sourceSize.height: 40
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    antialiasing: true
                    mipmap: true
                    layer.enabled: true
                    layer.smooth: true
                }

                // Volume text
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    font.pixelSize: UiI.UiScale.px(14)
                    font.weight: Font.Medium
                    color: "white"
                    text: volumeOverlay.playerName !== "" ? volumeOverlay.playerName : Lang.get("shell.volume", settingsMenu.uiLanguage)
                    width: Math.min(implicitWidth, 110)
                    elide: Text.ElideRight
                }

                // Percentage
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    font.pixelSize: UiI.UiScale.px(14)
                    font.weight: Font.Normal
                    color: "white"
                    text: volumeOverlay.isMuted ? Lang.get("shell.muted", settingsMenu.uiLanguage) :
                          Math.round(volumeOverlay.currentVolume * 100)
                }
            }

            // Volume bar
            Rectangle {
                width: parent.width
                height: 4
                radius: 2
                anchors.horizontalCenter: parent.horizontalCenter
                color: Qt.rgba(1, 1, 1, 0.15)

                Rectangle {
                    width: volumeOverlay.isMuted ? 0 : parent.width * volumeOverlay.currentVolume
                    height: parent.height
                    radius: 2
                    color: settingsMenu.accentColor

                    Behavior on width {
                        NumberAnimation { duration: 100 }
                    }
                }
            }
        }
    }
}

// Search Window
SearchWindow {
    id: searchWindow
    appsModel: allAppsModel
    darkMode: settingsMenu.darkMode
    borderRadius: settingsMenu.borderRadius
    accentColor: settingsMenu.accentColor
    uiLanguage: settingsMenu.uiLanguage
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }
}

// Super+S toggle via FIFO
Process {
    id: searchToggleProc
    command: ["bash", "-c", "mkfifo /tmp/qs-search-toggle 2>/dev/null; cat /tmp/qs-search-toggle"]
    running: true
    stdout: StdioCollector {
        onStreamFinished: {
            if (searchWindow.visible) searchWindow.closeSearch()
            else searchWindow.openSearch()
            searchToggleProc.running = false
            searchToggleProc.running = true
        }
    }
}

Process {
    id: deviceManagerLauncher
    command: ["windoesnot-device-manager"]
}

// Power Menu (StartOrb right-click)
FloatingWindow {
    id: powerMenu
    visible: false
    implicitWidth: 220
    implicitHeight: 528
    color: "transparent"
    title: "quickshell-powermenu"
    BackgroundEffect.blurRegion: GlassRegion { window: powerMenu; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    property int menuX: 0
    property int menuY: 0

    onVisibleChanged: {
        panelWindow.syncFocusGrab(powerMenuFocusGrab, visible)
        if (visible) gamingProbe.running = true
    }

    HyprlandFocusGrab {
        id: powerMenuFocusGrab
        // Static list on purpose: swapping the whitelist while the grab is
        // active (when the submenu appears on hover) re-creates the grab, and
        // the first click into the submenu was then treated as an outside click.
        windows: [powerMenu, powerSubMenu]
        onCleared: { powerMenu.visible = false; powerSubMenu.visible = false }
    }

    Item {
        anchors.fill: parent
        clip: true
        Rectangle {
            anchors.fill: parent
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdPowerMenu; title: "quickshell-powermenu"; active: powerMenu.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdPowerMenu.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdPowerMenu.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }
        Column {
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 6; bottomMargin: 8 }
            spacing: 0

            // Installierte Apps
            Rectangle {
                width: parent.width; height: 36; radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.installedApps", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["windoesnot-store", "--installed"]; running: true }', powerMenu)
                    }
                }
            }

            // Energieoptionen
            Rectangle {
                width: parent.width; height: 36; radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.powerManagement", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "gnome-power-statistics & disown"]; running: true }', powerMenu)
                    }
                }
            }

            // Ereignisanzeige
            Rectangle {
                width: parent.width; height: 36; radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.eventViewer", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "gnome-logs & disown"]; running: true }', powerMenu)
                    }
                }
            }

            // System (terminal with the WinDoesNot overview)
            Rectangle {
                width: parent.width; height: 36; radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.system", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        var term = settingsMenu.defaultTerminal.length > 0
                            ? settingsMenu.defaultTerminal
                            : "ghostty"
                        // Our own system overview (wordmark and info boxes), not the stock fastfetch with the CachyOS logo.
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "' + term + ' -e bash -c \\"windoesnot-greeting --force; exec bash\\" & disown"]; running: true }', powerMenu)
                    }
                }
            }

            // Device Manager — same menu row as the neighbouring system tools.
            Rectangle {
                width: parent.width; height: 36; radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.deviceManager", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        deviceManagerLauncher.running = true
                    }
                }
            }

            // Netzwerkverbindungen
            Rectangle {
                width: parent.width; height: 36; radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.networkConnections", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "if command -v windoesnot-network >/dev/null; then setsid windoesnot-network & else setsid nm-connection-editor & fi; disown -a"]; running: true }', powerMenu)
                    }
                }
            }

            // Datenträgerverwaltung
            Rectangle {
                width: parent.width; height: 36; radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.diskManager", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "gnome-disks & disown"]; running: true }', powerMenu)
                    }
                }
            }

            // Separator
            Item {
                width: parent.width; height: 5
                Rectangle {
                    x: 6; width: parent.width - 12; height: 1
                    anchors.verticalCenter: parent.verticalCenter
                    color: settingsMenu.darkMode ? Qt.rgba(1, 1, 1, 0.2) : Qt.rgba(0, 0, 0, 0.15)
                }
            }

            // Task-Manager
            Rectangle {
                width: parent.width; height: 36
                radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.taskManager", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "windoesnot-taskmanager & disown"]; running: true }', powerMenu)
                    }
                }
            }

            // Einstellungen
            Rectangle {
                width: parent.width; height: 36
                radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.settings", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        settingsMenu.visible = true
                    }
                }
            }

            // Explorer
            Rectangle {
                width: parent.width; height: 36
                radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.explorer", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "xdg-open $HOME & disown"]; running: true }', powerMenu)
                    }
                }
            }

            // Suchen
            Rectangle {
                width: parent.width; height: 36
                radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.search", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        searchWindow.openSearch()
                    }
                }
            }

            // Ausführen
            Rectangle {
                width: parent.width; height: 36
                radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.run", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "(ghostty || foot || kitty || alacritty || xterm) &"]; running: true }', powerMenu)
                    }
                }
            }

            // Separator
            Item {
                width: parent.width; height: 5
                Rectangle {
                    x: 6; width: parent.width - 12; height: 1
                    anchors.verticalCenter: parent.verticalCenter
                    color: settingsMenu.darkMode ? Qt.rgba(1, 1, 1, 0.2) : Qt.rgba(0, 0, 0, 0.15)
                }
            }

            // Herunterfahren oder abmelden (öffnet Untermenü)
            Rectangle {
                width: parent.width; height: 36
                radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered || powerSubMenu.visible ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.powerOptions", settingsMenu.uiLanguage)
                    // Leave room for the › submenu arrow on the right
                    width: parent.width - 36; elide: Text.ElideRight
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                Text {
                    anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    text: "›"
                    color: settingsMenu.darkMode ? "#aaaaaa" : "#666666"; font.pixelSize: UiI.UiScale.px(16)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: {
                        parent.hovered = true
                        if (powerSubMenu.visible) return
                        var primaryScreen = null
                        for (var s = 0; s < Quickshell.screens.length; s++) {
                            if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) {
                                primaryScreen = Quickshell.screens[s]; break
                            }
                        }
                        var monW = primaryScreen ? primaryScreen.width : (panelWindow.screen ? panelWindow.screen.width : 1280)
                        var monH = primaryScreen ? primaryScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)
                        var subX = powerMenu.menuX + 220
                        if (subX + powerSubMenu.implicitWidth > monW) subX = powerMenu.menuX - powerSubMenu.implicitWidth
                        var subY = monH - 45 - powerSubMenu.implicitHeight
                        var subProc = Qt.createQmlObject('import Quickshell.Io; Process { }', powerMenu)
                        subProc.command = ["windoesnot-bounded", "8", "windoesnot-hyprctl", "keyword", "windowrule[powersubmenu-config]:move", subX + " " + subY]
                        subProc.exited.connect(function() { powerSubMenu.visible = true })
                        subProc.running = true
                    }
                    onExited: parent.hovered = false
                }
            }

            // Desktop anzeigen
            Rectangle {
                width: parent.width; height: 36
                radius: settingsMenu.borderRadius
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.showDesktop", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: { parent.hovered = true; powerSubMenu.visible = false }
                    onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        // Same call as the show desktop button: the inline code imports only Quickshell.Io, so Quickshell.env() was undefined here
                        // (ReferenceError) and the script never started.
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["bash", "-c", "~/.config/hypr/hide_windows.sh"]; running: true }', powerMenu)
                    }
                }
            }

            Item { width: parent.width; height: 8 }
        }
    }
}

// Power Sub Menu (Herunterfahren oder abmelden)
FloatingWindow {
    id: powerSubMenu
    visible: false
    // Wider and two more rows when Big Picture can be started
    implicitWidth: 220 + (gamingReady ? 50 : 0)
    // Two more rows when the gaming session can be started (Steam + gamescope + session installed)
    implicitHeight: 156 + (gamingReady ? 72 : 0) + (hibernateReady ? 36 : 0)
    // Hibernate only shows when the system reports it works (opt-in in Settings > Power)
    property bool hibernateReady: false
    onVisibleChanged: if (visible) hibernateProbe.running = true
    Process {
        id: hibernateProbe
        command: ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/system_tools.py", "hibernate-status", "{}"]
        stdout: StdioCollector {
            onStreamFinished: { try { powerSubMenu.hibernateReady = JSON.parse(this.text).available === true } catch (error) { powerSubMenu.hibernateReady = false } }
        }
    }
    property bool gamingReady: false
    property bool gamingArmed: false
    property bool gamingThenReboot: false

    // Is the gaming session usable here, and is a one-time start already requested?
    Process {
        id: gamingProbe
        command: ["/bin/sh", "-c",
            "[ ! -e /etc/windoesnot-image-build ] && command -v gamescope >/dev/null && command -v steam >/dev/null " +
            "&& readlink -f /etc/systemd/system/display-manager.service | grep -q sddm.service " +
            "&& { [ -f /usr/share/wayland-sessions/windoesnot-gaming.desktop ] || [ -f /usr/share/windoesnot/wayland-sessions/windoesnot-gaming.desktop ]; } " +
            "&& echo ready; [ -f /etc/sddm.conf.d/zz-windoesnot-next-session.conf ] && echo armed; exit 0"]
        stdout: StdioCollector {
            onStreamFinished: {
                powerSubMenu.gamingReady = this.text.indexOf("ready") >= 0
                powerSubMenu.gamingArmed = this.text.indexOf("armed") >= 0
            }
        }
    }

    // Request (or cancel) the one-time start of the gaming session; the shell has the polkit agent for the password.
    Process {
        id: gamingNextProc
        property bool cancel: false
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py",
                  cancel ? "gaming-next-clear" : "gaming-next-set", "{}"]
        onExited: function(exitCode) {
            if (exitCode === 0) {
                powerSubMenu.gamingArmed = !cancel
                if (!cancel && powerSubMenu.gamingThenReboot)
                    Qt.createQmlObject('import Quickshell.Io; Process { command: ["windoesnot-leave", "restart"]; running: true }', powerSubMenu)
            } else if (exitCode !== 126) {
                Qt.createQmlObject('import Quickshell.Io; Process { command: ["notify-send", "-a", "WinDoesNot", "' + Lang.get("power.gamingFailed", settingsMenu.uiLanguage) + '"]; running: true }', powerSubMenu)
            }
            powerSubMenu.gamingThenReboot = false
        }
    }
    color: "transparent"
    title: "quickshell-powersubmenu"
    BackgroundEffect.blurRegion: GlassRegion { window: powerSubMenu; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    Item {
        anchors.fill: parent
        clip: true
        Rectangle {
            anchors.fill: parent
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdPowerSub; title: "quickshell-powersubmenu"; active: powerSubMenu.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdPowerSub.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdPowerSub.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }
        Column {
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 6 }
            spacing: 0

            // Abmelden
            Rectangle {
                width: parent.width; height: 36
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.logout", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["windoesnot-leave", "signout"]; running: true }', powerSubMenu)
                    }
                }
            }

            // Energie sparen
            Rectangle {
                width: parent.width; height: 36
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.sleep", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["windoesnot-bounded", "8", "systemctl", "suspend"]; running: true }', powerSubMenu)
                    }
                }
            }

            // Ruhezustand (only when hibernation is set up and works)
            Rectangle {
                visible: powerSubMenu.hibernateReady
                width: parent.width; height: visible ? 36 : 0
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.hibernateMenu", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["windoesnot-bounded", "8", "systemctl", "hibernate"]; running: true }', powerSubMenu)
                    }
                }
            }

            // Herunterfahren
            Rectangle {
                width: parent.width; height: 36
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.shutdown", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["windoesnot-leave", "shutdown"]; running: true }', powerSubMenu)
                    }
                }
            }

            // Neu starten
            Rectangle {
                width: parent.width; height: 36
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.restart", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        Qt.createQmlObject('import Quickshell.Io; Process { command: ["windoesnot-leave", "restart"]; running: true }', powerSubMenu)
                    }
                }
            }

            // Gaming session (gamescope + Steam Big Picture), only when it can be started
            Rectangle {
                visible: powerSubMenu.gamingReady
                width: parent.width; height: visible ? 36 : 0
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("power.restartGaming", settingsMenu.uiLanguage)
                    width: parent.width - 16; elide: Text.ElideRight
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        gamingNextProc.cancel = false; powerSubMenu.gamingThenReboot = true; gamingNextProc.running = true
                    }
                }
            }

            Rectangle {
                visible: powerSubMenu.gamingReady
                width: parent.width; height: visible ? 36 : 0
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: powerSubMenu.gamingArmed ? Lang.get("power.gamingCancel", settingsMenu.uiLanguage) : Lang.get("power.gamingNext", settingsMenu.uiLanguage)
                    width: parent.width - 16; elide: Text.ElideRight
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        powerMenu.visible = false; powerSubMenu.visible = false
                        gamingNextProc.cancel = powerSubMenu.gamingArmed; powerSubMenu.gamingThenReboot = false; gamingNextProc.running = true
                    }
                }
            }

            Item { width: parent.width; height: 6 }
        }
    }
}

// App Context Menu (Taskbar app right-click)
// Same window kind, title and placement rule as taskbarBgMenu: a PopupWindow is
// dismissed by the compositor right after it opens, so the right-click menu closed
// again at once.
FloatingWindow {
    id: appContextMenu
    visible: false
    title: "quickshell-tbgmenu"
    BackgroundEffect.blurRegion: GlassRegion { window: appContextMenu; radius: settingsMenu.borderRadius }
    color: "transparent"
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }
    implicitWidth: 220
    implicitHeight: ctxIsSeparator ? 48 : (ctxIsOpen ? 165 : 84)

    // Centred above the clicked taskbar icon. The window is shown only after the
    // placement rule is set, and only if no other taskbar menu was opened meanwhile.
    function openAbove(iconItem) {
        var requestSerial = desktopShell.contextMenuRequestSerial
        var pScreen = null
        for (var s = 0; s < Quickshell.screens.length; s++) {
            if (Quickshell.screens[s].name === settingsMenu.primaryMonitor) { pScreen = Quickshell.screens[s]; break }
        }
        var monW = pScreen ? pScreen.width  : (panelWindow.screen ? panelWindow.screen.width : 1280)
        var monH = pScreen ? pScreen.height : (panelWindow.screen ? panelWindow.screen.height : 800)
        var iconPos = iconItem.mapToItem(panelWindow.contentItem, 0, 0)
        var menuW = implicitWidth
        var menuH = implicitHeight
        var mx = Math.max(4, Math.min(iconPos.x + iconItem.width / 2 - menuW / 2, monW - menuW - 4))
        var proc = Qt.createQmlObject('import Quickshell.Io; Process {}', panelWindow)
        proc.command = ["windoesnot-bounded", "8", "bash", "-c",
            "windoesnot-hyprctl keyword 'windowrule[tbgmenu]:move " + Math.round(mx) + " " + (monH - 45 - menuH) + "'"]
        proc.exited.connect(function() {
            if (requestSerial === desktopShell.contextMenuRequestSerial)
                appContextMenu.visible = true
        })
        proc.running = true
    }

    // Quickshell clears a HyprlandFocusGrab's `active` once it has dismissed it, so it
    // is set again on every open (same as taskbarBgMenu).
    HyprlandFocusGrab {
        id: appContextMenuFocusGrab
        windows: [appContextMenu]
        onCleared: appContextMenu.visible = false
    }

    onVisibleChanged: {
        if (visible) Qt.callLater(function() { appContextMenuFocusGrab.active = true })
        else appContextMenuFocusGrab.active = false
    }

    property string ctxAppName: ""
    property string ctxAppCmd: ""
    property bool ctxAppPinned: false
    property bool ctxAppTemporary: false
    property bool ctxIsSeparator: false
    property int ctxModelIndex: -1
    property var ctxAppWindows: []
    property bool ctxIsOpen: ctxAppWindows.length > 0
    property bool ctxHasVisible: {
        for (var i = 0; i < ctxAppWindows.length; i++) {
            if (!ctxAppWindows[i].hidden) return true
        }
        return false
    }
    Item {
        anchors.fill: parent
        clip: true
        Rectangle {
            anchors.fill: parent
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdAppMenu; title: "quickshell-tbgmenu"; active: appContextMenu.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdAppMenu.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdAppMenu.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }
        Column {
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 6 }
            spacing: 0

            Rectangle {
                width: parent.width; height: appContextMenu.ctxIsSeparator ? 36 : 0
                clip: true; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("taskbar.removeSeparator", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        panelWindow.removeTaskbarSeparator(appContextMenu.ctxModelIndex)
                        appContextMenu.visible = false
                    }
                }
            }

            // Open (only when app is NOT running)
            Rectangle {
                width: parent.width
                height: !appContextMenu.ctxIsSeparator && !appContextMenu.ctxIsOpen && appContextMenu.ctxAppCmd !== "" ? 36 : 0
                clip: true
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("taskbar.open", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    enabled: !appContextMenu.ctxIsOpen
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        var proc = Qt.createQmlObject('import Quickshell.Io; Process { }', appContextMenu)
                        proc.command = ["bash", "-c", appContextMenu.ctxAppCmd]
                        proc.running = true
                        appContextMenu.visible = false
                    }
                }
            }

            // New instance is available even while this app is already running.
            Rectangle {
                width: parent.width
                height: !appContextMenu.ctxIsSeparator && appContextMenu.ctxIsOpen && appContextMenu.ctxAppCmd !== "" ? 36 : 0
                clip: true
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("taskbar.newInstance", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    enabled: appContextMenu.ctxAppCmd !== ""
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        var proc = Qt.createQmlObject('import Quickshell.Io; Process { }', appContextMenu)
                        proc.command = ["windoesnot-open-app", "--new", "--cmd", String(appContextMenu.ctxAppCmd), "--name", String(appContextMenu.ctxAppName || "")]
                        proc.running = true
                        appContextMenu.visible = false
                    }
                }
            }

            // Hide / Show (only when app is running)
            Rectangle {
                width: parent.width
                height: !appContextMenu.ctxIsSeparator && appContextMenu.ctxIsOpen ? 36 : 0
                clip: true
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: appContextMenu.ctxHasVisible
                          ? Lang.get("taskbar.hide", settingsMenu.uiLanguage)
                          : Lang.get("taskbar.show", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    enabled: appContextMenu.ctxIsOpen
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        var windows = appContextMenu.ctxAppWindows
                        var proc = Qt.createQmlObject('import Quickshell.Io; Process { }', appContextMenu)
                        var visibleWins = [], hiddenWins = []
                        for (var i = 0; i < windows.length; i++) {
                            if (windows[i].hidden) hiddenWins.push(windows[i])
                            else visibleWins.push(windows[i])
                        }
                        if (visibleWins.length > 0) proc.command = desktopShell.minimizeCommand(visibleWins)
                        else if (hiddenWins.length > 0) proc.command = desktopShell.restoreCommand(hiddenWins)
                        proc.running = true
                        appContextMenu.visible = false
                    }
                }
            }

            // Close / Beenden (only when app is running)
            Rectangle {
                width: parent.width
                height: !appContextMenu.ctxIsSeparator && appContextMenu.ctxIsOpen ? 36 : 0
                clip: true
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("taskbar.close", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    enabled: appContextMenu.ctxIsOpen
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        var windows = appContextMenu.ctxAppWindows
                        var cmds = []
                        for (var i = 0; i < windows.length; i++)
                            cmds.push("windoesnot-hyprctl dispatch closewindow address:" + windows[i].address)
                        var proc = Qt.createQmlObject('import Quickshell.Io; Process { }', appContextMenu)
                        proc.command = ["bash", "-c", cmds.join("; ")]   // each window on its own: one that is already gone must not stop the rest
                        proc.running = true
                        appContextMenu.visible = false
                    }
                }
            }

            // Separator (only when app is running)
            Item {
                width: parent.width
                height: !appContextMenu.ctxIsSeparator && appContextMenu.ctxIsOpen ? 9 : 0
                clip: true
                Rectangle {
                    x: 6; width: parent.width - 12; height: 1
                    anchors.verticalCenter: parent.verticalCenter
                    color: settingsMenu.darkMode ? Qt.rgba(1, 1, 1, 0.2) : Qt.rgba(0, 0, 0, 0.15)
                }
            }

            // Pin / Unpin (always visible)
            Rectangle {
                width: parent.width; height: appContextMenu.ctxIsSeparator ? 0 : 36
                clip: true
                radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: appContextMenu.ctxAppTemporary
                          ? Lang.get("taskbar.pin", settingsMenu.uiLanguage)
                          : Lang.get("taskbar.unpin", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"; font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        if (appContextMenu.ctxAppTemporary) {
                            for (var i = 0; i < panelWindow.taskbarApps.length; i++) {
                                if (!panelWindow.taskbarApps[i].isSeparator && panelWindow.taskbarApps[i].name === appContextMenu.ctxAppName) {
                                    panelWindow.taskbarApps[i].temporary = false
                                    panelWindow.taskbarApps[i].pinned = true
                                    break
                                }
                            }
                            panelWindow.saveTaskbarApps()
                            panelWindow.rebuildTaskbarModel()
                        } else {
                            panelWindow.removeFromTaskbar(appContextMenu.ctxAppName)
                        }
                        appContextMenu.visible = false
                    }
                }
            }
            Item { width: parent.width; height: appContextMenu.ctxIsSeparator ? 0 : 6 }
        }
    }
}

// Taskbar background right-click menu
FloatingWindow {
    id: taskbarBgMenu
    visible: false
    color: "transparent"
    title: "quickshell-tbgmenu"
    BackgroundEffect.blurRegion: GlassRegion { window: taskbarBgMenu; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    property var hiddenWindows: []

    // 4 fixed items + 1 separator + hidden section
    implicitWidth:  220
    implicitHeight: 6 + 36 + 36 + 36 + 36 + 1
                    + (hiddenWindows.length > 0 ? (22 + hiddenWindows.length * 36) : 36)
                    + 6

    HyprlandFocusGrab {
        id: taskbarBgMenuFocusGrab
        windows: [taskbarBgMenu]
        onCleared: taskbarBgMenu.visible = false
    }

    // Quickshell clears a HyprlandFocusGrab's `active` internally once it's
    // dismissed, which breaks a plain `active: taskbarBgMenu.visible`
    // binding for good: every open after the first then leaves outside
    // clicks unable to close the menu again. Re-set it explicitly instead,
    // same fix as Settings.qml's syncFocusGrab().
    onVisibleChanged: {
        if (visible) Qt.callLater(function() { taskbarBgMenuFocusGrab.active = true })
        else taskbarBgMenuFocusGrab.active = false
    }

    Item {
        anchors.fill: parent
        clip: true
        Rectangle {
            anchors.fill: parent
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdTaskbarMenu; title: "quickshell-tbgmenu"; active: taskbarBgMenu.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdTaskbarMenu.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdTaskbarMenu.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }

        Column {
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 6 }
            spacing: 0

            // Desktop anzeigen / Fenster einblenden
            Rectangle {
                width: parent.width; height: 36; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: taskbarBgMenu.hiddenWindows.length > 0
                        ? (settingsMenu.uiLanguage === "en" ? "Show Windows Again" : "Fenster wieder einblenden")
                        : (settingsMenu.uiLanguage === "en" ? "Show Desktop"  : "Desktop anzeigen")
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        taskbarBgMenu.visible = false
                        // Toggle: if any hidden windows exist → restore all, else minimize all
                        var hasHidden = taskbarBgMenu.hiddenWindows.length > 0
                        // Bring back what is hidden, else hide everything: hide_windows.sh does both with checks and retries
                        if (hasHidden) desktopShell.runCommand(desktopShell.restoreCommand(taskbarBgMenu.hiddenWindows), taskbarBgMenu)
                        else desktopShell.runCommand(desktopShell.windowScript([]), taskbarBgMenu)
                    }
                }
            }

            // Taskbar-Ausrichtung
            Rectangle {
                width: parent.width; height: 36; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: settingsMenu.uiLanguage === "en" ? "Taskbar Alignment" : "Taskbar-Ausrichtung"
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        taskbarBgMenu.visible = false
                        settingsMenu.currentCategory = "alignment"
                        settingsMenu.visible = true
                    }
                }
            }

            // Oberfläche neu starten (gleiches Skript wie im Desktop-Menü)
            Rectangle {
                width: parent.width; height: 36; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: settingsMenu.uiLanguage === "en" ? "Restart interface" : "Oberfläche neu starten"
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                Process {
                    id: tbgRestartProc
                    command: ["windoesnot-restart-shell"]
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        taskbarBgMenu.visible = false
                        tbgRestartProc.running = true
                    }
                }
            }

            // Add a draggable separator to the taskbar row.
            Rectangle {
                width: parent.width; height: 36; radius: 6
                property bool hovered: false
                color: hovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: Lang.get("taskbar.addSeparator", settingsMenu.uiLanguage)
                    color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                    font.pixelSize: UiI.UiScale.px(13)
                }
                MouseArea {
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: parent.hovered = true; onExited: parent.hovered = false
                    onClicked: {
                        taskbarBgMenu.visible = false
                        panelWindow.addTaskbarSeparator()
                    }
                }
            }

            // Separator
            Rectangle {
                width: parent.width; height: 1
                color: settingsMenu.darkMode ? "#3a3a3a" : "#e0e0e0"
            }

            // Hidden windows section header (only when there are hidden windows)
            Item {
                width: parent.width
                height: taskbarBgMenu.hiddenWindows.length > 0 ? 22 : 0
                clip: true
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: settingsMenu.uiLanguage === "en" ? "Hidden Windows" : "Versteckte Fenster"
                    font.pixelSize: UiI.UiScale.px(11)
                    color: settingsMenu.darkMode ? "#a0a0a0" : "#6e6e6e"
                }
            }

            // Empty state
            Rectangle {
                width: parent.width
                height: taskbarBgMenu.hiddenWindows.length === 0 ? 36 : 0
                clip: true; color: "transparent"
                Text {
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    text: settingsMenu.uiLanguage === "en" ? "No hidden windows" : "Keine versteckten Fenster"
                    font.pixelSize: UiI.UiScale.px(13)
                    color: settingsMenu.darkMode ? "#a0a0a0" : "#6e6e6e"
                }
            }

            // Hidden window items
            Repeater {
                model: taskbarBgMenu.hiddenWindows
                delegate: Rectangle {
                    width: parent.width; height: 36; radius: 6
                    property bool itemHovered: false
                    color: itemHovered ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"

                    Row {
                        anchors { left: parent.left; leftMargin: 8; rightMargin: 8; verticalCenter: parent.verticalCenter }
                        spacing: 8
                        Image {
                            width: 16; height: 16
                            anchors.verticalCenter: parent.verticalCenter
                            source: modelData.customIcon
                                ? Qt.resolvedUrl("img/" + modelData.icon + ".svg")
                                : ("image://icon/" + modelData.icon)
                            fillMode: Image.PreserveAspectFit
                        }
                        Text {
                            text: modelData.title !== modelData.appName
                                  ? modelData.appName + " – " + modelData.title
                                  : modelData.appName
                            font.pixelSize: UiI.UiScale.px(13)
                            color: settingsMenu.darkMode ? "white" : "#1a1a1a"
                            width: 180; elide: Text.ElideRight
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    MouseArea {
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: parent.itemHovered = true; onExited: parent.itemHovered = false
                        onClicked: {
                            taskbarBgMenu.visible = false
                            desktopShell.runCommand(desktopShell.restoreCommand([{address: modelData.address, restoreWorkspace: modelData.restoreWorkspace}]), taskbarBgMenu)
                        }
                    }
                }
            }

            Item { width: parent.width; height: 6 }
        }
    }
}

// Weather Popup
FloatingWindow {
    id: weatherPopup
    visible: false
    // The window is created at the generated rule's default position and moved over its icon;
    // its content stays invisible until that has happened, so nothing is seen jumping.
    property bool placed: false
    color: "transparent"
    title: "quickshell-weather"
    BackgroundEffect.blurRegion: GlassRegion { window: weatherPopup; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor) return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }
    implicitWidth: 380
    implicitHeight: Math.round(weatherPopupCol.height + 30)

    onVisibleChanged: { panelWindow.syncFocusGrab(weatherPopupFocusGrab, visible); if (!visible) placed = false }

    HyprlandFocusGrab {
        id: weatherPopupFocusGrab
        windows: [weatherPopup]
        onCleared: weatherPopup.visible = false
    }

    Item {
        anchors.fill: parent
        clip: true
        opacity: weatherPopup.placed ? 1 : 0

        Rectangle {
            anchors { top: parent.top; left: parent.left; right: parent.right }
            height: weatherPopupCol.height + 30
            topLeftRadius: settingsMenu.borderRadius; topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0; bottomRightRadius: 0
            // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
            UiI.BackdropContrast { id: bdWeather; title: "quickshell-weather"; active: weatherPopup.visible; darkMode: settingsMenu.darkMode; baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
            color: settingsMenu.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdWeather.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdWeather.alpha)
            border.color: settingsMenu.darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
        }

        Column {
            id: weatherPopupCol
            anchors { top: parent.top; left: parent.left; right: parent.right; topMargin: 20; leftMargin: 20; rightMargin: 20 }
            spacing: 8
            onHeightChanged: if (weatherPopup.visible) Qt.callLater(panelWindow.repositionWeatherPopup)

            // Header: city name + last update time
            Item {
                width: parent.width
                height: 24
                Text {
                    text: settingsMenu.weatherCity
                    font.pixelSize: UiI.UiScale.px(16); font.bold: true
                    color: settingsMenu.darkMode ? "#fff" : "#1a1a1a"
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: panelWindow.weatherUpdateTime.length > 0 ? Lang.get("weather.updated", settingsMenu.uiLanguage) + " " + panelWindow.weatherUpdateTime : ""
                    font.pixelSize: UiI.UiScale.px(11)
                    color: settingsMenu.darkMode ? "#666" : "#6e6e6e"
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            // Current conditions
            Row {
                width: parent.width
                spacing: 16

                Rectangle {
                    width: 80; height: 80; radius: 8
                    color: "transparent"
                    anchors.verticalCenter: parent.verticalCenter
                    Image {
                        anchors.fill: parent
                        source: panelWindow.weatherCode >= 0
                            ? panelWindow.weatherIconPath(panelWindow.weatherCode, panelWindow.weatherIsDay)
                            : ""
                        sourceSize.width: 160; sourceSize.height: 160
                        fillMode: Image.PreserveAspectFit
                        smooth: true; antialiasing: true; mipmap: true
                    }
                }

                Column {
                    spacing: 4
                    anchors.verticalCenter: parent.verticalCenter

                    Text {
                        text: (panelWindow.weatherCode >= 0 ? panelWindow.weatherTemp : "--") + "°C"
                        font.pixelSize: UiI.UiScale.px(42); font.bold: true
                        color: settingsMenu.darkMode ? "#fff" : "#1a1a1a"
                    }
                    Text {
                        text: panelWindow.wmoToDesc(panelWindow.weatherCode)
                        font.pixelSize: UiI.UiScale.px(14)
                        color: settingsMenu.darkMode ? "#ccc" : "#444"
                    }
                    Row {
                        spacing: 16
                        Text {
                            text: Lang.get("weather.feelsLike", settingsMenu.uiLanguage) + " " + panelWindow.weatherFeelsLike + "°C"
                            font.pixelSize: UiI.UiScale.px(12); color: settingsMenu.darkMode ? "#888" : "#666"
                        }
                        Row {
                            spacing: 5
                            ProjectIcon { name: "drop"; font.pixelSize: UiI.UiScale.px(14); color: settingsMenu.darkMode ? "#aaa" : "#555" }
                            Text { text: panelWindow.weatherHumidity + "%"; font.pixelSize: UiI.UiScale.px(12); color: settingsMenu.darkMode ? "#888" : "#666" }
                        }
                        Row {
                            spacing: 5
                            ProjectIcon { name: "wind"; font.pixelSize: UiI.UiScale.px(14); color: settingsMenu.darkMode ? "#aaa" : "#555" }
                            Text { text: panelWindow.weatherWindSpeed + " km/h"; font.pixelSize: UiI.UiScale.px(12); color: settingsMenu.darkMode ? "#888" : "#666" }
                        }
                    }
                }
            }

            // Separator
            Rectangle {
                width: parent.width; height: 1
                color: settingsMenu.darkMode ? Qt.rgba(1,1,1,0.1) : Qt.rgba(0,0,0,0.1)
            }

            // Tabs
            Rectangle {
                width: parent.width
                height: 30
                radius: 6
                color: settingsMenu.darkMode ? Qt.rgba(1,1,1,0.04) : Qt.rgba(0,0,0,0.04)
                Row {
                    anchors.fill: parent
                    spacing: 0

                    Rectangle {
                        width: parent.width / 2
                        height: parent.height
                        radius: 6
                        color: panelWindow.weatherActiveTab === 0
                               ? (settingsMenu.darkMode ? Qt.rgba(1,1,1,0.10) : Qt.rgba(0,0,0,0.10))
                               : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: Lang.get("weather.today", settingsMenu.uiLanguage)
                            font.pixelSize: UiI.UiScale.px(12); font.bold: panelWindow.weatherActiveTab === 0
                            color: settingsMenu.darkMode ? "#d7d7d7" : "#4a4a4a"
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                panelWindow.weatherActiveTab = 0
                                Qt.callLater(function() { panelWindow.scrollWeatherHourlyToNow() })
                            }
                        }
                    }

                    Rectangle {
                        width: parent.width / 2
                        height: parent.height
                        radius: 6
                        color: panelWindow.weatherActiveTab === 1
                               ? (settingsMenu.darkMode ? Qt.rgba(1,1,1,0.10) : Qt.rgba(0,0,0,0.10))
                               : "transparent"
                        Text {
                            anchors.centerIn: parent
                            text: Lang.get("weather.forecast7", settingsMenu.uiLanguage)
                            font.pixelSize: UiI.UiScale.px(12); font.bold: panelWindow.weatherActiveTab === 1
                            color: settingsMenu.darkMode ? "#d7d7d7" : "#4a4a4a"
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: panelWindow.weatherActiveTab = 1
                        }
                    }
                }
            }

            // Today timeline
            Flickable {
                id: weatherHourlyFlick
                width: parent.width
                height: 108
                visible: panelWindow.weatherActiveTab === 0
                clip: true
                contentWidth: hourlyRow.width
                contentHeight: height
                onVisibleChanged: {
                    if (visible) Qt.callLater(function() { panelWindow.scrollWeatherHourlyToNow() })
                }
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.NoButton
                    onWheel: function(wheel) {
                        var rawDelta = wheel.angleDelta.y !== 0 ? wheel.angleDelta.y : wheel.angleDelta.x
                        if (rawDelta === 0) return
                        var steps = rawDelta / 120.0
                        var stepPx = 36
                        var maxX = Math.max(0, weatherHourlyFlick.contentWidth - weatherHourlyFlick.width)
                        var nextX = weatherHourlyFlick.contentX - (steps * stepPx)
                        weatherHourlyFlick.contentX = Math.max(0, Math.min(maxX, nextX))
                        wheel.accepted = true
                    }
                }

                Row {
                    id: hourlyRow
                    spacing: panelWindow.weatherHourlyItemSpacing

                    Repeater {
                        model: panelWindow.weatherHourlyToday
                        delegate: Column {
                            width: panelWindow.weatherHourlyItemWidth
                            spacing: 5

                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: modelData.time
                                font.pixelSize: UiI.UiScale.px(10)
                                color: settingsMenu.darkMode ? "#aaa" : "#666"
                            }
                            Rectangle {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: 24; height: 24; radius: 6
                                color: "transparent"
                                Image {
                                    anchors.centerIn: parent
                                    width: 24; height: 24
                                    source: panelWindow.weatherIconPath(modelData.code, modelData.isDay)
                                    sourceSize.width: 48; sourceSize.height: 48
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true; antialiasing: true; mipmap: true
                                }
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: modelData.temp + "°"
                                font.pixelSize: UiI.UiScale.px(11); font.bold: true
                                color: settingsMenu.darkMode ? "#fff" : "#1a1a1a"
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: modelData.precipProb + "%"
                                font.pixelSize: UiI.UiScale.px(10)
                                color: "#4fc3f7"
                            }
                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: modelData.wind + " km/h"
                                font.pixelSize: UiI.UiScale.px(10)
                                color: settingsMenu.darkMode ? "#888" : "#777"
                            }
                        }
                    }
                }
            }

            // 7-day forecast
            Row {
                width: parent.width
                spacing: 0
                visible: panelWindow.weatherActiveTab === 1

                Repeater {
                    model: panelWindow.weatherForecast

                    delegate: Column {
                        width: parent.width / 7
                        spacing: 6

                        property var d: new Date(modelData.date + "T12:00:00")
                        property string dayName: {
                            var idx = d.getDay()
                            return Lang.get("weather.days", settingsMenu.uiLanguage)[idx]
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: index === 0 ? Lang.get("weather.today", settingsMenu.uiLanguage) : dayName
                            font.pixelSize: UiI.UiScale.px(11); font.bold: index === 0
                            color: settingsMenu.darkMode ? "#aaa" : "#666"
                        }

                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 32; height: 32; radius: 6
                            color: "transparent"
                            Image {
                                anchors.centerIn: parent
                                width: 32; height: 32
                                source: panelWindow.weatherIconPath(modelData.code, true)
                                sourceSize.width: 64; sourceSize.height: 64
                                fillMode: Image.PreserveAspectFit
                                smooth: true; antialiasing: true; mipmap: true
                            }
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData.tempMax + "°"
                            font.pixelSize: UiI.UiScale.px(12); font.bold: true
                            color: settingsMenu.darkMode ? "#fff" : "#1a1a1a"
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData.tempMin + "°"
                            font.pixelSize: UiI.UiScale.px(11)
                            color: settingsMenu.darkMode ? "#888" : "#6e6e6e"
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData.precipProb + "%"
                            font.pixelSize: UiI.UiScale.px(10)
                            color: "#4fc3f7"
                            visible: modelData.precipProb > 0
                        }
                    }
                }
            }

            // Refresh button
            Rectangle {
                width: parent.width; height: 32; radius: 6
                color: refreshMouse.containsMouse ? UiI.Glass.hover(settingsMenu.accentColor) : "transparent"
                Behavior on color { ColorAnimation { duration: 80 } }
                Text {
                    anchors.centerIn: parent
                    text: Lang.get("weather.refresh", settingsMenu.uiLanguage)
                    font.pixelSize: UiI.UiScale.px(12)
                    color: settingsMenu.darkMode ? "#888" : "#666"
                }
                MouseArea {
                    id: refreshMouse
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: panelWindow.fetchWeather()
                }
            }
        }
    }
}

// Taskbar Window Preview (hover über Icons mit mehreren Fenstern)
TaskbarPreview {
    id: taskbarPreview
    settingsMenu: settingsMenu
}

// Snap Preview Overlay
SnapPreviewSimple {
    snapManager: snapManager
    settingsMenu: settingsMenu
}

// Docker Panel
FloatingWindow {
    id: dockerWindow
    visible: false
    implicitWidth: 340
    implicitHeight: 420
    color: "transparent"
    title: "quickshell-docker"
    BackgroundEffect.blurRegion: GlassRegion { window: dockerWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    onVisibleChanged: panelWindow.syncFocusGrab(dockerFocusGrab, visible)

    HyprlandFocusGrab {
        id: dockerFocusGrab
        windows: [dockerWindow]
        onCleared: dockerWindow.visible = false
    }

    Loader {
        id: dockerLoader
        anchors.fill: parent
        active: settingsMenu.showDockerTray
        source: "widgets/DockerPanel.qml"
        asynchronous: false

        onLoaded: {
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.windowVisible = Qt.binding(function() { return dockerWindow.visible })
        }
    }
}

// Ollama Panel
FloatingWindow {
    id: ollamaWindow
    visible: false
    implicitWidth: 360
    implicitHeight: 480
    color: "transparent"
    title: "quickshell-ollama"
    BackgroundEffect.blurRegion: GlassRegion { window: ollamaWindow; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    onVisibleChanged: panelWindow.syncFocusGrab(ollamaFocusGrab, visible)

    HyprlandFocusGrab {
        id: ollamaFocusGrab
        windows: [ollamaWindow]
        onCleared: ollamaWindow.visible = false
    }

    Loader {
        anchors.fill: parent
        active: settingsMenu.showOllamaTray
        source: "widgets/OllamaPanel.qml"
        onLoaded: {
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.windowVisible = Qt.binding(function() { return ollamaWindow.visible })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })
            item.defaultTerminal = Qt.binding(function() { return settingsMenu.defaultTerminal })
        }
    }
}

Connections {
    target: settingsMenu
    function onShowDockerTrayChanged() { if (!settingsMenu.showDockerTray) dockerWindow.visible = false }
    function onShowOllamaTrayChanged() { if (!settingsMenu.showOllamaTray) ollamaWindow.visible = false }
    function onShowNearbyTrayChanged() { if (!settingsMenu.showNearbyTray) nearbyWindow.visible = false }
    function onShowBatteryTrayChanged() { if (!settingsMenu.showBatteryTray) batteryWindow.visible = false }
    function onShowGraphicsTrayChanged() { if (!settingsMenu.showGraphicsTray) graphicsWindow.visible = false }
    function onShowPrinterTrayChanged() { if (!settingsMenu.showPrinterTray) printerWindow.visible = false }
    function onWinmodeEnabledChanged() { if (!settingsMenu.winmodeEnabled) winmodeWindow.visible = false }
    function onShowWinmodeTrayChanged() { if (!settingsMenu.showWinmodeTray) winmodeWindow.visible = false }
}

// Does (AI panel). A window closed by the compositor (title bar X) cannot be
// shown again, so the loader builds a fresh one; chats are stored on disk.
LazyLoader {
    id: copilotWindowLoader
    active: false

FloatingWindow {
    id: copilotFloating
    visible: false
    readonly property var host: copilotLoader.item
    onClosed: Qt.callLater(function() {
        copilotWindowLoader.active = false
        copilotWindowLoader.active = true
    })
    implicitWidth: 1100
    implicitHeight: 760
    color: "transparent"
    title: copilotLoader.item && copilotLoader.item.isPinned ? "quickshell-does-pinned" : Lang.get("copilot.title", settingsMenu.uiLanguage)
    BackgroundEffect.blurRegion: GlassRegion { window: copilotFloating; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === settingsMenu.primaryMonitor)
                return Quickshell.screens[i]
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    // Panel is always pinned — no FocusGrab needed

    Loader {
        id: copilotLoader
        anchors.fill: parent
        source: "widgets/CopilotPanelHost.qml"
        asynchronous: false

        onLoaded: {
            console.log("Copilot panel host loaded successfully")
            item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
            item.borderRadius = Qt.binding(function() { return settingsMenu.borderRadius })
            item.darkMode = Qt.binding(function() { return settingsMenu.darkMode })
            item.windowVisible = Qt.binding(function() { return copilotFloating.visible })
            item.uiLanguage = Qt.binding(function() { return settingsMenu.uiLanguage })

            // Handle pin state changes - close and reopen window
            item.closeAndReopenWindow.connect(function(newPinState) {
                console.log("[Copilot] ========================================")
                console.log("[Copilot] closeAndReopenWindow signal received!")
                console.log("[Copilot] newPinState:", newPinState)
                console.log("[Copilot] Closing window...")
                copilotFloating.visible = false
                Qt.callLater(function() {
                    console.log("[Copilot] Reopening window with newPinState:", newPinState)
                    panelWindow.openCopilotPopup(null)  // null = no icon positioning
                    console.log("[Copilot] ========================================")
                })
            })
        }

        onStatusChanged: {
            if (status === Loader.Error) {
                console.error("Copilot panel host failed to load")
            } else if (status === Loader.Loading) {
                console.log("Copilot panel host is loading...")
            }
        }
    }
}
}

}
