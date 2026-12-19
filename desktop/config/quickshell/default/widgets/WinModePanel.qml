import QtQuick
import QtQuick.Effects
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Taskbar popup for the Windows mode: state, start/pause, the Windows programs as tiles, quick actions.
// Talks only to `windoesnot-winmode` (see desktop/bin/windoesnot-winmode for the JSON contract).
Item {
    id: panel
    width: 340
    height: 510

    property color accentColor: "#FE6F2D"
    property int borderRadius: 12
    property bool windowVisible: false
    property bool darkMode: true
    property string uiLanguage: "de"
    signal openSettings()
    signal closeRequested()

    property var st: ({ state: "not_setup" })
    property var apps: []
    property bool showAllApps: false
    property var menuApp: null
    property real menuX: 0
    property real menuY: 0
    readonly property var visibleApps: {
        var result = apps.filter(function(a) { return a.visible })
        result.sort(function(a, b) {
            if (a.pinned !== b.pinned) return a.pinned ? -1 : 1
            if (a.pinned && b.pinned) return a.pin_order - b.pin_order
            if (a.launches !== b.launches) return b.launches - a.launches
            return a.name.localeCompare(b.name, uiLanguage)
        })
        return result
    }
    readonly property var shownApps: showAllApps ? visibleApps : visibleApps.slice(0, 6)
    readonly property string state: st.state || "not_setup"
    readonly property bool ready: state !== "not_setup" && state !== "setting_up"
    readonly property bool docsShared: {
        var f = st.folders || []
        for (var i = 0; i < f.length; i++) if (f[i].id === "documents") return f[i].enabled === true
        return false
    }
    readonly property bool busyState: state === "setting_up" || state === "starting"

    readonly property color textColor: darkMode ? "#ffffff" : "#000000"
    readonly property color subColor: darkMode ? "#999999" : "#666666"
    readonly property color trackColor: darkMode ? "#2a2a2a" : "#d0d0d0"
    readonly property color tileColor: darkMode ? "#2b2b2b" : "#e6e6e6"
    readonly property color tileHover: darkMode ? "#383838" : "#d8d8d8"

    function tr(key) { return Lang.get("winmode." + key, uiLanguage) }
    function stateColor(s) {
        if (s === "running") return "#3fb950"
        if (s === "paused") return "#f5a524"
        if (s === "saved") return "#4d8fe6"
        if (s === "error") return "#e5484d"
        if (s === "setting_up" || s === "starting") return accentColor
        return subColor
    }
    function refresh() { if (!statusProc.running) statusProc.running = true }
    function run(args) { actProc.command = ["windoesnot-winmode"].concat(args); actProc.running = true }

    onWindowVisibleChanged: if (windowVisible) { refresh(); appsProc.running = true } else { menuApp = null; showAllApps = false }
    Component.onCompleted: { refresh(); appsProc.running = true }
    onReadyChanged: appsProc.running = true

    Timer { interval: panel.busyState ? 1000 : 3000; running: panel.windowVisible; repeat: true; onTriggered: panel.refresh() }
    Process {
        id: statusProc
        command: ["windoesnot-winmode", "status"]
        stdout: StdioCollector { id: statusOut }
        onExited: { try { panel.st = JSON.parse(statusOut.text) } catch (e) {} }
    }
    Process {
        id: appsProc
        command: ["windoesnot-winmode", "apps"]
        stdout: StdioCollector { id: appsOut }
        onExited: {
            try { panel.apps = JSON.parse(appsOut.text).apps || [] } catch (e) {}
        }
    }
    Process { id: actProc; onExited: { panel.refresh(); appsProc.running = true } }

    Rectangle {
        anchors.fill: parent
        // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
        UiI.BackdropContrast { id: bdWinMode; title: "quickshell-winmode"; active: windowVisible; darkMode: panel.darkMode; baseAlpha: panel.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
        color: darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdWinMode.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdWinMode.alpha)
        border.color: darkMode ? "#3a3a3f" : "#c0c0c0"
        border.width: 1
        topLeftRadius: borderRadius
        topRightRadius: borderRadius
        bottomLeftRadius: 0
        bottomRightRadius: 0
    }

    component Mini: Rectangle {
        id: mini
        property bool on: false
        signal toggled()
        width: 40; height: 22; radius: 11
        color: on ? panel.accentColor : (panel.darkMode ? "#4a4a4a" : "#b8b8b8")
        Behavior on color { ColorAnimation { duration: 120 } }
        Rectangle { width: 16; height: 16; radius: 8; color: panel.darkMode ? "#ffffff" : "#1a1a1a"; x: mini.on ? mini.width - width - 3 : 3; anchors.verticalCenter: parent.verticalCenter
                    Behavior on x { NumberAnimation { duration: 120 } } }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: mini.toggled() }
    }

    // Round icon button with a tooltip (Benni: icons like play/pause, no long text buttons).
    component IconBtn: Rectangle {
        id: ib
        property string icon: ""
        property string tip: ""
        property bool primary: false
        signal clicked()
        width: 36; height: 36; radius: 18
        color: primary ? panel.accentColor : (ibMouse.containsMouse ? panel.tileHover : panel.tileColor)
        Image {
            anchors.centerIn: parent; width: 18; height: 18; sourceSize.width: 36; sourceSize.height: 36
            source: Qt.resolvedUrl("../img/Win11-dark/" + ib.icon); fillMode: Image.PreserveAspectFit
            layer.enabled: true
            layer.effect: MultiEffect { colorization: 1.0; colorizationColor: ib.primary ? "#ffffff" : panel.textColor }
        }
        MouseArea { id: ibMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ib.clicked() }
        Rectangle {
            visible: ibMouse.containsMouse && ib.tip !== ""
            anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.top; anchors.bottomMargin: 6
            width: tipText.width + 16; height: tipText.height + 8; radius: 6; z: 10
            color: panel.darkMode ? "#2b2b2b" : "#ffffff"; border.width: 1; border.color: panel.darkMode ? "#444" : "#ccc"
            Text { id: tipText; anchors.centerIn: parent; text: ib.tip; font.pixelSize: UiI.UiScale.px(11); color: panel.textColor }
        }
    }

    component Chip: Rectangle {
        id: chip
        property string label: ""
        property bool primary: false
        signal clicked()
        height: 32; width: chipText.width + 28; radius: 8
        color: primary ? panel.accentColor : (chipMouse.containsMouse ? panel.tileHover : panel.tileColor)
        opacity: enabled ? 1 : 0.45
        Text { id: chipText; anchors.centerIn: parent; text: chip.label; font.pixelSize: UiI.UiScale.px(12); font.bold: chip.primary
               color: chip.primary ? "#ffffff" : panel.textColor }
        MouseArea { id: chipMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: chip.clicked() }
    }

    Item {
        anchors.fill: parent
        anchors.margins: 15

        // Header: badge, name, state
        Row {
            id: header
            width: parent.width
            spacing: 12
            Rectangle {
                width: 44; height: 44; radius: 12
                color: Qt.rgba(panel.stateColor(panel.state).r, panel.stateColor(panel.state).g, panel.stateColor(panel.state).b, 0.18)
                Image {
                    anchors.centerIn: parent; width: 24; height: 24; sourceSize.width: 48; sourceSize.height: 48
                    source: Qt.resolvedUrl("../img/windows-mode-symbolic.svg"); fillMode: Image.PreserveAspectFit
                    layer.enabled: !panel.darkMode
                    layer.effect: MultiEffect { colorization: 1.0; colorizationColor: "#333333" }
                }
                Rectangle { width: 12; height: 12; radius: 6; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: -2
                            color: panel.stateColor(panel.state); border.width: 2; border.color: panel.darkMode ? "#202020" : "#f2f2f2" }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 56
                spacing: 2
                Text { text: panel.tr("title"); font.pixelSize: UiI.UiScale.px(16); font.weight: Font.DemiBold; color: panel.textColor }
                Text {
                    width: parent.width; elide: Text.ElideRight
                    text: panel.tr("state." + panel.state) + (panel.st.version_label ? "  ·  " + panel.st.version_label : "")
                    font.pixelSize: UiI.UiScale.px(12); color: panel.stateColor(panel.state)
                }
            }
        }

        // Body
        Item {
            id: body
            anchors.top: header.bottom; anchors.topMargin: 14
            anchors.bottom: footer.top; anchors.bottomMargin: 10
            width: parent.width

            // not set up: invitation
            Column {
                visible: panel.state === "not_setup"
                anchors.centerIn: parent
                width: parent.width - 20; spacing: 14
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       text: panel.tr("hint.not_setup"); font.pixelSize: UiI.UiScale.px(13); color: panel.subColor }
                Chip { anchors.horizontalCenter: parent.horizontalCenter; primary: true; label: panel.tr("panel.setup"); onClicked: panel.openSettings() }
            }

            // setting up: progress
            Column {
                visible: panel.state === "setting_up"
                anchors.centerIn: parent
                width: parent.width - 20; spacing: 10
                Rectangle {
                    width: parent.width; height: 8; radius: 4; color: panel.trackColor
                    Rectangle { width: parent.width * ((panel.st.setup ? panel.st.setup.percent : 0) / 100); height: parent.height; radius: 4; color: panel.accentColor
                                Behavior on width { NumberAnimation { duration: 400 } } }
                }
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter
                       text: panel.st.setup ? panel.tr("phase." + panel.st.setup.phase) + " · " + Math.round(panel.st.setup.percent) + " %" : ""
                       font.pixelSize: UiI.UiScale.px(13); color: panel.textColor }
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       text: panel.tr("hint.setting_up"); font.pixelSize: UiI.UiScale.px(12); color: panel.subColor }
            }

            // ready: programs
            Column {
                visible: panel.ready
                anchors.fill: parent
                spacing: 8
                Text { text: panel.tr("panel.programs"); font.pixelSize: UiI.UiScale.px(13); font.bold: true; color: panel.subColor }
                Text { visible: panel.visibleApps.length === 0; width: parent.width; wrapMode: Text.WordWrap; text: panel.tr("panel.noApps"); font.pixelSize: UiI.UiScale.px(12); color: panel.subColor }
                Flickable {
                    visible: panel.visibleApps.length > 0
                    width: parent.width; height: parent.height - 26 - (allAppsLink.visible ? 28 : 0)
                    contentWidth: width; contentHeight: grid.height
                    clip: true; boundsBehavior: Flickable.StopAtBounds
                    Grid {
                        id: grid
                        columns: 3; spacing: 8
                        readonly property real cell: (parent.width - spacing * (columns - 1)) / columns
                        Repeater {
                            model: panel.shownApps
                            delegate: Rectangle {
                                id: tile
                                required property var modelData
                                width: grid.cell; height: 74; radius: 10
                                color: tileMouse.containsMouse ? panel.tileHover : panel.tileColor
                                Behavior on color { ColorAnimation { duration: 120 } }
                                Column {
                                    anchors.centerIn: parent; width: parent.width - 12; spacing: 6
                                    Rectangle {
                                        anchors.horizontalCenter: parent.horizontalCenter; width: 36; height: 36; radius: 9
                                        clip: true
                                        color: Qt.rgba(panel.accentColor.r, panel.accentColor.g, panel.accentColor.b, 0.2)
                                        Image { id: appIcon; anchors.fill: parent; source: modelData.icon ? "file://" + modelData.icon : ""; fillMode: Image.PreserveAspectFit; sourceSize.width: 72; sourceSize.height: 72 }
                                        Text { visible: appIcon.status !== Image.Ready; anchors.centerIn: parent; text: modelData.name.charAt(0).toUpperCase(); font.pixelSize: UiI.UiScale.px(17); font.bold: true; color: panel.accentColor }
                                    }
                                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; text: modelData.name; font.pixelSize: UiI.UiScale.px(11); color: panel.textColor }
                                }
                                Text { visible: modelData.pinned; anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 5; text: "📌"; font.pixelSize: UiI.UiScale.px(11); color: panel.accentColor }
                                MouseArea {
                                    id: tileMouse; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton; cursorShape: Qt.PointingHandCursor
                                    onClicked: function(mouse) {
                                        if (mouse.button === Qt.RightButton) {
                                            var point = tile.mapToItem(body, 0, 0)
                                            panel.menuX = Math.min(point.x, body.width - 150)
                                            panel.menuY = Math.min(point.y + tile.height, body.height - 78)
                                            panel.menuApp = modelData
                                        } else { panel.menuApp = null; panel.run(["launch", modelData.id]); panel.closeRequested() }
                                    }
                                }
                            }
                        }
                    }
                }
                Text {
                    id: allAppsLink
                    visible: panel.visibleApps.length > 6
                    text: panel.tr(panel.showAllApps ? "panel.fewerApps" : "panel.allApps")
                    font.pixelSize: UiI.UiScale.px(12); color: panel.accentColor
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { panel.showAllApps = !panel.showAllApps; panel.menuApp = null } }
                }
            }
            Rectangle {
                visible: panel.menuApp !== null && panel.ready
                x: panel.menuX; y: panel.menuY; z: 10
                width: 150; height: 76; radius: 9
                color: panel.darkMode ? "#383838" : "#ffffff"
                border.color: panel.darkMode ? "#555555" : "#bcbcbc"
                Column {
                    anchors.fill: parent; anchors.margins: 4
                    Repeater {
                        model: [panel.menuApp && panel.menuApp.pinned ? panel.tr("panel.unpin") : panel.tr("panel.pin"), panel.tr("panel.hide")]
                        delegate: Rectangle {
                            required property string modelData
                            required property int index
                            width: 142; height: 34; radius: 6
                            color: menuMouse.containsMouse ? panel.tileHover : "transparent"
                            Text { anchors.verticalCenter: parent.verticalCenter; anchors.left: parent.left; anchors.leftMargin: 8; text: modelData; font.pixelSize: UiI.UiScale.px(12); color: panel.textColor }
                            MouseArea {
                                id: menuMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (panel.menuApp) panel.run(index === 0 ? ["app-pinned", panel.menuApp.id, panel.menuApp.pinned ? "off" : "on"] : ["app-visible", panel.menuApp.id, "off"])
                                    panel.menuApp = null
                                }
                            }
                        }
                    }
                }
            }
        }

        // Footer: quick actions
        Column {
            id: footer
            anchors.bottom: parent.bottom
            width: parent.width
            spacing: 8
            Rectangle { visible: panel.ready; width: parent.width; height: 1; color: panel.darkMode ? "#3a3a3a" : "#cfcfcf" }
            // What Windows apps can reach (applies straight away)
            Column {
                visible: panel.ready
                width: parent.width
                spacing: 4
                Text { text: panel.tr("panel.reach"); font.pixelSize: UiI.UiScale.px(12); font.bold: true; color: panel.textColor }
                Item {
                    width: parent.width; height: 26
                    Text { anchors.verticalCenter: parent.verticalCenter; text: panel.tr("panel.reachDocs"); font.pixelSize: UiI.UiScale.px(12); color: panel.textColor }
                    Mini { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; on: panel.docsShared
                           onToggled: panel.run(["folder", "documents", on ? "off" : "on"]) }
                }
                Item {
                    width: parent.width; height: 26
                    Text { anchors.verticalCenter: parent.verticalCenter; text: panel.tr("access.printers"); font.pixelSize: UiI.UiScale.px(12); color: panel.textColor }
                    Mini { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; on: panel.st.printers === true
                           onToggled: panel.run(["set", "printers", on ? "off" : "on"]) }
                }
                Item {
                    width: parent.width; height: 26
                    Text { anchors.verticalCenter: parent.verticalCenter; text: panel.tr("access.clipboard"); font.pixelSize: UiI.UiScale.px(12); color: panel.textColor }
                    Mini { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; on: panel.st.clipboard === true
                           onToggled: panel.run(["set", "clipboard", on ? "off" : "on"]) }
                }
                Text { width: parent.width; wrapMode: Text.WordWrap; text: panel.tr("panel.reachNote"); font.pixelSize: UiI.UiScale.px(10); color: panel.subColor }
            }
            Row {
                visible: panel.ready
                width: parent.width
                Text { text: panel.tr("panel.windows").replace("%1", panel.st.open_windows || 0); font.pixelSize: UiI.UiScale.px(11); color: panel.subColor; anchors.verticalCenter: parent.verticalCenter }
            }
            Row {
                spacing: 8
                IconBtn { visible: panel.state === "stopped" || panel.state === "paused" || panel.state === "saved"; primary: true
                          icon: "actions/symbolic/media-playback-start-symbolic.svg"
                          tip: panel.state === "paused" ? panel.tr("btn.resume") : panel.tr("btn.start"); onClicked: panel.run(["start"]) }
                IconBtn { visible: panel.state === "running"; icon: "actions/symbolic/media-playback-pause-symbolic.svg"
                          tip: panel.tr("btn.pause"); onClicked: panel.run(["pause"]) }
                IconBtn { visible: panel.state === "running" || panel.state === "paused"; icon: "actions/symbolic/document-save-symbolic.svg"
                          tip: panel.tr("btn.save"); onClicked: panel.run(["save"]) }
                IconBtn { visible: panel.ready && panel.state !== "stopped"; icon: "actions/symbolic/system-shutdown-symbolic.svg"
                          tip: panel.tr("btn.shutdown"); onClicked: panel.run(["shutdown"]) }
                IconBtn { icon: "emblems/symbolic/emblem-system-symbolic.svg"; tip: panel.tr("panel.settings"); onClicked: panel.openSettings() }
            }
        }
    }
}
