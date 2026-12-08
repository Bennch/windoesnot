import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Taskbar popup for game controllers. Same structure as the Bluetooth panel:
// header, device list with one card per controller, quick action at the bottom.
Item {
    id: controllerPanel
    width: 320
    height: 370

    property var controllers: []
    property color accentColor: "#FE6F2D"
    property int borderRadius: 12
    property bool darkMode: true
    property string uiLanguage: "de"
    signal rumbleRequested(string node)
    signal disconnectRequested(string node)
    signal openAppRequested()

    clip: true

    Rectangle {
        anchors.fill: parent
        // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
        UiI.BackdropContrast { id: bdController; title: "quickshell-controller"; active: Window.window ? Window.window.visible : false; darkMode: controllerPanel.darkMode; baseAlpha: controllerPanel.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
        color: controllerPanel.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdController.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdController.alpha)
        border.color: controllerPanel.darkMode ? "#3a3a3f" : "#c0c0c0"
        border.width: 1
        topLeftRadius: controllerPanel.borderRadius
        topRightRadius: controllerPanel.borderRadius
        bottomLeftRadius: 0
        bottomRightRadius: 0
    }

    Item {
        anchors.fill: parent
        anchors.margins: 15

        Column {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            spacing: 15

            Item {
                width: parent.width
                height: 30
                Text {
                    text: Lang.get("controller.title", controllerPanel.uiLanguage)
                    font.pixelSize: UiI.UiScale.px(16)
                    font.weight: Font.DemiBold
                    color: controllerPanel.darkMode ? "#ffffff" : "#000000"
                    antialiasing: true
                    renderType: Text.NativeRendering
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            Rectangle {
                width: parent.width
                height: 1
                color: controllerPanel.darkMode ? "#3a3a3a" : "#d0d0d0"
            }

            Column {
                width: parent.width
                spacing: 10

                Text {
                    text: Lang.get("controller.devices", controllerPanel.uiLanguage)
                    font.pixelSize: UiI.UiScale.px(13)
                    color: controllerPanel.darkMode ? "#999999" : "#666666"
                }

                Rectangle {
                    width: parent.width
                    height: 200
                    radius: 8
                    color: controllerPanel.darkMode ? Qt.rgba(0.1, 0.1, 0.1, 0.5) : Qt.rgba(0.9, 0.9, 0.9, 0.8)
                    border.width: 1
                    border.color: controllerPanel.darkMode ? Qt.rgba(0.23, 0.23, 0.23, 0.5) : Qt.rgba(0.7, 0.7, 0.7, 0.8)
                    clip: true

                    Text {
                        visible: controllerPanel.controllers.length === 0
                        anchors.centerIn: parent
                        text: Lang.get("controller.none", controllerPanel.uiLanguage)
                        font.pixelSize: UiI.UiScale.px(12)
                        color: controllerPanel.darkMode ? "#666666" : "#444444"
                    }

                    ListView {
                        id: deviceListView
                        anchors.fill: parent
                        anchors.margins: 5
                        spacing: 5
                        clip: true
                        model: controllerPanel.controllers

                        delegate: Rectangle {
                            id: card
                            required property var modelData
                            width: deviceListView.width
                            height: 72
                            radius: 6
                            color: Qt.rgba(controllerPanel.accentColor.r, controllerPanel.accentColor.g, controllerPanel.accentColor.b, 0.3)
                            border.width: 1
                            border.color: controllerPanel.accentColor

                            Item {
                                anchors.fill: parent
                                anchors.margins: 12

                                Row {
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 12

                                    ProjectIcon {
                                        name: "gamepad"
                                        font.pixelSize: UiI.UiScale.px(24)
                                        anchors.verticalCenter: parent.verticalCenter
                                    }

                                    Column {
                                        anchors.verticalCenter: parent.verticalCenter
                                        spacing: 4
                                        width: parent.width - 24 - 84 - 24

                                        Text {
                                            text: card.modelData.name
                                            width: parent.width
                                            font.pixelSize: UiI.UiScale.px(13)
                                            color: controllerPanel.darkMode ? "#ffffff" : "#000000"
                                            wrapMode: Text.WordWrap
                                            maximumLineCount: 2
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            width: parent.width
                                            elide: Text.ElideRight
                                            font.pixelSize: UiI.UiScale.px(11)
                                            color: controllerPanel.accentColor
                                            text: {
                                                var parts = [Lang.get("controller.connected", controllerPanel.uiLanguage)]
                                                if (card.modelData.transport === "usb") parts.push("USB")
                                                else if (card.modelData.transport === "bluetooth") parts.push("Bluetooth")
                                                if (card.modelData.battery !== null && card.modelData.battery !== undefined)
                                                    parts.push(card.modelData.battery + "%")
                                                return parts.join(" • ")
                                            }
                                        }
                                    }

                                    Column {
                                        anchors.verticalCenter: parent.verticalCenter
                                        spacing: 4
                                        width: 84

                                        Repeater {
                                            model: [
                                                {show: card.modelData.rumble === true, label: "controller.rumble", action: "rumble"},
                                                {show: card.modelData.transport === "bluetooth", label: "controller.disconnect", action: "disconnect"}
                                            ]
                                            delegate: Rectangle {
                                                id: actionButton
                                                required property var modelData
                                                visible: modelData.show
                                                width: 84
                                                height: visible ? 24 : 0
                                                radius: 4
                                                color: controllerPanel.darkMode
                                                    ? (actionArea.containsMouse ? "#5a5a5a" : "#4a4a4a")
                                                    : (actionArea.containsMouse ? "#c0c0c0" : "#d0d0d0")

                                                Text {
                                                    anchors.centerIn: parent
                                                    text: Lang.get(actionButton.modelData.label, controllerPanel.uiLanguage)
                                                    font.pixelSize: UiI.UiScale.px(11)
                                                    color: controllerPanel.darkMode ? "#ffffff" : "#000000"
                                                }

                                                MouseArea {
                                                    id: actionArea
                                                    anchors.fill: parent
                                                    hoverEnabled: true
                                                    cursorShape: Qt.PointingHandCursor
                                                    onClicked: actionButton.modelData.action === "rumble"
                                                        ? controllerPanel.rumbleRequested(card.modelData.node)
                                                        : controllerPanel.disconnectRequested(card.modelData.node)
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

            Rectangle {
                width: parent.width
                height: 32
                radius: 6
                color: controllerPanel.darkMode
                    ? (openAppArea.containsMouse ? "#5a5a5a" : "#4a4a4a")
                    : (openAppArea.containsMouse ? "#c0c0c0" : "#d0d0d0")
                Text {
                    anchors.centerIn: parent
                    text: Lang.get("controller.openApp", controllerPanel.uiLanguage)
                    font.pixelSize: UiI.UiScale.px(12)
                    color: controllerPanel.darkMode ? "#ffffff" : "#000000"
                }
                MouseArea {
                    id: openAppArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: controllerPanel.openAppRequested()
                }
            }
        }

    }
}
