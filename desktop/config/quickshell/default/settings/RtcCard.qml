import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Input, language & time > Date and time: dual boot with Windows. Windows keeps the hardware clock in local time,
// Linux in UTC. Shown only when Windows is in the boot menu (or the clock already is in local time, to offer the way back).
Column {
    id: card
    property var settingsMenu: null
    property var status: ({})
    property string error: ""
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property bool local: !!(status && status.localRtc === true)
    property string pendingLocal: "true"
    visible: !!(status && status.showCard)
    width: parent ? parent.width : 650
    spacing: 10

    function tr(key) { return Lang.get(key, _lang) }
    function refresh() { if (!reader.running) reader.running = true }
    function windowsSideText() { return card.tr("rtc.windowsSide") + "\n\n    " + (status.windowsFix || "") }
    Component.onCompleted: refresh()

    Process {
        id: reader
        command: ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/rtc.py"]
        stdout: StdioCollector { id: readerOutput }
        onExited: (code) => {
            if (code !== 0) return
            try { card.status = JSON.parse(readerOutput.text) || ({}) } catch (error) { card.status = ({}) }
        }
    }
    Process {
        id: writer
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "rtc-local-set", "{\"local\":" + card.pendingLocal + "}"]
        onExited: (code) => {
            card.error = code === 0 || code === 126 ? "" : card.tr("rtc.failed")
            card.refresh()
        }
    }
    Tools.SystemToolsConfirm {
        id: confirmation
        settingsMenu: card.settingsMenu
        title: card.tr("systemTools.confirm")
        description: card.tr(card.pendingLocal === "true" ? "rtc.confirmLocal" : "rtc.confirmUtc")
        onAccepted: writer.running = true
    }

    Text { width: parent.width; text: card.tr("rtc.title"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(16); font.bold: true }
    Text { width: parent.width; text: card.tr("rtc.desc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Text {
        width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(13)
        text: card.tr(card.local ? "rtc.stateLocal" : "rtc.stateUtc")
    }
    Text {
        visible: !card.local; width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13)
        text: card.windowsSideText()
    }
    Row {
        spacing: 10
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; primary: true; visible: !card.local; enabled: !writer.running
            text: card.tr("rtc.fix"); onClicked: { card.pendingLocal = "true"; confirmation.open() }
        }
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; visible: card.local; enabled: !writer.running
            text: card.tr("rtc.undo"); onClicked: { card.pendingLocal = "false"; confirmation.open() }
        }
    }
    Text { visible: !card.local; width: parent.width; text: card.tr("rtc.caveat"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#999999" : "#666666"; font.pixelSize: UiI.UiScale.px(12) }
    Text { visible: card.error.length > 0; width: parent.width; text: card.error; wrapMode: Text.WordWrap
           color: card.settingsMenu ? card.settingsMenu.accentColor : "#fe6f2d"; font.pixelSize: UiI.UiScale.px(13) }
}
