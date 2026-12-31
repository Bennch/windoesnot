import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "i18n/Lang.js" as Lang

// Small on-screen display for hardware keys that have none of their own (keyboard backlight, touchpad on/off).
// Triggered by `windoesnot-fnkey`: qs ipc call windoesnot-osd show <kbd|touchpad-on|touchpad-off> <0..100>
// A layer-shell overlay on the primary monitor, click-through, hides itself after 1.5 s.
Scope {
    id: root

    property var settingsMenu: null
    property bool shown: false
    property string kind: "kbd"
    property int level: 0

    function present(newKind, value) {
        if (newKind !== "kbd" && newKind !== "touchpad-on" && newKind !== "touchpad-off") return
        kind = newKind
        level = Math.max(0, Math.min(100, isNaN(value) ? 0 : value))
        shown = true
        hideTimer.restart()
    }

    function title() {
        var language = root.settingsMenu ? root.settingsMenu.uiLanguage : "de"
        if (root.kind === "kbd") return Lang.get("osd.keyboardBacklight", language)
        return Lang.get(root.kind === "touchpad-on" ? "osd.touchpadOn" : "osd.touchpadOff", language)
    }

    IpcHandler {
        target: "windoesnot-osd"
        function show(kind: string, value: string): string {
            root.present(kind, parseInt(value))
            return "ok"
        }
    }

    Timer {
        id: hideTimer
        interval: 1500
        repeat: false
        onTriggered: root.shown = false
    }

    PanelWindow {
        id: osd
        visible: root.shown
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        anchors { bottom: true }
        margins { bottom: 96 }
        implicitWidth: 260
        implicitHeight: 76
        mask: Region { width: 0; height: 0 }
        WlrLayershell.namespace: "quickshell-osd"
        WlrLayershell.layer: WlrLayer.Overlay
        screen: {
            var wanted = root.settingsMenu ? root.settingsMenu.primaryMonitor : ""
            for (var i = 0; i < Quickshell.screens.length; i++) {
                if (Quickshell.screens[i].name === wanted) return Quickshell.screens[i]
            }
            return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null
        }

        Rectangle {
            anchors.fill: parent
            radius: root.settingsMenu ? root.settingsMenu.borderRadius : 8
            color: Qt.rgba(0.11, 0.11, 0.12, 0.95)
            border.color: Qt.rgba(1, 1, 1, 0.1)
            border.width: 1

            Column {
                anchors.centerIn: parent
                width: parent.width - 32
                spacing: 10

                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: root.title()
                    color: "#ffffff"
                    font.pixelSize: 14
                }

                // The level bar; not shown for the touchpad, which is just on or off.
                Rectangle {
                    visible: root.kind === "kbd"
                    width: parent.width
                    height: 6
                    radius: 3
                    color: Qt.rgba(1, 1, 1, 0.2)
                    Rectangle {
                        width: parent.width * root.level / 100
                        height: parent.height
                        radius: 3
                        color: root.settingsMenu ? root.settingsMenu.accentColor : "#fe6f2d"
                    }
                }
            }
        }
    }
}
