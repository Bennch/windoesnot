import QtQuick
import QtQuick.Controls
import "." as Tools
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

Item {
    id: page
    property var settingsMenu: null
    property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property color foreground: dark ? "#eeeeee" : "#202020"
    readonly property color secondary: dark ? "#bbbbbb" : "#555555"
    property bool autoLoad: true
    property bool busy: false
    property bool ready: false
    property var state: ({battery: null, profiles: [], currentProfile: "", profilesAvailable: false})
    property string profileError: ""
    // Idle and lock: seconds, 0 = never. The choice lists mirror CHOICES in desktop/lib/windoesnot/idle_config.py.
    property var idle: ({battery: {dim: 180, lock: 300, screen_off: 360, sleep: 900}, ac: {dim: 300, lock: 600, screen_off: 660, sleep: 0}, require_password: true})
    property bool idleExists: false
    property bool idleCustom: false
    property string idleError: ""
    readonly property var idleSteps: ["dim", "lock", "screen_off", "sleep"]
    readonly property var idleChoices: ({
        dim: [0, 60, 120, 180, 300, 600, 900, 1800],
        lock: [0, 60, 120, 180, 300, 600, 900, 1800, 3600],
        screen_off: [0, 60, 120, 180, 300, 360, 600, 660, 900, 1800, 3600],
        sleep: [0, 300, 600, 900, 1800, 3600, 7200]})
    // Lid and power button (systemd-logind). Values mirror system_tools.py; the defaults shown are systemd's own.
    property var policy: ({lid_battery: "sleep", lid_ac: "sleep", lid_docked: "nothing", power_key: "shutdown", canHibernate: false})
    property string policyError: ""
    readonly property var recommendedPolicy: ({lid_battery: "sleep", lid_ac: "sleep", lid_docked: "nothing", power_key: "sleep"})
    readonly property var lidChoices: policy.canHibernate ? ["sleep", "hibernate", "nothing", "shutdown"] : ["sleep", "nothing", "shutdown"]
    readonly property var keyChoices: policy.canHibernate ? ["sleep", "hibernate", "shutdown", "ask"] : ["sleep", "shutdown", "ask"]
    readonly property bool hasBattery: !!state.battery
    // New section/row look only in the experimental grouped Settings layout (docs/SETTINGS-LAYOUT.md); classic stays as it was.
    readonly property bool grouped: !!(settingsMenu && settingsMenu.navLayout === "grouped")
    width: parent ? parent.width : 650
    height: content.height

    function tr(key) { return Lang.get(key, _lang) }
    function samePolicy(a, b) { return a.lid_battery === b.lid_battery && a.lid_ac === b.lid_ac && a.lid_docked === b.lid_docked && a.power_key === b.power_key }
    function acceptStatus(data) { state = data; ready = true }
    function refresh() {
        busy = true
        statusWorker.command = ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/system_tools.py", "power-status", "{}"]
        statusWorker.running = true
        idleReader.command = ["windoesnot-bounded", "8", "windoesnot-idle", "get"]
        idleReader.running = true
        policyReader.command = ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/system_tools.py", "power-policy-status", "{}"]
        policyReader.running = true
    }
    function acceptIdle(data) { idle = data.settings; idleCustom = data.custom === true; idleExists = data.exists === true }
    function acceptPolicy(data) { policy = data }
    function setIdle(source, step, value) {
        var next = JSON.parse(JSON.stringify(idle))
        if (source === "require_password") next.require_password = value
        else if (source !== "all") next[source][step] = value
        idle = next
        idleError = ""
        console.log("[power] idle settings changed", source, step, value)
        idleWriter.command = ["windoesnot-bounded", "15", "windoesnot-idle", "set", JSON.stringify(next)]
        idleWriter.running = true
    }
    function setPolicy(name, value) {
        var next = {lid_battery: policy.lid_battery, lid_ac: policy.lid_ac, lid_docked: policy.lid_docked, power_key: policy.power_key}
        if (name === "all") next = JSON.parse(JSON.stringify(value))
        else next[name] = value
        policyError = ""
        console.log("[power] lid and power button policy", name, value)
        policyWriter.command = ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "power-policy-set", JSON.stringify(next)]
        policyWriter.running = true
    }
    Component.onCompleted: if (autoLoad) refresh()

    function batteryStateLabel(value) {
        const key = {charging: "power.stateCharging", discharging: "power.stateDischarging",
            "fully-charged": "power.stateFull", "pending-charge": "power.stateCharging",
            "pending-discharge": "power.stateDischarging"}[value]
        return key ? page.tr(key) : (value || page.tr("power.stateUnknown"))
    }

    function setProfile(name) {
        if (page.busy || profileWorker.running) return
        profileWorker.command = ["windoesnot-bounded", "8", "/usr/bin/powerprofilesctl", "set", name]
        profileWorker.running = true
    }

    Process {
        id: statusWorker
        stdout: StdioCollector { id: statusOutput }
        onExited: (code) => {
            busy = false
            if (code === 0) {
                try { page.acceptStatus(JSON.parse(statusOutput.text)) } catch (error) {}
            }
        }
    }

    Process {
        id: idleReader
        stdout: StdioCollector { id: idleReaderOutput }
        onExited: (code) => { if (code === 0) { try { page.acceptIdle(JSON.parse(idleReaderOutput.text)) } catch (error) {} } }
    }
    Process {
        id: idleWriter
        stdout: StdioCollector { id: idleWriterOutput }
        onExited: (code) => {
            if (code === 0) { try { page.acceptIdle(JSON.parse(idleWriterOutput.text)) } catch (error) {} }
            else page.idleError = page.tr("power.idle.failed")
        }
    }
    Process {
        id: policyReader
        stdout: StdioCollector { id: policyReaderOutput }
        onExited: (code) => { if (code === 0) { try { page.acceptPolicy(JSON.parse(policyReaderOutput.text)) } catch (error) {} } }
    }
    Process {
        id: policyWriter
        stdout: StdioCollector { id: policyWriterOutput }
        onExited: (code) => {
            if (code !== 0) page.policyError = page.tr("power.lid.failed")
            policyReader.running = true
        }
    }

    Process {
        id: profileWorker
        stdout: StdioCollector { id: profileOutput }
        stderr: StdioCollector { id: profileErrors }
        onExited: (code) => {
            page.profileError = code === 0 ? "" : (profileErrors.text || profileOutput.text || page.tr("power.profileFailed")).trim()
            page.refresh()
        }
    }

    component Note: Text {
        width: parent.width
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
        color: page.secondary
        font.pixelSize: UiI.UiScale.px(13)
    }
    component Heading: Text {
        width: parent.width
        wrapMode: Text.WordWrap
        color: page.foreground
        font.pixelSize: UiI.UiScale.px(18)
        font.bold: true
    }

    Column {
        id: content
        width: parent.width
        spacing: 20

        Note { text: page.tr("power.intro") }
        Tools.SettingsSpinner { width: 32; height: 32; running: page.busy; visible: running; color: settingsMenu ? settingsMenu.accentColor : "#fe6f2d" }

        // Classic layout: the tray toggle sits above the battery heading as before. Grouped layout: the same switch is a
        // row inside the "Battery" section below (same property, same handler).
        Tools.SystemToolsToggle {
            visible: !page.grouped
            settingsMenu: page.settingsMenu
            text: page.tr("power.trayToggle")
            checked: !!(page.settingsMenu && page.settingsMenu.showBatteryTray)
            onToggled: if (page.settingsMenu) page.settingsMenu.showBatteryTray = checked
        }
        Note { visible: !page.grouped; text: page.tr("apps.batteryTrayDesc") }

        // Sections: classic layout renders them like the old page (heading + controls); grouped layout shows a muted
        // header above a rounded container (settings/SettingsSection.qml).
        Tools.SettingsSection {
            settingsMenu: page.settingsMenu
            title: page.tr("power.battery")
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: !page.ready && page.busy; text: page.tr("systemTools.loading") }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.ready && !page.state.battery; text: page.tr("power.noBattery") }
            Rectangle {
                visible: page.ready && !!page.state.battery
                width: parent.width
                height: batteryRows.height + 32
                radius: page.grouped ? 0 : (settingsMenu ? settingsMenu.borderRadius : 10)
                color: page.grouped ? "transparent" : (page.dark ? "#141414" : "#f5f5f5")
                border.width: page.grouped ? 0 : 1
                border.color: page.dark ? "#3a3a3a" : "#d0d0d0"
                Column {
                    id: batteryRows
                    x: 16; y: 16; width: parent.width - 32; spacing: 8
                    Text {
                        text: (page.state.battery ? page.state.battery.percentage : "0") + "%"
                        color: page.foreground
                        font.pixelSize: UiI.UiScale.px(28)
                        font.bold: true
                    }
                    Note { text: page.state.battery ? page.batteryStateLabel(page.state.battery.state) : "" }
                    Note {
                        readonly property string remaining: page.state.battery && page.state.battery.state === "charging" && page.state.battery.timeToFull
                            ? page.tr("power.timeToFull") + " " + page.state.battery.timeToFull
                            : (page.state.battery && page.state.battery.timeToEmpty ? page.tr("power.timeToEmpty") + " " + page.state.battery.timeToEmpty : "")
                        visible: remaining.length > 0
                        text: remaining
                    }
                }
            }
            Tools.SettingsRow {
                visible: page.grouped
                settingsMenu: page.settingsMenu
                title: page.tr("power.trayToggle")
                description: page.tr("apps.batteryTrayDesc")
                Tools.SystemToolsToggle {
                    width: 50
                    settingsMenu: page.settingsMenu
                    checked: !!(page.settingsMenu && page.settingsMenu.showBatteryTray)
                    onToggled: if (page.settingsMenu) page.settingsMenu.showBatteryTray = checked
                }
            }
        }

        Tools.SettingsSection {
            settingsMenu: page.settingsMenu
            title: page.tr("power.profile")
            Tools.SettingsNote { settingsMenu: page.settingsMenu; text: page.tr("power.profileHint") }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.ready && !page.state.profilesAvailable; text: page.tr("power.profileUnavailable") }
            Tools.SettingsRow {
                visible: page.ready && page.state.profilesAvailable
                settingsMenu: page.settingsMenu
                leftControl: true
                Row {
                    spacing: 10
                    Repeater {
                        model: ["power-saver", "balanced", "performance"]
                        delegate: Rectangle {
                            required property string modelData
                            // a plan the hardware driver does not offer stays visible but greyed out
                            readonly property bool supported: page.state.profiles.indexOf(modelData) >= 0
                            readonly property bool active: supported && page.state.currentProfile === modelData
                            width: page.grouped ? 130 : 140
                            height: 35
                            radius: 6
                            color: active ? (settingsMenu ? settingsMenu.accentColor : "#fe6f2d") : (page.dark ? "#2a2a2a" : "#f0f0f0")
                            border.width: 1
                            border.color: page.dark ? "#3a3a3a" : "#d0d0d0"
                            opacity: !supported ? 0.4 : (profileWorker.running ? 0.5 : 1)
                            Behavior on color { ColorAnimation { duration: 150 } }
                            Text {
                                anchors.centerIn: parent
                                text: page.tr("power.profile." + modelData)
                                color: active ? "#ffffff" : (page.dark ? "#ffffff" : "#1a1a1a")
                                font.pixelSize: UiI.UiScale.px(12)
                            }
                            MouseArea {
                                anchors.fill: parent
                                enabled: supported && !profileWorker.running
                                cursorShape: supported ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: page.setProfile(modelData)
                            }
                        }
                    }
                }
            }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.ready && page.state.profilesAvailable && page.state.profiles.indexOf("performance") < 0; text: page.tr("power.performanceMissing") }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.profileError.length > 0; text: page.profileError; textColor: settingsMenu ? settingsMenu.accentColor : "#fe6f2d" }
        }

        Tools.SettingsSection {
            settingsMenu: page.settingsMenu
            title: page.tr("power.idle.title")
            Tools.SettingsNote { settingsMenu: page.settingsMenu; text: page.tr("power.idle.hint") }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: !page.idleExists; text: page.tr("power.idle.off") }
            Tools.SettingsRow {
                visible: !page.idleExists
                settingsMenu: page.settingsMenu
                leftControl: true
                Tools.SystemToolsButton {
                    settingsMenu: page.settingsMenu
                    text: page.tr("power.idle.enable")
                    onClicked: page.setIdle("all", "", 0)
                }
            }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.idleCustom; text: page.tr("power.idle.custom"); textColor: settingsMenu ? settingsMenu.accentColor : "#fe6f2d" }
            Tools.SettingsRow {
                visible: page.idleExists
                settingsMenu: page.settingsMenu
                Row {
                    spacing: 10
                    Note { visible: page.hasBattery; width: 180; text: page.tr("power.idle.onBattery") }
                    Note { width: 180; text: page.tr("power.idle.pluggedIn") }
                }
            }
            Repeater {
                model: page.idleExists ? page.idleSteps : []
                delegate: Tools.SettingsRow {
                    required property string modelData
                    settingsMenu: page.settingsMenu
                    title: page.tr("power.idle." + modelData)
                    Row {
                        spacing: 10
                        Tools.SystemToolsChoice {
                            visible: page.hasBattery
                            settingsMenu: page.settingsMenu; width: 180
                            labelPrefix: "power.idle.time"
                            model: page.idleChoices[modelData]
                            currentIndex: Math.max(0, model.indexOf(page.idle.battery[modelData]))
                            onActivated: function(index) { page.setIdle("battery", modelData, model[index]) }
                        }
                        Tools.SystemToolsChoice {
                            settingsMenu: page.settingsMenu; width: 180
                            labelPrefix: "power.idle.time"
                            model: page.idleChoices[modelData]
                            currentIndex: Math.max(0, model.indexOf(page.idle.ac[modelData]))
                            onActivated: function(index) { page.setIdle("ac", modelData, model[index]) }
                        }
                    }
                }
            }
            Tools.SystemToolsToggle {
                visible: page.idleExists && !page.grouped
                settingsMenu: page.settingsMenu
                text: page.tr("power.idle.password")
                checked: page.idle.require_password
                onToggled: page.setIdle("require_password", "", checked)
            }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.idleExists && !page.grouped; text: page.tr("power.idle.passwordHint") }
            Tools.SettingsRow {
                visible: page.idleExists && page.grouped
                settingsMenu: page.settingsMenu
                title: page.tr("power.idle.password")
                description: page.tr("power.idle.passwordHint")
                Tools.SystemToolsToggle {
                    width: 50
                    settingsMenu: page.settingsMenu
                    checked: page.idle.require_password
                    onToggled: page.setIdle("require_password", "", checked)
                }
            }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.idleError.length > 0; text: page.idleError; textColor: settingsMenu ? settingsMenu.accentColor : "#fe6f2d" }
        }

        Tools.SettingsSection {
            settingsMenu: page.settingsMenu
            title: page.tr("power.lid.title")
            Tools.SettingsNote { settingsMenu: page.settingsMenu; text: page.tr("power.lid.hint") }
            Tools.SettingsRow {
                visible: !page.samePolicy(page.policy, page.recommendedPolicy)
                settingsMenu: page.settingsMenu
                leftControl: true
                Tools.SystemToolsButton {
                    settingsMenu: page.settingsMenu
                    text: page.tr("power.lid.recommended")
                    onClicked: page.setPolicy("all", page.recommendedPolicy)
                }
            }
            Repeater {
                model: page.hasBattery ? ["lid_battery", "lid_ac", "lid_docked"] : ["lid_ac", "lid_docked"]
                delegate: Tools.SettingsRow {
                    required property string modelData
                    settingsMenu: page.settingsMenu
                    title: page.tr("power.lid." + modelData)
                    Tools.SystemToolsChoice {
                        settingsMenu: page.settingsMenu; width: 260
                        labelPrefix: "power.action"
                        model: page.lidChoices
                        currentIndex: Math.max(0, model.indexOf(page.policy[modelData]))
                        onActivated: function(index) { page.setPolicy(modelData, model[index]) }
                    }
                }
            }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; text: page.tr("power.lid.dockedHint") }
            Tools.SettingsRow {
                settingsMenu: page.settingsMenu
                title: page.tr("power.key.label")
                Tools.SystemToolsChoice {
                    settingsMenu: page.settingsMenu; width: 260
                    labelPrefix: "power.action"
                    model: page.keyChoices
                    currentIndex: Math.max(0, model.indexOf(page.policy.power_key))
                    onActivated: function(index) { page.setPolicy("power_key", model[index]) }
                }
            }
            Tools.SettingsNote { settingsMenu: page.settingsMenu; visible: page.policyError.length > 0; text: page.policyError; textColor: settingsMenu ? settingsMenu.accentColor : "#fe6f2d" }
        }

        // The two cards keep their own look and headings; the grouped layout only adds a muted header above them.
        Tools.SettingsSection {
            settingsMenu: page.settingsMenu
            title: page.tr("power.section.more")
            framed: false
            plainHeader: false
            visible: page.ready
            Tools.BatteryAlertsCard { visible: page.ready && !!page.state.battery; settingsMenu: page.settingsMenu; power: page.state; onRefreshRequested: page.refresh() }
            Tools.HibernateCard { visible: page.ready; settingsMenu: page.settingsMenu; status: page.state.hibernate || ({}); onRefreshRequested: page.refresh() }
        }
    }
}
