import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Power: opt-in hibernation (swap file). Nothing is created until the button is pressed.
Column {
    id: card
    property var settingsMenu: null
    property var status: ({})
    property string pendingAction: ""
    property string error: ""
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property bool known: status && status.reason !== undefined
    signal refreshRequested()
    width: parent ? parent.width : 650
    spacing: 12

    function tr(key) { return Lang.get(key, _lang) }
    function gib(bytes) { return (bytes / 1073741824).toFixed(1) + " GB" }
    function request(action) { pendingAction = action; confirmation.open() }

    Process {
        id: worker
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", card.pendingAction, "{}"]
        stdout: StdioCollector { id: workerOutput }
        onExited: (code) => {
            let data = {}
            try { data = JSON.parse(workerOutput.text) } catch (error) {}
            const reason = data.error ? card.tr("power.hibReason." + data.error) : ""
            card.error = code === 0 && !data.error ? "" : (code === 126 ? "" : (data.error ? (reason !== "power.hibReason." + data.error ? reason : data.error) : card.tr("power.hibernateFailed")))
            card.refreshRequested()
        }
    }
    Tools.SystemToolsConfirm {
        id: confirmation
        settingsMenu: card.settingsMenu
        title: card.tr("systemTools.confirm")
        description: card.pendingAction === "hibernate-enable" ? card.tr("power.hibernateConfirmEnable") + " " + card.gib(card.status.sizeBytes || 0) : card.tr("power.hibernateConfirmDisable")
        destructive: card.pendingAction === "hibernate-disable"
        onAccepted: worker.running = true
    }

    Text { width: parent.width; text: card.tr("power.hibernate"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(18); font.bold: true }
    Text { width: parent.width; text: card.tr("power.hibernateDesc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Text {
        visible: card.known; width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(13)
        text: card.tr("power.hibReason." + card.status.reason)
              + (card.status.supported && !card.status.enabled ? "\n" + card.tr("power.hibernateSize") + " " + card.gib(card.status.sizeBytes || 0)
                  + " · " + card.tr("power.hibernateFree") + " " + card.gib(card.status.freeBytes || 0) : "")
    }
    Row {
        spacing: 10
        visible: card.known && card.status.supported
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; primary: true; visible: !card.status.enabled
            enabled: !worker.running && card.status.reason === "not-enabled"
            text: card.tr("power.hibernateEnable"); onClicked: card.request("hibernate-enable")
        }
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; visible: !!card.status.enabled; enabled: !worker.running
            text: card.tr("power.hibernateDisable"); onClicked: card.request("hibernate-disable")
        }
    }
    Text { visible: card.error.length > 0; width: parent.width; text: card.error; wrapMode: Text.WordWrap
           color: card.settingsMenu ? card.settingsMenu.accentColor : "#fe6f2d"; font.pixelSize: UiI.UiScale.px(13) }
}
