import QtQuick
import QtQuick.Controls
import Quickshell.Io
import "." as Tools
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Security overview: one traffic light plus one row per protection. Read-only; the data comes from
// security_status.py (no root). The buttons only jump to the page or tool that changes the setting.
Column {
    id: page
    property var settingsMenu: null
    property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property color cardColor: dark ? "#232323" : "#f4f4f4"
    readonly property color lineColor: dark ? "#3a3a3a" : "#d6d6d6"
    readonly property color textColor: dark ? "#ffffff" : "#1a1a1a"
    readonly property color mutedColor: dark ? "#aaaaaa" : "#666666"
    readonly property color okColor: "#3aa655"
    readonly property color warnColor: "#e8a020"
    readonly property color badColor: "#cc4444"
    property bool autoLoad: true
    property bool busy: false
    property bool ready: false
    property bool failedToLoad: false
    property var status: ({level: "unknown", items: []})
    width: parent ? parent.width : 650
    spacing: 16

    function tr(key) { return Lang.get("security." + key, _lang) }
    function stateColor(state) { return state === "ok" ? okColor : (state === "warn" ? warnColor : (state === "bad" ? badColor : mutedColor)) }
    function detailText(entry) {
        var parts = String(entry.detail).split(":")
        return tr("d." + entry.id + "." + parts[0]).replace("%1", parts.length > 1 ? parts.slice(1).join(":") : "")
    }
    // Where the setting lives: a Settings page, or a tool of its own. Items without a target show no button.
    readonly property var pages: ({ updates: "updates", backups: "backups", restore_points: "backups", screen_lock: "power", password: "maintenance", fingerprint: "maintenance" })
    readonly property var pageLabels: ({ updates: "updates", backups: "backups", restore_points: "backups", screen_lock: "power", password: "account", fingerprint: "account" })
    readonly property var tools: ({ firewall: ["windoesnot-open-network", "--page", "firewall"], dns: ["windoesnot-open-network", "--page", "dns"] })
    function hasTarget(id) { return pages[id] !== undefined || tools[id] !== undefined }
    function openItem(id) {
        if (pages[id]) { settingsMenu.currentCategory = pages[id]; return }
        if (tools[id]) { openApp.command = tools[id]; openApp.running = true; settingsMenu.visible = false }
    }
    // Protection level (sysctl hardening): status is read without root, changing it goes through pkexec + confirm dialog.
    property var hardening: ({level: "unknown", active: null, keys: 0, matching: 0})
    property bool hardeningBusy: false
    property string pendingLevel: ""
    property string hardeningResult: ""
    readonly property var hardeningLevels: ["default", "standard", "strict", "maximum"]
    function hardeningName(level) { return tr("hardening.level." + level) }
    function runHardening(command) {
        if (hardeningBusy) return
        hardeningBusy = true
        hardeningWorker.command = command
        hardeningWorker.running = true
    }
    function askLevel(level) {
        if (level === hardening.level || hardeningBusy) return
        pendingLevel = level
        hardeningConfirm.open()
    }
    function loadHardening() { runHardening(["python3", "-I", "/usr/lib/windoesnot/system_tools.py", "hardening-status", "{}"]) }
    function refresh() { if (busy) return; busy = true; failedToLoad = false; probe.running = true; loadHardening(); loadSecureBoot() }
    Component.onCompleted: if (autoLoad) refresh()

    Process {
        id: probe
        command: ["python3", "-I", "/usr/lib/windoesnot/security_status.py"]
        stdout: StdioCollector { id: probeOut }
        onExited: function(code) {
            page.busy = false
            try { page.status = JSON.parse(probeOut.text); page.ready = code === 0 } catch (e) { page.failedToLoad = true }
            if (code !== 0) page.failedToLoad = true
        }
    }
    Process { id: openApp }
    Process {
        id: hardeningWorker
        stdout: StdioCollector { id: hardeningOut }
        onExited: function(code) {
            page.hardeningBusy = false
            var data = {}
            try { data = JSON.parse(hardeningOut.text) } catch (e) {}
            if (command.indexOf("hardening-status") >= 0) {
                if (code === 0 && data.level) page.hardening = data
                return
            }
            if (code === 0 && !data.error) page.hardeningResult = page.tr(data.reboot === true ? "hardening.doneRestart" : "hardening.done")
            else page.hardeningResult = Lang.get(code === 126 ? "systemTools.cancelled" : "systemTools.failed", page._lang)
            page.refresh()
        }
    }
    Tools.SystemToolsConfirm {
        id: hardeningConfirm
        settingsMenu: page.settingsMenu
        title: page.tr("hardening.confirm")
        description: page.tr("hardening.confirmBody").replace("%1", page.hardeningName(page.pendingLevel)) + "\n\n"
            + page.tr("hardening.desc." + page.pendingLevel)
            + (page.pendingLevel === "maximum" ? "\n\n" + page.tr("hardening.warnMaximum") : "")
            + "\n\n" + page.tr("hardening.restart")
        confirmText: page.tr("hardening.apply")
        destructive: page.pendingLevel === "maximum"
        onAccepted: { page.hardeningResult = ""; page.runHardening(["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "hardening-set", JSON.stringify({level: page.pendingLevel})]) }
    }

    // Secure Boot (opt in, never automatic): status is read without root; every step is one pkexec call after a confirm dialog.
    property var sb: ({})
    property bool sbBusy: false
    property string sbPending: ""
    property string sbResult: ""
    readonly property var sbSteps: ["create-keys", "enroll-keys", "sign-all", "verify"]
    readonly property var sbPlan: sb.plan ? sb.plan : ({steps: [], blocked: "", next: "", complete: false})
    function sbStep(id) {
        for (var i = 0; i < sbPlan.steps.length; i++) if (sbPlan.steps[i].id === id) return sbPlan.steps[i]
        return ({done: false, blocked: ""})
    }
    function sbReason(code) {
        var parts = String(code).split(":")
        return tr("sb.blocked." + parts[0]).replace("%1", parts.length > 1 ? parts[1] : "")
    }
    function sbCanRun(id) { var step = sbStep(id); return !sbBusy && step.blocked === "" && (id === "verify" ? step.blocked === "" && !!(sb.status && sb.status.keys_present) : id === sbPlan.next) }
    function runSecureBoot(command) {
        if (sbBusy) return
        sbBusy = true
        sbWorker.command = command
        sbWorker.running = true
    }
    function loadSecureBoot() { runSecureBoot(["python3", "-I", "/usr/lib/windoesnot/system_tools.py", "secureboot-status", "{}"]) }
    function askSbStep(id) { if (!sbCanRun(id)) return; sbPending = id; sbConfirm.open() }
    Process {
        id: sbWorker
        stdout: StdioCollector { id: sbOut }
        onExited: function(code) {
            page.sbBusy = false
            var data = {}
            try { data = JSON.parse(sbOut.text) } catch (e) {}
            if (command.indexOf("secureboot-status") >= 0) {
                if (code === 0 && data.plan) page.sb = data
                return
            }
            if (code === 0 && !data.error) page.sbResult = page.tr(data.step === "verify" ? (data.ok ? "sb.verifyOk" : "sb.verifyBad") : (data.reboot === true ? "sb.doneRestart" : "sb.done"))
            else page.sbResult = Lang.get(code === 126 ? "systemTools.cancelled" : "systemTools.failed", page._lang)
            page.loadSecureBoot()
        }
    }
    Tools.SystemToolsConfirm {
        id: sbConfirm
        settingsMenu: page.settingsMenu
        title: page.tr("sb.confirm." + page.sbPending)
        description: page.tr("sb.what." + page.sbPending)
            + (page.sbPending === "enroll-keys" ? "\n\n" + page.tr("sb.restart") : "")
            + (page.sbPending !== "verify" && page.sb.status && page.sb.status.windows ? "\n\n" + page.tr("sb.bitlocker") : "")
        confirmText: page.tr("sb.run." + page.sbPending)
        destructive: page.sbPending === "enroll-keys"
        onAccepted: { page.sbResult = ""; page.runSecureBoot(["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "secureboot-step", JSON.stringify({step: page.sbPending})]) }
    }

    component Card: Rectangle {
        default property alias rows: rowColumn.data
        width: parent.width; height: rowColumn.height + 2; radius: 8
        color: page.cardColor; border.color: page.lineColor; border.width: 1; clip: true
        Column { id: rowColumn; x: 1; y: 1; width: parent.width - 2 }
    }
    component Line: Rectangle { width: parent.width; height: 1; color: page.lineColor }
    component Pill: Rectangle {
        property string label: ""
        property color tint: page.mutedColor
        implicitWidth: pillText.implicitWidth + 20; implicitHeight: 24; radius: 12
        color: Qt.rgba(tint.r, tint.g, tint.b, 0.2)
        Text { id: pillText; anchors.centerIn: parent; text: parent.label; font.pixelSize: UiI.UiScale.px(12); font.bold: true; color: parent.tint }
    }

    Text { text: page.tr("title"); font.pixelSize: UiI.UiScale.px(18); font.bold: true; color: page.textColor }
    Text { width: parent.width; text: page.tr("intro"); wrapMode: Text.WordWrap; color: page.mutedColor; font.pixelSize: UiI.UiScale.px(13) }
    Text { visible: page.failedToLoad; text: page.tr("error"); color: page.badColor }

    // Traffic light
    Rectangle {
        visible: page.ready
        width: parent.width; height: summaryText.implicitHeight + 28; radius: 8
        color: Qt.rgba(page.stateColor(page.status.level).r, page.stateColor(page.status.level).g, page.stateColor(page.status.level).b, 0.12)
        border.color: page.stateColor(page.status.level); border.width: 1
        Text {
            id: summaryText; x: 14; y: 14; width: parent.width - 28; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(14); font.bold: true; color: page.textColor
            text: page.tr("level." + page.status.level)
        }
    }
    Tools.SystemToolsButton { settingsMenu: page.settingsMenu; primary: true; enabled: !page.busy; text: page.busy ? page.tr("checking") : page.tr("recheck"); onClicked: page.refresh() }

    Card {
        visible: page.ready
        Repeater {
            model: page.status.items
            Column {
                required property var modelData
                required property int index
                width: parent.width
                Line { visible: index > 0 }
                Item {
                    width: parent.width; height: 44
                    Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: page.tr("item." + modelData.id); font.pixelSize: UiI.UiScale.px(13); color: page.textColor }
                    Pill {
                        anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                        tint: page.stateColor(modelData.state)
                        label: page.tr("state." + modelData.state)
                    }
                }
                Text {
                    x: 14; width: parent.width - 28; bottomPadding: openButton.visible ? 6 : 10; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor
                    text: page.detailText(modelData)
                }
                Item {
                    id: openButton
                    visible: page.hasTarget(modelData.id)
                    width: parent.width; height: visible ? 46 : 0
                    Tools.SystemToolsButton {
                        x: 14; y: 0; settingsMenu: page.settingsMenu
                        text: page.tr("open." + (page.pageLabels[modelData.id] ? page.pageLabels[modelData.id] : modelData.id))
                        onClicked: page.openItem(modelData.id)
                    }
                }
            }
        }
    }
    // Protection level card: the four choices are buttons, the active one is filled with the accent color.
    Card {
        Column {
            x: 14; width: parent.width - 28; spacing: 10; topPadding: 14; bottomPadding: 14
            Text { text: page.tr("hardening.title"); font.pixelSize: UiI.UiScale.px(15); font.bold: true; color: page.textColor }
            Text { width: parent.width; text: page.tr("hardening.intro"); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
            Text {
                width: parent.width; font.pixelSize: UiI.UiScale.px(13); font.bold: true; color: page.textColor
                text: page.tr("hardening.current").replace("%1", page.hardeningName(page.hardening.level))
            }
            Flow {
                width: parent.width; spacing: 8
                Repeater {
                    model: page.hardeningLevels
                    Tools.SystemToolsButton {
                        required property string modelData
                        settingsMenu: page.settingsMenu
                        primary: modelData === page.hardening.level
                        enabled: !page.hardeningBusy
                        text: page.hardeningName(modelData)
                        onClicked: page.askLevel(modelData)
                    }
                }
            }
            Text {
                visible: page.hardeningLevels.indexOf(page.hardening.level) >= 0
                width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor
                text: page.tr("hardening.desc." + page.hardening.level)
            }
            Text {
                visible: page.hardening.active === false
                width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.warnColor
                text: page.tr("hardening.partial").replace("%1", String(page.hardening.matching)).replace("%2", String(page.hardening.keys))
            }
            Text { width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.warnColor; text: page.tr("hardening.warnMaximum") }
            Text { visible: page.hardeningResult !== ""; width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.textColor; text: page.hardeningResult }
        }
    }
    // Secure Boot card: opt-in wizard, one confirmed step at a time. Nothing runs by itself.
    Card {
        visible: page.sb.plan !== undefined
        Column {
            x: 14; width: parent.width - 28; spacing: 10; topPadding: 14; bottomPadding: 14
            Text { text: page.tr("sb.title"); font.pixelSize: UiI.UiScale.px(15); font.bold: true; color: page.textColor }
            Text { width: parent.width; text: page.tr("sb.intro"); wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor }
            Text {
                width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(13); font.bold: true; color: page.textColor
                text: page.sbPlan.blocked !== "" ? page.sbReason(page.sbPlan.blocked) : page.tr(page.sbPlan.complete ? "sb.summary.complete" : "sb.summary.todo")
            }
            Text { visible: page.sbPlan.notes && page.sbPlan.notes.indexOf("foreign-keys-reused") >= 0; width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor; text: page.tr("sb.foreignKeys") }
            Repeater {
                model: page.sbPlan.blocked === "" ? page.sbSteps : []
                Column {
                    required property string modelData
                    width: parent.width; spacing: 4
                    Row {
                        spacing: 10
                        Pill { label: page.tr(page.sbStep(modelData).done ? "sb.stepDone" : "sb.stepTodo"); tint: page.sbStep(modelData).done ? page.okColor : page.mutedColor }
                        Text { anchors.verticalCenter: parent.verticalCenter; text: page.tr("sb.step." + modelData); font.pixelSize: UiI.UiScale.px(13); color: page.textColor }
                    }
                    Text {
                        visible: page.sbStep(modelData).blocked !== ""
                        width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.warnColor
                        text: page.sbReason(page.sbStep(modelData).blocked)
                    }
                    Tools.SystemToolsButton {
                        visible: modelData === page.sbPlan.next || modelData === "verify"
                        settingsMenu: page.settingsMenu
                        primary: modelData === page.sbPlan.next
                        enabled: page.sbCanRun(modelData)
                        text: page.tr("sb.run." + modelData)
                        onClicked: page.askSbStep(modelData)
                    }
                }
            }
            Text { visible: page.sbPlan.blocked === "" && page.sbStep("enroll-keys").blocked === "not-setup-mode"; width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.textColor; text: page.tr("sb.setupMode") }
            Text { visible: page.sb.status !== undefined && page.sb.status.windows === true; width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.warnColor; text: page.tr("sb.bitlocker") }
            Text { width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.mutedColor; text: page.tr("sb.undo") }
            Text { visible: page.sbResult !== ""; width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: UiI.UiScale.px(12); color: page.textColor; text: page.sbResult }
        }
    }
}
