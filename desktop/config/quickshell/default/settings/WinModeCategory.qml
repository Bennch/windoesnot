import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Dialogs as Dialogs
import Quickshell.Io
import "." as Tools
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Windows mode: status and controls, Windows version choice, Windows programs, resources, access.
// Talks only to `windoesnot-winmode` (JSON on stdout); see desktop/bin/windoesnot-winmode for the contract.
Column {
    id: page
    property var settingsMenu: null
    property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property color accent: settingsMenu ? settingsMenu.accentColor : "#fe6f2d"
    readonly property color cardColor: dark ? "#232323" : "#f4f4f4"
    readonly property color lineColor: dark ? "#3a3a3a" : "#d6d6d6"
    readonly property color textColor: dark ? "#ffffff" : "#1a1a1a"
    readonly property color mutedColor: dark ? "#aaaaaa" : "#666666"
    readonly property color trackColor: dark ? "#3a3a3a" : "#c0c0c0"
    // Three colours for the setup phases: getting Windows (blue), installing it
    // (violet), making it ours (accent).
    function phaseColor(phase) {
        if (phase === "media") return "#3b82f6"
        if (phase === "install" || phase === "activate") return "#8b5cf6"
        return accent
    }

    property var st: ({ state: "not_setup", demo: false })
    property var versions: []
    property var apps: []
    property var perms: ({})
    property var problems: []
    property int openProblem: -1
    property string appQuery: ""
    // Most important first: pinned, then in Start by use, hidden ones last (Benni 19.12.2026).
    // The order is fixed when the page first gets the list, so a row does not jump
    // away under the pointer when its Start switch is flipped.
    property var appOrder: ({})
    function appRank(a) { return (a.pinned ? 0 : a.visible ? 1 : 2) }
    onAppsChanged: {
        var order = appOrder, fresh = apps.filter(function (a) { return order[a.id || a.name] === undefined })
        if (fresh.length === 0) return
        fresh.sort(function (a, b) {
            if (appRank(a) !== appRank(b)) return appRank(a) - appRank(b)
            if ((a.launches || 0) !== (b.launches || 0)) return (b.launches || 0) - (a.launches || 0)
            return a.name.localeCompare(b.name)
        })
        var next = Object.keys(order).length
        var copy = Object.assign({}, order)
        for (var i = 0; i < fresh.length; i++) copy[fresh[i].id || fresh[i].name] = next + i
        appOrder = copy
    }
    readonly property var sortedApps: apps.slice().sort(function (a, b) {
        return (appOrder[a.id || a.name] || 0) - (appOrder[b.id || b.name] || 0) })
    readonly property var shownApps: appQuery === "" ? sortedApps : sortedApps.filter(function (a) {
        return (a.name + " " + a.exe).toLowerCase().indexOf(appQuery.toLowerCase()) >= 0 })
    property string chosen: ""
    property bool confirmRemove: false
    property bool termsOk: false
    property string ownIso: ""
    property string replaceId: ""
    readonly property string state: st.state || "not_setup"
    readonly property bool busyState: state === "setting_up" || state === "starting"
    readonly property bool ready: state !== "not_setup" && state !== "setting_up"
    readonly property bool running: state === "running" || state === "starting"

    width: parent ? parent.width : 650
    spacing: 22

    function tr(key) { return Lang.get("winmode." + key, _lang) }
    function note(v) { return _lang === "de" ? v.note_de : v.note_en }
    function stateColor(s) {
        if (s === "running") return "#3fb950"
        if (s === "paused") return "#f5a524"
        if (s === "saved") return "#4d8fe6"
        if (s === "error") return "#e5484d"
        if (s === "setting_up" || s === "starting") return page.accent
        return page.mutedColor
    }
    function runSetup() { actProc.command = ["env", "WINDOESNOT_WINMODE_TERMS_ACCEPTED=1"].concat(ownIso !== "" ? ["WINDOESNOT_WINMODE_ISO=" + ownIso] : []).concat(["windoesnot-winmode", "setup", chosen]); actProc.running = true }
    function run(args) { page.actError = ""; actProc.command = ["windoesnot-winmode"].concat(args); actProc.running = true }
    // The service's answer when a change did not go through (e.g. more memory than this PC can spare).
    property string actError: ""
    function refresh() { if (!statusProc.running) statusProc.running = true }

    Component.onCompleted: { refresh(); versionsProc.running = true; appsProc.running = true; problemsProc.running = true }
    onReadyChanged: appsProc.running = true

    Timer { interval: page.busyState ? 1000 : 4000; running: page.visible; repeat: true; onTriggered: page.refresh() }
    Process {
        id: statusProc
        command: ["windoesnot-winmode", "status"]
        stdout: StdioCollector { id: statusOut }
        onExited: {
            try { page.st = JSON.parse(statusOut.text) } catch (e) {}
            // Windows finds its programs a little after setup ends: keep asking while the list is still empty.
            if (page.ready && page.apps.length === 0 && !appsProc.running) appsProc.running = true
        }
    }
    Process {
        id: versionsProc
        command: ["windoesnot-winmode", "versions"]
        stdout: StdioCollector { id: versionsOut }
        onExited: {
            try {
                page.versions = JSON.parse(versionsOut.text).versions || []
                if (page.chosen === "" && page.versions.length > 0) {
                    for (var i = 0; i < page.versions.length; i++) if (page.versions[i].recommended && page.versions[i].available !== false) page.chosen = page.versions[i].id
                }
            } catch (e) {}
        }
    }
    Process {
        id: appsProc
        command: ["windoesnot-winmode", "apps"]
        stdout: StdioCollector { id: appsOut }
        onExited: { try { page.apps = JSON.parse(appsOut.text).apps || [] } catch (e) {} permProc.running = true }
    }
    Process {
        id: permProc
        command: ["windoesnot-winmode", "permissions"]
        stdout: StdioCollector { id: permOut }
        onExited: { try { page.perms = JSON.parse(permOut.text) || {} } catch (e) {} }
    }
    Process {
        id: problemsProc
        command: ["windoesnot-winmode", "problems"]
        stdout: StdioCollector { id: problemsOut }
        onExited: { try { page.problems = JSON.parse(problemsOut.text).problems || [] } catch (e) {} }
    }
    Process { id: clearProblemsProc; command: ["windoesnot-winmode", "problems-clear"]; onExited: { page.openProblem = -1; problemsProc.running = true } }
    Process { id: copyProc }
    // The backend stores English titles; show the known ones in the UI language.
    readonly property var problemTitles: ({
        "Windows mode couldn't start.": "problems.t.start",
        "Windows mode lost its connection to Windows.": "problems.t.lost",
        "Windows mode couldn't reconnect to Windows.": "problems.t.reconnect",
        "Windows mode couldn't sign in to Windows.": "problems.t.signin",
        "That Windows app didn't open.": "problems.t.app",
        "Windows setup had a problem.": "problems.t.setup"
    })
    // Setup texts with numbers in them (space) and the offline wait.
    function problemText(t) {
        if (!t) return ""
        var m = /needs (.+?) free and this PC has (.+?)\./.exec(t)
        if (m) return tr("problems.space").replace("%1", m[1].replace(".", _lang === "de" ? "," : ".")).replace("%2", m[2].replace(".", _lang === "de" ? "," : "."))
        if (t.indexOf("Waiting for the internet") === 0) return tr("problems.offline")
        return t
    }
    function problemTitle(p) { var k = problemTitles[p.title]; return k ? tr(k) : problemText(p.title) }
    function problemTime(p) {
        var d = new Date(p.time)
        return isNaN(d.getTime()) ? "" : d.toLocaleString(Qt.locale(_lang === "de" ? "de_DE" : "en_GB"), Locale.ShortFormat)
    }
    Process { id: actProc
              stdout: StdioCollector { id: actOut }
              onExited: (code) => {
                  var msg = ""
                  try { var r = JSON.parse(actOut.text || "{}"); if (r.ok === false || r.error) msg = r.message || r.error || "" } catch (e) {}
                  if (!msg && code !== 0) msg = page.tr("resources.failed")
                  page.actError = msg
                  page.refresh(); appsProc.running = true; problemsProc.running = true } }
    Process { id: pickFolderProc; command: ["windoesnot-windows-program", "--winmode-pick-folder"]; onExited: page.refresh() }
    // An outside file chooser: keep Settings open while it has the focus.
    Process { id: pickProc; command: ["windoesnot-windows-program", "--winmode-pick"]
              onRunningChanged: if (running) page.settingsMenu.fileDialogOpen = true
              onExited: { page.settingsMenu.fileDialogOpen = false; page.refresh(); appsProc.running = true } }

    // Round icon button with tooltip, as in the Windows mode widget.
    component IconBtn: Rectangle {
        id: ib
        property string icon: ""
        property string tip: ""
        property bool primary: false
        signal clicked()
        width: 38; height: 38; radius: 19
        color: primary ? page.accent : (ibMouse.containsMouse ? (page.dark ? "#3a3a3a" : "#d8d8d8") : (page.dark ? "#2e2e2e" : "#e6e6e6"))
        border.width: primary ? 0 : 1; border.color: page.lineColor
        Image {
            anchors.centerIn: parent; width: 18; height: 18; sourceSize.width: 36; sourceSize.height: 36
            source: Qt.resolvedUrl("../img/Win11-dark/" + ib.icon); fillMode: Image.PreserveAspectFit
            layer.enabled: true
            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: ib.primary ? "#ffffff" : page.textColor }
        }
        MouseArea { id: ibMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ib.clicked() }
        ToolTip.visible: ibMouse.containsMouse && ib.tip !== ""
        ToolTip.text: ib.tip
        ToolTip.delay: 400
    }

    component Card: Rectangle {
        default property alias content: inner.data
        width: page.width; height: inner.height + 2; radius: 8; color: page.cardColor
        border.color: page.lineColor; border.width: 1; clip: true
        Column { id: inner; x: 1; y: 1; width: parent.width - 2 }
    }
    component Heading: Text { font.pixelSize: UiI.UiScale.px(18); font.bold: true; color: page.textColor }
    component Toggle: Rectangle {
        id: tg
        property bool on: false
        signal toggled()
        width: 60; height: 32; radius: 16
        color: on ? page.accent : page.trackColor
        Behavior on color { ColorAnimation { duration: 150 } }
        Rectangle {
            width: 24; height: 24; radius: 12; color: page.dark ? "#ffffff" : "#1a1a1a"
            x: tg.on ? tg.width - width - 4 : 4; anchors.verticalCenter: parent.verticalCenter
            Behavior on x { NumberAnimation { duration: 150 } }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: tg.toggled() }
    }
    component Row2: Item {
        id: r2
        property string title: ""
        property string desc: ""
        default property alias control: slot.data
        width: parent ? parent.width : 400; height: Math.max(64, txt.height + 28)
        Column {
            id: txt; x: 16; anchors.verticalCenter: parent.verticalCenter; width: parent.width - slot.width - 48; spacing: 3
            Text { width: parent.width; text: r2.title; font.pixelSize: UiI.UiScale.px(14); color: page.textColor; wrapMode: Text.WordWrap }
            Text { visible: r2.desc !== ""; width: parent.width; text: r2.desc; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor; wrapMode: Text.WordWrap }
        }
        Item { id: slot; anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; width: childrenRect.width; height: childrenRect.height }
    }
    component Divider: Rectangle { width: parent ? parent.width : 100; height: 1; color: page.lineColor }

    // Preview note (the demo backend only simulates Windows)
    Rectangle {
        visible: page.st.demo === true
        width: parent.width; height: demoText.height + 20; radius: 8
        color: Qt.rgba(page.accent.r, page.accent.g, page.accent.b, 0.14); border.width: 1; border.color: page.accent
        Text { id: demoText; x: 14; y: 10; width: parent.width - 28; text: page.tr("demo"); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.textColor }
    }

    // Status card with the main actions
    Card {
        Item {
            width: parent.width; height: statusCol.height + 40
            Rectangle {
                id: badge
                x: 20; y: 20; width: 56; height: 56; radius: 14
                // Neutral grey tile (Benni: grey, not a brown state tint); the dot shows the state.
                color: page.dark ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(0, 0, 0, 0.07)
                border.width: 1; border.color: page.dark ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.06)
                Image {
                    anchors.centerIn: parent; width: 30; height: 30; sourceSize.width: 60; sourceSize.height: 60
                    source: Qt.resolvedUrl("../img/windows-mode-symbolic.svg"); fillMode: Image.PreserveAspectFit
                    layer.enabled: !page.dark
                    layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                }
                Rectangle { width: 14; height: 14; radius: 7; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: -3
                            color: page.stateColor(page.state); border.width: 3; border.color: page.cardColor }
            }
            Column {
                id: statusCol
                x: 92; y: 20; width: parent.width - 112; spacing: 6
                Text { text: page.tr("title"); font.pixelSize: UiI.UiScale.px(20); font.bold: true; color: page.textColor }
                Text {
                    text: page.tr("state." + page.state) + (page.st.version_label ? "  ·  " + page.st.version_label : "")
                    font.pixelSize: UiI.UiScale.px(14); font.bold: true; color: page.stateColor(page.state)
                }
                Text { width: parent.width; text: page.tr("hint." + page.state); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
                // setup progress
                Column {
                    visible: page.state === "setting_up" && !!page.st.setup
                    width: parent.width; spacing: 6; topPadding: 6
                    Rectangle {
                        width: parent.width; height: 8; radius: 4; color: page.trackColor
                        Rectangle { width: parent.width * ((page.st.setup ? page.st.setup.percent : 0) / 100); height: parent.height; radius: 4
                                    color: page.phaseColor(page.st.setup ? page.st.setup.phase : "")
                                    Behavior on width { NumberAnimation { duration: 400 } }
                                    Behavior on color { ColorAnimation { duration: 400 } } }
                    }
                    Text {
                        text: page.st.setup ? page.tr("phase." + page.st.setup.phase) + " · " + Math.round(page.st.setup.percent) + " %" : ""
                        font.pixelSize: UiI.UiScale.px(12); font.bold: true; color: page.phaseColor(page.st.setup ? page.st.setup.phase : "")
                    }
                    Text {
                        visible: !!(page.st.setup && page.st.setup.detail)
                        width: parent.width; wrapMode: Text.WordWrap
                        text: page.st.setup && page.st.setup.detail ? page.st.setup.detail : ""
                        font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor
                    }
                    Text {
                        visible: !!(page.st.setup && page.st.setup.problem)
                        width: parent.width; wrapMode: Text.WordWrap
                        text: page.st.setup && page.st.setup.problem ? page.problemText(page.st.setup.problem) : ""
                        font.pixelSize: UiI.UiScale.px(12); font.bold: true; color: "#e5484d"
                    }
                }
                // The licence confirmation right above the button it unlocks
                // (Benni, 17.12.2026: otherwise it is unclear why Set up is grey).
                Column {
                    visible: page.state === "not_setup"
                    width: parent.width; spacing: 6; topPadding: 8
                    Text { width: parent.width; text: page.tr("licence"); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(11); color: page.mutedColor }
                    Row {
                        spacing: 12
                        Toggle { anchors.verticalCenter: parent.verticalCenter; scale: 0.8; on: page.termsOk; onToggled: page.termsOk = !page.termsOk }
                        Text { anchors.verticalCenter: parent.verticalCenter; width: parent.parent.width - 70; text: page.tr("terms"); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.textColor }
                    }
                }
                Flow {
                    width: parent.width; spacing: 8; topPadding: 8
                    Tools.SystemToolsButton { visible: page.state === "not_setup"; settingsMenu: page.settingsMenu; primary: true; enabled: page.chosen !== "" && page.st.kvm !== false && page.termsOk
                        text: page.tr("btn.setup"); onClicked: page.runSetup() }
                    Tools.SystemToolsButton { visible: page.state === "setting_up"; settingsMenu: page.settingsMenu; text: page.tr("btn.cancel"); onClicked: page.run(["cancel-setup"]) }
                    IconBtn { visible: page.state === "stopped" || page.state === "paused" || page.state === "saved"; primary: true
                        icon: "actions/symbolic/media-playback-start-symbolic.svg"
                        tip: page.state === "paused" ? page.tr("btn.resume") : page.tr("btn.start"); onClicked: page.run(["start"]) }
                    IconBtn { visible: page.state === "running"; icon: "actions/symbolic/media-playback-pause-symbolic.svg"
                        tip: page.tr("btn.pause"); onClicked: page.run(["pause"]) }
                    IconBtn { visible: page.state === "running" || page.state === "paused"; icon: "actions/symbolic/document-save-symbolic.svg"
                        tip: page.tr("btn.save"); onClicked: page.run(["save"]) }
                    IconBtn { visible: page.ready && page.state !== "stopped"; icon: "actions/symbolic/system-shutdown-symbolic.svg"
                        tip: page.tr("btn.shutdown"); onClicked: page.run(["shutdown"]) }
                }
            }
        }
        Divider { visible: page.st.kvm === false }
        Text {
            visible: page.st.kvm === false
            x: 20; width: parent.width - 40; topPadding: 12; bottomPadding: 12; wrapMode: Text.WordWrap
            text: page.tr("noKvm"); font.pixelSize: UiI.UiScale.px(12); color: "#e5484d"
        }
    }

    // Windows version choice (before setup)
    Column {
        visible: page.state === "not_setup"
        width: parent.width; spacing: 10
        Heading { text: page.tr("versions.title") }
        Row {
            spacing: 12
            Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: page.tr("iso.choose"); onClicked: { page.settingsMenu.fileDialogOpen = true; isoPick.open() } }
            Text { anchors.verticalCenter: parent.verticalCenter; width: page.width - 260; text: page.ownIso !== "" ? page.ownIso.split("/").pop() : page.tr("iso.none"); elide: Text.ElideMiddle; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
        }
        Dialogs.FileDialog {
            id: isoPick
            title: page.tr("iso.choose")
            nameFilters: ["Windows ISO (*.iso *.ISO)"]
            onAccepted: { page.settingsMenu.fileDialogOpen = false; page.ownIso = decodeURIComponent(selectedFile.toString().replace(/^file:\/\//, "")) }
            onRejected: page.settingsMenu.fileDialogOpen = false
        }
        Repeater {
            model: ["official", "test"]
            delegate: Column {
                required property string modelData
                width: page.width; spacing: 8
                Text { text: page.tr("group." + modelData); font.pixelSize: UiI.UiScale.px(13); font.bold: true; color: page.mutedColor; topPadding: 4 }
                Repeater {
                    model: page.versions.filter(function(v) { return v.group === modelData })
                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool picked: page.chosen === modelData.id
                        readonly property bool usable: modelData.available !== false
                        opacity: usable ? 1 : 0.5
                        width: page.width; height: vcol.height + 24; radius: 8
                        color: picked ? Qt.rgba(page.accent.r, page.accent.g, page.accent.b, 0.12) : page.cardColor
                        border.width: picked ? 2 : 1; border.color: picked ? page.accent : page.lineColor
                        Rectangle {
                            x: 16; anchors.verticalCenter: parent.verticalCenter; width: 20; height: 20; radius: 10; color: "transparent"
                            border.width: 2; border.color: picked ? page.accent : page.mutedColor
                            Rectangle { anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: page.accent; visible: picked }
                        }
                        Column {
                            id: vcol
                            x: 52; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 68; spacing: 4
                            Row {
                                spacing: 8
                                Text { text: modelData.label; font.pixelSize: UiI.UiScale.px(14); font.bold: true; color: page.textColor; anchors.verticalCenter: parent.verticalCenter }
                                Rectangle { visible: !usable; height: 18; width: soonText.width + 12; radius: 9; color: "transparent"; border.width: 1; border.color: page.mutedColor
                                            Text { id: soonText; anchors.centerIn: parent; text: page.tr("comingSoon"); font.pixelSize: UiI.UiScale.px(10); font.bold: true; color: page.mutedColor } }
                                Rectangle { visible: modelData.recommended; height: 18; width: recText.width + 12; radius: 9; color: page.accent
                                            Text { id: recText; anchors.centerIn: parent; text: page.tr("recommended"); font.pixelSize: UiI.UiScale.px(10); font.bold: true; color: "#ffffff" } }
                                Rectangle { visible: true; height: 18; width: optText.width + 12; radius: 9; color: "transparent"; border.width: 1; border.color: "#3fb950"
                                            Text { id: optText; anchors.centerIn: parent; text: page.tr("optimized"); font.pixelSize: UiI.UiScale.px(10); font.bold: true; color: "#3fb950" } }
                                Rectangle { visible: modelData.experimental; height: 18; width: expText.width + 12; radius: 9; color: "transparent"; border.width: 1; border.color: "#f5a524"
                                            Text { id: expText; anchors.centerIn: parent; text: page.tr("experimental"); font.pixelSize: UiI.UiScale.px(10); font.bold: true; color: "#f5a524" } }
                            }
                            Text { width: parent.width; text: page.note(modelData); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
                            Text { text: page.tr("versions.size").replace("%1", modelData.download_gb).replace("%2", modelData.disk_gb).replace("%3", modelData.ram_gb); font.pixelSize: UiI.UiScale.px(11); color: page.mutedColor }
                        }
                        MouseArea { anchors.fill: parent; cursorShape: usable ? Qt.PointingHandCursor : Qt.ArrowCursor; onClicked: if (usable) page.chosen = modelData.id }
                    }
                }
            }
        }
    }

    // Windows programs
    Column {
        visible: page.ready
        width: parent.width; spacing: 10
        Heading { text: page.tr("apps.title") }
        Card {
            Column {
                width: parent.width
                Column {
                    visible: page.apps.length === 0
                    x: 20; width: parent.width - 40; topPadding: 24; bottomPadding: 24
                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: page.tr("apps.empty"); font.pixelSize: UiI.UiScale.px(13); color: page.mutedColor }
                }
                Item {
                    visible: page.apps.length > 4
                    width: parent.width; height: visible ? 56 : 0
                    Rectangle {
                        x: 16; width: parent.width - 32; height: 34; anchors.verticalCenter: parent.verticalCenter; radius: 8
                        color: "transparent"; border.width: 1
                        border.color: appSearch.activeFocus ? page.accent : page.lineColor
                        TextInput {
                            id: appSearch
                            anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12
                            verticalAlignment: TextInput.AlignVCenter; clip: true; selectByMouse: true
                            font.pixelSize: UiI.UiScale.px(13); color: page.textColor; selectionColor: page.accent
                            onTextChanged: page.appQuery = text.trim()
                            Keys.onEscapePressed: text = ""
                            Text {
                                visible: parent.text.length === 0; anchors.verticalCenter: parent.verticalCenter
                                text: page.tr("apps.search"); font.pixelSize: UiI.UiScale.px(13); color: page.mutedColor
                            }
                        }
                    }
                }
                Text {
                    visible: page.apps.length > 0 && page.shownApps.length === 0
                    x: 20; width: parent.width - 40; height: visible ? 48 : 0; verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                    text: page.tr("apps.noMatch"); font.pixelSize: UiI.UiScale.px(13); color: page.mutedColor
                }
                Repeater {
                    model: page.shownApps
                    delegate: Column {
                        required property var modelData
                        required property int index
                        width: parent.width
                        Divider { visible: index > 0 || page.apps.length > 4 }
                        Item {
                            width: parent.width; height: 58
                            Rectangle {
                                x: 16; anchors.verticalCenter: parent.verticalCenter; width: 34; height: 34; radius: 8; clip: true
                                color: rowIcon.status === Image.Ready ? "transparent" : Qt.rgba(page.accent.r, page.accent.g, page.accent.b, 0.16)
                                Image { id: rowIcon; anchors.fill: parent; source: modelData.icon ? "file://" + modelData.icon : ""; fillMode: Image.PreserveAspectFit
                                        sourceSize.width: 68; sourceSize.height: 68; asynchronous: true }
                                Text { visible: rowIcon.status !== Image.Ready; anchors.centerIn: parent; text: modelData.name.charAt(0).toUpperCase(); font.pixelSize: UiI.UiScale.px(16); font.bold: true; color: page.accent }
                            }
                            Column {
                                x: 64; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 450; spacing: 2
                                Text { width: parent.width; text: modelData.name; elide: Text.ElideRight; font.pixelSize: UiI.UiScale.px(14); color: page.textColor }
                                Text { width: parent.width; text: modelData.exe; elide: Text.ElideMiddle; font.pixelSize: UiI.UiScale.px(11); color: page.mutedColor }
                            }
                            Row {
                                anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; spacing: 12
                                Text { anchors.verticalCenter: parent.verticalCenter; text: page.tr("apps.inStart"); font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
                                Toggle { scale: 0.8; anchors.verticalCenter: parent.verticalCenter; on: modelData.visible
                                         onToggled: page.run(["app-visible", modelData.id, on ? "off" : "on"]) }
                                Text { anchors.verticalCenter: parent.verticalCenter; text: page.tr("apps.internet"); font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
                                Toggle { scale: 0.8; anchors.verticalCenter: parent.verticalCenter
                                         on: !(page.perms[modelData.id] && page.perms[modelData.id].internet === false)
                                         onToggled: page.run(["set-permission", modelData.id, "internet", on ? "off" : "on"]) }
                                Tools.SystemToolsButton { anchors.verticalCenter: parent.verticalCenter; settingsMenu: page.settingsMenu; text: page.tr("apps.open"); onClicked: page.run(["launch", modelData.id]) }
                            }
                        }
                    }
                }
                Divider {}
                Row2 {
                    title: page.tr("apps.install")
                    desc: page.tr("apps.installDesc")
                    Tools.SystemToolsButton { settingsMenu: page.settingsMenu; primary: true; text: page.tr("apps.choose"); onClicked: pickProc.running = true }
                }
            }
        }
    }

    // Resources
    Column {
        visible: page.ready
        width: parent.width; spacing: 10
        Heading { text: page.tr("resources.title") }
        Card {
            Column {
                width: parent.width
                // Changes only apply to a shut-down Windows: say so instead of greyed buttons that do nothing.
                Item {
                    visible: page.state !== "stopped" && page.state !== "not_setup"
                    width: parent.width; height: visible ? lockRow.height + 24 : 0
                    Rectangle { anchors.fill: parent; anchors.margins: 1; radius: 7; color: Qt.rgba(page.accent.r, page.accent.g, page.accent.b, 0.10) }
                    Row {
                        id: lockRow
                        x: 16; y: 12; width: parent.width - 32; spacing: 12
                        Text { anchors.verticalCenter: parent.verticalCenter; width: parent.width - (lockBtn.visible ? lockBtn.width + 12 : 0)
                               text: page.tr(page.state === "setting_up" ? "resources.lockedSetup" : (page.st.memory_pending ? "resources.pending" : "resources.nextStart"))
                               wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.textColor }
                        Tools.SystemToolsButton { id: lockBtn; anchors.verticalCenter: parent.verticalCenter; settingsMenu: page.settingsMenu
                            visible: page.ready && page.state !== "setting_up"; text: page.tr("btn.shutdown"); onClicked: page.run(["shutdown"]) }
                    }
                }
                Item {
                    id: perfRow
                    // Three steps worked out from this computer's memory (never more than half of it).
                    readonly property int hostGb: page.st.host_ram_gb || 8
                    readonly property var steps: [4, Math.max(4, Math.min(16, Math.floor(hostGb / 4))), Math.max(4, Math.min(32, Math.floor(hostGb / 2)))]
                    width: parent.width; height: perfCol.height + 28
                    Column {
                        id: perfCol
                        x: 16; y: 14; width: parent.width - 32; spacing: 3
                        Text { width: parent.width; text: page.tr("resources.perf"); font.pixelSize: UiI.UiScale.px(14); color: page.textColor; wrapMode: Text.WordWrap }
                        Text { width: parent.width; text: page.tr("resources.perfDesc"); font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor; wrapMode: Text.WordWrap }
                        Item { width: 1; height: 8 }
                        Tools.SegmentedTabs {
                            width: parent.width
                            settingsMenu: page.settingsMenu
                            enabled: page.ready
                            opacity: enabled ? 1 : 0.55
                            model: [0, 1, 2].map(function (i) { return page.tr("resources." + ["economy", "balanced", "power"][i]) + " · " + perfRow.steps[i] + " GB" })
                            currentIndex: perfRow.steps.indexOf(page.st.ram_gb || 4)
                            onActivated: (index) => page.run(["set", "ram_gb", String(perfRow.steps[index])])
                        }
                    }
                }
                Divider {}
                Row2 {
                    title: page.tr("resources.ram") + ": " + (page.st.ram_gb || 4) + " GB"
                    desc: page.tr("resources.hostRam").replace("%1", page.st.host_ram_gb || 0)
                    Row {
                        spacing: 8
                        Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: "−"; enabled: page.ready && (page.st.ram_gb || 4) > 4; onClicked: page.run(["set", "ram_gb", String((page.st.ram_gb || 4) - 1)]) }
                        Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: "+"; enabled: page.ready && (page.st.ram_gb || 4) < Math.floor((page.st.host_ram_gb || 8) * 0.75); onClicked: page.run(["set", "ram_gb", String((page.st.ram_gb || 4) + 1)]) }
                    }
                }
                Divider {}
                Text {
                    visible: page.actError !== ""
                    x: 16; width: parent.width - 32; height: visible ? implicitHeight + 12 : 0; wrapMode: Text.WordWrap
                    text: page.actError; font.pixelSize: UiI.UiScale.px(12); font.bold: true; color: "#e5484d"
                }
                Row2 {
                    // Windows gets every processor thread, up to 8, at each cold start (system.match_cpus).
                    title: page.tr("resources.cpus") + ": " + Math.max(2, Math.min(8, page.st.host_cpus || 4))
                    desc: page.tr("resources.cpusAuto")
                }
                Divider {}
                Row2 {
                    title: page.tr("resources.disk")
                    desc: (page.st.disk_used_gb || 0).toFixed(1) + " / " + (page.st.disk_gb || 0) + " GB · " + page.tr("resources.free").replace("%1", page.st.free_disk_gb || 0)
                }
            }
        }
    }

    // Shared folders (Save as ... in Windows programs lands here)
    Column {
        visible: page.ready
        width: parent.width; spacing: 10
        Heading { text: page.tr("folders.title") }
        Text { width: parent.width; text: page.tr("folders.desc"); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
        Card {
            Column {
                width: parent.width
                Repeater {
                    model: page.st.folders || []
                    delegate: Column {
                        required property var modelData
                        required property int index
                        width: parent.width
                        Divider { visible: index > 0 }
                        Item {
                            width: parent.width; height: 58
                            Column {
                                x: 16; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 200; spacing: 2
                                Text { width: parent.width; text: modelData.label; elide: Text.ElideRight; font.pixelSize: UiI.UiScale.px(14); color: page.textColor }
                                Text { width: parent.width; text: modelData.path; elide: Text.ElideMiddle; font.pixelSize: UiI.UiScale.px(11)
                                       color: modelData.custom === true ? page.accent : page.mutedColor; font.underline: modelData.custom === true && pathArea.containsMouse
                                       MouseArea { id: pathArea; anchors.fill: parent; enabled: modelData.custom === true; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                   onClicked: { page.replaceId = modelData.id; page.settingsMenu.fileDialogOpen = true; folderPick.open() } } }
                            }
                            Row {
                                anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; spacing: 12
                                Tools.SystemToolsButton { visible: modelData.custom === true; anchors.verticalCenter: parent.verticalCenter; settingsMenu: page.settingsMenu
                                                          text: page.tr("folders.remove"); onClicked: page.run(["folder-remove", modelData.id]) }
                                Toggle { anchors.verticalCenter: parent.verticalCenter; on: modelData.enabled
                                         onToggled: page.run(["folder", modelData.id, on ? "off" : "on"]) }
                            }
                        }
                    }
                }
                Divider {}
                Row2 {
                    title: page.tr("folders.add"); desc: page.tr("folders.addDesc")
                    Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: page.tr("folders.choose"); onClicked: { page.replaceId = ""; page.settingsMenu.fileDialogOpen = true; folderPick.open() } }
                }
            }
        }
    }

    // Access and network
    Column {
        visible: page.ready
        width: parent.width; spacing: 10
        Heading { text: page.tr("access.title") }
        Card {
            Column {
                width: parent.width
                Row2 {
                    title: page.tr("access.printers"); desc: page.tr("access.printersDesc")
                    Toggle { on: page.st.printers !== false; onToggled: page.run(["set", "printers", on ? "off" : "on"]) }
                }
                Divider {}
                Row2 {
                    title: page.tr("access.clipboard"); desc: page.tr("access.clipboardDesc")
                    Toggle { on: page.st.clipboard === true; onToggled: page.run(["set", "clipboard", on ? "off" : "on"]) }
                }
                Text {
                    visible: page.st.options_pending === true
                    text: page.tr("access.pendingReconnect")
                    color: page.mutedColor
                    font.pixelSize: UiI.UiScale.px(12)
                    wrapMode: Text.WordWrap
                    width: parent.width - 32
                    x: 16
                }
                Divider {}
                Row2 {
                    title: page.tr("access.devices"); desc: page.tr("access.devicesDesc")
                    Row {
                        spacing: 4
                        Repeater {
                            model: ["ask", "always", "never"]
                            Rectangle {
                                required property string modelData
                                readonly property bool chosen: (page.st.devices || "ask") === modelData
                                width: choiceText.implicitWidth + 24; height: 32; radius: 16
                                color: chosen ? Qt.rgba(page.accent.r, page.accent.g, page.accent.b, 0.22) : page.trackColor
                                Text {
                                    id: choiceText; anchors.centerIn: parent
                                    text: page.tr("access.devices_" + parent.modelData)
                                    font.pixelSize: UiI.UiScale.px(12); font.bold: parent.chosen
                                    color: parent.chosen ? page.accent : page.textColor
                                }
                                MouseArea {
                                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: if (!parent.chosen) page.run(["set", "devices", parent.modelData])
                                }
                            }
                        }
                    }
                }
                Divider {}
                Row2 {
                    title: page.tr("access.internet"); desc: page.tr("access.internetDesc")
                    Toggle { on: page.st.network !== "offline"; onToggled: page.run(["set", "network", on ? "offline" : "internet"]) }
                }
                Divider {}
                Row2 {
                    title: page.tr("access.lean"); desc: page.tr("access.leanDesc")
                    Toggle { on: page.st.lean !== false; onToggled: page.run(["set", "lean", on ? "off" : "on"]) }
                }
                Divider {}
                Row2 {
                    title: page.tr("access.autosave"); desc: page.tr("access.autosaveDesc")
                    Toggle { on: page.st.autosave !== false && page.st.keepRunning !== true; onToggled: page.run(["set", "autosave", on ? "off" : "on"]) }
                }
                Divider {}
                Row2 {
                    title: page.tr("access.keepRunning"); desc: page.tr("access.keepRunningDesc")
                    Toggle { on: page.st.keepRunning === true; onToggled: page.run(["set", "keeprunning", on ? "off" : "on"]) }
                }
                Divider {}
                Row2 {
                    title: page.tr("access.notepadSession"); desc: page.tr("access.notepadSessionDesc")
                    Toggle { on: page.st.notepad_session === true; onToggled: page.run(["set", "notepad_session", on ? "off" : "on"]) }
                }
            }
        }
        Text { width: parent.width; text: page.tr("licence"); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(11); color: page.mutedColor }
    }

    // Recent problems: what went wrong lately, with details to copy for a bug report
    Column {
        visible: page.ready || page.problems.length > 0
        width: parent.width; spacing: 10
        Heading { text: page.tr("problems.title") }
        Card {
            Text {
                visible: page.problems.length === 0
                x: 16; width: parent.width - 32; height: implicitHeight + 32; verticalAlignment: Text.AlignVCenter
                text: page.tr("problems.none"); font.pixelSize: UiI.UiScale.px(13); color: page.mutedColor; wrapMode: Text.WordWrap
            }
            Repeater {
                model: page.problems
                Column {
                    id: probItem
                    required property var modelData
                    required property int index
                    readonly property bool expanded: page.openProblem === index
                    width: parent.width
                    Divider { visible: probItem.index > 0 }
                    Item {
                        width: parent.width; height: Math.max(56, probText.height + 22)
                        Rectangle {
                            x: 16; anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4
                            color: probItem.modelData.kind === "app" ? page.mutedColor : "#e5534b"
                        }
                        Column {
                            id: probText
                            x: 36; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 36 - 60; spacing: 2
                            Text { width: parent.width; text: page.problemTitle(probItem.modelData); font.pixelSize: UiI.UiScale.px(14); color: page.textColor; wrapMode: Text.WordWrap }
                            Text { width: parent.width; text: page.problemTime(probItem.modelData) + (probItem.modelData.app ? "  ·  " + probItem.modelData.app : "")
                                   font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor; elide: Text.ElideRight }
                        }
                        Text {
                            visible: !!probItem.modelData.details
                            anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter
                            text: probItem.expanded ? "▴" : "▾"; font.pixelSize: UiI.UiScale.px(14); color: page.mutedColor
                        }
                        MouseArea {
                            anchors.fill: parent; enabled: !!probItem.modelData.details; cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: page.openProblem = probItem.expanded ? -1 : probItem.index
                        }
                    }
                    Item {
                        visible: probItem.expanded
                        width: parent.width; height: visible ? detailBox.height + 14 : 0
                        Rectangle {
                            id: detailBox
                            x: 36; width: parent.width - 52; height: detailText.height + 50; radius: 6
                            color: page.dark ? "#161616" : "#f1f1f1"; border.width: 1; border.color: page.lineColor
                            Text {
                                id: detailText; x: 10; y: 10; width: parent.width - 20
                                text: probItem.modelData.details || ""; wrapMode: Text.WrapAnywhere
                                font.family: "monospace"; font.pixelSize: UiI.UiScale.px(11); color: page.mutedColor
                            }
                            Tools.SystemToolsButton {
                                anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 6; height: 28
                                settingsMenu: page.settingsMenu; text: page.tr("problems.copy")
                                onClicked: { copyProc.command = ["wl-copy", page.problemTitle(probItem.modelData) + "\n" + probItem.modelData.time + "\n" + (probItem.modelData.details || "")]; copyProc.running = true }
                            }
                        }
                    }
                }
            }
            Divider { visible: page.problems.length > 0 }
            Item {
                visible: page.problems.length > 0
                width: parent.width; height: visible ? 52 : 0
                Tools.SystemToolsButton {
                    anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
                    settingsMenu: page.settingsMenu; text: page.tr("problems.clear"); onClicked: clearProblemsProc.running = true
                }
            }
        }
    }

    // Remove
    Column {
        visible: page.ready
        width: parent.width; spacing: 10
        Heading { text: page.tr("remove.title") }
        Card {
            Row2 {
                title: page.confirmRemove ? page.tr("remove.confirm") : page.tr("remove.label")
                desc: page.tr("remove.desc")
                Row {
                    spacing: 8
                    Tools.SystemToolsButton { visible: page.confirmRemove; settingsMenu: page.settingsMenu; text: page.tr("btn.cancel"); onClicked: page.confirmRemove = false }
                    Tools.SystemToolsButton { settingsMenu: page.settingsMenu; destructive: true; text: page.tr("remove.button")
                        onClicked: { if (page.confirmRemove) { page.confirmRemove = false; page.run(["reset"]) } else page.confirmRemove = true } }
                }
            }
        }
    }

    Dialogs.FolderDialog {
        id: folderPick
        title: page.tr("folders.choose")
        onAccepted: {
            page.settingsMenu.fileDialogOpen = false
            var path = decodeURIComponent(selectedFolder.toString().replace(/^file:\/\//, ""))
            if (page.replaceId !== "") {
                actProc.command = ["sh", "-c", "windoesnot-winmode folder-remove \"$1\"; windoesnot-winmode folder-add \"$2\"", "sh", page.replaceId, path]
                actProc.running = true
            } else page.run(["folder-add", path])
        }
        onRejected: page.settingsMenu.fileDialogOpen = false
    }
}
