import QtQuick
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Appearance: which sidebar layout Settings uses. "Classic" is the default; "Grouped" is experimental and
// asks for confirmation (Settings.qml shows a bar with a countdown and reverts to classic when it is not confirmed).
// The card only sets settingsMenu.layoutRequest; Settings.qml does the rest.
Column {
    id: card
    property var settingsMenu: null
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property color accent: settingsMenu ? settingsMenu.accentColor : "#fe6f2d"
    readonly property bool grouped: !!(settingsMenu && settingsMenu.settingsLayout === "grouped")
    width: parent ? parent.width : 650
    spacing: 10

    function tr(key) { return Lang.get(key, _lang) }

    Text {
        text: card.tr("layout.title")
        font.pixelSize: UiI.UiScale.px(18)
        font.bold: true
        color: card.dark ? "#fff" : "#1a1a1a"
    }

    Text {
        width: parent.width
        text: card.tr("layout.desc")
        font.pixelSize: UiI.UiScale.px(12)
        color: card.dark ? "#666" : "#6e6e6e"
        wrapMode: Text.WordWrap
    }

    Row {
        spacing: 10

        Rectangle {
            width: 170
            height: 35
            radius: 6
            color: !card.grouped ? card.accent : (card.dark ? "#2a2a2a" : "#f0f0f0")
            border.width: 1
            border.color: card.dark ? "#3a3a3a" : "#d0d0d0"
            Text {
                anchors.centerIn: parent
                text: card.tr("layout.classic")
                color: card.dark || !card.grouped ? "#fff" : "#1a1a1a"
                font.pixelSize: UiI.UiScale.px(12)
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: if (card.settingsMenu) card.settingsMenu.layoutRequest = "classic"
            }
        }

        Rectangle {
            width: 220
            height: 35
            radius: 6
            color: card.grouped ? card.accent : (card.dark ? "#2a2a2a" : "#f0f0f0")
            border.width: 1
            border.color: card.dark ? "#3a3a3a" : "#d0d0d0"
            Text {
                anchors.centerIn: parent
                text: card.tr("layout.grouped")
                color: card.dark || card.grouped ? "#fff" : "#1a1a1a"
                font.pixelSize: UiI.UiScale.px(12)
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: if (card.settingsMenu) card.settingsMenu.layoutRequest = "grouped"
            }
        }
    }

    Text {
        visible: !!(card.settingsMenu && card.settingsMenu.layoutOverride === "classic")
        width: parent.width
        text: card.tr("layout.override")
        font.pixelSize: UiI.UiScale.px(12)
        color: card.dark ? "#e0a050" : "#9a5a00"
        wrapMode: Text.WordWrap
    }
}
