import QtQuick
import "../i18n" as UiI

// Muted explanatory text inside a SettingsSection. Classic layout: identical to the pages' own Note (plain wrapped
// text). Grouped layout: padded to sit inside the rounded container.
Item {
    id: note
    property var settingsMenu: null
    property alias text: label.text
    property color textColor: dark ? "#bbbbbb" : "#555555"
    readonly property bool card: !!(settingsMenu && settingsMenu.navLayout === "grouped")
    readonly property bool dark: !settingsMenu || !!settingsMenu.darkMode
    width: parent ? parent.width : 650
    height: label.implicitHeight + (card ? 16 : 0)
    Text {
        id: label
        x: note.card ? 16 : 0
        y: note.card ? 8 : 0
        width: note.width - (note.card ? 32 : 0)
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
        color: note.textColor
        font.pixelSize: UiI.UiScale.px(note.card ? 12 : 13)
    }
}
