// qmllint disable unqualified

import QtQuick 2.15
import Qt5Compat.GraphicalEffects

// Account chooser shown above the login fields when SDDM knows several
// accounts (userModel.count > 1), plus an "Other user…" entry for manual
// input. Hidden for a single account and with ShowUserList="false".
Item {
    id: picker
    property string currentName: ""
    property bool busy: false
    signal userChosen(string name)
    signal otherUserChosen

    readonly property bool available: config.ShowUserList !== "false" && typeof userModel !== "undefined" && userModel && userModel.count > 1
    readonly property int avatarSize: root.font.pointSize * 3.4

    visible: available
    implicitWidth: parent ? parent.width : 0
    implicitHeight: available ? chips.implicitHeight + 8 : 0
    height: implicitHeight

    Flow {
        id: chips
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width, implicitWidth)
        spacing: root.font.pointSize

        Repeater {
            model: picker.available ? userModel : null

            Item {
                id: chip
                required property string name
                required property string realName
                required property string icon
                readonly property bool selected: picker.currentName === name
                width: Math.max(picker.avatarSize + 16, label.implicitWidth + 8)
                height: picker.avatarSize + label.implicitHeight + 10
                activeFocusOnTab: true
                enabled: !picker.busy
                Accessible.role: Accessible.RadioButton
                Accessible.name: realName || name
                Keys.onReturnPressed: pick()
                Keys.onEnterPressed: pick()
                Keys.onSpacePressed: pick()
                function pick() {
                    console.log("[sddm-theme] user selected: " + name);
                    picker.userChosen(name);
                }

                Rectangle {
                    id: ring
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: picker.avatarSize
                    height: width
                    radius: width / 2
                    color: "transparent"
                    border.width: chip.selected || chip.activeFocus ? 2 : 0
                    border.color: config.HoverSystemButtonsIconsColor
                    Text {
                        anchors.centerIn: parent
                        visible: photo.status !== Image.Ready
                        text: (chip.realName || chip.name).charAt(0).toUpperCase()
                        color: config.SystemButtonsIconsColor
                        font.family: root.font.family
                        font.pointSize: root.font.pointSize * 1.3
                        font.weight: Font.Bold
                    }
                    Image {
                        id: photo
                        anchors.fill: parent
                        anchors.margins: 3
                        visible: false
                        fillMode: Image.PreserveAspectCrop
                        sourceSize.width: 128
                        sourceSize.height: 128
                        source: chip.icon === "" ? "" : (String(chip.icon).indexOf("file:") === 0 ? chip.icon : "file://" + chip.icon)
                    }
                    OpacityMask {
                        anchors.fill: photo
                        source: photo
                        visible: photo.status === Image.Ready
                        maskSource: Rectangle { width: photo.width; height: photo.height; radius: width / 2; visible: false }
                    }
                }
                Text {
                    id: label
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: ring.bottom
                    anchors.topMargin: 4
                    text: chip.realName || chip.name
                    elide: Text.ElideRight
                    width: Math.min(implicitWidth, picker.avatarSize * 2.2)
                    color: chip.selected || chip.activeFocus || chipArea.containsMouse ? config.HoverEnvironmentButtonTextColor : config.EnvironmentButtonTextColor
                    font.pointSize: root.font.pointSize * 0.85
                    font.family: root.font.family
                }
                MouseArea {
                    id: chipArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: chip.pick()
                }
            }
        }

        Item {
            id: otherChip
            width: Math.max(picker.avatarSize + 16, otherLabel.implicitWidth + 8)
            height: picker.avatarSize + otherLabel.implicitHeight + 10
            activeFocusOnTab: true
            enabled: !picker.busy
            Accessible.role: Accessible.Button
            Accessible.name: root.systemLocale.text("otherUser")
            Keys.onReturnPressed: pick()
            Keys.onEnterPressed: pick()
            Keys.onSpacePressed: pick()
            function pick() {
                console.log("[sddm-theme] other user selected");
                picker.otherUserChosen();
            }
            Rectangle {
                id: otherRing
                anchors.horizontalCenter: parent.horizontalCenter
                width: picker.avatarSize
                height: width
                radius: width / 2
                color: "transparent"
                border.width: picker.currentName === "" || otherChip.activeFocus ? 2 : 1
                border.color: picker.currentName === "" || otherChip.activeFocus ? config.HoverSystemButtonsIconsColor : config.DropdownBorderColor
                Text {
                    anchors.centerIn: parent
                    text: "+"
                    color: config.SystemButtonsIconsColor
                    font.family: root.font.family
                    font.pointSize: root.font.pointSize * 1.5
                }
            }
            Text {
                id: otherLabel
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: otherRing.bottom
                anchors.topMargin: 4
                text: root.systemLocale.text("otherUser")
                color: picker.currentName === "" || otherChip.activeFocus ? config.HoverEnvironmentButtonTextColor : config.EnvironmentButtonTextColor
                font.pointSize: root.font.pointSize * 0.85
                font.family: root.font.family
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: otherChip.pick()
            }
        }
    }
}
