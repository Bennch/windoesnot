import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import Qt5Compat.GraphicalEffects
import Quickshell
import Quickshell.Wayland
import Quickshell.Io
import Quickshell.Hyprland
import Quickshell.Widgets
import "i18n/Lang.js" as Lang
import "LocaleNames.js" as LocaleNames
import "settings/Search.js" as SettingsSearch
import "widgets"
import "./i18n" as UiI

FloatingWindow {
    id: settingsMenu
    visible: false
    implicitWidth: Math.min(900, screen ? Math.max(1, screen.width - 16) : 900)
    implicitHeight: Math.min(700, screen ? Math.max(1, screen.height - 61) : 700)
    color: "transparent"
    title: "quickshell-settings"
    BackgroundEffect.blurRegion: GlassRegion { window: settingsMenu; radius: settingsMenu.borderRadius }
    screen: {
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === primaryMonitor) {
                return Quickshell.screens[i]
            }
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
    }

    // External references (passed from shell.qml)
    property var workspaceContainer
    property var panelWindow

    // Track if file dialog is open to prevent auto-close
    property bool fileDialogOpen: false
    property var authentication: null
    readonly property bool backupAuthenticationActive: authentication !== null && authentication.embedded
    // Any password dialog (embedded or its own window) must not close Settings: it takes the focus from the window.
    readonly property bool authenticationDialogActive: authentication !== null && authentication.active

    HyprlandFocusGrab {
        id: settingsFocusGrab
        windows: [settingsMenu]
        onCleared: {
            if (!settingsMenu.fileDialogOpen && !settingsMenu.colorPaletteVisible && !settingsMenu.authenticationDialogActive) {
                settingsMenu.visible = false
            }
        }
    }

    function syncFocusGrab() {
        if (!visible || fileDialogOpen || colorPaletteVisible || authenticationDialogActive) {
            settingsFocusGrab.active = false
        } else {
            // Quickshell clears active when a grab is dismissed or the window
            // has not mapped yet; a binding to visible is then lost.
            Qt.callLater(function() {
                if (settingsMenu.visible && !settingsMenu.fileDialogOpen && !settingsMenu.colorPaletteVisible
                        && !settingsMenu.authenticationDialogActive)
                    settingsFocusGrab.active = true
            })
        }
    }

    onFileDialogOpenChanged: syncFocusGrab()
    onAuthenticationDialogActiveChanged: syncFocusGrab()
    onColorPaletteVisibleChanged: syncFocusGrab()

    // Wenn Settings geschlossen wird, schließe auch colorPalette
    onVisibleChanged: {
        if (!visible) {
            colorPaletteVisible = false
            settingsQuery = ""
        } else {
            focusSearchTimer.restart()
            refreshLayoutOverride()
        }
        syncFocusGrab()
    }

    // The search field has the keyboard focus when the window opens (like the start menu): just type. The window must be
    // mapped and hold the focus grab first, so the focus is taken a moment after it became visible.
    Timer {
        id: focusSearchTimer
        interval: 120
        onTriggered: if (settingsMenu.visible) searchField.forceActiveFocus()
    }

    property string currentCategory: "desktop"
    // Experimental grouped sidebar (docs/SETTINGS-LAYOUT.md). The classic layout is the default and works without any of this:
    // when the nav model cannot be loaded, is inconsistent, or ~/.config/windoesnot/settings-layout-override says "classic",
    // navLayout stays "classic".
    property string settingsLayout: "classic"
    property string layoutOverride: ""
    property string layoutRequest: ""
    property bool layoutConfirmActive: false
    property int layoutConfirmSeconds: 0
    property bool navModelFailed: false
    property var navModel: null
    property string currentEntry: ""
    property int navTab: -1
    property bool navEntryOpening: false
    readonly property string navLayout: (navModel !== null && !navModelFailed && layoutOverride !== "classic" && settingsLayout === "grouped") ? "grouped" : "classic"
    readonly property bool navPageOpen: String(currentCategory).indexOf("nav_") === 0
    readonly property var navKnownPages: ["desktop", "monitors", "background", "appearance", "alignment", "input", "accessibility", "power", "apps", "winmode", "maintenance", "backups", "security", "updates", "info"]
    // Weather switched on in Apps without a place: turn it on once a place is chosen.
    property bool pendingWeatherOn: false
    // Full-text settings search (sidebar): results come from settings/Search.js.
    property string settingsQuery: ""
    property var settingsResults: navDecorateResults(SettingsSearch.search(settingsQuery, uiLanguage, 30))
    property string searchTargetText: ""
    property int searchTargetTries: 0
    // result.quiet: scroll to the setting but draw no highlight (opened from the tray, not from the search box)
    property bool searchTargetQuiet: false
    property Item searchTargetRow: null
    function openSearchResult(result) {
        searchTargetQuiet = result.quiet === true
        searchTargetRow = null
        currentCategory = result.page
        // Grouped layout: a hit inside a tab of a tabbed page opens that tab's entry
        if (navLayout === "grouped" && navModel !== null && typeof result.tab === "number" && result.tab >= 0) {
            var tabEntry = navModel.entryForPage(result.page, result.tab)
            if (tabEntry !== null) openNavEntry(tabEntry.id)
        }
        settingsQuery = ""
        searchTargetText = result.isCategory ? "" : result.text
        searchTargetTries = 0
        if (searchTargetText !== "") searchLocateTimer.restart()
    }
    // Tray settings (right click on the taskbar's system area): the Apps page, scrolled to the "Optional tools" section where
    // the taskbar symbols are switched on and off. The window may still be opening, so the search keeps trying for a while.
    function showOptionalTools() {
        searchTargetQuiet = true
        searchTargetRow = null
        currentCategory = "apps"
        settingsQuery = ""
        searchTargetText = Lang.get("apps.optionalTools", uiLanguage)
        searchTargetTries = -25
        searchLocateTimer.restart()
    }
    function currentPageItem() {
        if (navPageOpen) return navPageLoader.item
        var loaders = { desktop: desktopLoader, monitors: monitorsLoader, background: backgroundSettingsLoader,
                        appearance: appearanceLoader, alignment: alignmentLoader, input: inputLoader, accessibility: accessibilityLoader,
                        power: powerLoader, apps: appsLoader, winmode: winmodeLoader, maintenance: maintenanceLoader,
                        backups: backupsLoader, security: securityLoader, updates: updatesLoader, info: infoLoader }
        var loader = loaders[currentCategory]
        return loader ? loader.item : null
    }
    // First visible item of the loaded page that shows exactly this text.
    function findTextItem(root, text) {
        var stack = [root]
        while (stack.length > 0) {
            var node = stack.pop()
            if (node.visible === false) continue
            if (typeof node.text === "string" && node.text === text && node.width > 0) return node
            var kids = node.children
            if (kids) for (var i = kids.length - 1; i >= 0; i--) stack.push(kids[i])
        }
        return null
    }
    // Scroll to the setting a search result names and flash its row.
    function placeSearchHighlight() {
        var row = searchTargetRow
        if (!row || !settingsFlickable || !settingsFlickable.contentItem) return
        var spot = row.mapToItem(settingsFlickable.contentItem, 0, 0)
        // generous padding so the wash does not hug the text
        searchHighlight.x = spot.x - 14
        searchHighlight.y = spot.y - 9
        searchHighlight.width = row.width + 28
        searchHighlight.height = row.height + 18
    }
    function locateSearchTarget() {
        var page = currentPageItem()
        var item = page ? findTextItem(page, searchTargetText) : null
        if (!item) return false
        var row = item
        while (row.parent && row.parent !== page && row.parent.height <= 140 && row.parent.width >= row.width)
            row = row.parent
        var spot = row.mapToItem(settingsFlickable.contentItem, 0, 0)
        var maxY = Math.max(0, settingsFlickable.contentHeight - settingsFlickable.height)
        settingsFlickable.contentY = Math.max(0, Math.min(maxY, spot.y - 60))
        if (!searchTargetQuiet) {
            searchTargetRow = row
            placeSearchHighlight()
            searchHighlightAnimation.restart()
            // The page may still lay itself out (loaders, collapsing sections): place the highlight again once it is settled.
            searchSettleTimer.restart()
        }
        return true
    }
    Timer {
        id: searchSettleTimer
        interval: 300
        onTriggered: settingsMenu.placeSearchHighlight()
    }
    Timer {
        id: searchLocateTimer
        interval: 120
        repeat: true
        onTriggered: {
            if (settingsMenu.locateSearchTarget() || ++settingsMenu.searchTargetTries > 20) stop()
        }
    }

    // Scrollposition zurücksetzen beim Kategorie-Wechsel
    onCurrentCategoryChanged: {
        if (settingsFlickable) {
            settingsFlickable.contentY = 0
        }
        // Jumps from other pages (Security, Diagnosis, search ...) set currentCategory directly: keep the grouped sidebar in step.
        if (!navEntryOpening) {
            navTab = -1
            syncNavEntry()
        }
    }

    // ---- Grouped layout (experimental) ----
    function navFallbackToClassic(reason) {
        navModelFailed = true
        console.warn("[settings-nav] grouped layout disabled, using classic:", reason)
        if (navPageOpen) currentCategory = navModel !== null ? navModel.classicPageFor(currentCategory) : "desktop"
    }
    function initNavModel() {
        try {
            var component = Qt.createComponent("settings/NavModel.qml")
            if (component.status !== Component.Ready) throw new Error(component.errorString())
            var model = component.createObject(settingsMenu)
            if (model === null) throw new Error("NavModel.qml could not be created")
            var problems = model.problems(navKnownPages)
            if (problems.length > 0) throw new Error(problems.join("; "))
            navModel = model
            syncNavEntry()
        } catch (error) {
            navFallbackToClassic(String(error))
        }
    }
    function syncNavEntry() {
        if (navModel === null) return
        var entry = navModel.entryById(currentEntry)
        if (entry !== null && entry.page === currentCategory) return
        var found = navModel.entryForPage(currentCategory, -1)
        currentEntry = found !== null ? found.id : ""
    }
    function openNavEntry(id) {
        if (navModel === null) return
        var entry = navModel.entryById(id)
        if (entry === null) {
            console.warn("[settings-nav] unknown entry", id)
            return
        }
        navEntryOpening = true
        navTab = -1
        currentEntry = entry.id
        currentCategory = entry.page
        navTab = entry.initialTab
        navEntryOpening = false
    }
    function navDecorateResults(results) {
        if (navLayout !== "grouped" || navModel === null) return results
        var decorated = []
        for (var i = 0; i < results.length; i++) {
            var hit = results[i]
            var entry = navModel.entryForPage(hit.page, typeof hit.tab === "number" ? hit.tab : -1)
            decorated.push({ page: hit.page, tab: hit.tab, pageLabel: entry !== null ? Lang.get(entry.labelKey, uiLanguage) : hit.pageLabel,
                             text: hit.text, isCategory: hit.isCategory })
        }
        return decorated
    }
    onNavLayoutChanged: {
        if (navLayout === "classic") {
            if (navPageOpen && navModel !== null) currentCategory = navModel.classicPageFor(currentCategory)
        } else {
            syncNavEntry()
        }
    }
    function refreshLayoutOverride() {
        if (!layoutOverrideProbe.running) layoutOverrideProbe.running = true
    }
    // Escape hatch: a file containing "classic" wins over the saved value (written by `windoesnot-settings --layout classic`).
    Process {
        id: layoutOverrideProbe
        command: ["bash", "-c", "f=\"${XDG_CONFIG_HOME:-$HOME/.config}/windoesnot/settings-layout-override\"; if [ -r \"$f\" ]; then head -c 32 \"$f\"; fi; true"]
        running: false
        stdout: StdioCollector { id: layoutOverrideOut }
        onExited: settingsMenu.layoutOverride = layoutOverrideOut.text.trim().toLowerCase() === "classic" ? "classic" : ""
    }
    onLayoutRequestChanged: {
        if (layoutRequest === "") return
        var wanted = layoutRequest
        layoutRequest = ""
        applyLayoutRequest(wanted)
    }
    function applyLayoutRequest(wanted) {
        if (wanted === "grouped") {
            if (settingsLayout === "grouped") return
            settingsLayout = "grouped"
            // With the override file in force nothing changes on screen: no confirmation to give.
            if (layoutOverride !== "classic") {
                layoutConfirmSeconds = 15
                layoutConfirmActive = true
                layoutConfirmTimer.restart()
            }
        } else if (wanted === "classic") {
            layoutConfirmTimer.stop()
            layoutConfirmActive = false
            settingsLayout = "classic"
            saveSettings()
        }
    }
    function confirmLayout() {
        layoutConfirmTimer.stop()
        layoutConfirmActive = false
        saveSettings()
    }
    function revertLayout() {
        layoutConfirmTimer.stop()
        layoutConfirmActive = false
        settingsLayout = "classic"
        saveSettings()
    }
    Timer {
        id: layoutConfirmTimer
        interval: 1000
        repeat: true
        onTriggered: {
            settingsMenu.layoutConfirmSeconds -= 1
            if (settingsMenu.layoutConfirmSeconds <= 0) settingsMenu.revertLayout()
        }
    }

    property string accentColor: "#FE6F2D"
    property string inactiveBorderColor: "#595959"
    property int borderRadius: 10
    property int windowGaps: 5
    // Glass: how see-through menus and windows are (percent, the dark theme; light themes get a little more) and how
    // strongly Hyprland blurs what lies behind them (0 = off, 20 = strongest). See i18n/Glass.qml.
    // Browsers (Firefox, Chrome, Chromium, Brave, Edge, Vivaldi) follow the desktop's light/dark choice live: their profiles are set to "System" (no pinned values); off = profiles are left alone.
    property bool browsersFollowDesktop: true
    property int glassOpacity: 62
    property int glassBlur: 10
    property bool glassAdaptive: true
    property bool workspaceToggleEnabled: true
    property bool showSearchButton: true
    property bool showSettingsButton: true
    property bool showStoreButton: true
    property string taskbarAlignmentSetting: "center"
    // Seeded by the start scripts: settings.txt loads asynchronously, and until it arrives the panel would
    // sit on the first screen and then jump to the primary one (wrong monitor, flicker).
    property string primaryMonitor: Quickshell.env("WINDOESNOT_PRIMARY_MONITOR") || ""

    // Weather settings
    property bool showOllamaTray: false
    property bool showDockerTray: false
    property bool showNearbyTray: true
    property bool showBatteryTray: false
    property bool showGraphicsTray: false
    property bool showPrinterTray: true   // the printer icon (only there while a print job waits)
    property bool showWinmodeTray: true   // the Windows mode tray icon (only exists while the mode is enabled)
    property bool graphicsTraySeen: false  // not persisted; true once showGraphicsTray has been loaded or auto-detected
    property bool batteryTraySeen: false  // not persisted; true once showBatteryTray has been loaded or auto-detected
    property bool weatherEnabled: false
    property string weatherLocation: "tray"  // "tray" | "taskbar"
    property int weatherTaskbarIndex: -1  // position in taskbar model (-1 = end)
    property int weatherStartAreaSlot: -1  // -1 = in app repeater, 0/1/2 = before start / after start / after settings
    property string trayOrder: "weather,audio,bluetooth,network,battery,docker,ollama"
    property int traySeparatorNextId: 1
    property string weatherCity: ""
    property real weatherLatitude: 0.0
    property real weatherLongitude: 0.0

    // Start menu sidebar settings
    property string startMenuSidebarPosition: "left"
    property bool startMenuShowAllApps: true
    property bool startMenuShowPersonalized: true
    property bool startMenuShowDesktop: true
    property bool startMenuShowDocuments: true
    property bool startMenuShowDownloads: true
    property bool startMenuShowPictures: true
    property bool startMenuShowMusic: true
    property bool startMenuShowVideos: true
    // Construction-time bindings emit changes before Component.onCompleted.
    // Never write defaults until the saved settings have actually been read.
    property bool isLoadingSettings: true
    // Windows mode: the sidebar entry and the tray icon only exist once `windoesnot-winmode status` says enabled.
    property bool winmodeEnabled: false
    Process {
        id: winmodeProbe
        command: ["windoesnot-winmode", "status"]
        running: true
        stdout: StdioCollector { id: winmodeProbeOut }
        onExited: { try { settingsMenu.winmodeEnabled = JSON.parse(winmodeProbeOut.text).enabled === true } catch (e) { settingsMenu.winmodeEnabled = false } }
    }
    property bool colorPaletteVisible: false
    property string colorPaletteTarget: "accent"  // "accent" or "inactive"

    // Desktop settings
    property int desktopIconSize: 64
    property int desktopGridSize: 16
    property bool desktopShowTrash: true
    property int desktopLabelLines: 2

    // Appearance settings
    property string startOrbStyle: "classic"
    property string startOrbCustomSource: ""
    property bool darkMode: true
    property string gtkTheme: ""  // Current active theme (auto-updated from gsettings)
    property string gtkThemeDark: "adw-gtk3-dark"  // Preferred theme for dark mode
    property string gtkThemeLight: "adw-gtk3"      // Preferred theme for light mode
    property string cursorTheme: "Adwaita"
    property string iconTheme: "Win11"
    property string windowMode: "tiling"  // "tiling" or "floating"
    property bool floatingAvoidOverlap: false  // floating: new windows go where they hide the least of the open ones
    property bool hyprbarsPluginEnabled: true  // Enable/disable titlebar via bar_height
    property bool hyprbarsEnabled: false
    property int hyprbarsHeight: 30
    property string hyprbarsButtonAlign: "right"  // "left" or "right"

    // Individual button toggles
    property bool hyprbarsCloseButtonEnabled: true
    property bool hyprbarsMaxButtonEnabled: true
    property bool hyprbarsMinButtonEnabled: true

    // Hyprbars Design - Windows 11 Style
    property string hyprbarsBarColor: "rgba(2B2B2BDD)"
    property bool hyprbarsBarBlur: true
    property string hyprbarsTextColor: "#cccccc"
    property string hyprbarsBarColorDark: "rgba(2B2B2BDD)"  // Dark transparent
    property string hyprbarsBarColorLight: "rgba(FFFFFFDD)"  // White transparent
    property string hyprbarsTextColorDark: "#cccccc"  // Light gray text for dark mode
    property string hyprbarsTextColorLight: "#000000"  // Black text for light mode

    property int hyprbarsTextSize: 10
    property string hyprbarsTextFont: "Sans"
    property string hyprbarsTextAlign: "center"
    property bool hyprbarsBarTitleEnabled: true
    property int hyprbarsBarPadding: 10
    property int hyprbarsButtonPadding: 2

    // Hyprbars Button Colors (transparent for Windows 11 style)
    property string hyprbarsCloseButtonColor: "rgba(00000000)"
    property string hyprbarsMaxButtonColor: "rgba(00000000)"
    property string hyprbarsMinButtonColor: "rgba(00000000)"

    // Button Text Colors - Dark Mode (light icons)
    property string hyprbarsButtonTextColorDark: "#ffffff"  // White X
    property string hyprbarsButtonTextColorNeutralDark: "#cccccc"  // Light gray for maximize/minimize

    // Button Text Colors - Light Mode (dark icons - alle gleich dunkel)
    property string hyprbarsButtonTextColorLight: "#000000"  // Black X
    property string hyprbarsButtonTextColorNeutralLight: "#000000"  // Black for maximize/minimize (same as close)

    // Current active button text colors
    property string hyprbarsButtonTextColor: "#ffffff"
    property string hyprbarsButtonTextColorNeutral: "#cccccc"

    // Input settings - Mouse
    property real mouseSensitivity: 0.0  // -1.0 to 1.0
    property string mouseAccelProfile: "flat"  // "flat" or "adaptive"
    property int followMouse: 1  // 0=disabled, 1=move, 2=move+focus, 3=focus

    // Input settings - Keyboard
    property string keyboardLayout: "us"
    property int repeatRate: 25
    property int repeatDelay: 600
    property bool numlockByDefault: true

    // Input settings - Touchpad
    property bool touchpadNaturalScroll: false
    property bool touchpadDisableWhileTyping: true
    property bool touchpadTapToClick: true
    property string touchpadClickMethod: "areas"       // "areas" or "clickfinger"
    property bool touchpadMiddleEmulation: false
    property bool touchpadTapAndDrag: true
    property bool touchpadDragLock: false
    property real touchpadScrollFactor: 1.0            // 0.1 to 10
    property bool touchpadSpeedCustom: false           // false: the touchpad follows the global speed above
    property real touchpadSpeed: 0.0                   // -1.0 to 1.0, only used with touchpadSpeedCustom

    // UI Language
    property string uiLanguage: Qt.locale().name.indexOf("de") === 0 ? "de" : "en"

    // System language & region
    property string systemLocale: Quickshell.env("LANG") || "en_US.UTF-8"

    property bool localeChangeBusy: false
    property bool localeDialogOpen: false
    property string localeTaskStage: "authorize"
    property int localeTaskStep: 0
    property int localeTaskTotal: 0
    property string localeTaskDetail: ""
    property bool localeChangeFailed: false
    property string pendingSystemLocale: ""
    property string previousUiLanguage: ""

    // Date & Time settings
    property string timeZone: "UTC"
    property bool use24HourFormat: true
    // Calendar: holidays and week numbers
    property bool calendarHolidays: true
    property string calendarRegion: "auto"
    property string calendarState: "ALL"
    property bool calendarRegional: true
    property bool calendarObservances: true
    property bool calendarWeekNumbers: false
    property string calendarFirstDay: "auto"
    property bool ntpEnabled: true

    // Font settings
    property string fontInterface: "Cantarell 11"
    property string fontDocument: "Sans 11"
    property string fontMonospace: "Monospace 10"
    property string fontHinting: "slight"  // "none", "slight", "medium", "full"
    property string fontAntialiasing: "rgba"  // "none", "grayscale", "rgba"
    property real fontScaling: 1.0  // 0.5 to 2.0

    // Default applications
    property string defaultFileManager: "org.gnome.Nautilus.desktop"
    property string defaultTextEditor: "org.gnome.TextEditor.desktop"
    property string defaultImageViewer: "org.gnome.Loupe.desktop"
    property string defaultPdfViewer: "com.wps.Office.pdf.desktop"
    property string defaultWebBrowser: "firefox.desktop"
    property string defaultTerminal: ""

    // Model aliases for module access
    property alias iconThemesModel: _iconThemesModel
    property alias cursorThemesModel: _cursorThemesModel
    property alias keyboardLayoutsModel: _keyboardLayoutsModel
    property alias timezonesModel: _timezonesModel
    property alias systemLocalesModel: _systemLocalesModel
    property alias gtkThemesModel: _gtkThemesModel
    property alias desktopAppsModel: _desktopAppsModel
    property alias fileManagerAppsModel: _fileManagerAppsModel
    property alias textEditorAppsModel: _textEditorAppsModel
    property alias imageViewerAppsModel: _imageViewerAppsModel
    property alias pdfViewerAppsModel: _pdfViewerAppsModel
    property alias webBrowserAppsModel: _webBrowserAppsModel
    property alias terminalAppsModel: _terminalAppsModel
    property alias fontsModel: _fontsModel
    property alias monospaceFontsModel: _monospaceFontsModel

    // App override reference from shell.qml
    property var appReplace: null
    property var appReplaceLoader: null

    // Function to save app override to replace.qml
    // Merge rapid changes and serialize writes; the backend locks and commits
    // one data file, then checks the compositor's actual reload result.
    property var pendingHyprState: ({})
    property string windowModeTransitionAfterApply: ""

    function requestHyprState(group, values) {
        pendingHyprState[group] = values
        hyprStateTimer.restart()
    }

    Timer {
        id: hyprStateTimer
        interval: 120
        onTriggered: {
            if (hyprStateProc.running) {
                restart()
                return
            }
            hyprStateProc.command = ["windoesnot-settings", JSON.stringify(settingsMenu.pendingHyprState)]
            settingsMenu.pendingHyprState = ({})
            hyprStateProc.running = true
        }
    }

    Process {
        id: hyprStateProc
        stderr: StdioCollector {
            onStreamFinished: {
                if (text.trim().length > 0) console.error("Hyprland settings:", text)
            }
        }
        onExited: function(code) {
            if (code !== 0) console.error("Hyprland settings could not be applied:", code)
            rearmFocusGrabTimer.restart()
            if (windowModeTransitionAfterApply.length > 0) {
                var transition = windowModeTransitionAfterApply
                windowModeTransitionAfterApply = ""
                if (code === 0)
                    windowModeTransitionProc.mode = transition
                if (code === 0)
                    windowModeTransitionProc.running = true
            }
        }
    }

    // Applying Hyprland state reloads the compositor config, which drops the focus grab on the compositor side while
    // Quickshell still believes it is active. The settings window then stays open on clicks elsewhere and keeps eating
    // pointer input. Re-create the grab once the reload and the window transition are done.
    Timer {
        id: rearmFocusGrabTimer
        interval: 500
        repeat: false
        onTriggered: {
            settingsFocusGrab.active = false
            settingsMenu.syncFocusGrab()
        }
    }

    // A mode switch is a one-off transition. New windows are handled by the
    // floating-mode rule; current normal clients retain their arrangement and
    // are simply released from their tiled layout after the config reload.
    Process {
        id: windowModeTransitionProc
        property string mode: ""
        command: ["windoesnot-transition-window-mode", mode]
        running: false
        onExited: rearmFocusGrabTimer.restart()
        stderr: StdioCollector {
            onStreamFinished: {
                if (text.trim().length > 0) console.error("Window mode transition:", text)
            }
        }
    }

    function saveAppOverride(appName, iconPath, cmdPath, isCustomIcon) {
        console.log("=== Saving app override:", appName, iconPath, cmdPath, isCustomIcon)

        var workDir = Qt.resolvedUrl(".").toString().replace("file://", "")
        var customIconStr = isCustomIcon ? "true" : "false"

        var saveProc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["python3", "update_replace.py", "save", "' +
                     appName.replace(/"/g, '\\"') + '", "' +
                     iconPath.replace(/"/g, '\\"') + '", "' +
                     cmdPath.replace(/"/g, '\\"') + '", "' + customIconStr + '"]; ' +
            'running: true; ' +
            'workingDirectory: "' + workDir + '"; }',
            settingsMenu
        )

        saveProc.stdout = Qt.createQmlObject('import Quickshell.Io; StdioCollector { }', saveProc)
        saveProc.stderr = Qt.createQmlObject('import Quickshell.Io; StdioCollector { }', saveProc)

        saveProc.stdout.streamFinished.connect(function() {
            if (saveProc.stdout.text.trim().length > 0) {
                console.log("Save output:", saveProc.stdout.text)
            }
        })

        saveProc.stderr.streamFinished.connect(function() {
            if (saveProc.stderr.text.trim().length > 0) {
                console.error("Save error:", saveProc.stderr.text)
            }
        })

        saveProc.exited.connect(function() {
            console.log("=== Override saved, reloading replace.qml...")
            Qt.callLater(function() {
                if (appReplaceLoader) {
                    appReplaceLoader.source = ""
                    Qt.callLater(function() {
                        appReplaceLoader.source = "replace.qml"
                        console.log("=== replace.qml reloaded")
                        // Trigger reload of overrides list in GUI
                        overridesListChanged()
                    })
                }
            })
        })
    }

    signal overridesListChanged()

    // Function to delete app override from replace.qml
    function deleteAppOverride(appName) {
        console.log("=== Deleting app override:", appName)

        var workDir = Qt.resolvedUrl(".").toString().replace("file://", "")

        var deleteProc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["python3", "update_replace.py", "delete", "' + appName.replace(/"/g, '\\"') + '"]; ' +
            'running: true; ' +
            'workingDirectory: "' + workDir + '"; }',
            settingsMenu
        )

        deleteProc.stdout = Qt.createQmlObject('import Quickshell.Io; StdioCollector { }', deleteProc)
        deleteProc.stderr = Qt.createQmlObject('import Quickshell.Io; StdioCollector { }', deleteProc)

        deleteProc.stdout.streamFinished.connect(function() {
            if (deleteProc.stdout.text.trim().length > 0) {
                console.log("Delete output:", deleteProc.stdout.text)
            }
        })

        deleteProc.stderr.streamFinished.connect(function() {
            if (deleteProc.stderr.text.trim().length > 0) {
                console.error("Delete error:", deleteProc.stderr.text)
            }
        })

        deleteProc.exited.connect(function() {
            console.log("=== Override deleted, reloading replace.qml...")
            Qt.callLater(function() {
                if (appReplaceLoader) {
                    appReplaceLoader.source = ""
                    Qt.callLater(function() {
                        appReplaceLoader.source = "replace.qml"
                        console.log("=== replace.qml reloaded")
                        // Trigger reload of overrides list in GUI
                        overridesListChanged()
                    })
                }
            })
        })
    }

    // Dynamic icon themes model
    ListModel {
        id: _iconThemesModel
    }

    // Load available icon themes from system
    Process {
        id: iconThemesLoader
        command: ["bash", "-c", "find /usr/share/icons ~/.local/share/icons ~/.icons -maxdepth 1 -type d 2>/dev/null | while read dir; do [ -f \"$dir/index.theme\" ] && basename \"$dir\"; done | sort -u"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var themes = this.text.trim().split("\n").filter(function(t) { return t.length > 0; })
                    _iconThemesModel.clear()
                    for (var i = 0; i < themes.length; i++) {
                        _iconThemesModel.append({name: themes[i]})
                    }
                    console.log("Loaded", _iconThemesModel.count, "icon themes")
                } catch (e) {
                    console.error("Error loading icon themes:", e)
                }
            }
        }

        stderr: StdioCollector {
            onStreamFinished: {
                if (this.text.trim().length > 0) {
                    console.error("Icon themes loader error:", this.text.trim())
                }
            }
        }
    }

    // Dynamic cursor themes model
    ListModel {
        id: _cursorThemesModel
    }

    // Load available cursor themes from system
    Process {
        id: cursorThemesLoader
        command: ["bash", "-c", "find /usr/share/icons ~/.local/share/icons ~/.icons -maxdepth 2 -type d -name 'cursors' 2>/dev/null | while read dir; do dirname \"$dir\"; done | while read dir; do basename \"$dir\"; done | sort -u"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                var themes = this.text.trim().split("\n").filter(function(t) { return t.length > 0; })
                _cursorThemesModel.clear()
                for (var i = 0; i < themes.length; i++) {
                    _cursorThemesModel.append({name: themes[i]})
                }
                console.log("Loaded", _cursorThemesModel.count, "cursor themes")
            }
        }
    }

    // Dynamic keyboard layouts model
    ListModel {
        id: _keyboardLayoutsModel
    }

    // Load available keyboard layouts from system
    Process {
        id: keyboardLayoutsLoader
        command: ["bash", "-c", "awk '/^! layout/,/^! variant/' /usr/share/X11/xkb/rules/base.lst 2>/dev/null | grep -E '^\\s+\\w+\\s+' | awk '{code=$1; $1=\"\"; gsub(/^\\s+/, \"\"); print code\"|\"$0}' | sort -t'|' -k2"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                var lines = this.text.trim().split("\n").filter(function(l) { return l.length > 0 && l.indexOf("|") > 0; })
                _keyboardLayoutsModel.clear()
                for (var i = 0; i < lines.length; i++) {
                    var parts = lines[i].split("|")
                    if (parts.length === 2) {
                        _keyboardLayoutsModel.append({value: parts[0].trim(), text: parts[1].trim()})
                    }
                }
                console.log("Loaded", _keyboardLayoutsModel.count, "keyboard layouts")
            }
        }
    }

    // Dynamic timezones model
    ListModel {
        id: _timezonesModel
    }

    // Load available timezones from system
    Process {
        id: timezonesLoader
        command: ["bash", "-c", "timedatectl list-timezones 2>/dev/null | sort"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                var zones = this.text.trim().split("\n").filter(function(z) { return z.length > 0; })
                _timezonesModel.clear()
                for (var i = 0; i < zones.length; i++) {
                    var zone = zones[i].trim()
                    _timezonesModel.append({value: zone, text: zone})
                }
                console.log("Loaded", _timezonesModel.count, "timezones")
            }
        }
    }

    // Dynamic system locales model
    ListModel {
        id: _systemLocalesModel
    }

    // Load available locales from system
    Process {
        id: systemLocalesLoader
        command: ["locale", "-a"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                var locales = this.text.trim().split("\n").filter(function(l) { return l.length > 0; })
                _systemLocalesModel.clear()
                for (var i = 0; i < locales.length; i++) {
                    var locale = LocaleNames.normalize(locales[i])
                    if (!LocaleNames.isLanguageLocale(locale) || locale.indexOf(".UTF-8") < 0) continue
                    var info = Qt.locale(locale)
                    var label = info.nativeLanguageName || locale
                    if (info.nativeTerritoryName) label += " (" + info.nativeTerritoryName + ")"
                    _systemLocalesModel.append({value: locale, text: label, installed: true})
                }
                for (const target of ["de_DE.UTF-8", "en_US.UTF-8"]) {
                    var found = false
                    for (var j = 0; j < _systemLocalesModel.count; j++) if (_systemLocalesModel.get(j).value === target) found = true
                    if (!found) {
                        var info = Qt.locale(target)
                        var label = info.nativeLanguageName + " (" + info.nativeTerritoryName + ")"
                            + " · " + Lang.get("input.localeSetup", settingsMenu.uiLanguage)
                        _systemLocalesModel.append({value: target, text: label, installed: false})
                    }
                }
                console.log("Loaded", _systemLocalesModel.count, "system locales")
            }
        }
    }

    // Dynamic GTK themes model
    ListModel {
        id: _gtkThemesModel
    }

    // Load available GTK themes from system
    Process {
        id: gtkThemesLoader
        command: ["bash", "-c", "find /usr/share/themes ~/.local/share/themes ~/.themes -maxdepth 2 -type d \\( -name 'gtk-3.0' -o -name 'gtk-4.0' \\) 2>/dev/null | while read dir; do dirname \"$dir\"; done | while read dir; do basename \"$dir\"; done | sort -u"]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                var themes = this.text.trim().split("\n").filter(function(t) { return t.length > 0; })
                _gtkThemesModel.clear()
                for (var i = 0; i < themes.length; i++) {
                    _gtkThemesModel.append({name: themes[i]})
                }
                console.log("Loaded", _gtkThemesModel.count, "GTK themes")
            }
        }
    }

    // Load current GTK theme from gsettings
    Process {
        id: currentGtkThemeLoader
        command: ["bash", "-c", "gsettings get org.gnome.desktop.interface gtk-theme | tr -d \"'\""]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                var currentTheme = this.text.trim()
                if (currentTheme.length > 0) {
                    settingsMenu.gtkTheme = currentTheme
                    console.log("Loaded current GTK theme from gsettings:", currentTheme)
                }
            }
        }
    }

    // General app model (all non-game apps, for override section)
    ListModel { id: _desktopAppsModel }
    Process {
        id: desktopAppsLoader
        command: ["bash", "-c",
            "find /usr/share/applications ~/.local/share/applications /var/lib/flatpak/exports/share/applications -maxdepth 1 -name '*.desktop' 2>/dev/null | while read f; do" +
            "  grep -q '^NoDisplay=true' \"$f\" 2>/dev/null && continue;" +
            "  categories=$(grep '^Categories=' \"$f\" 2>/dev/null | head -1 | cut -d= -f2-);" +
            "  echo \"$categories\" | grep -qi 'game' && continue;" +
            "  name=$(grep '^Name=' \"$f\" 2>/dev/null | head -1 | cut -d= -f2-);" +
            "  [ -z \"$name\" ] && continue;" +
            "  grep -q '^Exec=' \"$f\" 2>/dev/null || continue;" +
            "  echo \"$name\";" +
            "done | sort -u"
        ]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                var apps = this.text.trim().split("\n").filter(function(a) { return a.length > 0 })
                _desktopAppsModel.clear()
                for (var i = 0; i < apps.length; i++)
                    _desktopAppsModel.append({ name: apps[i] })
            }
        }
    }

    // Per-category app models
    ListModel { id: _fileManagerAppsModel }
    ListModel { id: _textEditorAppsModel }
    ListModel { id: _imageViewerAppsModel }
    ListModel { id: _pdfViewerAppsModel }
    ListModel { id: _webBrowserAppsModel }
    ListModel { id: _terminalAppsModel }
    ListModel { id: _fontsModel }
    ListModel { id: _monospaceFontsModel }

    // Helper: parse "Name|file.desktop" lines into a ListModel
    function parseAppsIntoModel(text, model) {
        var lines = text.trim().split("\n").filter(function(a) { return a.length > 0 })
        model.clear()
        for (var i = 0; i < lines.length; i++) {
            var sep = lines[i].indexOf("|")
            if (sep > 0)
                model.append({ name: lines[i].substring(0, sep), desktopFile: lines[i].substring(sep + 1) })
        }
    }

    // Build a per-MIME gio-based app lookup command
    // requireCat: grep -E pattern that must match Categories= (empty = no requirement)
    // excludeCat: grep -E pattern that must NOT match Categories= (empty = no exclusion)
    function mimeAppsCmd(mimeType, requireCat, excludeCat) {
        var catFilter = ""
        if (requireCat || excludeCat) {
            catFilter = " cats=$(grep '^Categories=' \"$f\" 2>/dev/null | head -1);"
            if (excludeCat)
                catFilter += " echo \"$cats\" | grep -qE '" + excludeCat + "' && break;"
            if (requireCat)
                catFilter += " echo \"$cats\" | grep -qE '" + requireCat + "' || break;"
        }
        return "gio mime " + mimeType + " 2>/dev/null | sed -n \"s/^\\t//p\" | while read d; do" +
               " for dir in /usr/share/applications \"$HOME/.local/share/applications\" /var/lib/flatpak/exports/share/applications; do" +
               "  f=\"$dir/$d\"; if [ -f \"$f\" ]; then" +
               catFilter +
               // the app's name in the UI language (Name[de]=...), else the plain Name=
               (uiLanguage !== "en" ? "   name=$(awk -F= '/^\\[/{s=($0==\"[Desktop Entry]\")} s && $1==\"Name[" + uiLanguage + "]\"{print substr($0,index($0,\"=\")+1); exit}' \"$f\" 2>/dev/null);" : "   name=;") +
               "   [ -n \"$name\" ] || name=$(grep \"^Name=\" \"$f\" 2>/dev/null | head -1 | cut -d= -f2-);" +
               "   [ -n \"$name\" ] && echo \"$name|$d\" && break;" +
               "  fi; done; done | sort -u"
    }

    Process {
        id: fileManagerAppsLoader
        command: ["bash", "-c", settingsMenu.mimeAppsCmd("inode/directory")]
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.parseAppsIntoModel(this.text, _fileManagerAppsModel) }
    }
    Process {
        id: textEditorAppsLoader
        command: ["bash", "-c", settingsMenu.mimeAppsCmd("text/plain")]
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.parseAppsIntoModel(this.text, _textEditorAppsModel) }
    }
    Process {
        id: imageViewerAppsLoader
        // Require Viewer category, exclude browsers and PDF-only apps
        command: ["bash", "-c", settingsMenu.mimeAppsCmd("image/png", "Viewer", "WebBrowser|Office")]
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.parseAppsIntoModel(this.text, _imageViewerAppsModel) }
    }
    Process {
        id: pdfViewerAppsLoader
        // Require Office category (PDF viewers), exclude browsers
        command: ["bash", "-c", settingsMenu.mimeAppsCmd("application/pdf", "Office", "WebBrowser")]
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.parseAppsIntoModel(this.text, _pdfViewerAppsModel) }
    }
    Process {
        id: webBrowserAppsLoader
        // Only apps that register for http scheme handler
        command: ["bash", "-c", settingsMenu.mimeAppsCmd("x-scheme-handler/http", "WebBrowser", "")]
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.parseAppsIntoModel(this.text, _webBrowserAppsModel) }
    }
    Process {
        id: terminalAppsLoader
        command: ["bash", "-c",
            "grep -rl 'TerminalEmulator' /usr/share/applications/ \"$HOME/.local/share/applications\" 2>/dev/null | while read f; do " +
            "  grep -q '^NoDisplay=true' \"$f\" && continue; " +
            "  basename \"$f\" | grep -qiE 'server|client|preferences' && continue; " +
            "  n=$(grep '^Name=' \"$f\" | head -1 | cut -d= -f2-); " +
            "  e=$(grep '^Exec=' \"$f\" | head -1 | cut -d= -f2- | awk '{print $1}'); " +
            "  [ -n \"$n\" ] && [ -n \"$e\" ] && printf '%s (%s)|%s\\n' \"$n\" \"$e\" \"$e\"; " +
            "done | sort -u | awk -F'|' '!seen[$2]++'"]
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.parseAppsIntoModel(this.text, _terminalAppsModel) }
    }

    // The fields show the fonts that are really in use, not this file's built-in defaults.
    Process {
        id: currentFontsLoader
        command: ["bash", "-c", "for key in font-name document-font-name monospace-font-name; do gsettings get org.gnome.desktop.interface $key; done"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                var values = this.text.trim().split("\n").map(line => line.trim().replace(/^'|'$/g, ""))
                if (values.length !== 3 || values.indexOf("") >= 0) return
                settingsMenu.isLoadingSettings = true
                settingsMenu.fontInterface = values[0]
                settingsMenu.fontDocument = values[1]
                settingsMenu.fontMonospace = values[2]
                settingsMenu.isLoadingSettings = false
            }
        }
    }
    Process {
        id: fontsLoader
        command: ["bash", "-c", "fc-list --format='%{family[0]}\\n' | sort -u"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                var lines = this.text.trim().split("\n")
                _fontsModel.clear()
                for (var i = 0; i < lines.length; i++) {
                    var f = lines[i].trim()
                    if (f) _fontsModel.append({ name: f })
                }
            }
        }
    }
    Process {
        id: monospaceFontsLoader
        command: ["bash", "-c", "fc-list :spacing=mono --format='%{family[0]}\\n' | sort -u"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                var lines = this.text.trim().split("\n")
                _monospaceFontsModel.clear()
                for (var i = 0; i < lines.length; i++) {
                    var f = lines[i].trim()
                    if (f) _monospaceFontsModel.append({ name: f })
                }
            }
        }
    }

    // Load current default applications from xdg-mime
    Process {
        id: defaultAppsLoader
        command: ["bash", "-c",
            "echo \"filemanager=$(xdg-mime query default inode/directory)\" && " +
            "echo \"texteditor=$(xdg-mime query default text/plain)\" && " +
            "echo \"imageviewer=$(xdg-mime query default image/png)\" && " +
            "echo \"pdfviewer=$(xdg-mime query default application/pdf)\" && " +
            "echo \"webbrowser=$(xdg-mime query default x-scheme-handler/http)\""
        ]
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                // Guard: prevent onChange handlers from writing back to xdg-mime while loading
                var wasLoading = settingsMenu.isLoadingSettings
                settingsMenu.isLoadingSettings = true
                var lines = this.text.trim().split("\n")
                for (var i = 0; i < lines.length; i++) {
                    var eqPos = lines[i].indexOf("=")
                    if (eqPos > 0) {
                        var key = lines[i].substring(0, eqPos)
                        var value = lines[i].substring(eqPos + 1).trim()
                        if (value.length === 0) continue
                        if (key === "filemanager") settingsMenu.defaultFileManager = value
                        else if (key === "texteditor") settingsMenu.defaultTextEditor = value
                        else if (key === "imageviewer") settingsMenu.defaultImageViewer = value
                        else if (key === "pdfviewer") settingsMenu.defaultPdfViewer = value
                        else if (key === "webbrowser") settingsMenu.defaultWebBrowser = value
                    }
                }
                settingsMenu.isLoadingSettings = wasLoading
                console.log("Loaded default applications from xdg-mime")
            }
        }
    }

    Component.onCompleted: {
        Lang.setCurrent(uiLanguage)
        initNavModel()
        refreshLayoutOverride()
        loadSettings()
        // Load themes with a small delay to ensure proper initialization
        Qt.callLater(function() {
            console.log("Starting theme loaders...")
            iconThemesLoader.running = true
            cursorThemesLoader.running = true
            keyboardLayoutsLoader.running = true
            timezonesLoader.running = true
            systemLocalesLoader.running = true
            gtkThemesLoader.running = true
            desktopAppsLoader.running = true
            fileManagerAppsLoader.running = true
            textEditorAppsLoader.running = true
            imageViewerAppsLoader.running = true
            pdfViewerAppsLoader.running = true
            webBrowserAppsLoader.running = true
            terminalAppsLoader.running = true
            defaultAppsLoader.running = true
            fontsLoader.running = true
            monospaceFontsLoader.running = true
            currentFontsLoader.running = true
        })
    }

    onInactiveBorderColorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprlandBorders()
        }
    }

    onBorderRadiusChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprlandAppearance()
            updateGtkAccentCss()
            updateSnappySwitcherTheme()
        }
    }

    onPrimaryMonitorChanged: {
        if (!isLoadingSettings) updateSnappySwitcherTheme()
    }

    onWindowGapsChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprlandAppearance()
        }
    }

    onBrowsersFollowDesktopChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateBrowserTheme()
        }
    }

    onGlassAdaptiveChanged: {
        UiI.Glass.adaptive = glassAdaptive
        if (!isLoadingSettings) saveSettings()
    }

    onGlassOpacityChanged: {
        UiI.Glass.alpha = Math.max(0.3, Math.min(1.0, glassOpacity / 100))
        if (!isLoadingSettings) saveSettings()
    }

    onGlassBlurChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprlandGlass()
        }
    }

    function updateHyprlandBorders() {
        requestHyprState("borders", {active: accentColor, inactive: inactiveBorderColor})
    }

    function updateHyprlandAppearance() {
        requestHyprState("appearance", {radius: borderRadius, gaps: windowGaps})
    }

    function updateHyprlandGlass() {
        requestHyprState("glass", {blur: glassBlur})
    }

    Process {
        id: updateHyprlandProc
        command: ["bash", "-c", ""]
        running: false
        onRunningChanged: {
            if (!running) {
                console.log("Hyprland borders updated")
            }
        }
    }

    Process {
        id: updateHyprlandAppearanceProc
        command: ["bash", "-c", ""]
        running: false
        onRunningChanged: {
            if (!running) {
                console.log("Hyprland appearance updated")
            }
        }
    }

    Process {
        id: localeProc
        running: false
        stdout: SplitParser { onRead: (line) => settingsMenu.acceptLocaleProgress(line) }
        stderr: StdioCollector { id: localeErrors }
        onExited: (code) => settingsMenu.finishLanguageChange(code)
    }

    Process {
        id: userDirsProc
        running: false
    }

    Process {
        id: timezoneProc
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.acceptTimeZone(this.text.trim()) }
    }

    Process {
        id: ntpProc
        running: false
        stdout: StdioCollector { onStreamFinished: settingsMenu.acceptNtp(this.text.trim()) }
    }

    function updateWindowPositions() {
        var sidebarHidden = startMenuSidebarPosition === "hidden"
        var startmenuW = sidebarHidden ? 605 : 820
        var startmenuH = Math.min(720, Math.max(300, (settingsMenu.screen ? settingsMenu.screen.height : 800) - 60))
        var startmenuX = taskbarAlignmentSetting === "left" ? 10
                       : Math.max(0, Math.round(((settingsMenu.screen ? settingsMenu.screen.width : 1280) - startmenuW) / 2))
        var settingsX = taskbarAlignmentSetting === "left" ? 10 : Math.max(0, Math.round(((settingsMenu.screen ? settingsMenu.screen.width : 1280) - 900) / 2))
        var startmenuY = Math.max(0, (settingsMenu.screen ? settingsMenu.screen.height : 800) - 45 - startmenuH)
        var settingsY = Math.max(0, (settingsMenu.screen ? settingsMenu.screen.height : 800) - 45 - 700)

        // Update the existing named rule so the size also applies on future maps.
        var startmenuSizeRuleProc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["windoesnot-bounded", "8", "windoesnot-hyprctl", "keyword", "windowrule[startmenu-config]:size", "' + startmenuW + ' ' + startmenuH + '"]; ' +
            'running: true; }',
            settingsMenu
        )
        // Also directly resize the existing window in case it's already mapped
        var startmenuResizeProc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["windoesnot-bounded", "8", "windoesnot-hyprctl", "dispatch", "resizewindowpixel", "exact ' + startmenuW + ' ' + startmenuH + ',title:quickshell-startmenu"]; ' +
            'running: true; }',
            settingsMenu
        )
        var startmenuMoveProc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["windoesnot-bounded", "8", "windoesnot-hyprctl", "keyword", "windowrule[startmenu-config]:move", "' + startmenuX + ' ' + startmenuY + '"]; ' +
            'running: true; }',
            settingsMenu
        )
        var settingsRuleProc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["windoesnot-bounded", "8", "windoesnot-hyprctl", "keyword", "windowrule[settings-config]:move", "' + settingsX + ' ' + settingsY + '"]; ' +
            'running: true; }',
            settingsMenu
        )

        console.log("Updated window positions: startmenu " + startmenuW + "x" + startmenuH + " at " + startmenuX + "," + startmenuY)
    }

    function loadSettings() {
        var configPath = Qt.resolvedUrl("settings.txt").toString().replace("file://", "")
        console.log("Loading settings from:", configPath)

        isLoadingSettings = true

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "if [ -f \'' + configPath + '\' ]; then cat \'' + configPath + '\'; fi"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { ' +
            'onStreamFinished: { ' +
            'var lines = this.text.trim().split("\\n"); ' +
            'for (var i = 0; i < lines.length; i++) { ' +
            'var parts = lines[i].split("="); ' +
            'if (parts.length === 2) { ' +
            'var key = parts[0]; ' +
            'var value = parts[1]; ' +
            'if (key === "accentColor") settingsMenu.accentColor = value; ' +
            'else if (key === "inactiveBorderColor") settingsMenu.inactiveBorderColor = value; ' +
            'else if (key === "borderRadius") settingsMenu.borderRadius = parseInt(value); ' +
            'else if (key === "windowGaps") settingsMenu.windowGaps = parseInt(value); ' +
            'else if (key === "browsersFollowDesktop") settingsMenu.browsersFollowDesktop = (value === "true"); ' +
            'else if (key === "glassOpacity") settingsMenu.glassOpacity = parseInt(value); ' +
            'else if (key === "glassBlur") settingsMenu.glassBlur = parseInt(value); ' +
            'else if (key === "glassAdaptive") settingsMenu.glassAdaptive = (value !== "false"); ' +
            'else if (key === "workspaceToggle") { ' +
            'settingsMenu.workspaceToggleEnabled = (value === "true"); ' +
            'workspaceContainer.visible = settingsMenu.workspaceToggleEnabled; ' +
            '} ' +
            'else if (key === "showSearchButton") settingsMenu.showSearchButton = (value === "true"); ' +
            'else if (key === "showSettingsButton") settingsMenu.showSettingsButton = (value === "true"); ' +
            'else if (key === "showStoreButton") settingsMenu.showStoreButton = (value === "true"); ' +
            'else if (key === "defaultTerminal") settingsMenu.defaultTerminal = value; ' +
            'else if (key === "taskbarAlignment") { ' +
            'settingsMenu.taskbarAlignmentSetting = value; ' +
            'panelWindow.taskbarAlignment = value; ' +
            '} ' +
            'else if (key === "startOrbStyle") settingsMenu.startOrbStyle = value; ' +
            'else if (key === "startOrbCustomSource") settingsMenu.startOrbCustomSource = value; ' +
            'else if (key === "settingsLayout") settingsMenu.settingsLayout = (value === "grouped" ? "grouped" : "classic"); ' +
            'else if (key === "darkMode") settingsMenu.darkMode = (value === "true"); ' +
            'else if (key === "gtkThemeDark") settingsMenu.gtkThemeDark = value; ' +
            'else if (key === "gtkThemeLight") settingsMenu.gtkThemeLight = value; ' +
            'else if (key === "cursorTheme") settingsMenu.cursorTheme = value; ' +
            'else if (key === "iconTheme") settingsMenu.iconTheme = value; ' +
            'else if (key === "windowMode") settingsMenu.windowMode = value; ' +
            'else if (key === "floatingAvoidOverlap") settingsMenu.floatingAvoidOverlap = (value === "true"); ' +
            'else if (key === "hyprbarsPluginEnabled") settingsMenu.hyprbarsPluginEnabled = (value === "true"); ' +
            'else if (key === "hyprbarsEnabled") settingsMenu.hyprbarsEnabled = (value === "true"); ' +
            'else if (key === "hyprbarsHeight") settingsMenu.hyprbarsHeight = parseInt(value); ' +
            'else if (key === "hyprbarsButtonAlign") settingsMenu.hyprbarsButtonAlign = value; ' +
            'else if (key === "hyprbarsCloseButtonEnabled") settingsMenu.hyprbarsCloseButtonEnabled = (value === "true"); ' +
            'else if (key === "hyprbarsMaxButtonEnabled") settingsMenu.hyprbarsMaxButtonEnabled = (value === "true"); ' +
            'else if (key === "hyprbarsMinButtonEnabled") settingsMenu.hyprbarsMinButtonEnabled = (value === "true"); ' +
            'else if (key === "hyprbarsBarColor") settingsMenu.hyprbarsBarColor = value; ' +
            'else if (key === "hyprbarsBarBlur") settingsMenu.hyprbarsBarBlur = (value === "true"); ' +
            'else if (key === "hyprbarsTextColor") settingsMenu.hyprbarsTextColor = value; ' +
            'else if (key === "hyprbarsTextSize") settingsMenu.hyprbarsTextSize = parseInt(value); ' +
            'else if (key === "hyprbarsTextFont") settingsMenu.hyprbarsTextFont = value; ' +
            'else if (key === "hyprbarsTextAlign") settingsMenu.hyprbarsTextAlign = value; ' +
            'else if (key === "hyprbarsBarTitleEnabled") settingsMenu.hyprbarsBarTitleEnabled = (value === "true"); ' +
            'else if (key === "hyprbarsCloseButtonColor") settingsMenu.hyprbarsCloseButtonColor = value; ' +
            'else if (key === "hyprbarsMaxButtonColor") settingsMenu.hyprbarsMaxButtonColor = value; ' +
            'else if (key === "hyprbarsMinButtonColor") settingsMenu.hyprbarsMinButtonColor = value; ' +
            'else if (key === "hyprbarsButtonTextColor") settingsMenu.hyprbarsButtonTextColor = value; ' +
            'else if (key === "hyprbarsButtonTextColorNeutral") settingsMenu.hyprbarsButtonTextColorNeutral = value; ' +
            'else if (key === "mouseSensitivity") settingsMenu.mouseSensitivity = parseFloat(value); ' +
            'else if (key === "mouseAccelProfile") settingsMenu.mouseAccelProfile = value; ' +
            'else if (key === "followMouse") settingsMenu.followMouse = parseInt(value); ' +
            'else if (key === "keyboardLayout") settingsMenu.keyboardLayout = value; ' +
            'else if (key === "repeatRate") settingsMenu.repeatRate = parseInt(value); ' +
            'else if (key === "repeatDelay") settingsMenu.repeatDelay = parseInt(value); ' +
            'else if (key === "numlockByDefault") settingsMenu.numlockByDefault = (value === "true"); ' +
            'else if (key === "touchpadNaturalScroll") settingsMenu.touchpadNaturalScroll = (value === "true"); ' +
            'else if (key === "touchpadDisableWhileTyping") settingsMenu.touchpadDisableWhileTyping = (value === "true"); ' +
            'else if (key === "touchpadTapToClick") settingsMenu.touchpadTapToClick = (value === "true"); ' +
            'else if (key === "touchpadClickMethod") settingsMenu.touchpadClickMethod = (value === "clickfinger" ? "clickfinger" : "areas"); ' +
            'else if (key === "touchpadMiddleEmulation") settingsMenu.touchpadMiddleEmulation = (value === "true"); ' +
            'else if (key === "touchpadTapAndDrag") settingsMenu.touchpadTapAndDrag = (value === "true"); ' +
            'else if (key === "touchpadDragLock") settingsMenu.touchpadDragLock = (value === "true"); ' +
            'else if (key === "touchpadScrollFactor") settingsMenu.touchpadScrollFactor = Math.max(0.1, Math.min(10, parseFloat(value) || 1)); ' +
            'else if (key === "touchpadSpeedCustom") settingsMenu.touchpadSpeedCustom = (value === "true"); ' +
            'else if (key === "touchpadSpeed") settingsMenu.touchpadSpeed = Math.max(-1, Math.min(1, parseFloat(value) || 0)); ' +
            'else if (key === "uiLanguage") settingsMenu.uiLanguage = value; ' +
            'else if (key === "systemLocale") settingsMenu.systemLocale = value; ' +
            'else if (key === "timeZone") settingsMenu.timeZone = value; ' +
            'else if (key === "use24HourFormat") settingsMenu.use24HourFormat = (value === "true"); ' +
            'else if (key === "calendarHolidays") settingsMenu.calendarHolidays = (value === "true"); ' +
            'else if (key === "calendarRegion") settingsMenu.calendarRegion = value; ' +
            'else if (key === "calendarState") settingsMenu.calendarState = value; ' +
            'else if (key === "calendarRegional") settingsMenu.calendarRegional = (value === "true"); ' +
            'else if (key === "calendarObservances") settingsMenu.calendarObservances = (value === "true"); ' +
            'else if (key === "calendarWeekNumbers") settingsMenu.calendarWeekNumbers = (value === "true"); ' +
            'else if (key === "calendarFirstDay") settingsMenu.calendarFirstDay = value; ' +
            'else if (key === "ntpEnabled") settingsMenu.ntpEnabled = (value === "true"); ' +
            'else if (key === "fontInterface") settingsMenu.fontInterface = value; ' +
            'else if (key === "fontDocument") settingsMenu.fontDocument = value; ' +
            'else if (key === "fontMonospace") settingsMenu.fontMonospace = value; ' +
            'else if (key === "fontHinting") settingsMenu.fontHinting = value; ' +
            'else if (key === "fontAntialiasing") settingsMenu.fontAntialiasing = value; ' +
            'else if (key === "fontScaling") settingsMenu.fontScaling = parseFloat(value); ' +
            'else if (key === "desktopIconSize") settingsMenu.desktopIconSize = parseInt(value); ' +
            'else if (key === "desktopGridSize") settingsMenu.desktopGridSize = parseInt(value); ' +
            'else if (key === "desktopShowTrash") settingsMenu.desktopShowTrash = (value === "true"); ' +
            'else if (key === "desktopLabelLines") settingsMenu.desktopLabelLines = parseInt(value); ' +
            'else if (key === "primaryMonitor") settingsMenu.primaryMonitor = value; ' +
            'else if (key === "showOllamaTray") settingsMenu.showOllamaTray = (value === "true"); ' +
            'else if (key === "showDockerTray") settingsMenu.showDockerTray = (value === "true"); ' +
            'else if (key === "showNearbyTray") settingsMenu.showNearbyTray = (value === "true"); ' +
            'else if (key === "showBatteryTray") { settingsMenu.showBatteryTray = (value === "true"); settingsMenu.batteryTraySeen = true; } ' +
            'else if (key === "showGraphicsTray") { settingsMenu.showGraphicsTray = (value === "true"); settingsMenu.graphicsTraySeen = true; } ' +
            'else if (key === "showWinmodeTray") settingsMenu.showWinmodeTray = (value === "true"); ' +
            'else if (key === "showPrinterTray") settingsMenu.showPrinterTray = (value === "true"); ' +
            'else if (key === "weatherEnabled") settingsMenu.weatherEnabled = (value === "true"); ' +
            'else if (key === "weatherLocation") settingsMenu.weatherLocation = value; ' +
            'else if (key === "weatherTaskbarIndex") settingsMenu.weatherTaskbarIndex = parseInt(value); ' +
            'else if (key === "weatherStartAreaSlot") settingsMenu.weatherStartAreaSlot = parseInt(value); ' +
            'else if (key === "trayOrder") settingsMenu.trayOrder = value; ' +
            'else if (key === "traySeparatorNextId") settingsMenu.traySeparatorNextId = Math.max(1, parseInt(value) || 1); ' +
            'else if (key === "weatherCity") settingsMenu.weatherCity = value; ' +
            'else if (key === "weatherLatitude") settingsMenu.weatherLatitude = parseFloat(value); ' +
            'else if (key === "weatherLongitude") settingsMenu.weatherLongitude = parseFloat(value); ' +
            'else if (key === "startMenuSidebarPosition") settingsMenu.startMenuSidebarPosition = value; ' +
            'else if (key === "startMenuShowAllApps") settingsMenu.startMenuShowAllApps = (value === "true"); ' +
            'else if (key === "startMenuShowPersonalized") settingsMenu.startMenuShowPersonalized = (value === "true"); ' +
            'else if (key === "startMenuShowDesktop") settingsMenu.startMenuShowDesktop = (value === "true"); ' +
            'else if (key === "startMenuShowDocuments") settingsMenu.startMenuShowDocuments = (value === "true"); ' +
            'else if (key === "startMenuShowDownloads") settingsMenu.startMenuShowDownloads = (value === "true"); ' +
            'else if (key === "startMenuShowPictures") settingsMenu.startMenuShowPictures = (value === "true"); ' +
            'else if (key === "startMenuShowMusic") settingsMenu.startMenuShowMusic = (value === "true"); ' +
            'else if (key === "startMenuShowVideos") settingsMenu.startMenuShowVideos = (value === "true"); ' +
            '} } ' +
            'settingsMenu.finishLoadingSettings(); ' +
            'settingsMenu.updateWindowPositions(); ' +
            'settingsMenu.updateHyprlandAppearance(); ' +
            'settingsMenu.updateHyprlandBorders(); ' +
            'settingsMenu.updateGtkSettingsIni(); ' +
            'settingsMenu.updateGtkAccentCss(); ' +
            'settingsMenu.updateGtkColorScheme(); ' +
            'settingsMenu.updateBrowserTheme(); ' +
            'settingsMenu.updateIconTheme(); ' +
            'settingsMenu.detectBatteryTrayDefault(); ' +
            'settingsMenu.detectGraphicsTrayDefault(); ' +
            'console.log("Settings loaded and applied to Hyprland"); ' +
            'currentGtkThemeLoader.running = true; ' +
            '} } }',
            settingsMenu
        )
    }

    IpcHandler {
        target: "windoesnot-settings"
        function setLanguage(language: string): string {
            if (language !== "de" && language !== "en") return "unsupported"
            settingsMenu.uiLanguage = language
            return settingsMenu.uiLanguage
        }
        function setKeyboardLayout(layout: string): string {
            // Plain XKB layout names only, e.g. "de" or "ru,us" from the installer.
            if (!/^[a-z]{2,8}(,[a-z]{2,8})?$/.test(layout)) return "unsupported"
            settingsMenu.keyboardLayout = layout
            return settingsMenu.keyboardLayout
        }
        function setMouseSensitivity(value: string): string {
            // -1.0 (slow) to 1.0 (fast); applied and saved like the slider in Settings > Input.
            var speed = parseFloat(value)
            if (isNaN(speed)) return "unsupported"
            settingsMenu.mouseSensitivity = Math.max(-1, Math.min(1, speed))
            return String(settingsMenu.mouseSensitivity)
        }
        function setDarkMode(enabled: bool): string {
            settingsMenu.darkMode = enabled
            return enabled ? "dark" : "light"
        }
        // A new combination of monitors was set up: show Settings > Monitors (with the note about the new setup).
        function openMonitors(): string {
            settingsMenu.currentCategory = "monitors"
            settingsMenu.visible = true
            return "monitors"
        }
        // Settings layout: "classic" | "grouped" (grouped asks for confirmation like the Appearance card does).
        function setLayout(layout: string): string {
            if (layout !== "classic" && layout !== "grouped") return "unsupported"
            settingsMenu.layoutRequest = layout
            return settingsMenu.navLayout
        }
        function layout(): string {
            return settingsMenu.navLayout
        }
        function setCategory(category: string): string {
            var valid = ["desktop", "monitors", "background", "appearance", "alignment", "input", "accessibility", "power", "apps", "winmode", "maintenance", "backups", "security", "updates", "info"]
            if (valid.indexOf(category) < 0) return "unsupported"
            settingsMenu.currentCategory = category
            return category
        }
        function setSection(section: string): string {
            // Tab of the Maintenance & Kernel page: 0 account, 1 maintenance, 2 kernel and performance, 3 diagnosis.
            var index = parseInt(section)
            if (isNaN(index) || index < 0 || index > 3) return "unsupported"
            if (!maintenanceLoader.item) return "not loaded"
            maintenanceLoader.item.section = index
            return String(index)
        }
        function state(): string {
            var locales = []
            for (var i = 0; i < settingsMenu.systemLocalesModel.count; i++) {
                var entry = settingsMenu.systemLocalesModel.get(i)
                locales.push({value: entry.value, installed: entry.installed})
            }
            return JSON.stringify({locale: settingsMenu.systemLocale, localeOptions: locales, language: settingsMenu.uiLanguage, dark: settingsMenu.darkMode,
                loading: settingsMenu.isLoadingSettings, docker: settingsMenu.showDockerTray,
                ollama: settingsMenu.showOllamaTray, nearby: settingsMenu.showNearbyTray})
        }
    }

    function finishLoadingSettings() {
        Lang.setCurrent(uiLanguage)
        isLoadingSettings = false
        if (panelWindow) panelWindow.rebuildTrayModel()
    }

    function reloadPresetWallpapers() {
        if (backgroundSettingsLoader.item) backgroundSettingsLoader.item.loadCurrentWallpapers()
    }

    function saveSettings() {
        if (isLoadingSettings) {
            console.log("Skipping save during settings load")
            return
        }

        var configPath = Qt.resolvedUrl("settings.txt").toString().replace("file://", "")
        var content = "accentColor=" + accentColor + "\\n" +
                      "inactiveBorderColor=" + inactiveBorderColor + "\\n" +
                      "borderRadius=" + borderRadius + "\\n" +
                      "windowGaps=" + windowGaps + "\\n" +
                      "browsersFollowDesktop=" + (browsersFollowDesktop ? "true" : "false") + "\\n" +
                      "glassOpacity=" + glassOpacity + "\\n" +
                      "glassBlur=" + glassBlur + "\\n" +
                      "glassAdaptive=" + (glassAdaptive ? "true" : "false") + "\\n" +
                      "workspaceToggle=" + (workspaceToggleEnabled ? "true" : "false") + "\\n" +
                      "showSearchButton=" + (showSearchButton ? "true" : "false") + "\\n" +
                      "showSettingsButton=" + (showSettingsButton ? "true" : "false") + "\\n" +
                      "showStoreButton=" + (showStoreButton ? "true" : "false") + "\\n" +
                      "defaultTerminal=" + defaultTerminal + "\\n" +
                      "taskbarAlignment=" + taskbarAlignmentSetting + "\\n" +
                      "startOrbStyle=" + startOrbStyle + "\\n" +
                      "startOrbCustomSource=" + startOrbCustomSource + "\\n" +
                      "darkMode=" + (darkMode ? "true" : "false") + "\\n" +
                      "gtkThemeDark=" + gtkThemeDark + "\\n" +
                      "gtkThemeLight=" + gtkThemeLight + "\\n" +
                      "cursorTheme=" + cursorTheme + "\\n" +
                      "iconTheme=" + iconTheme + "\\n" +
                      "windowMode=" + windowMode + "\\n" +
                      "floatingAvoidOverlap=" + (floatingAvoidOverlap ? "true" : "false") + "\\n" +
                      "hyprbarsPluginEnabled=" + (hyprbarsPluginEnabled ? "true" : "false") + "\\n" +
                      "hyprbarsEnabled=" + (hyprbarsEnabled ? "true" : "false") + "\\n" +
                      "hyprbarsHeight=" + hyprbarsHeight + "\\n" +
                      "hyprbarsButtonAlign=" + hyprbarsButtonAlign + "\\n" +
                      "hyprbarsCloseButtonEnabled=" + (hyprbarsCloseButtonEnabled ? "true" : "false") + "\\n" +
                      "hyprbarsMaxButtonEnabled=" + (hyprbarsMaxButtonEnabled ? "true" : "false") + "\\n" +
                      "hyprbarsMinButtonEnabled=" + (hyprbarsMinButtonEnabled ? "true" : "false") + "\\n" +
                      "hyprbarsBarColor=" + hyprbarsBarColor + "\\n" +
                      "hyprbarsBarBlur=" + (hyprbarsBarBlur ? "true" : "false") + "\\n" +
                      "hyprbarsTextColor=" + hyprbarsTextColor + "\\n" +
                      "hyprbarsTextSize=" + hyprbarsTextSize + "\\n" +
                      "hyprbarsTextFont=" + hyprbarsTextFont + "\\n" +
                      "hyprbarsTextAlign=" + hyprbarsTextAlign + "\\n" +
                      "hyprbarsBarTitleEnabled=" + (hyprbarsBarTitleEnabled ? "true" : "false") + "\\n" +
                      "hyprbarsCloseButtonColor=" + hyprbarsCloseButtonColor + "\\n" +
                      "hyprbarsMaxButtonColor=" + hyprbarsMaxButtonColor + "\\n" +
                      "hyprbarsMinButtonColor=" + hyprbarsMinButtonColor + "\\n" +
                      "hyprbarsButtonTextColor=" + hyprbarsButtonTextColor + "\\n" +
                      "hyprbarsButtonTextColorNeutral=" + hyprbarsButtonTextColorNeutral + "\\n" +
                      "mouseSensitivity=" + mouseSensitivity + "\\n" +
                      "mouseAccelProfile=" + mouseAccelProfile + "\\n" +
                      "followMouse=" + followMouse + "\\n" +
                      "keyboardLayout=" + keyboardLayout + "\\n" +
                      "repeatRate=" + repeatRate + "\\n" +
                      "repeatDelay=" + repeatDelay + "\\n" +
                      "numlockByDefault=" + (numlockByDefault ? "true" : "false") + "\\n" +
                      "touchpadNaturalScroll=" + (touchpadNaturalScroll ? "true" : "false") + "\\n" +
                      "touchpadDisableWhileTyping=" + (touchpadDisableWhileTyping ? "true" : "false") + "\\n" +
                      "touchpadTapToClick=" + (touchpadTapToClick ? "true" : "false") + "\\n" +
                      "touchpadClickMethod=" + touchpadClickMethod + "\\n" +
                      "touchpadMiddleEmulation=" + (touchpadMiddleEmulation ? "true" : "false") + "\\n" +
                      "touchpadTapAndDrag=" + (touchpadTapAndDrag ? "true" : "false") + "\\n" +
                      "touchpadDragLock=" + (touchpadDragLock ? "true" : "false") + "\\n" +
                      "touchpadScrollFactor=" + touchpadScrollFactor + "\\n" +
                      "touchpadSpeedCustom=" + (touchpadSpeedCustom ? "true" : "false") + "\\n" +
                      "touchpadSpeed=" + touchpadSpeed + "\\n" +
                      "uiLanguage=" + uiLanguage + "\\n" +
                      "systemLocale=" + systemLocale + "\\n" +
                      "timeZone=" + timeZone + "\\n" +
                      "use24HourFormat=" + (use24HourFormat ? "true" : "false") + "\\n" +
                      "calendarHolidays=" + (calendarHolidays ? "true" : "false") + "\\n" +
                      "calendarRegion=" + calendarRegion + "\\n" +
                      "calendarState=" + calendarState + "\\n" +
                      "calendarRegional=" + (calendarRegional ? "true" : "false") + "\\n" +
                      "calendarObservances=" + (calendarObservances ? "true" : "false") + "\\n" +
                      "calendarWeekNumbers=" + (calendarWeekNumbers ? "true" : "false") + "\\n" +
                      "calendarFirstDay=" + calendarFirstDay + "\\n" +
                      "ntpEnabled=" + (ntpEnabled ? "true" : "false") + "\\n" +
                      "fontInterface=" + fontInterface + "\\n" +
                      "fontDocument=" + fontDocument + "\\n" +
                      "fontMonospace=" + fontMonospace + "\\n" +
                      "fontHinting=" + fontHinting + "\\n" +
                      "fontAntialiasing=" + fontAntialiasing + "\\n" +
                      "fontScaling=" + fontScaling + "\\n" +
                      "desktopIconSize=" + desktopIconSize + "\\n" +
                      "desktopGridSize=" + desktopGridSize + "\\n" +
                      "desktopShowTrash=" + (desktopShowTrash ? "true" : "false") + "\\n" +
                      "desktopLabelLines=" + desktopLabelLines + "\\n" +
                      "primaryMonitor=" + primaryMonitor + "\\n" +
                      "startMenuSidebarPosition=" + startMenuSidebarPosition + "\\n" +
                      "startMenuShowAllApps=" + (startMenuShowAllApps ? "true" : "false") + "\\n" +
                      "startMenuShowPersonalized=" + (startMenuShowPersonalized ? "true" : "false") + "\\n" +
                      "startMenuShowDesktop=" + (startMenuShowDesktop ? "true" : "false") + "\\n" +
                      "startMenuShowDocuments=" + (startMenuShowDocuments ? "true" : "false") + "\\n" +
                      "startMenuShowDownloads=" + (startMenuShowDownloads ? "true" : "false") + "\\n" +
                      "startMenuShowPictures=" + (startMenuShowPictures ? "true" : "false") + "\\n" +
                      "startMenuShowMusic=" + (startMenuShowMusic ? "true" : "false") + "\\n" +
                      "startMenuShowVideos=" + (startMenuShowVideos ? "true" : "false") + "\\n" +
                      "showOllamaTray=" + (showOllamaTray ? "true" : "false") + "\\n" +
                      "showDockerTray=" + (showDockerTray ? "true" : "false") + "\\n" +
                      "showNearbyTray=" + (showNearbyTray ? "true" : "false") + "\\n" +
                      "showBatteryTray=" + (showBatteryTray ? "true" : "false") + "\\n" +
                      "showGraphicsTray=" + (showGraphicsTray ? "true" : "false") + "\\n" +
                      "showWinmodeTray=" + (showWinmodeTray ? "true" : "false") + "\\n" +
                      "showPrinterTray=" + (showPrinterTray ? "true" : "false") + "\\n" +
                      "weatherEnabled=" + (weatherEnabled ? "true" : "false") + "\\n" +
                      "weatherLocation=" + weatherLocation + "\\n" +
                      "weatherTaskbarIndex=" + weatherTaskbarIndex + "\\n" +
                      "weatherStartAreaSlot=" + weatherStartAreaSlot + "\\n" +
                      "trayOrder=" + trayOrder + "\\n" +
                      "traySeparatorNextId=" + traySeparatorNextId + "\\n" +
                      "weatherCity=" + weatherCity + "\\n" +
                      "weatherLatitude=" + weatherLatitude + "\\n" +
                      "weatherLongitude=" + weatherLongitude + "\\n" +
                      "settingsLayout=" + (layoutConfirmActive ? "classic" : settingsLayout)

        console.log("Saving settings to:", configPath)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "printf \'%b\' \'' + content.replace(/'/g, "'\\''") + '\\n\' > \'' + configPath + '\'"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { onStreamFinished: console.log("Settings saved") } }',
            settingsMenu
        )
    }

    onAccentColorChanged: {
        saveSettings()
        if (!isLoadingSettings) {
            updateHyprlandBorders()
            updateGtkAccentCss()
            updateSnappySwitcherTheme()
        }
    }
    onSettingsLayoutChanged: saveSettings()
    onStartOrbStyleChanged: saveSettings()
    onStartOrbCustomSourceChanged: saveSettings()
    onWorkspaceToggleEnabledChanged: saveSettings()
    onShowSearchButtonChanged: saveSettings()
    onShowSettingsButtonChanged: saveSettings()
    onShowStoreButtonChanged: saveSettings()
    onWeatherEnabledChanged: saveSettings()
    onWeatherLocationChanged: saveSettings()
    onWeatherStartAreaSlotChanged: saveSettings()
    onWeatherCityChanged: saveSettings()
    onWeatherLatitudeChanged: saveSettings()
    onWeatherLongitudeChanged: saveSettings()
    onStartMenuSidebarPositionChanged: { saveSettings(); updateWindowPositions() }
    onStartMenuShowAllAppsChanged: saveSettings()
    onStartMenuShowPersonalizedChanged: saveSettings()
    onStartMenuShowDesktopChanged: saveSettings()
    onStartMenuShowDocumentsChanged: saveSettings()
    onStartMenuShowDownloadsChanged: saveSettings()
    onStartMenuShowPicturesChanged: saveSettings()
    onStartMenuShowMusicChanged: saveSettings()
    onStartMenuShowVideosChanged: saveSettings()
    onDefaultTerminalChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            if (defaultTerminal !== "") {
                Qt.createQmlObject(
                    'import Quickshell.Io; Process { command: ["bash", "-c", ' +
                    '"printf \'%s\\n\' ' + JSON.stringify(defaultTerminal) + ' > ~/.config/xdg-terminals.list"]; running: true }',
                    settingsMenu)
            }
        }
    }
    onDesktopIconSizeChanged: saveSettings()
    onDesktopGridSizeChanged: saveSettings()
    onDesktopShowTrashChanged: saveSettings()
    onFloatingAvoidOverlapChanged: if (!isLoadingSettings) saveSettings()
    onDesktopLabelLinesChanged: saveSettings()
    onTaskbarAlignmentSettingChanged: {
        console.log("=== taskbarAlignmentSetting changed to:", taskbarAlignmentSetting)
        console.log("=== isLoadingSettings:", isLoadingSettings)
        saveSettings()

        // Update window positions when alignment changes
        if (!isLoadingSettings) {
            updateWindowPositions()

            // Close and reopen settings window to apply new position
            var wasVisible = settingsMenu.visible
            if (wasVisible) {
                settingsMenu.visible = false
                alignmentReopenTimer.start()
            }
        }
    }

    Timer {
        id: alignmentReopenTimer
        interval: 100
        running: false
        repeat: false
        onTriggered: {
            settingsMenu.visible = true
        }
    }

    // Appearance settings onChange handlers
    onDarkModeChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            // Auto-switch GTK theme based on dark/light mode
            var targetTheme = darkMode ? gtkThemeDark : gtkThemeLight
            gtkTheme = targetTheme
            updateGtkColorScheme()
            updateGtkSettingsIni()
            updateGhosttyColors()
            updateHyprbarsColors()
            updateSwayncStyle()
            updateSnappySwitcherTheme()
        }
    }

    onGtkThemeChanged: {
        if (!isLoadingSettings) {
            updateGtkTheme()
        }
    }

    onGtkThemeDarkChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            // If currently in dark mode, apply this theme immediately
            if (darkMode) {
                gtkTheme = gtkThemeDark
            }
        }
    }

    onGtkThemeLightChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            // If currently in light mode, apply this theme immediately
            if (!darkMode) {
                gtkTheme = gtkThemeLight
            }
        }
    }

    onCursorThemeChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateCursorTheme()
        }
    }

    onIconThemeChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateIconTheme()
        }
    }

    onWindowModeChanged: {
        if (!isLoadingSettings) {
            windowModeTransitionAfterApply = windowMode
            saveSettings()
            updateWindowMode()
            // Applying the mode reloads the compositor config; an open Settings window then lost its focus grab and
            // kept eating pointer input (windows resized on a normal drag). Close it as soon as the mode is switched.
            settingsMenu.visible = false
        }
    }

    onHyprbarsPluginEnabledChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsPlugin()
        }
    }

    onHyprbarsEnabledChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbars()
        }
        // The scroll range is a live binding on the selected page; never re-assign it here.
    }

    onHyprbarsCloseButtonEnabledChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsButtonToggles()
        }
    }

    onHyprbarsMaxButtonEnabledChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsButtonToggles()
        }
    }

    onHyprbarsMinButtonEnabledChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsButtonToggles()
        }
    }

    // Update functions for appearance settings
    function updateGtkTheme() {
        var cmd = "gsettings set org.gnome.desktop.interface gtk-theme '" + gtkTheme + "'"

        console.log("Updating GTK theme:", gtkTheme)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "' + cmd + '"]; ' +
            'running: true; }',
            settingsMenu
        )

        updateGtkSettingsIni()
    }

    function updateBrowserTheme() {
        var mode = browsersFollowDesktop ? "system" : "off"
        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { command: ["windoesnot-browser-theme", "' + mode + '"]; running: true }',
            settingsMenu
        )
    }

    function updateGtkColorScheme() {
        var colorScheme = darkMode ? "prefer-dark" : "prefer-light"

        var cmd = "gsettings set org.gnome.desktop.interface color-scheme '" + colorScheme + "'"

        console.log("Updating GTK color-scheme:", colorScheme)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "' + cmd + '"]; ' +
            'running: true; }',
            settingsMenu
        )
    }

    function updateGtkSettingsIni() {
        var preferDark = darkMode ? "1" : "0"
        var cmd = "printf '[Settings]\\ngtk-theme-name=" + gtkTheme + "\\ngtk-icon-theme-name=Win11\\ngtk-application-prefer-dark-theme=" + preferDark + "\\n' > ~/.config/gtk-3.0/settings.ini && cp ~/.config/gtk-3.0/settings.ini ~/.config/gtk-4.0/settings.ini"

        console.log("Updating GTK settings.ini for XWayland apps:", gtkTheme, "dark=" + preferDark)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "' + cmd + '"]; ' +
            'running: true; }',
            settingsMenu
        )
    }

    // GTK4/libadwaita apps (Nautilus, etc.) pick their selection-rectangle
    // ("rubberband") color from the GNOME accent-color variables, and have
    // no rounding on it at all by default. User gtk.css is loaded as an
    // override on top of the active theme, so this makes both follow our
    // own accent color and border radius settings instead.
    function updateGtkAccentCss() {
        var accent = accentColor.toString()
        // :root { --custom-prop: ... } is not valid GTK CSS (Gtk-WARNING:
        // Invalid name of pseudo-class) even though some shipped themes get
        // away with it internally. Override the rubberband rule directly
        // with literal values instead of relying on the --accent-color
        // custom property cascading down to it.
        var css = "@define-color accent_color " + accent + ";\\n" +
            "@define-color accent_bg_color " + accent + ";\\n" +
            "rubberband {\\n" +
            "  border: 1px solid " + accent + ";\\n" +
            "  background-color: alpha(" + accent + ", 0.2);\\n" +
            "  border-radius: " + borderRadius + "px;\\n" +
            "}\\n"
        // GTK4 only: GTK3 cannot parse custom properties and warns about them.
        // Nautilus pins a grey accent on its views and only draws a thin
        // selection outline; give selected items the desktop icon look.
        var gtk4Css = css +
            ".nautilus-grid-view gridview,\\n" +
            ".nautilus-list-view listview,\\n" +
            ".nautilus-list-view columnview,\\n" +
            ".nautilus-network-view listview {\\n" +
            "  --accent-bg-color: " + accent + ";\\n" +
            "  --accent-color: " + accent + ";\\n" +
            "}\\n" +
            ".nautilus-grid-view gridview > child:selected,\\n" +
            ".nautilus-list-view columnview > listview > row:selected,\\n" +
            ".nautilus-network-view listview > row:selected {\\n" +
            "  background-color: alpha(" + accent + ", 0.22);\\n" +
            "  box-shadow: inset 0 0 0 2px " + accent + ";\\n" +
            "}\\n" +
            // Files sidebar entries: the same short accent stroke as in Settings, inside the highlighted box (selected and hovered).
            // Only in Nautilus: apps with a stroke of their own (the Store) got two (12.12.-17.12.2026).
            "placessidebar row:hover,\\n" +
            ".nautilus-window .navigation-sidebar row:hover {\\n" +
            "  background-color: alpha(currentColor, 0.07);\\n" +
            "  background-image: linear-gradient(alpha(" + accent + ", 0.55), alpha(" + accent + ", 0.55));\\n" +
            "  background-size: 3px 55%;\\n" +
            "  background-position: 6px 50%;\\n" +
            "  background-repeat: no-repeat;\\n" +
            "}\\n" +
            "placessidebar row:selected,\\n" +
            ".nautilus-window .navigation-sidebar row:selected {\\n" +
            "  background-color: alpha(currentColor, 0.11);\\n" +
            "  background-image: linear-gradient(" + accent + ", " + accent + ");\\n" +
            "  background-size: 3px 60%;\\n" +
            "  background-position: 6px 50%;\\n" +
            "  background-repeat: no-repeat;\\n" +
            "}\\n" +
            // Room between the stroke and the icon, as in Settings.
            "placessidebar row,\\n" +
            ".nautilus-window .navigation-sidebar row {\\n" +
            "  padding-left: 7px;\\n" +
            "}\\n"

        // GTK only reads gtk.css when a process starts, so a running Nautilus
        // keeps the old accent until it is restarted (done in the command below).
        console.log("Updating GTK accent CSS:", accent, "radius=" + borderRadius)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["windoesnot-bounded", "8", "bash", "-c", "mkdir -p ~/.config/gtk-4.0 ~/.config/gtk-3.0 && printf \'%b\' \'' + css.replace(/'/g, "'\\''") + '\' > ~/.config/gtk-3.0/gtk.css && printf \'%b\' \'' + gtk4Css.replace(/'/g, "'\\''") + '\' > ~/.config/gtk-4.0/gtk.css; nautilus -q 2>/dev/null; true"]; ' +
            'running: true; }',
            settingsMenu
        )
    }

    // Battery tray icon defaults to shown on a system that actually has a
    // battery, hidden otherwise, but only the first time it is ever decided
    // (batteryTraySeen false means the key was never found in settings.txt).
    // After that it is a plain persisted user toggle like the other tray
    // icons, same as the rest of loadSettings()/saveSettings().
    // Graphics tray icon: shown by default once, on a system that has the
    // graphics control app (LACT) and a GPU; after that a plain persisted toggle.
    function detectGraphicsTrayDefault() {
        if (graphicsTraySeen) return
        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "command -v lact >/dev/null 2>&1 && ls /sys/class/drm/card*/device/vendor >/dev/null 2>&1 && echo yes || echo no"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { onStreamFinished: { ' +
            'settingsMenu.graphicsTraySeen = true; ' +
            'if (this.text.trim() === "yes") { settingsMenu.showGraphicsTray = true; settingsMenu.saveSettings() } ' +
            '} } }',
            settingsMenu
        )
    }

    function detectBatteryTrayDefault() {
        if (batteryTraySeen) return
        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["windoesnot-bounded", "8", "bash", "-c", "upower -e 2>/dev/null | grep -q /battery_ && echo yes || echo no"]; ' +
            'running: true; ' +
            'stdout: StdioCollector { onStreamFinished: { ' +
            'settingsMenu.batteryTraySeen = true; ' +
            'if (this.text.trim() === "yes") { settingsMenu.showBatteryTray = true; settingsMenu.saveSettings() } ' +
            '} } }',
            settingsMenu
        )
    }

    function updateGhosttyColors() {
        console.log("Checking Ghostty theme configuration...")

        // Ensure Ghostty config has auto-switching theme line
        // Ghostty will automatically switch based on system theme
        var cmd = "grep -q '^theme = light:Adwaita,dark:Adwaita Dark' ~/.config/ghostty/config || " +
                  "(sed -i -e '/^theme = /d' -e '/^background = /d' -e '/^foreground = /d' " +
                  "-e '1i theme = light:Adwaita,dark:Adwaita Dark' ~/.config/ghostty/config)"

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "' + cmd + '"]; ' +
            'running: true; }',
            settingsMenu
        )
    }

    function updateSwayncStyle() {
        var styleFile = darkMode ? "style-dark.css" : "style-light.css"
        var cmd = "ln -sf ~/.config/swaync/" + styleFile + " ~/.config/swaync/style.css && timeout --kill-after=1 5 swaync-client --reload-css"

        console.log("Switching swaync to:", styleFile)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "' + cmd + '"]; ' +
            'running: true; }',
            settingsMenu
        )
    }

    // Alt+Tab switcher: light/dark theme, accent border, corner radius and the
    // primary monitor. Values are passed explicitly because settings.txt is
    // written asynchronously; the helper reloads the running daemon live.
    function updateSnappySwitcherTheme() {
        var args = ["windoesnot-snappy-sync",
                    "--accent", accentColor.toString(),
                    "--dark", darkMode ? "true" : "false",
                    "--radius", String(borderRadius)]
        if (primaryMonitor !== "") { args.push("--monitor"); args.push(primaryMonitor) }
        console.log("Syncing snappy-switcher:", args.join(" "))
        Qt.createQmlObject(
            'import Quickshell.Io; Process { command: ' + JSON.stringify(args) + '; running: true; }',
            settingsMenu
        )
    }

    function updateCursorTheme() {
        var cmd = "gsettings set org.gnome.desktop.interface cursor-theme '" + cursorTheme + "'"

        console.log("Updating cursor theme:", cursorTheme)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "' + cmd + '"]; ' +
            'running: true; }',
            settingsMenu
        )
    }

    function updateIconTheme() {
        var cmd = "gsettings set org.gnome.desktop.interface icon-theme '" + iconTheme + "'"

        console.log("Updating icon theme:", iconTheme)

        var proc = Qt.createQmlObject(
            'import Quickshell.Io; Process { ' +
            'command: ["bash", "-c", "' + cmd + '"]; ' +
            'running: true; }',
            settingsMenu
        )
    }

    function updateHyprbarsColors() {
        hyprbarsButtonTextColor = darkMode ? hyprbarsButtonTextColorDark : hyprbarsButtonTextColorLight
        hyprbarsButtonTextColorNeutral = darkMode ? hyprbarsButtonTextColorNeutralDark : hyprbarsButtonTextColorNeutralLight
        updateButtonIconColors()
    }

    function updateButtonIconColors() {
        requestHyprState("colors", {
            bar: darkMode ? hyprbarsBarColorDark : hyprbarsBarColorLight,
            text: darkMode ? hyprbarsTextColorDark : hyprbarsTextColorLight,
            inactive: darkMode ? "rgb(212125)" : "rgb(E0E0E0)",
            close: hyprbarsButtonTextColor, neutral: hyprbarsButtonTextColorNeutral
        })
    }

    function updateWindowMode() {
        requestHyprState("window_mode", windowMode)
    }

    onHyprbarsHeightChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsButtonAlignChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
            // Reload needed to apply button order change
            Qt.callLater(function() {
                var reloadProc = Qt.createQmlObject(
                    'import Quickshell.Io; Process { command: ["windoesnot-bounded", "8", "windoesnot-hyprctl", "reload"]; running: true; }',
                    settingsMenu
                )
            })
        }
    }

    onHyprbarsBarColorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsBarBlurChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsTextColorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsTextSizeChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsTextFontChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsTextAlignChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
            updateHyprbarsTextAlignLive()
        }
    }

    onHyprbarsBarTitleEnabledChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsCloseButtonColorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsMaxButtonColorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsMinButtonColorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateHyprbarsConfig()
        }
    }

    onHyprbarsButtonTextColorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            // SKIP updateHyprbarsConfig() - wird von updateHyprbarsColors() gesetzt
        }
    }

    onHyprbarsButtonTextColorNeutralChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            // SKIP updateHyprbarsConfig() - wird von updateHyprbarsColors() gesetzt
        }
    }

    // Input onChange handlers
    onMouseSensitivityChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onMouseAccelProfileChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onFollowMouseChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onKeyboardLayoutChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onRepeatRateChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onRepeatDelayChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onNumlockByDefaultChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadNaturalScrollChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadDisableWhileTypingChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadTapToClickChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadClickMethodChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadMiddleEmulationChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadTapAndDragChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadDragLockChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadScrollFactorChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadSpeedCustomChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onTouchpadSpeedChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateInputSettings()
        }
    }

    onShowDockerTrayChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            if (panelWindow) panelWindow.rebuildTrayModel()
        }
    }
    onShowOllamaTrayChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            if (panelWindow) panelWindow.rebuildTrayModel()
        }
    }
    onShowBatteryTrayChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            if (panelWindow) panelWindow.rebuildTrayModel()
        }
    }
    onShowNearbyTrayChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            if (panelWindow) panelWindow.rebuildTrayModel()
        }
    }
    onShowGraphicsTrayChanged: {
        if (!isLoadingSettings) {
            // A manual choice must also mark the one-time hardware default as
            // decided. Otherwise a missing key is re-detected as "show it" on
            // every Quickshell start.
            graphicsTraySeen = true
            saveSettings()
            if (panelWindow) panelWindow.rebuildTrayModel()
        }
    }

    onUiLanguageChanged: {
        Lang.setCurrent(uiLanguage)  // Always update Lang, even during loading
        if (!isLoadingSettings) {
            saveSettings()
        }
    }

    onSystemLocaleChanged: {
        if (!isLoadingSettings) saveSettings()
    }

    onTimeZoneChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateTimeZone()
        }
    }

    onUse24HourFormatChanged: {
        if (!isLoadingSettings) {
            saveSettings()
        }
    }

    onCalendarHolidaysChanged: if (!isLoadingSettings) saveSettings()
    onCalendarRegionChanged: if (!isLoadingSettings) saveSettings()
    onCalendarStateChanged: if (!isLoadingSettings) saveSettings()
    onCalendarRegionalChanged: if (!isLoadingSettings) saveSettings()
    onCalendarObservancesChanged: if (!isLoadingSettings) saveSettings()
    onCalendarWeekNumbersChanged: if (!isLoadingSettings) saveSettings()
    onCalendarFirstDayChanged: if (!isLoadingSettings) saveSettings()

    onNtpEnabledChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateNtpSettings()
        }
    }

    // Font onChange handlers
    onFontInterfaceChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateFontSettings()
        }
    }

    onFontDocumentChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateFontSettings()
        }
    }

    onFontMonospaceChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateFontSettings()
        }
    }

    onFontHintingChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateFontSettings()
        }
    }

    onFontAntialiasingChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateFontSettings()
        }
    }

    onFontScalingChanged: {
        if (!isLoadingSettings) {
            saveSettings()
            updateFontSettings()
        }
    }

    // Default applications onChange handlers
    onDefaultFileManagerChanged: {
        if (!isLoadingSettings)
            updateDefaultApps(["inode/directory"], defaultFileManager)
    }

    onDefaultTextEditorChanged: {
        if (!isLoadingSettings)
            updateDefaultApps(["text/plain", "text/x-script.python", "text/x-shellscript",
                               "text/x-c", "text/x-csrc", "text/x-chdr",
                               "text/x-cmake", "text/markdown"], defaultTextEditor)
    }

    onDefaultImageViewerChanged: {
        if (!isLoadingSettings)
            updateDefaultApps(["image/png", "image/jpeg", "image/gif", "image/webp",
                               "image/svg+xml", "image/tiff", "image/bmp", "image/avif",
                               "image/heic", "image/heif"], defaultImageViewer)
    }

    onDefaultPdfViewerChanged: {
        if (!isLoadingSettings)
            updateDefaultApps(["application/pdf", "application/x-pdf"], defaultPdfViewer)
    }

    onDefaultWebBrowserChanged: {
        if (!isLoadingSettings)
            updateDefaultApps(["x-scheme-handler/http", "x-scheme-handler/https",
                               "text/html", "application/xhtml+xml",
                               "x-scheme-handler/about", "x-scheme-handler/unknown"], defaultWebBrowser)
    }

    // Set multiple MIME types to the same app in one batch process
    function updateDefaultApps(mimeTypes, desktopFile) {
        if (!desktopFile || desktopFile.length === 0) return
        var cmds = mimeTypes.map(function(m) {
            return "xdg-mime default " + desktopFile + " " + m
        }).join(" && ")
        console.log("Setting default app to:", desktopFile, "for", mimeTypes.length, "MIME types")
        var proc = Qt.createQmlObject('import Quickshell.Io; Process { }', settingsMenu)
        proc.command = ["bash", "-c", cmds]
        proc.running = true
    }

    // Process for enabling/disabling titlebar via bar_height
    Process {
        id: hyprbarsPluginProc
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                if (this.text.trim().length > 0) {
                    console.log("Titlebar toggle output:", this.text.trim())
                }
            }
        }

        stderr: StdioCollector {
            onStreamFinished: {
                if (this.text.trim().length > 0) {
                    console.error("Titlebar toggle error:", this.text.trim())
                }
            }
        }
    }

    // Process for enabling/disabling hyprbars
    Process {
        id: hyprbarsToggleProc
        running: false
    }

    // Process for toggling individual hyprbars buttons
    Process {
        id: hyprbarsButtonToggleProc
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                if (this.text.trim().length > 0) {
                    console.log("Button toggle output:", this.text.trim())
                }
            }
        }

        stderr: StdioCollector {
            onStreamFinished: {
                if (this.text.trim().length > 0) {
                    console.error("Button toggle error:", this.text.trim())
                }
            }
        }
    }

    // Process for updating hyprbars config (height/alignment)
    Process {
        id: hyprbarsConfigProc
        running: false
    }

    // Process for updating input settings
    Process {
        id: inputSettingsProc
        running: false
    }

    // Process for updating font settings
    Process {
        id: fontSettingsProc
        running: false
    }

    // Process for updating hyprbars text align live
    Process {
        id: hyprbarsTextAlignProc
        running: false

        stdout: StdioCollector {
            onStreamFinished: {
                if (this.text.trim().length > 0) {
                    console.log("Text align update output:", this.text.trim())
                }
            }
        }

        stderr: StdioCollector {
            onStreamFinished: {
                if (this.text.trim().length > 0) {
                    console.error("Text align update error:", this.text.trim())
                }
            }
        }
    }

    function updateFontSettings() {
        console.log("Updating font settings")

        // Build command to update GTK font settings via gsettings
        var cmd = "gsettings set org.gnome.desktop.interface font-name '" + fontInterface + "' && " +
                  "gsettings set org.gnome.desktop.interface document-font-name '" + fontDocument + "' && " +
                  "gsettings set org.gnome.desktop.interface monospace-font-name '" + fontMonospace + "' && " +
                  "gsettings set org.gnome.desktop.interface text-scaling-factor " + fontScaling + " && " +
                  "gsettings set org.gnome.desktop.interface font-hinting '" + fontHinting + "' && " +
                  "gsettings set org.gnome.desktop.interface font-antialiasing '" + fontAntialiasing + "'"

        fontSettingsProc.command = ["bash", "-c", cmd]
        fontSettingsProc.running = true
    }

    function updateInputSettings() {
        requestHyprState("input", {
            sensitivity: mouseSensitivity, accel_profile: mouseAccelProfile,
            follow_mouse: followMouse, kb_layout: keyboardLayout,
            repeat_rate: repeatRate, repeat_delay: repeatDelay,
            numlock_by_default: numlockByDefault,
            natural_scroll: touchpadNaturalScroll,
            disable_while_typing: touchpadDisableWhileTyping,
            tap_to_click: touchpadTapToClick,
            touchpad_click_method: touchpadClickMethod,
            touchpad_middle_emulation: touchpadMiddleEmulation,
            touchpad_tap_and_drag: touchpadTapAndDrag,
            touchpad_drag_lock: touchpadDragLock,
            touchpad_scroll_factor: touchpadScrollFactor,
            touchpad_speed: touchpadSpeedCustom ? touchpadSpeed : null
        })
    }

    function selectLanguage(locale) {
        if (localeChangeBusy) return
        pendingSystemLocale = locale
        previousUiLanguage = uiLanguage
        localeDialogOpen = true
        localeTaskStage = "authorize"
        localeTaskStep = 0
        localeTaskTotal = 0
        localeTaskDetail = ""
        const language = locale.split(/[_ .@-]/)[0]
        uiLanguage = language === "de" ? "de" : "en"
        updateSystemLocale()
    }

    function updateSystemLocale() {
        localeChangeBusy = true
        localeChangeFailed = false
        // Not localectl for the two shipped languages: localed gives the password prompt only 25 seconds, then
        // fails the change and faillock counts it as a wrong password. pkexec waits for the user.
        const shipped = {"de_DE.UTF-8": "de", "en_US.UTF-8": "en"}[pendingSystemLocale]
        localeProc.command = shipped ? ["windoesnot-language-setup", shipped]
            : ["pkexec", "--disable-internal-agent", "localectl", "set-locale", "LANG=" + pendingSystemLocale, "LC_MESSAGES=" + pendingSystemLocale, "LC_TIME=" + pendingSystemLocale]
        localeProc.running = true
    }

    function acceptLocaleProgress(line) {
        try {
            const value = JSON.parse(line)
            if (value.event === "progress" && ["install", "prepare", "generate", "apply"].indexOf(value.stage) >= 0) {
                localeTaskStage = value.stage
                localeTaskStep = Number(value.step) || 0
                localeTaskTotal = Number(value.total) || 0
            } else if (value.error) localeTaskDetail = String(value.error)
        } catch (error) {}
    }

    function finishLanguageChange(code) {
        localeChangeBusy = false
        localeChangeFailed = code !== 0
        localeTaskStage = code === 0 ? "done" : code === 126 ? "cancelled" : "failed"
        if (code === 0) {
            systemLocale = pendingSystemLocale
            systemLocalesLoader.running = true
            // Documents, Pictures, ... follow the language, also when switched live
            userDirsProc.command = ["bash", "-c", "windoesnot-user-dirs --locale \"$1\" >/dev/null 2>&1 || true", "bash", pendingSystemLocale]
            userDirsProc.running = true
        } else uiLanguage = previousUiLanguage
    }

    // Through pkexec: timedated itself gives the password prompt only 25 seconds. The system's real value is read
    // back, so a cancelled prompt does not leave the setting showing something else.
    function setSystemTime(process, action, payload, property) {
        process.command = ["sh", "-c", "pkexec --disable-internal-agent /usr/lib/windoesnot/system_tools.py \"$1\" \"$2\" >&2; timedatectl show -p \"$3\" --value", "sh", action, JSON.stringify(payload), property]
        process.running = true
    }

    function updateTimeZone() {
        setSystemTime(timezoneProc, "timezone-set", {zone: timeZone}, "Timezone")
    }

    function updateNtpSettings() {
        setSystemTime(ntpProc, "ntp-set", {enabled: ntpEnabled}, "NTP")
    }

    function acceptTimeZone(value) {
        if (!value || value === timeZone) return
        isLoadingSettings = true
        timeZone = value
        isLoadingSettings = false
        saveSettings()
    }

    function acceptNtp(value) {
        if (!value || (value === "yes") === ntpEnabled) return
        isLoadingSettings = true
        ntpEnabled = value === "yes"
        isLoadingSettings = false
        saveSettings()
    }

    function updateHyprbars() {
        requestHyprState("bars", {
            plugin_enabled: hyprbarsPluginEnabled, height: hyprbarsHeight,
            alignment: hyprbarsButtonAlign, blur: hyprbarsBarBlur,
            text_size: hyprbarsTextSize, font: hyprbarsTextFont,
            text_align: hyprbarsTextAlign, title_enabled: hyprbarsBarTitleEnabled,
            buttons_enabled: hyprbarsEnabled, close: hyprbarsCloseButtonEnabled,
            max: hyprbarsMaxButtonEnabled, min: hyprbarsMinButtonEnabled
        })
    }

    function updateHyprbarsPlugin() {
        requestHyprState("bars", {
            plugin_enabled: hyprbarsPluginEnabled, height: hyprbarsHeight,
            alignment: hyprbarsButtonAlign, blur: hyprbarsBarBlur,
            text_size: hyprbarsTextSize, font: hyprbarsTextFont,
            text_align: hyprbarsTextAlign, title_enabled: hyprbarsBarTitleEnabled,
            buttons_enabled: hyprbarsEnabled, close: hyprbarsCloseButtonEnabled,
            max: hyprbarsMaxButtonEnabled, min: hyprbarsMinButtonEnabled
        })
    }

    function updateHyprbarsButtonToggles() {
        requestHyprState("bars", {
            plugin_enabled: hyprbarsPluginEnabled, height: hyprbarsHeight,
            alignment: hyprbarsButtonAlign, blur: hyprbarsBarBlur,
            text_size: hyprbarsTextSize, font: hyprbarsTextFont,
            text_align: hyprbarsTextAlign, title_enabled: hyprbarsBarTitleEnabled,
            buttons_enabled: hyprbarsEnabled, close: hyprbarsCloseButtonEnabled,
            max: hyprbarsMaxButtonEnabled, min: hyprbarsMinButtonEnabled
        })
    }

    function updateHyprbarsTextAlignLive() {
        requestHyprState("bars", {
            plugin_enabled: hyprbarsPluginEnabled, height: hyprbarsHeight,
            alignment: hyprbarsButtonAlign, blur: hyprbarsBarBlur,
            text_size: hyprbarsTextSize, font: hyprbarsTextFont,
            text_align: hyprbarsTextAlign, title_enabled: hyprbarsBarTitleEnabled,
            buttons_enabled: hyprbarsEnabled, close: hyprbarsCloseButtonEnabled,
            max: hyprbarsMaxButtonEnabled, min: hyprbarsMinButtonEnabled
        })
    }

    function updateHyprbarsConfig() {
        requestHyprState("bars", {
            plugin_enabled: hyprbarsPluginEnabled, height: hyprbarsHeight,
            alignment: hyprbarsButtonAlign, blur: hyprbarsBarBlur,
            text_size: hyprbarsTextSize, font: hyprbarsTextFont,
            text_align: hyprbarsTextAlign, title_enabled: hyprbarsBarTitleEnabled,
            buttons_enabled: hyprbarsEnabled, close: hyprbarsCloseButtonEnabled,
            max: hyprbarsMaxButtonEnabled, min: hyprbarsMinButtonEnabled
        })
    }

    Item {
        anchors.fill: parent
        clip: true

        // Schließt Color Palette bei Klick auf Settings
        MouseArea {
            anchors.fill: parent
            propagateComposedEvents: true
            onClicked: function(mouse) {
                if (settingsMenu.colorPaletteVisible) {
                    settingsMenu.colorPaletteVisible = false
                    mouse.accepted = true
                } else {
                    mouse.accepted = false
                }
            }
        }

        // Opacity that follows what is behind the window: bright backdrop -> a little more body, text stays readable.
        UiI.BackdropContrast {
            id: glassContrast
            title: settingsMenu.title
            active: settingsMenu.visible
            darkMode: settingsMenu.darkMode
            baseAlpha: settingsMenu.darkMode ? UiI.Glass.alpha : UiI.Glass.light
        }

        Rectangle {
            anchors.fill: parent
            color: darkMode ? Qt.rgba(0.125, 0.125, 0.125, glassContrast.alpha) : Qt.rgba(0.95, 0.95, 0.95, glassContrast.alpha)
            border.color: darkMode ? "#3a3a3f" : "#c0c0c0"
            border.width: 1
            topLeftRadius: settingsMenu.borderRadius
            topRightRadius: settingsMenu.borderRadius
            bottomLeftRadius: 0
            bottomRightRadius: 0
        }

        Row {
            anchors.fill: parent
            spacing: 0

            // Linke Navigation
            Rectangle {
                width: 250
                height: parent.height
                color: "transparent"
                clip: true

                // Main background with full radius (wird unten abgeschnitten)
                Rectangle {
                    anchors.fill: parent
                    color: darkMode ? Qt.rgba(0.05, 0.05, 0.05, glassContrast.alpha * 0.72) : Qt.rgba(0.85, 0.85, 0.85, glassContrast.alpha * 0.8)
                    topLeftRadius: settingsMenu.borderRadius
                    topRightRadius: 0
                    bottomLeftRadius: 0
                    bottomRightRadius: 0
                }

                Column {
                    anchors.fill: parent
                    spacing: 0

                    Text {
                        text: Lang.get("nav.settings", settingsMenu.uiLanguage)
                        font.pixelSize: UiI.UiScale.px(20)
                        font.bold: true
                        color: darkMode ? "#fff" : "#1a1a1a"
                        leftPadding: 20
                        topPadding: 40
                        bottomPadding: 30
                        width: parent.width
                    }

                    // Search field: type a word, pick a result, its page opens
                    Item {
                        id: searchBar
                        width: parent.width
                        height: 46

                        Rectangle {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            anchors.bottomMargin: 8
                            radius: 6
                            color: darkMode ? "#1e1e1e" : "#dedede"
                            border.width: searchField.activeFocus ? 1 : 0
                            border.color: settingsMenu.accentColor

                            TextInput {
                                id: searchField
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                anchors.rightMargin: 12
                                verticalAlignment: TextInput.AlignVCenter
                                font.pixelSize: UiI.UiScale.px(13)
                                color: darkMode ? "#fff" : "#1a1a1a"
                                selectionColor: settingsMenu.accentColor
                                clip: true
                                text: settingsMenu.settingsQuery
                                onTextChanged: { settingsMenu.settingsQuery = text; searchResultsList.currentIndex = 0 }
                                Keys.onDownPressed: searchResultsList.currentIndex = Math.min(searchResultsList.count - 1, searchResultsList.currentIndex + 1)
                                Keys.onUpPressed: searchResultsList.currentIndex = Math.max(0, searchResultsList.currentIndex - 1)
                                Keys.onReturnPressed: if (searchResultsList.count > 0) settingsMenu.openSearchResult(settingsMenu.settingsResults[searchResultsList.currentIndex])
                                Keys.onEnterPressed: if (searchResultsList.count > 0) settingsMenu.openSearchResult(settingsMenu.settingsResults[searchResultsList.currentIndex])
                                Keys.onEscapePressed: { settingsMenu.settingsQuery = ""; focus = false }

                                Text {
                                    anchors.fill: parent
                                    verticalAlignment: Text.AlignVCenter
                                    visible: searchField.text.length === 0
                                    text: Lang.get("nav.search", settingsMenu.uiLanguage)
                                    font.pixelSize: UiI.UiScale.px(13)
                                    color: darkMode ? "#777" : "#777"
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }

                    Shortcut {
                        sequence: "Ctrl+F"
                        enabled: settingsMenu.visible
                        onActivated: searchField.forceActiveFocus()
                    }

                    // Search results replace the page list while a query is typed
                    ListView {
                        id: searchResultsList
                        visible: settingsMenu.settingsQuery.length > 0
                        width: parent.width
                        height: parent.height - 110 - searchBar.height
                        clip: true
                        model: settingsMenu.settingsResults
                        spacing: 4
                        boundsBehavior: Flickable.StopAtBounds
                        topMargin: 0
                        bottomMargin: 20

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: 20
                            visible: searchResultsList.count === 0
                            text: Lang.get("nav.searchNone", settingsMenu.uiLanguage)
                            font.pixelSize: UiI.UiScale.px(13)
                            color: darkMode ? "#888" : "#666"
                        }

                        delegate: Rectangle {
                            width: searchResultsList.width - 20
                            x: 10
                            height: resultColumn.implicitHeight + 16
                            radius: 6
                            color: ListView.isCurrentItem ? (darkMode ? "#2a2a2a" : "#c8c8c8")
                                   : resultMouse.containsMouse ? (darkMode ? Qt.rgba(1, 1, 1, 0.07) : Qt.rgba(0, 0, 0, 0.06)) : "transparent"

                            Column {
                                id: resultColumn
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.leftMargin: 12
                                anchors.rightMargin: 12
                                spacing: 2

                                Text {
                                    width: parent.width
                                    text: modelData.pageLabel
                                    font.pixelSize: UiI.UiScale.px(11)
                                    color: settingsMenu.accentColor
                                    elide: Text.ElideRight
                                }
                                Text {
                                    width: parent.width
                                    text: modelData.text
                                    font.pixelSize: UiI.UiScale.px(13)
                                    color: darkMode ? "#fff" : "#1a1a1a"
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 3
                                    elide: Text.ElideRight
                                }
                            }

                            MouseArea {
                                id: resultMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: settingsMenu.openSearchResult(modelData)
                            }
                        }
                    }

                    Flickable {
                        visible: settingsMenu.settingsQuery.length === 0
                        width: parent.width
                        height: parent.height - 110 - searchBar.height
                        contentWidth: width
                        contentHeight: navColumn.height
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds

                        Column {
                            id: navColumn
                            width: parent.width
                            spacing: 8
                            topPadding: 0
                            leftPadding: 10
                            rightPadding: 10
                            bottomPadding: 30

                            // Navigation Items (classic layout; the grouped layout has its own Repeater below)
                            ListModel {
                                id: classicNavModel
                            ListElement { category: "desktop";    labelKey: "nav.desktop";    icon: "img/Win11-dark/places/symbolic/user-desktop-symbolic.svg" }
                            ListElement { category: "monitors";   labelKey: "nav.monitors";   icon: "img/Win11-dark/devices/symbolic/video-display-symbolic.svg" }
                            ListElement { category: "background"; labelKey: "nav.background"; icon: "img/Win11-dark/places/symbolic/folder-pictures-symbolic.svg" }
                            ListElement { category: "appearance"; labelKey: "nav.appearance"; icon: "img/Win11-dark/actions/symbolic/builder-appearance-symbolic.svg" }
                            ListElement { category: "alignment";  labelKey: "nav.alignment";  icon: "img/Win11-dark/actions/symbolic/align-on-canvas-symbolic.svg" }
                            ListElement { category: "input";      labelKey: "nav.input";      icon: "img/Win11-dark/devices/symbolic/input-mouse-symbolic.svg" }
                            ListElement { category: "accessibility"; labelKey: "nav.accessibility"; icon: "img/Win11-dark/apps/symbolic/preferences-desktop-accessibility-symbolic.svg" }
                            ListElement { category: "power";      labelKey: "nav.power";      icon: "img/Win11-dark/devices/symbolic/battery-symbolic.svg" }
                            ListElement { category: "apps";       labelKey: "nav.apps";       icon: "img/Win11-dark/actions/symbolic/view-app-grid-symbolic.svg" }
                            ListElement { category: "winmode";    labelKey: "nav.winmode";    icon: "img/windows-mode-symbolic.svg" }
                            ListElement { category: "maintenance"; labelKey: "nav.maintenance"; icon: "img/Win11-dark/categories/symbolic/preferences-system-symbolic.svg" }
                            ListElement { category: "backups";    labelKey: "nav.backups";    icon: "img/Win11-dark/places/symbolic/folder-documents-symbolic.svg" }
                            ListElement { category: "security";   labelKey: "nav.security";   icon: "img/Win11-dark/places/symbolic/folder-locked-symbolic.svg" }
                            ListElement { category: "updates";    labelKey: "nav.updates";    icon: "img/Win11-dark/actions/symbolic/system-update-symbolic.svg" }
                            ListElement { category: "info";       labelKey: "nav.info";       icon: "img/Win11-dark/actions/symbolic/link-symbolic.svg" }
                            }

                            Repeater {
                        model: settingsMenu.navLayout === "grouped" ? 0 : classicNavModel

                        delegate: Rectangle {
                            id: navItemRect
                            visible: category !== "winmode" || settingsMenu.winmodeEnabled
                            width: parent.width - 20
                            height: 45
                            radius: 6
                            property bool isActive: settingsMenu.currentCategory === category
                            color: isActive ? (darkMode ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(0, 0, 0, 0.11))
                                           : navMouseArea.containsMouse ? (darkMode ? Qt.rgba(1, 1, 1, 0.07) : Qt.rgba(0, 0, 0, 0.06)) : "transparent"
                            anchors.left: parent.left
                            anchors.leftMargin: 10

                            // Active indicator - vertical accent line
                            Rectangle {
                                visible: navItemRect.isActive
                                width: 3
                                height: 22
                                radius: 2
                                color: settingsMenu.accentColor
                                anchors.left: parent.left
                                anchors.leftMargin: 4
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: 15
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 12

                                Image {
                                    source: icon
                                    width: 20
                                    height: 20
                                    sourceSize.width: 20
                                    sourceSize.height: 20
                                    fillMode: Image.PreserveAspectFit
                                    anchors.verticalCenter: parent.verticalCenter
                                    smooth: true
                                    antialiasing: true
                                    mipmap: true
                                    layer.enabled: !darkMode
                                    layer.smooth: true
                                    layer.effect: ColorOverlay { color: "#000000" }
                                }

                                Text {
                                    text: Lang.get(labelKey, uiLanguage)
                                    font.pixelSize: UiI.UiScale.px(14)
                                    color: darkMode ? "#aaa" : "#555"
                                    width: parent.width - 40
                                    wrapMode: Text.WordWrap
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }

                            MouseArea {
                                id: navMouseArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: settingsMenu.currentCategory = category
                            }
                        }
                    }  // End Repeater

                            // Grouped layout (experimental): labelled groups of flat entries, from settings/NavModel.qml
                            Repeater {
                                model: settingsMenu.navLayout === "grouped" && settingsMenu.navModel !== null ? settingsMenu.navModel.groupedRows : []

                                delegate: Item {
                                    id: groupedRow
                                    readonly property var row: modelData
                                    readonly property bool isHeader: !!(row && row.kind === "header")
                                    readonly property bool shown: isHeader || !(row && row.requires === "winmode") || settingsMenu.winmodeEnabled
                                    readonly property bool isActive: !isHeader && settingsMenu.currentEntry === row.id
                                    visible: shown
                                    width: parent.width - 20
                                    height: shown ? (isHeader ? 30 : 45) : 0
                                    anchors.left: parent.left
                                    anchors.leftMargin: 10

                                    Text {
                                        visible: groupedRow.isHeader
                                        anchors.left: parent.left
                                        anchors.leftMargin: 15
                                        anchors.right: parent.right
                                        anchors.bottom: parent.bottom
                                        anchors.bottomMargin: 4
                                        text: groupedRow.isHeader ? Lang.get(groupedRow.row.headerKey, uiLanguage) : ""
                                        font.pixelSize: UiI.UiScale.px(12)
                                        font.bold: true
                                        color: settingsMenu.accentColor
                                        elide: Text.ElideRight
                                    }

                                    Rectangle {
                                        visible: !groupedRow.isHeader
                                        anchors.fill: parent
                                        radius: 6
                                        color: groupedRow.isActive ? (darkMode ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(0, 0, 0, 0.11))
                                                       : groupedMouseArea.containsMouse ? (darkMode ? Qt.rgba(1, 1, 1, 0.07) : Qt.rgba(0, 0, 0, 0.06)) : "transparent"

                                        Rectangle {
                                            visible: groupedRow.isActive
                                            width: 3
                                            height: 22
                                            radius: 2
                                            color: settingsMenu.accentColor
                                            anchors.left: parent.left
                                            anchors.leftMargin: 4
                                            anchors.verticalCenter: parent.verticalCenter
                                        }

                                        Row {
                                            anchors.fill: parent
                                            anchors.leftMargin: 15
                                            anchors.verticalCenter: parent.verticalCenter
                                            spacing: 12

                                            Image {
                                                source: groupedRow.isHeader ? "" : groupedRow.row.icon
                                                width: 20
                                                height: 20
                                                sourceSize.width: 20
                                                sourceSize.height: 20
                                                fillMode: Image.PreserveAspectFit
                                                anchors.verticalCenter: parent.verticalCenter
                                                smooth: true
                                                antialiasing: true
                                                mipmap: true
                                                layer.enabled: !darkMode
                                                layer.smooth: true
                                                layer.effect: ColorOverlay { color: "#000000" }
                                            }

                                            Text {
                                                text: groupedRow.isHeader ? "" : Lang.get(groupedRow.row.labelKey, uiLanguage)
                                                font.pixelSize: UiI.UiScale.px(14)
                                                color: darkMode ? "#aaa" : "#555"
                                                anchors.verticalCenter: parent.verticalCenter
                                            }
                                        }

                                        MouseArea {
                                            id: groupedMouseArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: settingsMenu.openNavEntry(groupedRow.row.id)
                                        }
                                    }
                                }
                            }  // End grouped Repeater
                }  // End Column (navColumn)
            }  // End Flickable
            }  // End outer Column
        }

            // Rechter Inhaltsbereich
            Rectangle {
                width: parent.width - 250
                height: parent.height
                color: "transparent"
                clip: true

                // Main background with full radius
                Rectangle {
                    anchors.fill: parent
                    color: darkMode ? Qt.rgba(0.125, 0.125, 0.125, 0) : Qt.rgba(0.95, 0.95, 0.95, 0)
                    radius: 12
                }

                // Cover left side to make corners square
                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 12
                    color: "transparent"
                }

                // Cover bottom to make corners square
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 12
                    color: "transparent"
                }

                Column {
                    anchors.fill: parent
                    anchors.margins: 30
                    spacing: 20

                    // Header
                    Text {
                        text: {
                            if (settingsMenu.currentCategory === "desktop") return Lang.get("header.desktop", uiLanguage)
                            if (settingsMenu.currentCategory === "background") return Lang.get("header.background", uiLanguage)
                            if (settingsMenu.currentCategory === "appearance") return Lang.get("header.appearance", uiLanguage)
                            if (settingsMenu.currentCategory === "alignment") return Lang.get("header.alignment", uiLanguage)
                            if (settingsMenu.currentCategory === "input") return Lang.get("header.input", uiLanguage)
                            if (settingsMenu.currentCategory === "accessibility") return Lang.get("header.accessibility", uiLanguage)
                            if (settingsMenu.currentCategory === "power") return Lang.get("header.power", uiLanguage)
                            if (settingsMenu.currentCategory === "apps") return Lang.get("header.apps", uiLanguage)
                            if (settingsMenu.currentCategory === "winmode") return Lang.get("header.winmode", uiLanguage)
                            if (settingsMenu.currentCategory === "maintenance") return Lang.get("header.maintenance", uiLanguage)
                            if (settingsMenu.currentCategory === "backups") return Lang.get("header.backups", uiLanguage)
                            if (settingsMenu.currentCategory === "monitors") return Lang.get("header.monitors", uiLanguage)
                            if (settingsMenu.currentCategory === "security") return Lang.get("header.security", uiLanguage)
                            if (settingsMenu.currentCategory === "updates") return Lang.get("header.updates", uiLanguage)
                            if (settingsMenu.currentCategory === "info") return Lang.get("header.info", uiLanguage)
                            if (settingsMenu.navPageOpen) return Lang.get("header." + settingsMenu.currentCategory, uiLanguage)
                            return Lang.get("nav.settings", uiLanguage)
                        }
                        font.pixelSize: UiI.UiScale.px(24)
                        font.bold: true
                        color: darkMode ? "#fff" : "#1a1a1a"
                    }

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: darkMode ? "#3a3a3a" : "#d0d0d0"
                    }

                    // Content basierend auf Kategorie (mit Scroll)
                    Item {
                        width: parent.width
                        height: parent.height - 45  // Taskbar height

                        // Scrollable Container für alle Kategorien
                        Flickable {
                            id: settingsFlickable
                            anchors.fill: parent
                            anchors.rightMargin: 20  // Platz für Scrollbar
                            contentWidth: width
                            // Read the selected page directly. Measuring contentContainer's childrenRect
                            // here loops through Flickable geometry and also counts hidden loaders.
                            contentHeight: Math.max(height, getCurrentCategoryHeight() + 20)
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds

                            // Flashes around the setting a search result points to
                            Rectangle {
                                id: searchHighlight
                                z: 100
                                visible: opacity > 0
                                opacity: 0
                                radius: Math.min(settingsMenu.borderRadius, 8)
                                // Subtle: a soft accent wash that fades in and out, no frame
                                color: Qt.rgba(Qt.color(settingsMenu.accentColor).r, Qt.color(settingsMenu.accentColor).g, Qt.color(settingsMenu.accentColor).b, 0.14)
                                SequentialAnimation {
                                    id: searchHighlightAnimation
                                    NumberAnimation { target: searchHighlight; property: "opacity"; from: 0; to: 1; duration: 180 }
                                    PauseAnimation { duration: 700 }
                                    NumberAnimation { target: searchHighlight; property: "opacity"; to: 0; duration: 700 }
                                }
                            }

                            function getCurrentCategoryHeight() {
                                // Dynamische Höhe basierend auf tatsächlichem Inhalt + padding
                                var padding = 20
                                if (settingsMenu.currentCategory === "desktop") return desktopLoader.item ? desktopLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "appearance") return appearanceLoader.item ? appearanceLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "alignment") return alignmentLoader.item ? alignmentLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "input") return inputLoader.item ? inputLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "accessibility") return accessibilityLoader.item ? accessibilityLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "power") return powerLoader.item ? powerLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "apps") return appsLoader.item ? appsLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "winmode") return winmodeLoader.item ? winmodeLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "maintenance") return maintenanceLoader.item ? maintenanceLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "backups") return backupsLoader.item ? backupsLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "monitors") return monitorsLoader.item ? monitorsLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "security") return securityLoader.item ? securityLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "updates") return updatesLoader.item ? updatesLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "info") return infoLoader.item ? infoLoader.item.height + padding : height
                                if (settingsMenu.currentCategory === "background") return backgroundSettingsLoader.item ? backgroundSettingsLoader.item.implicitHeight + padding : height
                                if (settingsMenu.navPageOpen) return navPageLoader.item ? navPageLoader.item.height + padding : height
                                return height
                            }

                            Item {
                                id: contentContainer
                                width: parent.width
                                height: childrenRect.height

                        // Desktop Settings
                        Loader {
                            id: desktopLoader
                            active: settingsMenu.currentCategory === "desktop" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "desktop"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/DesktopCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/DesktopCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Background Settings
                        Loader {
                            id: backgroundSettingsLoader
                            active: (settingsMenu.currentCategory === "background" && settingsMenu.visible) || item !== null
                            visible: settingsMenu.currentCategory === "background"
                            width: parent.width
                            source: "settings/BackgroundCategory.qml"

                            onLoaded: {
                                if (item) {
                                    item.accentColor = Qt.binding(function() { return settingsMenu.accentColor })
                                    item.settingsMenu = settingsMenu
                                }
                            }
                        }

                        // Aussehen Settings
                        Loader {
                            id: appearanceLoader
                            active: settingsMenu.currentCategory === "appearance" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "appearance"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/AppearanceCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/AppearanceCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Ausrichtung Settings
                        Loader {
                            id: alignmentLoader
                            active: settingsMenu.currentCategory === "alignment" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "alignment"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/AlignmentCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/AlignmentCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Input Settings (Maus & Tastatur)
                        Loader {
                            id: inputLoader
                            active: settingsMenu.currentCategory === "input" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "input"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/InputCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/InputCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Akku & Energie Settings
                        Loader {
                            id: powerLoader
                            active: settingsMenu.currentCategory === "power" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "power"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/PowerCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/PowerCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Apps Settings
                        Loader {
                            id: appsLoader
                            active: settingsMenu.currentCategory === "apps" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "apps"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/AppsCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/AppsCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Windows mode (hidden until the backend reports it enabled)
                        Loader {
                            id: winmodeLoader
                            active: settingsMenu.currentCategory === "winmode" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "winmode"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/WinModeCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/WinModeCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        Loader {
                            id: maintenanceLoader
                            property bool keep: false
                            Connections { target: maintenanceLoader.item; ignoreUnknownSignals: true; function onBusyChanged() { maintenanceLoader.keep = maintenanceLoader.item.busy } }
                            active: (settingsMenu.currentCategory === "maintenance" && settingsMenu.visible) || keep
                            visible: settingsMenu.currentCategory === "maintenance"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/SystemCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active && !item) setSource("settings/SystemCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Accessibility
                        Loader {
                            id: accessibilityLoader
                            active: settingsMenu.currentCategory === "accessibility" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "accessibility"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/AccessibilityCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/AccessibilityCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Backup Settings
                        Loader {
                            id: backupsLoader
                            property bool keep: false
                            Connections { target: backupsLoader.item; ignoreUnknownSignals: true; function onBusyChanged() { backupsLoader.keep = backupsLoader.item.busy } }
                            active: (settingsMenu.currentCategory === "backups" && settingsMenu.visible) || keep
                            visible: settingsMenu.currentCategory === "backups"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/BackupsCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/BackupsCategory.qml", {"settingsMenu": settingsMenu})
                        }


                        // Monitor Settings
                        Loader {
                            id: monitorsLoader
                            // stays loaded while a new layout waits for confirmation, so it can still revert
                            property bool keep: false
                            Connections { target: monitorsLoader.item; ignoreUnknownSignals: true; function onConfirmSecondsChanged() { monitorsLoader.keep = monitorsLoader.item.confirmSeconds > 0 } }
                            active: (settingsMenu.currentCategory === "monitors" && settingsMenu.visible) || keep
                            visible: settingsMenu.currentCategory === "monitors"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/MonitorsCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active && !item) setSource("settings/MonitorsCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Security overview
                        Loader {
                            id: securityLoader
                            active: settingsMenu.currentCategory === "security" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "security"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/SecurityCenterCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/SecurityCenterCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Update Settings
                        Loader {
                            id: updatesLoader
                            active: settingsMenu.currentCategory === "updates" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "updates"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/UpdateCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/UpdateCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Info: Telemetry & Privacy and Help share one page
                        Loader {
                            id: infoLoader
                            active: settingsMenu.currentCategory === "info" && settingsMenu.visible
                            visible: settingsMenu.currentCategory === "info"
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/InfoCategory.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/InfoCategory.qml", {"settingsMenu": settingsMenu})
                        }

                        // Grouped layout only: small pages that stack existing cards (settings/NavPages.qml)
                        Loader {
                            id: navPageLoader
                            active: settingsMenu.navPageOpen && settingsMenu.visible
                            visible: settingsMenu.navPageOpen
                            width: parent.width
                            asynchronous: false
                            Component.onCompleted: if (active) setSource("settings/NavPages.qml", {"settingsMenu": settingsMenu})
                            onActiveChanged: if (active) setSource("settings/NavPages.qml", {"settingsMenu": settingsMenu})
                            onStatusChanged: if (status === Loader.Error) settingsMenu.navFallbackToClassic("settings/NavPages.qml failed to load")
                        }
                            }  // Ende contentContainer (Item)
                        }  // Ende Flickable

                        // Custom Scrollbar Indicator - nur wenn nötig
                        Rectangle {
                            id: scrollIndicator
                            anchors.right: parent.right
                            anchors.rightMargin: 0
                            y: {
                                if (scrollIndicatorArea.drag.active) {
                                    return scrollIndicatorArea.drag.target.y
                                } else {
                                    var scrollRange = settingsFlickable.height - height - 4
                                    var maxScroll = 1 - settingsFlickable.visibleArea.heightRatio
                                    if (maxScroll <= 0) return 2
                                    var normalizedPosition = settingsFlickable.visibleArea.yPosition / maxScroll
                                    return normalizedPosition * scrollRange + 2
                                }
                            }
                            width: 6
                            height: Math.max(30, settingsFlickable.visibleArea.heightRatio * (settingsFlickable.height - 4))
                            radius: 3
                            color: settingsMenu.accentColor
                            opacity: settingsFlickable.moving || scrollIndicatorArea.containsMouse || scrollIndicatorArea.drag.active ? 0.8 : 0.4
                            visible: settingsFlickable.contentHeight > settingsFlickable.height

                            Behavior on opacity {
                                NumberAnimation { duration: 150 }
                            }

                            MouseArea {
                                id: scrollIndicatorArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor

                                drag.target: scrollIndicator
                                drag.axis: Drag.YAxis
                                drag.minimumY: 2
                                drag.maximumY: settingsFlickable.height - scrollIndicator.height - 2

                                onPositionChanged: {
                                    if (drag.active) {
                                        var availableHeight = settingsFlickable.height - scrollIndicator.height - 4
                                        var scrollRatio = (scrollIndicator.y - 2) / availableHeight
                                        var maxContentY = settingsFlickable.contentHeight - settingsFlickable.height
                                        settingsFlickable.contentY = scrollRatio * maxContentY
                                    }
                                }
                            }
                        }
                    }  // Ende Item (Content Container)
                }
            }
        }
    }  // Ende Item (Clip Container)

    // "Keep the new layout?": the grouped layout reverts to classic by itself when this is not confirmed in time.
    Rectangle {
        id: layoutConfirmBar
        z: 9500
        visible: settingsMenu.layoutConfirmActive
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 24
        width: Math.min(560, parent.width - 40)
        height: 60
        radius: settingsMenu.borderRadius
        color: darkMode ? "#2a2a2a" : "#f4f4f4"
        border.width: 1
        border.color: settingsMenu.accentColor

        Row {
            anchors.fill: parent
            anchors.margins: 10
            spacing: 10

            Column {
                width: parent.width - keepLayoutButton.width - revertLayoutButton.width - 20
                anchors.verticalCenter: parent.verticalCenter
                Text {
                    width: parent.width
                    text: Lang.get("layout.keepTitle", uiLanguage)
                    font.pixelSize: UiI.UiScale.px(14)
                    font.bold: true
                    color: darkMode ? "#fff" : "#1a1a1a"
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: Lang.get("layout.countdown", uiLanguage).replace("%1", String(settingsMenu.layoutConfirmSeconds))
                    font.pixelSize: UiI.UiScale.px(12)
                    color: darkMode ? "#aaa" : "#555"
                    elide: Text.ElideRight
                }
            }

            Rectangle {
                id: keepLayoutButton
                width: 100
                height: 36
                radius: 6
                anchors.verticalCenter: parent.verticalCenter
                color: settingsMenu.accentColor
                Text {
                    anchors.centerIn: parent
                    text: Lang.get("layout.keep", uiLanguage)
                    font.pixelSize: UiI.UiScale.px(13)
                    font.bold: true
                    color: "#ffffff"
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: settingsMenu.confirmLayout()
                }
            }

            Rectangle {
                id: revertLayoutButton
                width: 100
                height: 36
                radius: 6
                anchors.verticalCenter: parent.verticalCenter
                color: darkMode ? "#3a3a3a" : "#dddddd"
                Text {
                    anchors.centerIn: parent
                    text: Lang.get("layout.revert", uiLanguage)
                    font.pixelSize: UiI.UiScale.px(13)
                    color: darkMode ? "#ffffff" : "#1a1a1a"
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: settingsMenu.revertLayout()
                }
            }
        }
    }

    Rectangle {
        id: backupAuthenticationOverlay
        anchors.fill: parent
        z: 10000
        visible: settingsMenu.backupAuthenticationActive || settingsMenu.localeDialogOpen
        color: "#99000000"
        MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true }
        AuthenticationCard {
            anchors.centerIn: parent
            width: Math.min(460, parent.width - 40)
            height: implicitHeight
            settingsMenu: settingsMenu
            flow: settingsMenu.backupAuthenticationActive ? settingsMenu.authentication.flow : null
            taskActive: settingsMenu.localeDialogOpen
            taskBusy: settingsMenu.localeChangeBusy
            taskTitle: Lang.get("input.languageTaskTitle", settingsMenu.uiLanguage)
            taskText: Lang.get("input.languageTask." + settingsMenu.localeTaskStage, settingsMenu.uiLanguage)
            taskStep: settingsMenu.localeTaskStep
            taskTotal: settingsMenu.localeTaskTotal
            taskError: settingsMenu.localeChangeFailed && settingsMenu.localeTaskStage !== "cancelled"
            taskDetail: settingsMenu.localeTaskDetail
            onDismissTask: settingsMenu.localeDialogOpen = false
        }
    }
}
