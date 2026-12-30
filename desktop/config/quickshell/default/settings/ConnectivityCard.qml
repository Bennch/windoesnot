import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Telemetry & Privacy: NetworkManager's connectivity check (needed to notice hotel / airport sign-in pages).
// The check sends a small request to a server now and then; this card says so and switches it off or on.
Column {
    id: card
    property var settingsMenu: null
    property var status: ({})
    property string error: ""
    property string pendingEnabled: "false"
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    // enabled === null: no WinDoesNot drop-in (an older installation): NetworkManager keeps the distribution default
    readonly property bool known: !!(status && status.enabled !== undefined)
    width: parent ? parent.width : 650
    spacing: 10

    function tr(key) { return Lang.get(key, _lang) }
    function refresh() { if (!reader.running) reader.running = true }
    Component.onCompleted: refresh()

    Process {
        id: reader
        command: ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/connectivity.py", "status"]
        stdout: StdioCollector { id: readerOutput }
        onExited: (code) => {
            if (code !== 0) return
            try { card.status = JSON.parse(readerOutput.text) || ({}) } catch (error) { card.status = ({}) }
        }
    }
    Process {
        id: writer
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "connectivity-set", "{\"enabled\":" + card.pendingEnabled + "}"]
        onExited: (code) => {
            card.error = code === 0 || code === 126 ? "" : card.tr("connectivity.failed")
            card.refresh()
        }
    }
    Tools.SystemToolsConfirm {
        id: confirmation
        settingsMenu: card.settingsMenu
        title: card.tr("systemTools.confirm")
        description: card.tr(card.pendingEnabled === "true" ? "connectivity.confirmOn" : "connectivity.confirmOff")
        onAccepted: writer.running = true
    }

    Text { width: parent.width; text: card.tr("connectivity.title"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(16); font.bold: true }
    Text { width: parent.width; text: card.tr("connectivity.desc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Text {
        visible: card.known; width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(13)
        text: card.tr(card.status.enabled === true ? "connectivity.stateOn" : (card.status.enabled === false ? "connectivity.stateOff" : "connectivity.stateDefault"))
    }
    Row {
        spacing: 10
        visible: card.known
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; visible: card.status.enabled !== false; enabled: !writer.running
            text: card.tr("connectivity.switchOff"); onClicked: { card.pendingEnabled = "false"; confirmation.open() }
        }
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; primary: true; visible: card.status.enabled !== true; enabled: !writer.running
            text: card.tr("connectivity.switchOn"); onClicked: { card.pendingEnabled = "true"; confirmation.open() }
        }
    }
    Text { visible: card.error.length > 0; width: parent.width; text: card.error; wrapMode: Text.WordWrap
           color: card.settingsMenu ? card.settingsMenu.accentColor : "#fe6f2d"; font.pixelSize: UiI.UiScale.px(13) }
}
