import QtQuick
import "../i18n" as UiI

// One setting inside a SettingsSection: title (+ optional muted description) on the left, the control on the right.
// Put the control as a child; give it an explicit width (a Switch needs width: 50, not parent.width).
// Grouped layout: padded, thin divider above (unless first visible child). Classic layout: no padding, no divider, so
// the row looks like the old "text left, control right" line. Narrow rows put the control under the text.
// leftControl: true puts the control left-aligned on its own (buttons, chip rows). A disabled row is dimmed and passes
// clicks through (Item.enabled propagates to the control).
Item {
    id: row
    property var settingsMenu: null
    property string title: ""
    property string description: ""
    property bool leftControl: false
    default property alias control: slot.data
    readonly property bool card: !!(settingsMenu && settingsMenu.navLayout === "grouped")
    readonly property bool dark: !settingsMenu || !!settingsMenu.darkMode
    readonly property real pad: card ? 16 : 0
    readonly property real vpad: card ? 12 : 0
    readonly property real ctrlW: slot.width
    readonly property real ctrlH: slot.height
    readonly property bool hasText: title.length > 0 || description.length > 0
    readonly property bool stacked: hasText && ctrlW > 0 && (leftControl || (width - 2 * pad - ctrlW - 12 < 160))
    readonly property real textW: Math.max(0, (hasText && ctrlW > 0 && !stacked) ? width - 2 * pad - ctrlW - 12 : width - 2 * pad)
    readonly property real contentH: stacked ? textCol.height + (ctrlH > 0 ? 8 + ctrlH : 0)
                                             : Math.max(hasText ? textCol.height : 0, ctrlH)
    readonly property bool isSettingsRow: true   // dividers are only drawn between rows, not after notes or headers
    readonly property bool firstVisible: {
        var siblings = row.parent ? row.parent.children : []
        for (var i = 0; i < siblings.length; ++i) {
            if (siblings[i] === row) return true
            if (siblings[i].isSettingsRow === true && siblings[i].visible && siblings[i].height > 0) return false
        }
        return true
    }
    width: parent ? parent.width : 650
    height: contentH + 2 * vpad
    opacity: enabled ? 1 : 0.5

    Rectangle {
        visible: row.card && !row.firstVisible
        x: 0; y: 0; width: row.width; height: 1
        color: row.dark ? "#3a3a3a" : "#d0d0d0"
    }
    Column {
        id: textCol
        visible: row.hasText
        x: row.pad
        y: row.vpad + (row.stacked ? 0 : Math.max(0, (row.contentH - height) / 2))
        width: row.textW
        spacing: 2
        Text {
            visible: row.title.length > 0
            width: parent.width
            wrapMode: Text.WordWrap
            text: row.title
            color: row.dark ? "#ffffff" : "#1a1a1a"
            font.pixelSize: UiI.UiScale.px(14)
        }
        Text {
            visible: row.description.length > 0
            width: parent.width
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            text: row.description
            color: row.dark ? "#bbbbbb" : "#555555"
            font.pixelSize: UiI.UiScale.px(12)
        }
    }
    Item {
        id: slot
        width: childrenRect.width
        height: childrenRect.height
        x: (row.leftControl || row.stacked) ? row.pad : row.width - row.pad - width
        y: row.vpad + (row.stacked ? (row.hasText ? textCol.height + 8 : 0) : Math.max(0, (row.contentH - height) / 2))
    }
}
