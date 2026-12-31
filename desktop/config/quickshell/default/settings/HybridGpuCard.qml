import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Maintenance & Kernel > Kernel: which graphics cards the computer has, which one draws the desktop, whether the
// dedicated GPU sleeps, and how to start one app on it. Read-only (hybrid_gpu.py); the only action is installing prime-run.
Column {
    id: card
    property var settingsMenu: null
    property var status: ({})
    property string error: ""
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property var gpus: (status && status.gpus) ? status.gpus : []
    readonly property var offload: (status && status.offload) ? status.offload : ({})
    readonly property bool known: gpus.length > 0
    readonly property bool hybrid: !!(status && status.hybrid)
    visible: known
    width: parent ? parent.width : 650
    spacing: 10

    function tr(key) { return Lang.get(key, _lang) }
    function kindLabel(kind) { return kind === "integrated" ? tr("gpu.integrated") : (kind === "discrete" ? tr("gpu.discrete") : tr("gpu.unknownKind")) }
    function refresh() { if (!detector.running) detector.running = true }
    function gpuLine(g) {
        var parts = [card.kindLabel(g.kind || "")]
        if (g.driver) parts.push(card.tr("gpu.driver") + " " + g.driver)
        if (status.desktopGpu && status.desktopGpu === g.slot) parts.push(card.tr("gpu.drawsDesktop"))
        return "• " + (g.name || "") + "\n   " + parts.join(" · ")
    }
    function hybridLine() {
        var first = status.desktopGpu
            ? card.tr(status.desktopOnDiscrete ? "gpu.desktopOnDiscrete" : "gpu.desktopOnIntegrated") + " (" + card.tr("gpu.source." + (status.desktopSource || "unknown")) + ")"
            : card.tr("gpu.desktopUnknown")
        var second = status.dgpuSleeps === true ? card.tr("gpu.sleeping") : (status.dgpuSleeps === false ? card.tr("gpu.awake") : card.tr("gpu.sleepUnknown"))
        return first + "\n" + second
    }
    function offloadText() {
        var out = card.tr("gpu.offloadIntro") + "\n\n    " + (offload.command || "") + "\n\n" + card.tr("gpu.offloadSteam")
        if (offload.alternative && offload.installable) out += "\n\n" + card.tr("gpu.offloadWithout") + "\n    " + offload.alternative
        return out
    }
    Component.onCompleted: refresh()

    Process {
        id: detector
        command: ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/hybrid_gpu.py"]
        stdout: StdioCollector { id: detectorOutput }
        onExited: (code) => {
            if (code !== 0) return
            try { card.status = JSON.parse(detectorOutput.text) || ({}) } catch (error) { card.status = ({}) }
        }
    }
    Process {
        id: installer
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "prime-install", "{}"]
        stdout: StdioCollector { id: installerOutput }
        onExited: (code) => {
            card.error = code === 0 ? "" : (code === 126 ? "" : card.tr("gpu.installFailed"))
            card.refresh()
        }
    }
    Tools.SystemToolsConfirm {
        id: confirmation
        settingsMenu: card.settingsMenu
        title: card.tr("systemTools.confirm")
        description: card.tr("gpu.installConfirm")
        onAccepted: installer.running = true
    }

    Text { width: parent.width; text: card.tr("gpu.title"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(18); font.bold: true }
    Text { width: parent.width; text: card.tr(card.hybrid ? "gpu.hybridDesc" : "gpu.singleDesc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Repeater {
        model: card.gpus
        Text {
            required property var modelData
            width: card.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
            color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(13)
            text: card.gpuLine(modelData)
        }
    }
    Text {
        visible: card.hybrid; width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(13)
        text: card.hybridLine()
    }
    Text {
        visible: card.hybrid && !!card.offload.command; width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13)
        text: card.offloadText()
    }
    Tools.SystemToolsButton {
        settingsMenu: card.settingsMenu; primary: true
        visible: card.hybrid && !!card.offload.installable
        enabled: !installer.running
        text: card.tr("gpu.install"); onClicked: confirmation.open()
    }
    Text { visible: card.hybrid; width: parent.width; text: card.tr("gpu.noSwitch"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#999999" : "#666666"; font.pixelSize: UiI.UiScale.px(12) }
    Text { visible: card.error.length > 0; width: parent.width; text: card.error; wrapMode: Text.WordWrap
           color: card.settingsMenu ? card.settingsMenu.accentColor : "#fe6f2d"; font.pixelSize: UiI.UiScale.px(13) }
}
