import QtQuick
import "../i18n" as UiI

// One labelled group of settings (docs/SETTINGS-LAYOUT.md, "Sections and rows").
// Grouped layout (settingsMenu.navLayout === "grouped"): a small muted header above a rounded container; children are
// stacked inside it and SettingsRow children draw thin dividers between each other.
// Classic layout: renders like the old page (bold heading, children at spacing 20, no container), so a page can use
// the same children in both layouts.
// Children go into the default slot. Properties: title, framed (false = grouped header only, children keep their own
// look, e.g. existing cards), plainHeader (false = no heading in the classic layout, e.g. when a card has its own).
Column {
    id: section
    property var settingsMenu: null
    property string title: ""
    property bool framed: true
    property bool plainHeader: true
    default property alias content: inner.data
    readonly property bool card: !!(settingsMenu && settingsMenu.navLayout === "grouped")
    readonly property bool dark: !settingsMenu || !!settingsMenu.darkMode
    readonly property real radiusValue: (settingsMenu && settingsMenu.borderRadius !== undefined) ? Number(settingsMenu.borderRadius) : 10
    width: parent ? parent.width : 650
    spacing: card ? 8 : 20

    Text {
        visible: section.title.length > 0 && (section.card || section.plainHeader)
        width: parent.width
        leftPadding: section.card ? 4 : 0
        wrapMode: Text.WordWrap
        text: section.title
        color: section.card ? (section.dark ? "#bbbbbb" : "#555555") : (section.dark ? "#eeeeee" : "#202020")
        font.pixelSize: section.card ? UiI.UiScale.px(12) : UiI.UiScale.px(18)
        font.bold: !section.card
    }
    Rectangle {
        id: frame
        readonly property bool boxed: section.card && section.framed
        width: parent.width
        height: inner.height
        radius: boxed ? section.radiusValue : 0
        color: boxed ? (section.dark ? "#141414" : "#f5f5f5") : "transparent"
        border.width: boxed ? 1 : 0
        border.color: section.dark ? "#3a3a3a" : "#d0d0d0"
        clip: boxed
        Column {
            id: inner
            width: parent.width
            spacing: frame.boxed ? 0 : 20
        }
    }
}
