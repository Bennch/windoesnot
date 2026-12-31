import QtQuick
import Quickshell
import "." as Tools
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Small pages of the experimental grouped Settings layout. Each one stacks EXISTING cards (the same components the classic
// pages use, nothing is copied or removed there). The page is chosen by settingsMenu.currentCategory = "nav_<kind>".
Column {
    id: page
    property var settingsMenu: null
    readonly property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property string category: settingsMenu ? String(settingsMenu.currentCategory) : ""
    readonly property string kind: category.indexOf("nav_") === 0 ? category.substring(4) : ""
    width: parent ? parent.width : 650
    spacing: 18

    function tr(key) { return Lang.get(key, _lang) }
    function openTool(command) { Quickshell.execDetached(["setsid", "-f"].concat(command)) }
    function openEntry(id) { if (settingsMenu && settingsMenu.openNavEntry) settingsMenu.openNavEntry(id) }

    // No explicit Loader height (same reason as in SystemCategory): the Loader follows the page it holds.
    Loader {
        id: body
        width: page.width
        sourceComponent: page.kind === "start" ? startPage
            : page.kind === "notifications" ? notificationsPage
            : page.kind === "printers" ? printersPage
            : page.kind === "network" ? networkPage
            : page.kind === "gaming" ? gamingPage : null
    }

    Component { id: startPage; Tools.StartOrbSettings { width: page.width; settingsMenu: page.settingsMenu } }
    Component { id: notificationsPage; Tools.NotificationSettings { width: page.width; settingsMenu: page.settingsMenu } }
    Component { id: printersPage; Tools.PrinterCategory { width: page.width; settingsMenu: page.settingsMenu } }

    // Connectivity check (classic: Info) plus the places where network, Bluetooth and sound are set up (taskbar panels).
    Component {
        id: networkPage
        Column {
            width: page.width
            spacing: 16
            Tools.ConnectivityCard { width: parent.width; settingsMenu: page.settingsMenu }
            Text {
                width: parent.width
                text: page.tr("navpages.panelsHint")
                font.pixelSize: UiI.UiScale.px(12)
                color: page.dark ? "#aaaaaa" : "#555555"
                wrapMode: Text.WordWrap
            }
            Row {
                spacing: 10
                Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: page.tr("diagnose.open.network"); onClicked: page.openTool(["windoesnot-network"]) }
                Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: page.tr("diagnose.open.bluetooth"); onClicked: page.openTool(["windoesnot-bluetooth"]) }
                Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: page.tr("diagnose.open.audio"); onClicked: page.openTool(["windoesnot-audio"]) }
            }
        }
    }

    // Graphics card (classic: Maintenance & Kernel > Kernel) and a way to the kernel tab where the scheduler and EAC live.
    Component {
        id: gamingPage
        Column {
            width: page.width
            spacing: 16
            Tools.HybridGpuCard { width: parent.width; settingsMenu: page.settingsMenu }
            Text {
                width: parent.width
                text: page.tr("navpages.gamingHint")
                font.pixelSize: UiI.UiScale.px(12)
                color: page.dark ? "#aaaaaa" : "#555555"
                wrapMode: Text.WordWrap
            }
            Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: page.tr("navpages.openKernel"); onClicked: page.openEntry("kernel") }
        }
    }
}
