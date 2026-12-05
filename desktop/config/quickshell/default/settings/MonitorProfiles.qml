import "../i18n/Lang.js" as Lang
import QtQuick
import QtQuick.Controls
import Quickshell.Io
import "../i18n" as UiI

// Settings > Monitors > Profiles: the saved desktop layouts (one per set of connected monitors).
// Everything goes through display_profiles.py, the same code the layout watcher uses.
Column {
    id: root
    spacing: 10

    property var settingsMenu
    property string lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    property bool dark: settingsMenu ? settingsMenu.darkMode : true
    property string accent: settingsMenu ? settingsMenu.accentColor : "#FE6F2D"

    property var profiles: []
    property bool loaded: false
    property bool busy: false
    property string renamingId: ""
    property string renameText: ""
    property string deleteId: ""
    property string newName: ""
    property string errorText: ""

    function tr(key) { return Lang.get(key, lang) }

    // Runs `display_profiles.py ARGS...` without a shell parsing the arguments (names may contain anything).
    function run(args) {
        if (busy) return
        busy = true
        errorText = ""
        worker.command = ["windoesnot-bounded", "40", "bash", "-c",
            "exec python3 \"$HOME/.config/hypr/lua/bin/display_profiles.py\" \"$@\"", "profiles"].concat(args)
        worker.running = true
    }
    function load() { run(["list"]) }

    function startRename(profile) {
        renamingId = profile.id
        renameText = profile.name
        deleteId = ""
    }
    function saveRename() {
        var name = renameText.trim()
        if (name === "" || renamingId === "") return
        var id = renamingId
        renamingId = ""
        run(["rename", id, name])
    }
    function askDelete(profile) {
        if (profile.active) { errorText = tr("monitors.profileDeleteActive"); return }
        if (deleteId === profile.id) { deleteId = ""; run(["delete", profile.id]); return }
        deleteId = profile.id
        deleteReset.restart()
    }
    function saveNew() {
        var name = newName.trim()
        if (name === "" || busy) return
        newName = ""
        run(["create", name])
    }

    Component.onCompleted: load()

    Process {
        id: worker
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                root.busy = false
                var reply = null
                try {
                    var lines = this.text.trim().split("\n")
                    reply = JSON.parse(lines[lines.length - 1])
                } catch (e) { reply = null }
                if (reply && reply.ok) {
                    if (reply.profiles !== undefined) { root.profiles = reply.profiles; root.loaded = true }
                    else root.load()
                } else {
                    root.errorText = root.tr("monitors.profileFailed").replace("%1", reply && reply.error ? reply.error : "?")
                }
            }
        }
        onExited: function(code) { root.busy = false }
    }

    Timer { id: deleteReset; interval: 4000; onTriggered: root.deleteId = "" }

    component SmallButton: Rectangle {
        id: button
        property string label: ""
        property bool primary: false
        property bool danger: false
        property bool enabledButton: true
        signal clicked()
        width: buttonText.implicitWidth + 24
        height: 30
        radius: 6
        opacity: enabledButton ? 1 : 0.4
        color: primary ? (hover.containsMouse && enabledButton ? Qt.darker(root.accent, 1.15) : root.accent)
             : danger ? (hover.containsMouse && enabledButton ? "#a83232" : "#c0392b")
             : (hover.containsMouse && enabledButton ? (root.dark ? "#383838" : "#dcdcdc") : (root.dark ? "#2a2a2a" : "#e8e8e8"))
        border.width: primary || danger ? 0 : 1
        border.color: root.dark ? "#444444" : "#cccccc"
        Text {
            id: buttonText
            anchors.centerIn: parent
            text: button.label
            color: button.primary || button.danger ? "#ffffff" : (root.dark ? "#cccccc" : "#444444")
            font.pixelSize: UiI.UiScale.px(12)
            font.bold: button.primary || button.danger
        }
        MouseArea {
            id: hover
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: button.enabledButton ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: if (button.enabledButton) button.clicked()
        }
    }

    component Badge: Rectangle {
        property string label: ""
        property bool filled: false
        width: badgeText.implicitWidth + 16
        height: 20
        radius: 10
        color: filled ? root.accent : "transparent"
        border.width: filled ? 0 : 1
        border.color: root.dark ? "#555555" : "#b5b5b5"
        Text {
            id: badgeText
            anchors.centerIn: parent
            text: parent.label
            color: parent.filled ? "#ffffff" : (root.dark ? "#aaaaaa" : "#666666")
            font.pixelSize: UiI.UiScale.px(11)
        }
    }

    Text {
        width: parent.width
        wrapMode: Text.WordWrap
        text: root.tr("monitors.profilesHint")
        color: root.dark ? "#888888" : "#6e6e6e"
        font.pixelSize: UiI.UiScale.px(11)
    }

    Text {
        visible: root.loaded && root.profiles.length === 0
        text: root.tr("monitors.profilesNone")
        color: root.dark ? "#cccccc" : "#444444"
        font.pixelSize: UiI.UiScale.px(12)
    }

    Repeater {
        model: root.profiles

        delegate: Rectangle {
            id: card
            property var profile: modelData
            property bool renaming: root.renamingId === profile.id
            width: root.width
            height: cardColumn.implicitHeight + 24
            radius: 8
            color: root.dark ? "#1f1f1f" : "#f0f0f0"
            border.width: profile.active ? 2 : 1
            border.color: profile.active ? root.accent : (root.dark ? "#333333" : "#cccccc")

            Column {
                id: cardColumn
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
                spacing: 8

                Row {
                    spacing: 8
                    height: 28
                    Text {
                        visible: !card.renaming
                        anchors.verticalCenter: parent.verticalCenter
                        text: card.profile.name
                        color: root.dark ? "#ffffff" : "#1a1a1a"
                        font.pixelSize: UiI.UiScale.px(14)
                        font.bold: true
                        elide: Text.ElideRight
                        width: Math.min(implicitWidth, cardColumn.width - 200)
                    }
                    TextField {
                        visible: card.renaming
                        width: 260; height: 28; maximumLength: 80; selectByMouse: true
                        text: root.renameText
                        onTextEdited: root.renameText = text
                        onAccepted: root.saveRename()
                        onVisibleChanged: if (visible) forceActiveFocus()
                        color: root.dark ? "#ffffff" : "#1a1a1a"
                        font.pixelSize: UiI.UiScale.px(13)
                        background: Rectangle {
                            radius: 6
                            color: root.dark ? "#2a2a2a" : "#ffffff"
                            border.width: 1
                            border.color: parent.activeFocus ? root.accent : (root.dark ? "#3a3a3a" : "#d0d0d0")
                        }
                    }
                    Badge { visible: card.profile.active; anchors.verticalCenter: parent.verticalCenter; label: root.tr("monitors.profileActive"); filled: true }
                    Badge { visible: !card.profile.active && card.profile.connected; anchors.verticalCenter: parent.verticalCenter; label: root.tr("monitors.profileConnected") }
                    Badge { visible: !card.profile.connected; anchors.verticalCenter: parent.verticalCenter; label: root.tr("monitors.profileAway") }
                }

                Text {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: root.tr("monitors.profileInfo").replace("%1", card.profile.monitors.join(", ")).replace("%2", card.profile.primary || "–")
                    color: root.dark ? "#999999" : "#666666"
                    font.pixelSize: UiI.UiScale.px(12)
                }

                Row {
                    spacing: 8
                    SmallButton {
                        visible: !card.renaming
                        label: root.tr("monitors.profileApply")
                        primary: true
                        enabledButton: !card.profile.active && card.profile.connected && !root.busy
                        onClicked: root.run(["apply", card.profile.id])
                    }
                    SmallButton {
                        visible: !card.renaming
                        label: root.tr("monitors.profileRename")
                        onClicked: root.startRename(card.profile)
                    }
                    SmallButton {
                        visible: !card.renaming
                        label: root.deleteId === card.profile.id ? root.tr("monitors.profileDeleteSure") : root.tr("monitors.profileDelete")
                        danger: root.deleteId === card.profile.id
                        enabledButton: !card.profile.active && !root.busy
                        onClicked: root.askDelete(card.profile)
                    }
                    SmallButton {
                        visible: card.renaming
                        label: root.tr("monitors.profileSave")
                        primary: true
                        enabledButton: root.renameText.trim() !== ""
                        onClicked: root.saveRename()
                    }
                    SmallButton {
                        visible: card.renaming
                        label: root.tr("monitors.profileCancel")
                        onClicked: root.renamingId = ""
                    }
                }
            }
        }
    }

    Text {
        visible: root.profiles.length > 0
        width: parent.width
        wrapMode: Text.WordWrap
        text: root.tr("monitors.profileApplyNote")
        color: root.dark ? "#888888" : "#6e6e6e"
        font.pixelSize: UiI.UiScale.px(11)
    }

    // Save what is on screen right now as a profile of its own.
    Text {
        topPadding: 8
        text: root.tr("monitors.profileNewTitle")
        color: root.dark ? "#ffffff" : "#1a1a1a"
        font.pixelSize: UiI.UiScale.px(13)
        font.bold: true
    }
    Row {
        spacing: 8
        TextField {
            width: 260; height: 36; maximumLength: 80; selectByMouse: true
            placeholderText: root.tr("monitors.profileNewName")
            text: root.newName
            onTextEdited: root.newName = text
            onAccepted: root.saveNew()
            color: root.dark ? "#ffffff" : "#1a1a1a"
            font.pixelSize: UiI.UiScale.px(13)
            background: Rectangle {
                radius: 6
                color: root.dark ? "#2a2a2a" : "#f0f0f0"
                border.width: 1
                border.color: parent.activeFocus ? root.accent : (root.dark ? "#3a3a3a" : "#d0d0d0")
            }
        }
        SmallButton {
            height: 36
            label: root.tr("monitors.profileSave")
            primary: true
            enabledButton: root.newName.trim() !== "" && !root.busy
            onClicked: root.saveNew()
        }
    }
    Text {
        width: parent.width
        wrapMode: Text.WordWrap
        text: root.tr("monitors.profileNewHint")
        color: root.dark ? "#888888" : "#6e6e6e"
        font.pixelSize: UiI.UiScale.px(11)
    }

    Text {
        visible: root.errorText !== ""
        width: parent.width
        wrapMode: Text.WordWrap
        text: root.errorText
        color: "#e05555"
        font.pixelSize: UiI.UiScale.px(12)
    }
}
