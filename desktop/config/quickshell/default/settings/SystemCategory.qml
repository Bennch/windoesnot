import QtQuick
import "." as Tools
import "../i18n/Lang.js" as Lang

Column {
    id: page
    property var settingsMenu: null
    property int section: 0
    width: parent.width
    // Grouped layout: each tab is its own sidebar entry, so the switcher would only repeat the sidebar.
    readonly property bool tabsShown: !(settingsMenu && settingsMenu.navLayout === "grouped")
    height: (tabsShown ? sectionTabs.height + spacing : 0) + sectionLoader.height
    spacing: 18

    Tools.SegmentedTabs {
        id: sectionTabs
        visible: page.tabsShown
        width: parent.width
        settingsMenu: page.settingsMenu
        model: [page.tr("system.account"), page.tr("system.maintenance"), page.tr("system.kernel"), page.tr("system.diagnose")]
        currentIndex: page.section
        onActivated: (index) => page.section = index
    }

    Loader {
        id: sectionLoader
        width: parent.width
        // No explicit height: a Loader with a set size resizes its page to that size, and the page's own
        // height (content.height) then stays stuck at the first tab's value. Without it the Loader follows the page.
        sourceComponent: page.section === 0 ? accountPage : page.section === 1 ? maintenancePage : page.section === 2 ? kernelPage : diagnosePage
    }

    readonly property bool busy: sectionLoader.item && sectionLoader.item.busy === true
    readonly property var activeSection: sectionLoader.item

    Component { id: accountPage; Tools.AccountCategory { width: page.width; settingsMenu: page.settingsMenu } }
    Component { id: maintenancePage; Tools.MaintenanceCategory { width: page.width; settingsMenu: page.settingsMenu } }
    Component { id: diagnosePage; Tools.DiagnoseCategory { width: page.width; settingsMenu: page.settingsMenu } }
    Component { id: kernelPage; Tools.KernelCategory { width: page.width; settingsMenu: page.settingsMenu } }

    function tr(key) { return Lang.get(key, settingsMenu ? settingsMenu.uiLanguage : "de") }

    // Grouped Settings layout: an entry such as "Kernel & performance" opens this page with its tab preselected
    // (settingsMenu.navTab, -1 = none). The classic layout never sets it, so nothing changes there.
    function applyNavTab() {
        var tab = settingsMenu ? settingsMenu.navTab : -1
        if (typeof tab === "number" && tab >= 0 && tab <= 3) section = tab
    }
    Connections {
        target: page.settingsMenu
        ignoreUnknownSignals: true
        function onNavTabChanged() { page.applyNavTab() }
    }
    Component.onCompleted: applyNavTab()
}
