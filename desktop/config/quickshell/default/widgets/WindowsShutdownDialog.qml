import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// The question before Windows (or WinDoesNot with Windows apps open) shuts
// down, restarts or signs out while an app may hold unsaved work. The Windows
// mode agent asks it through windoesnot-system-dialogs (D-Bus
// org.windoesnot.SystemDialogs), which hands it here over qs ipc and waits for
// the answer: keep (save Windows to disk, every window as it is), discard
// (shut down / restart / close the apps without saving) or back (nothing
// happens). Without an answer the service keeps the work after 60 s; the
// dialog counts down with it and closes.
Scope {
    id: root
    property var settingsMenu: null
    property string requestId: ""
    // windows-shutdown, windows-restart (Windows mode panel), or shutdown,
    // restart, signout (WinDoesNot itself ends the session).
    property string action: ""
    property var docs: []
    property int secondsLeft: 60
    readonly property bool open: requestId !== ""
    readonly property bool leaving: action.indexOf("windows-") !== 0
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property string language: settingsMenu ? settingsMenu.uiLanguage : Lang.getCurrent()
    readonly property color accent: settingsMenu ? settingsMenu.accentColor : "#fe6f2d"
    readonly property color foreground: dark ? "#eeeeee" : "#222222"
    readonly property color muted: dark ? "#aaaaaa" : "#666666"

    function tr(key) { return Lang.get(key, root.language) }

    function ask(id, action, payload) {
        // Only one question at a time: an older one still open keeps its work.
        if (root.open && root.requestId !== id) answer("keep")
        var list = []
        try { list = JSON.parse(payload || "[]") } catch (e) { list = [] }
        root.docs = Array.isArray(list) ? list : []
        root.action = action || "windows-shutdown"
        root.secondsLeft = 60
        root.requestId = id
        countdown.restart()
    }

    function answer(choice) {
        if (!root.open) return
        reply.command = ["windoesnot-system-dialogs", "answer", root.requestId, choice]
        reply.startDetached()
        root.requestId = ""
        countdown.stop()
    }

    Process { id: reply }
    Timer {
        id: countdown
        interval: 1000; repeat: true
        onTriggered: {
            root.secondsLeft -= 1
            // The service answers keep by itself at 60 s; the dialog only closes.
            if (root.secondsLeft <= 0) { countdown.stop(); root.requestId = "" }
        }
    }

    PanelWindow {
        visible: root.open
        screen: root.settingsMenu ? root.settingsMenu.screen : null
        implicitWidth: 480
        implicitHeight: card.implicitHeight
        color: "transparent"
        exclusiveZone: 0
        WlrLayershell.namespace: "windoesnot-windows-shutdown"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: root.open ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

        Rectangle {
            id: card
            anchors.fill: parent
            implicitHeight: content.implicitHeight + 40
            color: root.dark ? "#222222" : "#f6f6f6"
            radius: root.settingsMenu ? root.settingsMenu.borderRadius : 10
            border.color: root.dark ? "#444444" : "#cccccc"
            border.width: 1
            focus: root.open
            Keys.onEscapePressed: (event) => { root.answer("back"); event.accepted = true }
            Keys.onReturnPressed: (event) => { root.answer("keep"); event.accepted = true }
            Keys.onEnterPressed: (event) => { root.answer("keep"); event.accepted = true }

            Column {
                id: content
                x: 20; y: 20; width: parent.width - 40
                spacing: 14

                Row {
                    spacing: 12
                    Image {
                        width: 28; height: 28
                        source: Quickshell.iconPath("windoesnot-windows-app", true)
                        sourceSize.width: 56; sourceSize.height: 56
                        fillMode: Image.PreserveAspectFit
                        visible: status === Image.Ready
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: root.tr(root.action === "windows-restart" ? "winclose.titleRestart"
                            : root.leaving ? "winclose.titleLeave" : "winclose.titleShutdown")
                        color: root.foreground; font.pixelSize: UiI.UiScale.px(18); font.bold: true
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                Text {
                    width: parent.width
                    text: root.tr("winclose.text")
                    color: root.foreground; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(13)
                }

                // The apps and their documents; a long list scrolls.
                Rectangle {
                    width: parent.width
                    height: Math.min(list.contentHeight, 200) + 12
                    radius: 6
                    color: root.dark ? "#1a1a1a" : "#ffffff"
                    border.color: root.dark ? "#3a3a3a" : "#dddddd"
                    ListView {
                        id: list
                        x: 12; y: 6; width: parent.width - 24; height: parent.height - 12
                        clip: true
                        interactive: contentHeight > height
                        model: root.docs
                        delegate: Item {
                            required property var modelData
                            width: list.width
                            height: 34
                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - stateLabel.width - 12
                                Text {
                                    width: parent.width
                                    text: modelData.app || ""
                                    color: root.foreground; font.pixelSize: UiI.UiScale.px(13); font.bold: true
                                    elide: Text.ElideRight
                                }
                                Text {
                                    width: parent.width
                                    visible: text.length > 0 && text !== modelData.app
                                    text: modelData.document || ""
                                    color: root.muted; font.pixelSize: UiI.UiScale.px(12)
                                    elide: Text.ElideMiddle; textFormat: Text.PlainText
                                }
                            }
                            Text {
                                id: stateLabel
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                visible: modelData.unsaved !== false
                                text: root.tr(modelData.unsaved === true ? "winclose.unsaved" : "winclose.unknown")
                                color: modelData.unsaved === true ? "#e66c59" : root.muted
                                font.pixelSize: UiI.UiScale.px(12)
                            }
                        }
                    }
                }

                Text {
                    width: parent.width
                    text: root.tr(root.leaving ? "winclose.keepHintLeave" : "winclose.keepHintWindows")
                    color: root.muted; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12)
                }

                // Keep is the safe choice and the default (Enter, and the
                // answer when nobody answers); discard is the only one that
                // can lose work, so it stands apart in red.
                Column {
                    width: parent.width
                    spacing: 8
                    Rectangle {
                        width: parent.width; height: 36; radius: 6
                        color: root.accent
                        Text {
                            anchors.centerIn: parent
                            text: root.tr(root.leaving ? "winclose.keepLeave" : "winclose.keepWindows")
                            color: "#ffffff"; font.pixelSize: UiI.UiScale.px(13)
                        }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.answer("keep") }
                    }
                    Row {
                        width: parent.width
                        spacing: 8
                        Rectangle {
                            width: (parent.width - 8) / 2; height: 36; radius: 6
                            color: root.dark ? "#303030" : "#e6e6e6"
                            Text {
                                anchors.centerIn: parent
                                text: root.tr("winclose.back")
                                color: root.foreground; font.pixelSize: UiI.UiScale.px(13)
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.answer("back") }
                        }
                        Rectangle {
                            width: (parent.width - 8) / 2; height: 36; radius: 6
                            color: "transparent"
                            border.color: "#e66c59"; border.width: 1
                            Text {
                                anchors.centerIn: parent
                                width: parent.width - 16
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                                text: root.tr(root.action === "windows-restart" ? "winclose.discardRestart"
                                    : root.leaving ? "winclose.discardLeave" : "winclose.discardShutdown")
                                color: "#e66c59"; font.pixelSize: UiI.UiScale.px(13)
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.answer("discard") }
                        }
                    }
                }

                Text {
                    width: parent.width
                    visible: root.leaving
                    text: root.tr("winclose.countdown").replace("%1", String(root.secondsLeft))
                    color: root.muted; font.pixelSize: UiI.UiScale.px(12)
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
    }
}
