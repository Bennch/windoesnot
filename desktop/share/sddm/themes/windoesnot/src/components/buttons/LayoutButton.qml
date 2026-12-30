// qmllint disable unqualified

import QtQuick 2.15
import QtQuick.Layouts 1.15

// Keyboard layout indicator and switcher (keyboard.layouts / keyboard.currentLayout).
// Only shown when SDDM reports more than one layout; ShowLayoutSwitcher="false" hides it.
Item {
    id: layoutControl
    Layout.alignment: Qt.AlignHCenter

    readonly property bool available: config.ShowLayoutSwitcher !== "false" && typeof keyboard !== "undefined" && keyboard && keyboard.layouts && keyboard.layouts.length > 1
    readonly property string shortName: {
        if (!available || keyboard.currentLayout < 0 || keyboard.currentLayout >= keyboard.layouts.length)
            return "";
        const entry = keyboard.layouts[keyboard.currentLayout];
        return String(entry.shortName || entry.longName || "").toUpperCase();
    }

    visible: available
    implicitWidth: label.implicitWidth + 24
    implicitHeight: label.implicitHeight + 10
    activeFocusOnTab: true
    enabled: !root.loginBusy
    Accessible.role: Accessible.Button
    Accessible.name: root.systemLocale.text("keyboardLayout") + ": " + shortName

    function next() {
        if (!available)
            return;
        keyboard.currentLayout = (keyboard.currentLayout + 1) % keyboard.layouts.length;
        console.log("[sddm-theme] layout changed: " + shortName);
    }
    Keys.onReturnPressed: next()
    Keys.onEnterPressed: next()
    Keys.onSpacePressed: next()

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: "transparent"
        border.width: layoutControl.activeFocus ? 2 : 1
        border.color: layoutControl.activeFocus || area.containsMouse ? config.HoverEnvironmentButtonTextColor : config.DropdownBorderColor
    }
    Text {
        id: label
        anchors.centerIn: parent
        text: layoutControl.shortName
        color: layoutControl.activeFocus || area.containsMouse ? config.HoverEnvironmentButtonTextColor : config.EnvironmentButtonTextColor
        font.pointSize: root.font.pointSize * 0.85
        font.family: root.font.family
        font.weight: Font.Bold
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: layoutControl.next()
    }
}
