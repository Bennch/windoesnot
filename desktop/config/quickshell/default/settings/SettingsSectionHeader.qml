import QtQuick
import "../i18n" as UiI

// Small muted section label that only exists in the grouped layout (settingsMenu.navLayout === "grouped"). For long
// pages that keep their own blocks: put one above each group of blocks; classic layout shows nothing (no space either).
Item {
    id: header
    property var settingsMenu: null
    property alias text: label.text
    readonly property bool card: !!(settingsMenu && settingsMenu.navLayout === "grouped")
    readonly property bool dark: !settingsMenu || !!settingsMenu.darkMode
    visible: card
    width: parent ? parent.width : 650
    height: card ? label.implicitHeight : 0
    Text {
        id: label
        x: 4
        width: header.width - 8
        wrapMode: Text.WordWrap
        color: header.dark ? "#bbbbbb" : "#555555"
        font.pixelSize: UiI.UiScale.px(12)
    }
}
