import QtQuick
import "../i18n" as UiI

// Sections of one settings page: one track with a sliding highlight, so the
// parts read as views of the same page, not as buttons that do something.
Item {
    id: tabs
    property var settingsMenu: null
    property var model: []          // labels
    property int currentIndex: 0
    signal activated(int index)

    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property color accent: settingsMenu ? settingsMenu.accentColor : "#fe6f2d"
    // Panels with glass pass their own see-through track colors.
    property color trackColor: dark ? "#1e1e1e" : "#e9e9e9"
    property color trackBorder: dark ? "#3a3a3a" : "#d0d0d0"
    property int fontSize: 13
    readonly property int count: model ? model.length : 0
    readonly property real segment: count > 0 ? (width - 8) / count : 0

    width: parent ? parent.width : 400
    height: 40

    Rectangle {
        id: track
        anchors.fill: parent
        radius: Math.min(height / 2, (settingsMenu ? settingsMenu.borderRadius : 8) + 6)
        color: tabs.trackColor
        border.width: 1
        border.color: tabs.trackBorder
    }

    Rectangle {
        id: highlight
        visible: tabs.count > 0 && tabs.currentIndex >= 0
        x: 4 + Math.max(0, tabs.currentIndex) * tabs.segment
        y: 4
        width: tabs.segment
        height: tabs.height - 8
        radius: Math.max(0, track.radius - 4)
        color: Qt.rgba(tabs.accent.r, tabs.accent.g, tabs.accent.b, tabs.dark ? 0.22 : 0.16)
        border.width: 1
        border.color: Qt.rgba(tabs.accent.r, tabs.accent.g, tabs.accent.b, 0.75)
        Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    }

    Row {
        x: 4; y: 4
        Repeater {
            model: tabs.model
            Item {
                required property int index
                required property string modelData
                width: tabs.segment
                height: tabs.height - 8
                Text {
                    anchors.centerIn: parent
                    width: parent.width - 8
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: parent.modelData
                    font.pixelSize: UiI.UiScale.px(tabs.fontSize)
                    font.bold: tabs.currentIndex === parent.index
                    color: tabs.currentIndex === parent.index ? tabs.accent
                         : segArea.containsMouse ? (tabs.dark ? "#ffffff" : "#111111")
                         : (tabs.dark ? "#bbbbbb" : "#555555")
                }
                MouseArea {
                    id: segArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: tabs.activated(parent.index)
                }
            }
        }
    }
}
