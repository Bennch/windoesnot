import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Backups: the rescue options of the boot menu that do not depend on restore points.
//  * "Start recovery once": the next start only goes to the recovery image (systemd-boot, GRUB: native one-shot; Limine, rEFInd: firmware BootNext).
//  * Automatic fallback after failed starts for Limine and rEFInd (they have no boot counter): opt-in here, new installations get it from the installer.
Column {
    id: card
    property var settingsMenu: null
    property var status: ({})
    property string pendingAction: ""
    property string pendingPayload: "{}"
    property string message: ""
    property bool failed: false
    property bool onceDone: false
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property bool known: !!(status && status.loader !== undefined && status.loader !== "")
    readonly property bool fallbackRelevant: !!(status && status.relevant === true)
    readonly property bool fallbackOn: !!(status && status.enabled === true)
    width: parent ? parent.width : 650
    spacing: 10

    function tr(key) { return Lang.get(key, _lang) }
    function refresh() { if (!reader.running) reader.running = true }
    function request(action, payload) { pendingAction = action; pendingPayload = JSON.stringify(payload); confirmation.open() }
    function reasonText(code) {
        const key = "bootRecovery.reason." + code
        const text = Lang.get(key, _lang)
        return text === key ? code : text
    }
    function fallbackState() {
        if (!status) return ""
        if (!fallbackOn) return status.reason ? reasonText(status.reason) : tr("bootRecovery.fallbackOff")
        if (status.armed === true) return tr("bootRecovery.fallbackArmed")
        return tr("bootRecovery.fallbackOn").replace("%1", String(status.count || 0)).replace("%2", String(status.limit || 3))
            + (status.error ? "\n" + reasonText(status.error) : "")
    }
    Component.onCompleted: refresh()

    Process {
        id: reader
        command: ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/system_tools.py", "boot-fallback-status"]
        stdout: StdioCollector { id: readerOutput }
        onExited: (code) => {
            if (code !== 0) return
            try { card.status = JSON.parse(readerOutput.text) || ({}) } catch (error) { card.status = ({}) }
        }
    }
    Process {
        id: worker
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", card.pendingAction, card.pendingPayload]
        stdout: StdioCollector { id: workerOutput }
        onExited: (code) => {
            let data = ({})
            try { data = JSON.parse(workerOutput.text) || ({}) } catch (error) { data = ({}) }
            const problem = data && data.error ? String(data.error) : ""
            card.failed = code !== 0 && code !== 126
            card.onceDone = false
            if (code === 126) card.message = ""
            else if (problem.indexOf("boot-fallback:") === 0) card.message = card.reasonText(problem.substring(14))
            else if (card.failed) card.message = problem !== "" ? problem : card.tr("bootRecovery.failed")
            else if (card.pendingAction === "boot-recovery-once") {
                card.onceDone = true
                card.message = card.tr(data && data.target === "lts" ? "bootRecovery.onceDoneLts" : "bootRecovery.onceDone")
            } else card.message = ""
            card.refresh()
        }
    }
    Process { id: restartProcess; command: ["windoesnot-leave", "restart"] }
    Tools.SystemToolsConfirm {
        id: confirmation
        settingsMenu: card.settingsMenu
        title: card.tr("systemTools.confirm")
        description: card.tr(card.pendingAction === "boot-recovery-once" ? "bootRecovery.onceConfirm" : card.pendingPayload.indexOf("true") >= 0 ? "bootRecovery.enableConfirm" : "bootRecovery.disableConfirm")
        onAccepted: worker.running = true
    }

    Text { visible: card.known; width: parent.width; text: card.tr("bootRecovery.title"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(16); font.bold: true }
    Text { visible: card.known; width: parent.width; text: card.tr("bootRecovery.desc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Row {
        visible: card.known
        spacing: 10
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; primary: true; enabled: !worker.running
            text: card.tr("bootRecovery.once"); onClicked: card.request("boot-recovery-once", ({}))
        }
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; visible: card.onceDone
            text: card.tr("bootRecovery.restartNow"); onClicked: restartProcess.running = true
        }
    }
    Text { visible: card.fallbackRelevant; width: parent.width; text: card.tr("bootRecovery.fallbackTitle"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(14); font.bold: true }
    Text { visible: card.fallbackRelevant; width: parent.width; text: card.tr("bootRecovery.fallbackDesc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Text { visible: card.fallbackRelevant; width: parent.width; text: card.fallbackState(); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(13) }
    Row {
        visible: card.fallbackRelevant
        spacing: 10
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; primary: true; visible: !card.fallbackOn
            enabled: !worker.running && !!card.status && card.status.supported !== false
            text: card.tr("bootRecovery.enable"); onClicked: card.request("boot-fallback-set", ({enabled: true}))
        }
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; visible: card.fallbackOn; enabled: !worker.running
            text: card.tr("bootRecovery.disable"); onClicked: card.request("boot-fallback-set", ({enabled: false}))
        }
    }
    Text {
        visible: card.message.length > 0; width: parent.width; text: card.message; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.failed ? (card.settingsMenu ? card.settingsMenu.accentColor : "#fe6f2d") : (card.dark ? "#cccccc" : "#444444"); font.pixelSize: UiI.UiScale.px(13)
    }
}
