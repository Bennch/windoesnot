import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Settings > Input, language & time > Date and time: "Detect my time zone". Nothing is sent until the button is pressed; the
// result is shown first and only applied after a second click (the same path as the time zone list: settingsMenu.timeZone).
Column {
    id: card
    property var settingsMenu: null
    property string detected: ""
    property string error: ""
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    width: parent ? parent.width : 650
    spacing: 10

    function tr(key) { return Lang.get(key, _lang) }

    Process {
        id: detector
        command: ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/timezone_geo.py", "detect"]
        stdout: StdioCollector { id: detectorOutput }
        onExited: (code) => {
            var data = ({})
            try { data = JSON.parse(detectorOutput.text) || ({}) } catch (error) {}
            card.detected = data.timezone ? data.timezone : ""
            card.error = card.detected !== "" ? "" : card.tr(data.error === "offline" ? "tzdetect.offline" : "tzdetect.failed")
        }
    }

    Text { width: parent.width; text: card.tr("tzdetect.title"); wrapMode: Text.WordWrap; color: card.dark ? "#eeeeee" : "#202020"; font.pixelSize: UiI.UiScale.px(16); font.bold: true }
    Text { width: parent.width; text: card.tr("tzdetect.desc"); wrapMode: Text.WordWrap; textFormat: Text.PlainText; color: card.dark ? "#bbbbbb" : "#555555"; font.pixelSize: UiI.UiScale.px(13) }
    Row {
        spacing: 10
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; enabled: !detector.running
            text: card.tr("tzdetect.button"); onClicked: { card.detected = ""; card.error = ""; detector.running = true }
        }
        Tools.SystemToolsButton {
            settingsMenu: card.settingsMenu; primary: true; visible: card.detected !== ""
            enabled: !!card.settingsMenu && card.settingsMenu.timeZone !== card.detected
            text: card.tr("tzdetect.apply") + " " + card.detected
            onClicked: if (card.settingsMenu) card.settingsMenu.timeZone = card.detected
        }
    }
    Text { visible: card.error.length > 0; width: parent.width; text: card.error; wrapMode: Text.WordWrap
           color: card.settingsMenu ? card.settingsMenu.accentColor : "#fe6f2d"; font.pixelSize: UiI.UiScale.px(13) }
}
