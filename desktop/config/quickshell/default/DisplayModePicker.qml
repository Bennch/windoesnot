import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "i18n/Lang.js" as Lang

// Win+P style picker: PC screen only, Duplicate, Extend, Second screen only.
// Opened by XF86Display and Super+Shift+P (windoesnot-display-mode pick -> qs ipc call windoesnot-displaymode toggle).
// Applying runs `windoesnot-display-mode set <mode>`; the modes are runtime only (see display_mode.py).
Scope {
    id: root

    property var settingsMenu: null
    property bool opened: false
    property string targetName: ""
    property int current: 2
    property string message: ""

    readonly property var modes: [
        { id: "pc-only", labelKey: "displaymode.pcOnly" },
        { id: "duplicate", labelKey: "displaymode.duplicate" },
        { id: "extend", labelKey: "displaymode.extend" },
        { id: "second-only", labelKey: "displaymode.secondOnly" }
    ]

    function language() {
        return root.settingsMenu ? root.settingsMenu.uiLanguage : "de"
    }

    function primaryName() {
        var wanted = root.settingsMenu ? root.settingsMenu.primaryMonitor : ""
        for (var i = 0; i < Quickshell.screens.length; i++) {
            if (Quickshell.screens[i].name === wanted) return wanted
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0].name : ""
    }

    function open() {
        message = ""
        targetName = primaryName()
        if (Quickshell.screens.length < 2) message = Lang.get("displaymode.single", language())
        getProc.running = true
        opened = true
    }

    function close() {
        opened = false
    }

    function choose(index) {
        if (index < 0 || index >= modes.length) return
        current = index
        if (Quickshell.screens.length >= 2) {
            setProc.command = ["windoesnot-display-mode", "set", modes[index].id]
            setProc.running = true
        }
        close()
    }

    IpcHandler {
        target: "windoesnot-displaymode"
        function toggle(): string {
            if (root.opened) root.close()
            else root.open()
            return root.opened ? "open" : "closed"
        }
    }

    Process { id: setProc; running: false }

    // Highlight the mode that is active now.
    Process {
        id: getProc
        command: ["windoesnot-display-mode", "get"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var info = JSON.parse(this.text)
                    for (var i = 0; i < root.modes.length; i++) {
                        if (root.modes[i].id === info.mode) root.current = i
                    }
                } catch (e) { }
            }
        }
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: overlay
            required property var modelData
            screen: modelData
            visible: root.opened && modelData.name === root.targetName
            color: "transparent"
            exclusionMode: ExclusionMode.Ignore
            anchors { top: true; bottom: true; left: true; right: true }
            WlrLayershell.namespace: "quickshell-display-mode"
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive

            Item {
                anchors.fill: parent
                focus: true
                Keys.onEscapePressed: root.close()
                Keys.onLeftPressed: root.current = (root.current + root.modes.length - 1) % root.modes.length
                Keys.onRightPressed: root.current = (root.current + 1) % root.modes.length
                Keys.onReturnPressed: root.choose(root.current)
                Keys.onEnterPressed: root.choose(root.current)
                Keys.onPressed: function(event) {
                    if (event.key >= Qt.Key_1 && event.key <= Qt.Key_4) {
                        root.choose(event.key - Qt.Key_1)
                        event.accepted = true
                    }
                }
            }

            MouseArea {
                anchors.fill: parent
                onClicked: root.close()
            }

            Rectangle {
                id: card
                readonly property bool dark: root.settingsMenu ? root.settingsMenu.darkMode : true
                readonly property color accent: root.settingsMenu ? root.settingsMenu.accentColor : "#fe6f2d"
                anchors.centerIn: parent
                width: 4 * 120 + 5 * 12
                height: 150 + (root.message.length > 0 ? 28 : 0)
                radius: 12
                color: dark ? "#f0252528" : "#f5f6f8"
                border.width: 1
                border.color: dark ? "#4a4a50" : "#c9ccd2"

                MouseArea { anchors.fill: parent; onClicked: function(mouse) { mouse.accepted = true } }

                Row {
                    x: 12; y: 12
                    spacing: 12

                    Repeater {
                        model: root.modes

                        delegate: Rectangle {
                            id: tile
                            required property var modelData
                            required property int index
                            width: 120; height: 126; radius: 8
                            color: card.dark ? "#2e2e33" : "#e3e5ea"
                            border.width: tile.index === root.current || tileMouse.containsMouse ? 2 : 1
                            border.color: tile.index === root.current || tileMouse.containsMouse ? card.accent : (card.dark ? "#4a4a50" : "#c9ccd2")

                            // Two monitor glyphs: filled = shows the desktop, outline = dark.
                            Item {
                                id: glyph
                                x: 18; y: 18; width: 84; height: 56
                                readonly property bool firstOn: tile.modelData.id !== "second-only"
                                readonly property bool secondOn: tile.modelData.id !== "pc-only"
                                readonly property bool overlap: tile.modelData.id === "duplicate"
                                Rectangle {
                                    x: 0; y: glyph.overlap ? 8 : 6; width: 44; height: 32; radius: 3
                                    color: glyph.firstOn ? card.accent : "transparent"
                                    border.width: 2
                                    border.color: glyph.firstOn ? card.accent : (card.dark ? "#8a8a92" : "#8a8f99")
                                }
                                Rectangle {
                                    x: glyph.overlap ? 20 : 40; y: glyph.overlap ? 16 : 14; width: 44; height: 32; radius: 3
                                    color: glyph.secondOn ? (glyph.overlap ? Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.6) : card.accent) : "transparent"
                                    border.width: 2
                                    border.color: glyph.secondOn ? card.accent : (card.dark ? "#8a8a92" : "#8a8f99")
                                }
                            }

                            Text {
                                x: 6; y: 84; width: parent.width - 12; height: 36
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                wrapMode: Text.WordWrap
                                maximumLineCount: 2
                                elide: Text.ElideRight
                                text: Lang.get(tile.modelData.labelKey, root.language())
                                color: card.dark ? "#ffffff" : "#1a1a1a"
                                font.pixelSize: 13
                            }

                            MouseArea {
                                id: tileMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.choose(tile.index)
                            }
                        }
                    }
                }

                Text {
                    visible: root.message.length > 0
                    x: 12; y: 150 - 4; width: parent.width - 24
                    horizontalAlignment: Text.AlignHCenter
                    text: root.message
                    color: card.dark ? "#cccccc" : "#444444"
                    font.pixelSize: 12
                }
            }
        }
    }
}
