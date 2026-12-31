// qmllint disable unqualified

import QtQuick 2.15
import Qt5Compat.GraphicalEffects
import SddmComponents 2.0 as SDDM

Rectangle {
    id: secureInputContainer
    implicitHeight: root.font.pointSize * 4.5
    implicitWidth: parent.width / 2
    anchors.horizontalCenter: parent.horizontalCenter
    color: "transparent"

    property alias password: secureInput
    property Item nextDown
    property bool busy: false
    property bool revealed: false
    readonly property bool toggleEnabled: config.ShowPasswordToggle !== "false"
    signal accepted(string password)

    // Short horizontal shake after a failed login (shown by Main.qml).
    function shake() {
        shakeAnimation.restart();
    }

    SDDM.TextConstants {
        id: authConstants
    }

    Rectangle {
        id: inputWrapper
        anchors.centerIn: parent
        width: parent.width
        height: root.font.pointSize * 3
        radius: 24
        color: Qt.rgba(parseInt(config.PasswordFieldBackgroundColor.slice(1, 3), 16) / 255, parseInt(config.PasswordFieldBackgroundColor.slice(3, 5), 16) / 255, parseInt(config.PasswordFieldBackgroundColor.slice(5, 7), 16) / 255, 0.25)
        border.width: secureInput.activeFocus ? 2 : 0
        border.color: "transparent"

        transform: Translate {
            id: shakeOffset
        }

        SequentialAnimation {
            id: shakeAnimation
            NumberAnimation { target: shakeOffset; property: "x"; to: -12; duration: 50 }
            NumberAnimation { target: shakeOffset; property: "x"; to: 12; duration: 70 }
            NumberAnimation { target: shakeOffset; property: "x"; to: -8; duration: 60 }
            NumberAnimation { target: shakeOffset; property: "x"; to: 8; duration: 60 }
            NumberAnimation { target: shakeOffset; property: "x"; to: 0; duration: 50 }
        }

        layer.enabled: true
        layer.effect: DropShadow {
            horizontalOffset: 0
            verticalOffset: 2
            radius: 8
            samples: 16
            color: Qt.rgba(0, 0, 0, 0.15)
        }

        TextInput {
            id: secureInput
            anchors.centerIn: parent
            width: parent.width - (secureInputContainer.toggleEnabled ? revealButton.width + 24 : 16)
            height: parent.height
            enabled: !secureInputContainer.busy
            horizontalAlignment: TextInput.AlignHCenter
            verticalAlignment: TextInput.AlignVCenter

            font {
                pointSize: root.font.pointSize
                family: root.font.family
                weight: Font.Bold
            }
            color: config.PasswordFieldTextColor
            focus: true
            selectByMouse: true
            activeFocusOnTab: true
            renderType: Text.QtRendering

            echoMode: secureInputContainer.revealed ? TextInput.Normal : TextInput.Password
            passwordCharacter: "•"
            passwordMaskDelay: undefined

            onAccepted: secureInputContainer.accepted(secureInput.text)
            KeyNavigation.down: secureInputContainer.nextDown
            KeyNavigation.tab: (secureInputContainer.toggleEnabled && !secureInputContainer.busy) ? revealButton : secureInputContainer.nextDown

            Rectangle {
                id: placeholder
                anchors.fill: parent
                color: "transparent"
                visible: secureInput.text === ""

                Text {
                    anchors.centerIn: parent
                    text: root.systemLocale.text("password")
                    color: config.PlaceholderTextColor
                    font: secureInput.font
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }

        // Show/hide password toggle (config: ShowPasswordToggle="false" removes it).
        Rectangle {
            id: revealButton
            visible: secureInputContainer.toggleEnabled
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: revealLabel.implicitWidth + 16
            height: parent.height * 0.7
            radius: height / 2
            color: "transparent"
            border.width: activeFocus ? 2 : 0
            border.color: config.HoverSystemButtonsIconsColor
            activeFocusOnTab: false
            Accessible.role: Accessible.Button
            Accessible.name: secureInputContainer.revealed ? root.systemLocale.text("hidePassword") : root.systemLocale.text("showPassword")
            KeyNavigation.tab: secureInputContainer.nextDown
            KeyNavigation.backtab: secureInput
            function toggle() {
                secureInputContainer.revealed = !secureInputContainer.revealed;
            }
            Keys.onReturnPressed: toggle()
            Keys.onEnterPressed: toggle()
            Keys.onSpacePressed: toggle()

            Text {
                id: revealLabel
                anchors.centerIn: parent
                text: secureInputContainer.revealed ? root.systemLocale.text("hideShort") : root.systemLocale.text("showShort")
                color: revealArea.containsMouse || revealButton.activeFocus ? config.HoverSystemButtonsIconsColor : config.PlaceholderTextColor
                font.pointSize: root.font.pointSize * 0.8
                font.family: root.font.family
            }

            MouseArea {
                id: revealArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    revealButton.toggle();
                    secureInput.forceActiveFocus();
                }
            }
        }

        Behavior on border.color {
            ColorAnimation {
                duration: config.AnimationDuration || 80
                easing.type: {
                    switch (config.AnimationEasing) {
                    case "OutCubic":
                        return Easing.OutCubic;
                    case "OutBack":
                        return Easing.OutBack;
                    case "OutQuart":
                    default:
                        return Easing.OutQuart;
                    }
                }
            }
        }

        Behavior on border.width {
            NumberAnimation {
                duration: config.AnimationDuration || 80
                easing.type: {
                    switch (config.AnimationEasing) {
                    case "OutCubic":
                        return Easing.OutCubic;
                    case "OutBack":
                        return Easing.OutBack;
                    case "OutQuart":
                    default:
                        return Easing.OutQuart;
                    }
                }
            }
        }

        Behavior on opacity {
            NumberAnimation {
                duration: config.AnimationDuration || 80
                easing.type: {
                    switch (config.AnimationEasing) {
                    case "OutCubic":
                        return Easing.OutCubic;
                    case "OutBack":
                        return Easing.OutBack;
                    case "OutQuart":
                    default:
                        return Easing.OutQuart;
                    }
                }
            }
        }

        states: [
            State {
                name: "inputFocused"
                when: secureInput.activeFocus
                PropertyChanges {
                    inputWrapper.border.color: "#8ab4f8"
                }
                PropertyChanges {
                    secureInput.color: config.PasswordFieldTextColor
                }
            }
        ]
    }
}
