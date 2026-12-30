import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Power: low / very low / critical battery notifications (windoesnot-battery-watch) and the critical action.
Column {
    id: card
    property var settingsMenu: null
    property var power: ({})
    property var config: ({enabled: true, low: 20, verylow: 10, critical: 5, full: false, countdown: 60})
    property string actionError: ""
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property var actionChoices: ["auto", "hibernate", "hybrid-sleep", "poweroff"]
    readonly property var upowerNames: ({Hibernate: "hibernate", HybridSleep: "hybrid-sleep", PowerOff: "poweroff"})
    signal refreshRequested()
    width: parent ? parent.width : 650
    spacing: 12

    function tr(key) { return Lang.get(key, _lang) }
    function setValue(key, value) {
        setWorker.command = ["windoesnot-battery-watch", "set", key, String(value)]
        setWorker.running = true
    }
    function range(from, to) { var out = []; for (var i = from; i <= to; i++) out.push(i); return out }
    Component.onCompleted: loadWorker.running = true

    Process {
        id: loadWorker
        command: ["windoesnot-battery-watch", "config"]
        stdout: StdioCollector { id: loadOutput }
        onExited: (code) => { if (code === 0) { try { card.config = JSON.parse(loadOutput.text) } catch (error) {} } }
    }
    Process {
        id: setWorker
        stdout: StdioCollector { id: setOutput }
        onExited: (code) => {
            try { card.config = JSON.parse(setOutput.text) } catch (error) {}
            if (code !== 0) loadWorker.running = true
        }
    }
    Process {
        id: actionWorker
        property string choice: ""
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "battery-critical-set", JSON.stringify({action: choice})]
        stderr: StdioCollector { id: actionErrors }
        onExited: (code) => {
            card.actionError = code === 0 || code === 126 ? "" : (actionErrors.text || card.tr("power.criticalFailed")).trim()
            card.refreshRequested()
        }
    }

    Text { width: parent.width; text: card.tr("power.alerts"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(18); font.bold: true }
    Text { width: parent.width; text: card.tr("power.alertsDesc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Tools.SystemToolsToggle {
        settingsMenu: card.settingsMenu
        text: card.tr("power.alertsEnable")
        checked: card.config.enabled
        onToggled: card.setValue("enabled", checked)
    }
    Repeater {
        model: [{key: "low", from: 15, to: 50}, {key: "verylow", from: 6, to: 30}, {key: "critical", from: 3, to: 15}]
        delegate: Row {
            required property var modelData
            width: card.width; spacing: 15
            Text { text: card.tr("power.alert." + modelData.key) + " (%)"; width: parent.width - 120 - parent.spacing; anchors.verticalCenter: parent.verticalCenter
                   color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(14); elide: Text.ElideRight }
            Tools.SystemToolsChoice {
                settingsMenu: card.settingsMenu; width: 120; enabled: card.config.enabled
                model: card.range(modelData.from, modelData.to)
                currentIndex: Math.max(0, model.indexOf(card.config[modelData.key]))
                onActivated: function(index) { card.setValue(modelData.key, model[index]) }
            }
        }
    }
    Tools.SystemToolsToggle {
        settingsMenu: card.settingsMenu
        text: card.tr("power.alertFull")
        checked: card.config.full
        enabled: card.config.enabled
        onToggled: card.setValue("full", checked)
    }
    Row {
        width: parent.width; spacing: 15
        Text { text: card.tr("power.criticalAction"); width: parent.width - 260 - parent.spacing; anchors.verticalCenter: parent.verticalCenter
               color: card.dark ? "#cccccc" : "#444444"; font.pixelSize: UiI.UiScale.px(14); wrapMode: Text.WordWrap }
        Tools.SystemToolsChoice {
            settingsMenu: card.settingsMenu; width: 260; enabled: !actionWorker.running
            labelPrefix: "power.critical"; model: card.actionChoices
            currentIndex: card.actionChoices.indexOf(card.power.criticalPolicy || "")
            onActivated: function(index) { actionWorker.choice = card.actionChoices[index]; actionWorker.running = true }
        }
    }
    Text {
        width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.PlainText
        color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13)
        text: (card.power.criticalPolicy
              ? card.tr("power.criticalHint")
              : card.tr("power.criticalUnset") + " " + (card.upowerNames[card.power.criticalAction]
                    ? card.tr("power.critical." + card.upowerNames[card.power.criticalAction]) : (card.power.criticalAction || card.tr("power.stateUnknown"))))
    }
    Text { visible: card.actionError.length > 0; width: parent.width; text: card.actionError; wrapMode: Text.WordWrap
           color: card.settingsMenu ? card.settingsMenu.accentColor : "#fe6f2d"; font.pixelSize: UiI.UiScale.px(13) }
}
