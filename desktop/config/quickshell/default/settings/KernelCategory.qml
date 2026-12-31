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
    readonly property bool dark: settingsMenu ? settingsMenu.darkMode : true
    readonly property color foreground: dark ? "#eeeeee" : "#202020"
    readonly property color secondary: dark ? "#bbbbbb" : "#555555"
    property bool autoLoad: true
    property bool busy: false
    property bool ready: false
    property bool rebootNeeded: false
    property var state: ({kernels: [], repositories: [], scx: {schedulers: []}})
    property string resultKey: ""
    property string resultDetail: ""
    readonly property string resultText: resultKey ? tr(resultKey) : ""
    property string logPath: ""
    property string pendingAction: ""
    property var pendingArgs: ({})
    property string pendingDescription: ""
    // Desired install state per package. Entries are only kept when changed.
    property var selectedKernelStates: ({})
    property var queuedKernelActions: []
    width: parent ? parent.width : 650
    height: content.height

    property var eacChecks: []
    property bool eacFailed: false
    property bool eacBusy: false
    property bool checkingUpdates: false
    property var kernelUpdates: ({})
    property var kernelAvailable: ({})
    property string checkError: ""
    readonly property int updateCount: state.kernels.filter(function(row) { return page.updateFor(row) !== null }).length
    readonly property var firstUpdate: state.kernels.find(function(row) { return page.updateFor(row) !== null })
    function tr(key) { return Lang.get(key, _lang) }
    function check(id) { return eacChecks.find(function(item) { return item.id === id }) || null }
    function updateFor(row) {
        if (!row.installed) return null
        return kernelUpdates[row.name] || (row.updateAvailable ? {from: row.installed, to: row.available} : null)
    }
    function checkUpdates() { if (!checkingUpdates) { checkingUpdates = true; updateCheck.running = true } }
    function checkEac() { if (!eacBusy) { eacBusy = true; eacFailed = false; eacCheck.running = true } }
    function eacAdvice(item) {
        if (item.ok === true) return ""
        if (item.id === "eac_tools_installed") return tr("kernel.eacAdviceTools")
        if (item.id === "eac_kernel_installed") return tr("kernel.eacAdviceKernel")
        if (item.id === "eac_boot_active") return tr("kernel.eacAdviceBoot")
        if (item.id === "not_snapshot_boot") return tr("kernel.eacAdviceSnapshot")
        if (item.id === "boot_manager") return tr("kernel.eacAdviceLoader")
        return tr("kernel.eacAdviceFirmware")
    }
    function eacSummary() {
        if (eacFailed) return tr("kernel.eacUnavailable")
        if (!eacChecks.length) return tr("systemTools.loading")
        if (check("eac_boot_active") && check("eac_boot_active").ok === true) return tr("kernel.eacActive")
        const missing = eacChecks.filter(function(item) { return item.ok !== true && item.id !== "eac_kernel_installed" && item.id !== "eac_boot_active" })
        return missing.length ? tr("kernel.eacNotReady") + " " + missing.map(function(item) { return tr(eacLabel(item.id)) }).join(", ") : tr("kernel.eacReady")
    }
    function eacLabel(id) {
        return {uefi: "kernel.eacCheckUefi", tpm2: "kernel.eacCheckTpm2", iommu_table: "kernel.eacCheckIommu",
            secure_boot: "kernel.eacCheckSecureBoot", boot_manager: "kernel.eacCheckBootManager",
            not_snapshot_boot: "kernel.eacCheckSnapshot", eac_tools_installed: "kernel.eacCheckTools",
            eac_kernel_installed: "kernel.eacCheckKernel", eac_boot_active: "kernel.eacCheckBoot"}[id] || "kernel.eac"
    }
    // The EAC checklist: the read-only checks in the order they have to be done, plus the three steps of the setup itself.
    // ok: true (done), false (to do) or null (unknown); action names the button of the row.
    function buildEacSteps(checks) {
        function find(id) { return checks.find(function(item) { return item.id === id }) || null }
        function okOf(id) { var item = find(id); return item ? item.ok : null }
        function detailOf(id) { var item = find(id); return item ? item.detail : "" }
        var kernelDone = okOf("eac_kernel_installed") === true
        // Once the setup has enrolled the keys Secure Boot is on, which is the goal; before that it has to be in setup mode.
        var secureOk = okOf("secure_boot")
        if (secureOk !== true && kernelDone && detailOf("secure_boot") === "enabled") secureOk = true
        var prerequisitesOk = ["uefi", "tpm2", "iommu_table", "boot_manager", "not_snapshot_boot"].every(function(id) { return okOf(id) === true })
            && (secureOk === true)
        var toolsOk = okOf("eac_tools_installed") === true
        function row(id, title, ok, hint, action) { return {id: id, title: title, ok: ok, detail: detailOf(id), hint: hint, action: action} }
        return [
            row("uefi", tr("kernel.eacCheckUefi"), okOf("uefi"), tr("kernel.eacAdviceUefi"), "firmware"),
            row("tpm2", tr("kernel.eacCheckTpm2"), okOf("tpm2"), tr("kernel.eacAdviceTpm"), "firmware"),
            row("iommu_table", tr("kernel.eacCheckIommu"), okOf("iommu_table"), tr("kernel.eacAdviceIommu"), "firmware"),
            row("secure_boot", tr("kernel.eacCheckSecureBoot"), secureOk, tr("kernel.eacAdviceSecureBoot"), "firmware"),
            row("boot_manager", tr("kernel.eacCheckBootManager"), okOf("boot_manager"), tr("kernel.eacAdviceLoader"), ""),
            row("not_snapshot_boot", tr("kernel.eacCheckSnapshot"), okOf("not_snapshot_boot"), tr("kernel.eacAdviceSnapshot"), ""),
            row("eac_tools_installed", tr("kernel.eacCheckTools"), okOf("eac_tools_installed"), tr("kernel.eacAdviceTools"), "install"),
            {id: "eac_kernel_installed", title: tr("kernel.eacStepSetup"), ok: okOf("eac_kernel_installed"), detail: "",
             hint: prerequisitesOk && toolsOk ? tr("kernel.eacAdviceKernel") : tr("kernel.eacAdviceSetupFirst"), action: "setup", ready: prerequisitesOk && toolsOk},
            {id: "eac_boot_active", title: tr("kernel.eacStepBoot"), ok: okOf("eac_boot_active"), detail: "",
             hint: tr("kernel.eacAdviceBoot"), action: "boot", ready: kernelDone},
            {id: "verify", title: tr("kernel.eacStepVerify"), ok: null, detail: "", hint: tr("kernel.eacAdviceVerify"), action: "status", ready: toolsOk}
        ]
    }
    readonly property var eacSteps: buildEacSteps(eacChecks)
    // The first row that is not done yet: the one to work on now
    readonly property string eacNextId: {
        for (var i = 0; i < eacSteps.length; i++)
            if (eacSteps[i].ok !== true && eacSteps[i].id !== "verify") return eacSteps[i].id
        return ""
    }
    function runEacAction(name) {
        if (name === "firmware") requestAction("firmware-setup", {}, tr("kernel.confirmFirmware"))
        else if (name === "install") requestAction("eac-tools-install", {}, tr("kernel.confirmEacTools"))
        else if (name === "setup") { eacTerminal.script = "sudo eac-setup"; eacTerminal.running = true }
        else if (name === "boot") { eacTerminal.script = "sudo eac-setup boot"; eacTerminal.running = true }
        else if (name === "status") { eacTerminal.script = "eac-status"; eacTerminal.running = true }
    }
    function eacActionLabel(name) {
        return {firmware: "kernel.eacFirmware", install: "kernel.eacInstallTools", setup: "kernel.eacSetup", boot: "kernel.eacBoot", status: "kernel.eacStatus"}[name] || "kernel.eac"
    }
    function kernelCategory(name) {
        const base = name.replace(/-lto$/, "")
        let key = "kernel.stable"
        if (base === "linux" || base === "linux-lts") key = "kernel.mainline"
        else if (base.endsWith("-lts")) key = "kernel.longterm"
        else if (base.indexOf("-rt-") >= 0) key = "kernel.realtime"
        else if (base.endsWith("-server")) key = "kernel.server"
        else if (base.endsWith("-hardened")) key = "kernel.hardened"
        else if (base.endsWith("-deckify")) key = "kernel.handheld"
        else if (base.endsWith("-rc")) key = "kernel.preview"
        return tr(key) + (name.endsWith("-lto") ? " · LTO" : "")
    }
    function acceptStatus(data) {
        state = data
        selectedKernelStates = ({})
        ready = true
        const current = data.scx.schedulers.indexOf(data.scx.defaultScheduler)
        scheduler.currentIndex = Math.max(0, current)
        mode.currentIndex = Math.max(0, ["Auto", "Gaming", "PowerSave", "LowLatency", "Server"].indexOf(data.scx.defaultMode))
        onBoot.checked = data.scx.enabled === true
    }
    // The helper reports technical English messages; show the ones a user can reach in their language.
    function localizedError(text) {
        var keys = {
            "The running and last remaining kernel cannot be removed": "kernel.errRunning",
            "Cannot identify the running kernel. Restart before removing a kernel.": "kernel.errUnknownRunning",
            "Kernel is not installed": "kernel.errNotInstalled",
            "Kernel, headers or matching NVIDIA package missing from package sources": "kernel.errMissing",
            "The EFI boot partition must be mounted at /boot": "kernel.errEfiMount"
        }
        return keys[text] ? page.tr(keys[text]) : text
    }

    function desiredInstalled(kernel) {
        return Object.prototype.hasOwnProperty.call(selectedKernelStates, kernel.name)
            ? selectedKernelStates[kernel.name] : !!kernel.installed
    }
    function setDesiredInstalled(kernel, desired) {
        if (!kernel.selectable || (kernel.running && !desired)) return
        const next = ({})
        for (const name in selectedKernelStates) next[name] = selectedKernelStates[name]
        if (desired === !!kernel.installed) delete next[kernel.name]
        else next[kernel.name] = desired
        selectedKernelStates = next
    }
    function kernelChanges() {
        return state.kernels.filter(function(kernel) {
            return kernel.selectable && desiredInstalled(kernel) !== !!kernel.installed
        }).map(function(kernel) {
            return {action: desiredInstalled(kernel) ? "kernel-install" : "kernel-remove", name: kernel.name}
        })
    }
    function requestKernelChanges() {
        const changes = kernelChanges()
        if (!changes.length || busy || !ready || state.live) return
        queuedKernelActions = changes
        pendingAction = "kernel-batch"
        pendingArgs = ({})
        pendingDescription = changes.map(function(change) {
            return (change.action === "kernel-install" ? "+ " : "− ") + change.name
        }).join("\n") + "\n\n" + tr("kernel.confirmBatch")
        confirmation.open()
    }
    function runNextKernelAction() {
        if (!queuedKernelActions.length) {
            runAction("kernel-status", {})
            return
        }
        const change = queuedKernelActions.shift()
        runAction(change.action, {kernel: change.name})
    }
    function requestAction(action, args, description) {
        if (busy || !ready || state.live) return
        pendingAction = action; pendingArgs = args; pendingDescription = description
        confirmation.open()
    }
    function runAction(action, args) {
        if (busy) return
        busy = true
        worker.operation = action
        if (action !== "kernel-status") {
            resultKey = ""; resultDetail = ""; logPath = ""
        }
        worker.command = (action === "kernel-status" ? ["/usr/bin/python3", "-I"] : ["/usr/bin/pkexec", "--disable-internal-agent"])
            .concat(["/usr/lib/windoesnot/system_tools.py", action, JSON.stringify(args)])
        worker.running = true
    }
    Component.onCompleted: if (autoLoad) { runAction("kernel-status", {}); checkUpdates(); checkEac() }
    Process {
        id: updateCheck
        command: ["/usr/bin/python3", "-I", "/usr/lib/windoesnot/system_tools.py", "kernel-check", "{}"]
        stdout: StdioCollector { id: updateOutput }
        onExited: (code) => {
            page.checkingUpdates = false
            let data = {}
            try { data = JSON.parse(updateOutput.text) } catch (error) {}
            page.kernelUpdates = code === 0 && data.updates ? data.updates : ({})
            page.kernelAvailable = code === 0 && data.available ? data.available : ({})
            page.checkError = data.error || (code !== 0 ? page.tr("kernel.checkFailed") : "")
        }
    }
    Process {
        id: worker
        property string operation: ""
        stdout: StdioCollector { id: output }
        stderr: StdioCollector { id: errors }
        onExited: (code) => {
            busy = false
            let data = {}
            try { data = JSON.parse(output.text) } catch (error) {}
            if (code === 0 && !data.error) {
                if (operation === "kernel-status") {
                    acceptStatus(data)
                    if (resultKey === "kernel.statusFailed") {
                        resultKey = ""; resultDetail = ""; logPath = ""
                    }
                }
                else {
                    rebootNeeded = rebootNeeded || data.reboot === true
                    if (operation === "eac-tools-install") checkEac()
                    if (operation === "kernel-update") checkUpdates()
                    logPath = data.log || ""
                    resultKey = "systemTools.done"
                    if ((operation === "kernel-install" || operation === "kernel-remove") && queuedKernelActions.length)
                        runNextKernelAction()
                    else
                        runAction("kernel-status", {})
                }
            } else {
                logPath = data.log || ""
                resultKey = code === 126 ? "systemTools.cancelled" : (operation === "kernel-status" ? "kernel.statusFailed" : "systemTools.failed")
                resultDetail = code === 126 ? "" : localizedError(data.error || errors.text.trim() || output.text.trim())
                    + (data.detail ? "\n" + data.detail : "")
                queuedKernelActions = []
                if (operation !== "kernel-status") runAction("kernel-status", {})
            }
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
    component ActionButton: Tools.SystemToolsButton {
        settingsMenu: page.settingsMenu
        enabled: page.ready && !page.busy && !page.state.live
    }

    Column {
        id: content
        width: parent.width
        spacing: 20
        Note { text: page.tr("kernel.intro") }
        Note { visible: page.state.live === true; text: page.tr("systemTools.live") }
        Note { visible: !page.ready; text: page.busy ? page.tr("systemTools.loading") : page.tr("systemTools.unavailable") }
        Tools.SettingsSpinner { width: 32; height: 32; running: page.busy; visible: running; color: settingsMenu ? settingsMenu.accentColor : "#fe6f2d" }
        Note { visible: page.resultText.length > 0; text: page.resultText; color: page.foreground }
        Note { visible: page.ready && page.state.catalogAvailable === false; text: page.tr("kernel.catalogMissing") }
        Note { visible: page.resultDetail.length > 0; text: page.resultDetail }
        Note { visible: page.logPath.length > 0; text: page.tr("systemTools.log") + " " + page.logPath }
        Note { visible: page.rebootNeeded; text: page.tr("kernel.reboot"); color: settingsMenu ? settingsMenu.accentColor : "#fe6f2d" }
        Heading { text: page.tr("kernel.kernels") }
        Row {
            id: updateRow
            spacing: 10
            Note {
                width: Math.max(0, content.width - updateRow.buttonsWidth - 10)
                color: page.firstUpdate && !page.checkingUpdates ? (settingsMenu ? settingsMenu.accentColor : "#fe6f2d") : page.secondary
                text: page.checkingUpdates ? page.tr("kernel.checking")
                    : page.firstUpdate ? page.tr("kernel.newVersion") + ": " + page.firstUpdate.name + " " + page.updateFor(page.firstUpdate).from + " → " + page.updateFor(page.firstUpdate).to
                        + (page.updateCount > 1 ? " (+" + (page.updateCount - 1) + ")" : "")
                    : page.checkError.length ? page.checkError : page.tr("kernel.upToDate")
            }
            readonly property real buttonsWidth: checkButton.width + (updateBannerButton.visible ? updateBannerButton.width + 10 : 0)
            ActionButton { id: checkButton; text: page.tr("kernel.checkUpdates"); enabled: !page.checkingUpdates && !page.state.live; onClicked: page.checkUpdates() }
            ActionButton { id: updateBannerButton; primary: true; visible: !!page.firstUpdate; text: page.tr("kernel.update"); enabled: page.ready && !page.busy && !page.state.live && !!page.state.bootloader
                onClicked: page.requestAction("kernel-update", {kernel: page.firstUpdate.name}, page.tr("kernel.confirmUpdate")) }
        }
        Row {
            visible: page.state.restartNeeded === true || page.rebootNeeded
            spacing: 10
            Note { width: Math.max(0, content.width - restartButton.width - 10); color: settingsMenu ? settingsMenu.accentColor : "#fe6f2d"; text: page.tr("kernel.restartNeeded") }
            ActionButton { id: restartButton; text: page.tr("kernel.restartNow"); onClicked: page.requestAction("reboot", {}, page.tr("kernel.confirmRestart")) }
        }
        Note { text: page.tr("kernel.installHint") }
        Note { visible: page.ready && !page.state.bootloader; text: page.tr("kernel.noLoader") }
        Note { visible: page.ready && !page.state.kernels.length; text: page.tr("kernel.empty") }
        Rectangle {
            id: kernelTable
            width: content.width
            height: tableContent.implicitHeight + 2
            radius: settingsMenu ? settingsMenu.borderRadius : 8
            clip: true
            color: page.dark ? "#17191b" : "#f7f7f7"
            border.width: 0
            readonly property real chooseWidth: 78
            readonly property real packageWidth: Math.max(180, width * 0.42)
            readonly property real versionWidth: Math.max(150, width * 0.28)
            readonly property real categoryWidth: width - chooseWidth - packageWidth - versionWidth
            Column {
                id: tableContent
                width: parent.width
                spacing: 0
                Rectangle {
                    width: parent.width; height: 40
                    radius: kernelTable.radius
                    color: page.dark ? "#2c3034" : "#e7e7e7"
                    // square off the lower corners so only the top ones follow the table's rounding
                    Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: parent.radius; color: parent.color }
                    Row {
                        anchors.fill: parent
                        Text { width: kernelTable.chooseWidth; height: parent.height; text: page.tr("kernel.choose"); color: page.foreground; font.pixelSize: UiI.UiScale.px(13); verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter }
                        Text { width: kernelTable.packageWidth; height: parent.height; text: page.tr("kernel.package"); color: page.foreground; font.pixelSize: UiI.UiScale.px(13); verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                        Text { width: kernelTable.versionWidth; height: parent.height; text: page.tr("kernel.version"); color: page.foreground; font.pixelSize: UiI.UiScale.px(13); verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                        Text { width: kernelTable.categoryWidth; height: parent.height; text: page.tr("kernel.category"); color: page.foreground; font.pixelSize: UiI.UiScale.px(13); verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                    }
                }
                Repeater {
                    model: page.state.kernels
                    delegate: Rectangle {
                        id: kernelRow
                        required property var modelData
                        width: kernelTable.width; height: 52
                        color: modelData.running ? (page.dark ? "#2c2521" : "#fff0e8") : "transparent"
                        border.width: 0
                        Row {
                            anchors.fill: parent
                            CheckBox {
                                id: chooseBox
                                objectName: "kernelChoice-" + modelData.name
                                width: kernelTable.chooseWidth; height: parent.height
                                enabled: page.ready && !page.busy && !page.state.live && !!page.state.bootloader && modelData.selectable
                                    && !modelData.running
                                checked: page.desiredInstalled(modelData)
                                onToggled: page.setDesiredInstalled(modelData, checked)
                                indicator: Rectangle {
                                    x: (parent.width - width) / 2; y: (parent.height - height) / 2
                                    width: 16; height: 16; radius: 4
                                    color: chooseBox.checked ? (settingsMenu ? settingsMenu.accentColor : "#fe6f2d") : (page.dark ? "#30353a" : "#ffffff")
                                    border.width: 1; border.color: page.dark ? "#6a7176" : "#929292"
                                    Text { anchors.centerIn: parent; visible: chooseBox.checked; text: "✓"; color: "white"; font.bold: true; font.pixelSize: UiI.UiScale.px(12) }
                                }
                            }
                            Column { width: kernelTable.packageWidth; anchors.verticalCenter: parent.verticalCenter; spacing: 2
                                Text { width: parent.width; text: modelData.name; color: page.foreground; font.pixelSize: UiI.UiScale.px(13); leftPadding: 8; elide: Text.ElideRight }
                                Text { width: parent.width; text: page.tr("kernel.name." + modelData.name); color: page.secondary; font.pixelSize: UiI.UiScale.px(11); leftPadding: 8; elide: Text.ElideRight }
                            }
                            Text { width: kernelTable.versionWidth; height: parent.height; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                                text: page.updateFor(modelData) ? page.updateFor(modelData).from + " → " + page.updateFor(modelData).to : (modelData.installed || page.kernelAvailable[modelData.name] || modelData.available || "—")
                                color: page.updateFor(modelData) ? (settingsMenu ? settingsMenu.accentColor : "#fe6f2d") : page.foreground; font.pixelSize: UiI.UiScale.px(13) }
                            Text { width: kernelTable.categoryWidth; height: parent.height; text: modelData.running ? page.tr("kernel.current") : page.kernelCategory(modelData.name); color: modelData.running ? (settingsMenu ? settingsMenu.accentColor : "#fe6f2d") : page.secondary; font.pixelSize: UiI.UiScale.px(13); verticalAlignment: Text.AlignVCenter; leftPadding: 8; elide: Text.ElideRight }
                        }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: page.dark ? "#303438" : "#dddddd" }
                    }
                }
            }
            // the border is drawn last so the header fill cannot cover it at the rounded corners
            Rectangle {
                anchors.fill: parent; z: 5
                radius: kernelTable.radius; color: "transparent"
                border.width: 1; border.color: page.dark ? "#454a4d" : "#c8c8c8"
            }
        }
        Row {
            width: parent.width
            spacing: 12
            Item {
                width: parent.width - executeChanges.width - parent.spacing
                height: executeChanges.height
                Note { anchors.verticalCenter: parent.verticalCenter; text: page.kernelChanges().length ? page.tr("kernel.changesPending") : page.tr("kernel.tableHint") }
            }
            ActionButton {
                id: executeChanges
                primary: true
                visible: page.kernelChanges().length > 0
                text: page.tr("kernel.execute")
                onClicked: page.requestKernelChanges()
            }
        }
        Heading { text: page.tr("kernel.eac") }
        Note { text: page.tr("kernel.eacHint") }
        Note { text: page.eacSummary(); color: page.foreground }
        Column {
            id: eacList
            width: parent.width; spacing: 6
            Repeater {
                model: page.eacChecks.length > 0 ? page.eacSteps : []
                Rectangle {
                    id: eacRow
                    required property var modelData
                    readonly property bool isNext: modelData.id === page.eacNextId
                    readonly property bool wantsButton: modelData.action !== "" && (modelData.ok !== true || modelData.action === "status")
                    width: eacList.width
                    height: Math.max(52, rowText.implicitHeight + 20)
                    radius: 8
                    color: isNext ? (page.dark ? "#2b2b2b" : "#ececec") : "transparent"
                    border.width: isNext ? 1 : 0
                    border.color: settingsMenu ? settingsMenu.accentColor : "#fe6f2d"
                    Text {
                        id: glyph
                        anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                        width: 20
                        text: eacRow.modelData.ok === true ? "✓" : eacRow.modelData.ok === false ? "✗" : "•"
                        color: eacRow.modelData.ok === true ? "#3fb950" : eacRow.modelData.ok === false ? "#e5534b" : page.secondary
                        font.pixelSize: UiI.UiScale.px(17); font.bold: true
                    }
                    Column {
                        id: rowText
                        anchors { left: glyph.right; leftMargin: 8; right: rowButton.visible ? rowButton.left : parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                        spacing: 2
                        Text {
                            width: parent.width; wrapMode: Text.Wrap
                            text: eacRow.modelData.title + (eacRow.modelData.detail ? " (" + eacRow.modelData.detail + ")" : "") + (eacRow.isNext ? "  ·  " + page.tr("kernel.eacNext") : "")
                            color: page.foreground; font.pixelSize: UiI.UiScale.px(14); font.bold: eacRow.isNext
                        }
                        Text {
                            width: parent.width; wrapMode: Text.Wrap
                            visible: eacRow.modelData.ok !== true && eacRow.modelData.hint !== ""
                            text: eacRow.modelData.hint
                            color: page.secondary; font.pixelSize: UiI.UiScale.px(12)
                        }
                    }
                    ActionButton {
                        id: rowButton
                        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                        visible: eacRow.wantsButton
                        primary: eacRow.isNext
                        text: page.tr(page.eacActionLabel(eacRow.modelData.action))
                        enabled: page.ready && !page.busy && !page.state.live && (eacRow.modelData.ready === undefined || eacRow.modelData.ready === true)
                        onClicked: page.runEacAction(eacRow.modelData.action)
                    }
                }
            }
        }
        Row {
            width: parent.width; spacing: 12
            ActionButton { text: page.tr("kernel.eacRetry"); enabled: !page.eacBusy; onClicked: page.checkEac() }
            ActionButton { text: page.tr("kernel.eacDocs"); enabled: true; onClicked: eacDocs.running = true }
        }
        Note { text: page.tr("kernel.eacNotes") }
        Heading { text: page.tr("kernel.scheduler") }
        Note { text: page.tr("kernel.schedulerHint") }
        Note { visible: page.ready && !page.state.scx.supported; text: page.tr("kernel.noScx") }
        Column {
            visible: page.ready && page.state.scx.supported === true
            width: parent.width; spacing: 12
            Row {
                width: parent.width; spacing: 12
                Note { width: parent.width - schedulerState.width - parent.spacing; text: page.tr("kernel.schedulerActive") }
                Text {
                    id: schedulerState
                    width: Math.min(220, implicitWidth)
                    text: page.state.scx.current || (page.state.scx.state === "disabled" ? page.tr("kernel.schedulerOff") : page.state.scx.state) || page.tr("kernel.none")
                    color: page.foreground; font.pixelSize: UiI.UiScale.px(13); horizontalAlignment: Text.AlignRight; elide: Text.ElideRight
                }
            }
            ActionButton {
                visible: !page.state.scx.installed || !page.state.scx.schedulers.length
                text: page.tr("kernel.installScx")
                onClicked: page.requestAction("scx-install", {}, page.tr("kernel.confirmScxInstall"))
            }
            Row {
                width: parent.width; spacing: 12
                Note { width: parent.width - scheduler.width - parent.spacing; text: page.tr("kernel.schedulerChoice") }
                Tools.SystemToolsChoice { settingsMenu: page.settingsMenu; id: scheduler; width: Math.min(220, parent.width); model: page.state.scx.schedulers; enabled: !page.busy && !page.state.live }
            }
            Row {
                width: parent.width; spacing: 12
                Note { width: parent.width - mode.width - parent.spacing; text: page.tr("kernel.modeChoice") }
                Tools.SystemToolsChoice {
                    settingsMenu: page.settingsMenu
                    id: mode; objectName: "systemToolsMode"; width: Math.min(220, parent.width)
                    model: ["Auto", "Gaming", "PowerSave", "LowLatency", "Server"]
                    labelPrefix: "kernel.mode"
                    enabled: !page.busy && !page.state.live
                }
            }
            Tools.SystemToolsToggle { settingsMenu: page.settingsMenu; id: onBoot; text: page.tr("kernel.onBoot"); enabled: !page.busy && !page.state.live }
            ActionButton {
                primary: true
                text: page.tr("kernel.applyScheduler")
                enabled: page.ready && !page.busy && !page.state.live && page.state.scx.installed && scheduler.currentText.length > 0
                onClicked: page.requestAction("scx-set", {scheduler: scheduler.currentText,
                    mode: mode.currentText, onBoot: onBoot.checked},
                    scheduler.currentText + " · " + mode.displayText + "\n" + page.tr(onBoot.checked ? "kernel.persist" : "kernel.sessionOnly"))
            }
            ActionButton {
                text: page.tr("kernel.stopScheduler")
                enabled: page.ready && !page.busy && !page.state.live && (page.state.scx.active || page.state.scx.enabled)
                onClicked: page.requestAction("scx-stop", {}, page.tr("kernel.confirmScxStop"))
            }
        }
        Tools.HybridGpuCard { settingsMenu: page.settingsMenu }
    }
    Process {
        id: eacCheck
        // Installed system first; on a machine that runs the desktop from the repository the same file sits next to the sources
        command: ["/bin/sh", "-c", 'for f in /usr/lib/windoesnot/eac_check.py "$HOME/.local/share/windoesnot/desktop/lib/windoesnot/eac_check.py"; do [ -f "$f" ] && exec /usr/bin/python3 -I "$f"; done; exit 3']
        stdout: StdioCollector { id: eacCheckOutput }
        onExited: (code) => {
            page.eacBusy = false
            try { page.eacChecks = code === 0 ? JSON.parse(eacCheckOutput.text) : [] }
            catch (error) { page.eacChecks = [] }
            page.eacFailed = !page.eacChecks.length
        }
    }
    // Our own guide on the website (German and English); the page explains every step of this list
    Process {
        id: eacDocs
        command: ["windoesnot-bounded", "8", "/usr/bin/xdg-open",
                  page._lang === "en" ? "https://windoesnot.me/en/help/easy-anti-cheat/" : "https://windoesnot.me/hilfe/easy-anti-cheat/"]
    }
    Process { id: rebootProcess; command: ["windoesnot-leave", "restart"] }
    Process { id: firmwareProcess; command: ["windoesnot-bounded", "8", "/usr/bin/systemctl", "reboot", "--firmware-setup"] }
    Process {
        id: eacTerminal
        property string script: ""
        command: ["bash", "-c", 'T=ghostty; command -v "$T" >/dev/null 2>&1 || T=foot; setsid "$T" -e bash -lc "$1; echo; read -rp Enter" >/dev/null 2>&1 &', "terminal", script]
    }
    Tools.SystemToolsConfirm {
        id: confirmation
        settingsMenu: page.settingsMenu
        title: page.tr("systemTools.confirm")
        description: page.pendingDescription
        destructive: page.pendingAction === "kernel-remove"
        onAccepted: {
            if (page.pendingAction === "kernel-batch") page.runNextKernelAction()
            else if (page.pendingAction === "reboot") rebootProcess.running = true
            else if (page.pendingAction === "firmware-setup") firmwareProcess.running = true
            else page.runAction(page.pendingAction, page.pendingArgs)
        }
    }
}
