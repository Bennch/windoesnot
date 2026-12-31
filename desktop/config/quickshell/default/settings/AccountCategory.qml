import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs as Dialogs
import Quickshell.Io
import "." as Tools
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Own account: password and profile picture. All accounts: the list, and deleting another one (with confirmation; the helper checks again).
// Every write runs through the pkexec helper.
Item {
    id: page
    property var settingsMenu: null
    property string _lang: settingsMenu ? settingsMenu.uiLanguage : "de"
    readonly property bool dark: !settingsMenu || settingsMenu.darkMode
    readonly property color foreground: dark ? "#ffffff" : "#1a1a1a"
    readonly property color secondary: dark ? "#aaaaaa" : "#555555"
    readonly property color lineColor: dark ? "#3a3a3a" : "#d0d0d0"
    readonly property color accent: settingsMenu ? settingsMenu.accentColor : "#fe6f2d"
    property bool busy: false
    property string resultKey: ""
    property string errorText: ""
    property string logPath: ""
    readonly property bool passwordReady: !busy && currentField.text.length > 0
        && newField.text.length >= 8 && newField.text === repeatField.text
    width: parent ? parent.width : 650
    height: content.height

    function tr(key) { return Lang.get(key, _lang) }
    function finish(code, output, errors, pending) {
        busy = false
        let data = {}
        try { data = JSON.parse(output) } catch (error) {}
        logPath = data.log || ""
        if (code === 0 && !data.error) {
            resultKey = pending; errorText = ""
        } else {
            resultKey = code === 126 ? "systemTools.cancelled" : "systemTools.failed"
            errorText = code === 126 ? "" : (data.error || errors.trim() || output.trim())
        }
    }

    component Note: Text {
        width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText
        color: page.secondary; font.pixelSize: UiI.UiScale.px(13)
    }
    component AccountField: TextField {
        width: parent.width; height: 36
        echoMode: TextInput.Password
        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
        color: page.foreground
        placeholderTextColor: page.dark ? "#666" : "#999"
        font.pixelSize: UiI.UiScale.px(13)
        leftPadding: 10; rightPadding: 10
        background: Rectangle {
            radius: 6
            color: page.dark ? "#2a2a2a" : "#f0f0f0"
            border.color: parent.activeFocus ? page.accent : page.lineColor
            border.width: 1
        }
    }

    // Password: the payload goes to the helper on stdin. It never appears in argv or in the log.
    Process {
        id: passwordWorker
        stdinEnabled: true
        command: ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "password-change", "{}"]
        onStarted: {
            write(JSON.stringify({current: currentField.text, password: newField.text}) + "\n")
            currentField.text = ""; newField.text = ""; repeatField.text = ""
        }
        stdout: StdioCollector { id: passwordOutput }
        stderr: StdioCollector { id: passwordErrors }
        onExited: (code) => page.finish(code, passwordOutput.text, passwordErrors.text, "account.passwordDone")
    }

    // Profile picture: ImageMagick makes a 96x96 PNG on stdout, the helper validates and installs it.
    Process {
        id: avatarWorker
        command: ["/usr/bin/bash", "-c", "/usr/bin/magick \"$1[0]\" -auto-orient -strip -resize 96x96^ -gravity center -extent 96x96 PNG:- | /usr/bin/pkexec --disable-internal-agent /usr/lib/windoesnot/system_tools.py avatar-set '{}'", "avatar"]
        stdout: StdioCollector { id: avatarOutput }
        stderr: StdioCollector { id: avatarErrors }
        onExited: (code) => {
            page.finish(code, avatarOutput.text, avatarErrors.text, "account.avatarDone")
            if (code === 0) avatarStatus.running = true
        }
    }

    // All local accounts (read-only list). Deleting goes through the pkexec helper, which repeats every safety check.
    property var accountList: []
    property var deleteTarget: null      // account record shown in the confirmation
    property bool deleteHome: false      // also remove the personal files (/home/<name>)
    function loadAccounts() { accountsList.running = true }
    Process {
        id: accountsList
        command: ["windoesnot-accounts", "list"]
        stdout: StdioCollector {
            onStreamFinished: { try { page.accountList = JSON.parse(this.text) } catch (error) { page.accountList = [] } }
        }
    }
    Process {
        id: accountDelete
        stdout: StdioCollector { id: accountDeleteOutput }
        stderr: StdioCollector { id: accountDeleteErrors }
        onExited: (code) => {
            page.finish(code, accountDeleteOutput.text, accountDeleteErrors.text, "account.deleted")
            page.loadAccounts()
        }
    }
    function startDelete() {
        if (!deleteTarget) return
        busy = true; resultKey = ""; errorText = ""; logPath = ""
        accountDelete.command = ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "account-delete",
                                 JSON.stringify({name: deleteTarget.name, remove_home: deleteHome})]
        deleteTarget = null; deleteHome = false
        accountDelete.running = true
    }
    // Fingerprint: reader detection, enrollment and delete need no root (fprintd allows them for your own prints).
    // Only the PAM wiring (sudo, lock screen, login) goes through the pkexec helper.
    readonly property var fingerIds: ["right-index-finger", "left-index-finger", "right-thumb", "left-thumb", "right-middle-finger", "left-middle-finger",
                                      "right-ring-finger", "left-ring-finger", "right-little-finger", "left-little-finger"]
    property bool fpReader: false
    property bool fpModule: false
    property var fpEnrolled: []
    property var fpPam: ({sudo: false, lock: false, login: false})
    property bool fpEnrolling: false
    property string fpProgress: ""
    property int fpFinger: 0
    function fingerName(id) { return tr("fingerprint.finger." + id) }
    function loadFingerprint() { fpStatus.running = true }
    function startEnroll() {
        if (fpEnrolling) return
        fpEnrolling = true; fpProgress = tr("fingerprint.touch"); resultKey = ""; errorText = ""; logPath = ""
        fpEnroll.command = ["python3", "-I", "/usr/lib/windoesnot/fingerprint.py", "enroll", fingerIds[fpFinger]]
        fpEnroll.running = true
    }
    function setPam(key, value) {
        var next = {sudo: fpPam.sudo === true, lock: fpPam.lock === true, login: fpPam.login === true}
        next[key] = value
        fpPam = next
        busy = true; resultKey = ""; errorText = ""; logPath = ""
        fpPamWorker.command = ["/usr/bin/pkexec", "--disable-internal-agent", "/usr/lib/windoesnot/system_tools.py", "fingerprint-pam-set", JSON.stringify(next)]
        fpPamWorker.running = true
    }
    Process {
        id: fpStatus
        command: ["python3", "-I", "/usr/lib/windoesnot/fingerprint.py", "status"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var data = JSON.parse(this.text)
                    page.fpReader = data.reader === true; page.fpModule = data.module === true
                    page.fpEnrolled = data.enrolled || []; page.fpPam = data.pam || ({sudo: false, lock: false, login: false})
                } catch (error) { page.fpReader = false }
            }
        }
    }
    Process {
        id: fpEnroll
        stdout: SplitParser {
            onRead: function(line) {
                var event = {}
                try { event = JSON.parse(line) } catch (error) { return }
                if (event.event === "stage") page.fpProgress = page.tr("fingerprint.touchAgain").replace("%1", event.count)
                else if (event.event === "retry") page.fpProgress = page.tr("fingerprint.retry")
                else if (event.event === "done") {
                    if (event.ok) page.resultKey = "fingerprint.enrolled"
                    else page.errorText = page.tr("fingerprint.fail." + event.reason)
                }
            }
        }
        onExited: { page.fpEnrolling = false; page.fpProgress = ""; page.loadFingerprint() }
    }
    Process {
        id: fpDelete
        command: ["python3", "-I", "/usr/lib/windoesnot/fingerprint.py", "delete"]
        onExited: (code) => {
            page.busy = false
            if (code === 0) page.resultKey = "fingerprint.deleted"; else page.errorText = page.tr("fingerprint.deleteFailed")
            page.loadFingerprint()
        }
    }
    Process {
        id: fpPamWorker
        stdout: StdioCollector { id: fpPamOutput }
        stderr: StdioCollector { id: fpPamErrors }
        onExited: (code) => { page.finish(code, fpPamOutput.text, fpPamErrors.text, "fingerprint.pamDone"); page.loadFingerprint() }
    }
    Component.onCompleted: { loadAccounts(); loadFingerprint() }

    // Current picture for the preview, same lookup order as the start menu. Prints the
    // path (empty when none is set) and the user name for the placeholder letter.
    property string avatarSource: ""
    property string userName: ""
    Process {
        id: avatarStatus
        command: ["bash", "-c", "p=''; for c in \"$HOME/.face\" \"$HOME/.face.icon\" \"/var/lib/AccountsService/icons/$USER\"; do if [ -f \"$c\" ]; then p=\"$c\"; break; fi; done; printf '%s\\n%s' \"$p\" \"$USER\""]
        running: true
        stdout: StdioCollector {
            onStreamFinished: {
                var lines = this.text.split("\n")
                page.avatarSource = lines[0] ? "file://" + lines[0] : ""
                page.userName = lines.length > 1 ? lines[1] : ""
            }
        }
    }

    Dialogs.FileDialog {
        id: avatarPicker
        title: page.tr("account.avatarChoose")
        nameFilters: [page.tr("account.imageFilter") + " (*.png *.jpg *.jpeg *.webp)"]
        onAccepted: {
            page.settingsMenu.fileDialogOpen = false
            page.busy = true; page.resultKey = ""; page.errorText = ""; page.logPath = ""
            avatarWorker.command = ["/usr/bin/bash", "-c", avatarWorker.command[2], "avatar",
                decodeURIComponent(selectedFile.toString().replace(/^file:\/\//, ""))]
            avatarWorker.running = true
        }
        onRejected: page.settingsMenu.fileDialogOpen = false
    }

    Column {
        id: content
        width: parent.width; spacing: 20
        Note { text: page.tr("account.hint") }

        Rectangle {
            visible: page.resultKey.length > 0 || page.errorText.length > 0
            width: parent.width; height: resultColumn.implicitHeight + 32
            radius: settingsMenu ? settingsMenu.borderRadius : 10
            color: page.dark ? "#141414" : "#f5f5f5"
            border.width: 1; border.color: page.lineColor
            Column {
                id: resultColumn; x: 16; y: 16; width: parent.width - 32; spacing: 10
                Note { visible: page.resultKey.length > 0; text: page.tr(page.resultKey); color: page.foreground }
                Note { visible: page.errorText.length > 0; text: page.errorText; color: "#e65555" }
                Note { visible: page.logPath.length > 0; text: page.tr("systemTools.log") + " " + page.logPath; font.pixelSize: UiI.UiScale.px(11) }
            }
        }

        // Card pattern from the maintenance page: same radius, colors, padding and buttons.
        Rectangle {
            id: passwordCard
            width: content.width; height: passwordContent.implicitHeight + 32
            radius: settingsMenu ? settingsMenu.borderRadius : 10
            color: page.dark ? "#141414" : "#f5f5f5"
            border.width: 1; border.color: page.lineColor
            Column {
                id: passwordContent; x: 16; y: 16; width: parent.width - 32; spacing: 10
                Text { width: parent.width; text: page.tr("account.passwordTitle"); color: page.foreground; font.pixelSize: UiI.UiScale.px(15); font.bold: true; wrapMode: Text.WordWrap }
                Note { text: page.tr("account.passwordHint") }
                Loader { width: parent.width; sourceComponent: avatarContentComponent }
                AccountField { id: currentField; placeholderText: page.tr("account.currentPassword"); enabled: !page.busy }
                AccountField { id: newField; placeholderText: page.tr("account.newPassword"); enabled: !page.busy }
                AccountField { id: repeatField; placeholderText: page.tr("account.repeatPassword"); enabled: !page.busy }
                Note { visible: newField.text.length > 0 && newField.text.length < 8; text: page.tr("account.passwordRule"); color: "#e8a020" }
                Note { visible: repeatField.text.length > 0 && newField.text !== repeatField.text; text: page.tr("account.passwordMismatch"); color: "#e8a020" }
                Tools.SystemToolsButton {
                    settingsMenu: page.settingsMenu
                    enabled: page.passwordReady
                    primary: true
                    text: page.tr("account.passwordAction")
                    onClicked: {
                        page.busy = true; page.resultKey = ""; page.errorText = ""; page.logPath = ""
                        passwordWorker.running = true
                    }
                }
            }
        }

        // Fingerprint: only when a reader was found. The password always keeps working next to it.
        Rectangle {
            id: fingerprintCard
            visible: page.fpReader
            width: content.width; height: fingerprintContent.implicitHeight + 32
            radius: settingsMenu ? settingsMenu.borderRadius : 10
            color: page.dark ? "#141414" : "#f5f5f5"
            border.width: 1; border.color: page.lineColor
            Column {
                id: fingerprintContent; x: 16; y: 16; width: parent.width - 32; spacing: 10
                Text { width: parent.width; text: page.tr("fingerprint.title"); color: page.foreground; font.pixelSize: UiI.UiScale.px(15); font.bold: true; wrapMode: Text.WordWrap }
                Note { text: page.tr("fingerprint.hint") }
                Note {
                    text: page.fpEnrolled.length > 0
                          ? page.tr("fingerprint.enrolledList") + " " + page.fpEnrolled.map(function(id) { return page.fingerName(id) }).join(", ")
                          : page.tr("fingerprint.none")
                }
                Row {
                    spacing: 10
                    ComboBox {
                        id: fingerPick
                        width: 220; height: 35
                        enabled: !page.fpEnrolling && !page.busy
                        model: page.fingerIds.map(function(id) { return page.fingerName(id) })
                        onActivated: page.fpFinger = currentIndex
                    }
                    Tools.SystemToolsButton {
                        settingsMenu: page.settingsMenu
                        primary: true
                        enabled: !page.fpEnrolling && !page.busy
                        text: page.tr("fingerprint.enroll")
                        onClicked: page.startEnroll()
                    }
                    Tools.SystemToolsButton {
                        settingsMenu: page.settingsMenu
                        enabled: !page.fpEnrolling && !page.busy && page.fpEnrolled.length > 0
                        text: page.tr("fingerprint.delete")
                        onClicked: { page.busy = true; page.resultKey = ""; page.errorText = ""; page.logPath = ""; fpDelete.running = true }
                    }
                }
                Note { visible: page.fpEnrolling; text: page.fpProgress; color: page.foreground; font.bold: true }
                Note { visible: !page.fpModule; text: page.tr("fingerprint.noModule"); color: "#e8a020" }
                Repeater {
                    model: [{key: "sudo", warn: false}, {key: "lock", warn: false}, {key: "login", warn: true}]
                    delegate: Column {
                        required property var modelData
                        width: fingerprintContent.width; spacing: 2
                        CheckBox {
                            id: pamBox
                            enabled: !page.busy && page.fpEnrolled.length > 0 && page.fpModule
                            onToggled: page.setPam(modelData.key, checked)
                            text: page.tr("fingerprint.use." + modelData.key)
                            contentItem: Text { leftPadding: pamBox.indicator.width + 8; text: pamBox.text; wrapMode: Text.Wrap; color: page.foreground; font.pixelSize: UiI.UiScale.px(13); verticalAlignment: Text.AlignVCenter }
                            Binding { target: pamBox; property: "checked"; value: page.fpPam[modelData.key] === true }
                        }
                        Note { leftPadding: 30; text: page.tr("fingerprint.warn." + modelData.key); color: modelData.warn ? "#e8a020" : page.secondary; font.pixelSize: UiI.UiScale.px(12) }
                    }
                }
            }
        }

        // All accounts on this computer. Another account can be deleted here; the account in use, a logged-in one and the last
        // administrator cannot.
        Rectangle {
            id: accountsCard
            width: content.width; height: accountsContent.implicitHeight + 32
            radius: settingsMenu ? settingsMenu.borderRadius : 10
            color: page.dark ? "#141414" : "#f5f5f5"
            border.width: 1; border.color: page.lineColor
            Column {
                id: accountsContent; x: 16; y: 16; width: parent.width - 32; spacing: 10
                Text { width: parent.width; text: page.tr("account.allTitle"); color: page.foreground; font.pixelSize: UiI.UiScale.px(15); font.bold: true; wrapMode: Text.Wrap }
                Note { text: page.tr("account.allHint") }

                Repeater {
                    model: page.accountList
                    delegate: Rectangle {
                        required property var modelData
                        width: accountsContent.width; height: 52
                        radius: settingsMenu ? Math.max(4, settingsMenu.borderRadius - 2) : 8
                        color: page.dark ? "#1e1e1e" : "#ebebeb"
                        border.width: 1; border.color: page.lineColor
                        // Profile picture (the same rounded tile as the one above); the initial of the name when the account has none.
                        Rectangle {
                            id: initial
                            x: 10; anchors.verticalCenter: parent.verticalCenter
                            width: 36; height: 36
                            radius: settingsMenu ? Math.min(10, settingsMenu.borderRadius) : 8
                            clip: true
                            color: page.dark ? "#2f2f2f" : "#d8d8d8"
                            border.width: 1; border.color: page.lineColor
                            Image {
                                id: accountPicture
                                anchors.fill: parent
                                source: modelData.avatar ? "file://" + modelData.avatar : ""
                                fillMode: Image.PreserveAspectCrop
                                sourceSize.width: 72; sourceSize.height: 72
                                asynchronous: true; cache: false
                                visible: status === Image.Ready
                            }
                            Text {
                                anchors.centerIn: parent
                                visible: accountPicture.status !== Image.Ready
                                text: modelData.name.charAt(0).toUpperCase(); color: page.foreground; font.pixelSize: UiI.UiScale.px(15); font.bold: true
                            }
                        }
                        Column {
                            x: 56; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 56 - delButton.width - 22; spacing: 2
                            Text {
                                width: parent.width; elide: Text.ElideRight; color: page.foreground; font.pixelSize: UiI.UiScale.px(13); font.bold: true
                                text: modelData.fullname && modelData.fullname !== modelData.name ? modelData.fullname + "  (" + modelData.name + ")" : modelData.name
                            }
                            Text {
                                width: parent.width; elide: Text.ElideRight; color: page.secondary; font.pixelSize: UiI.UiScale.px(11)
                                text: (modelData.current ? page.tr("account.you") + " · " : "") + (modelData.admin ? page.tr("account.admin") : page.tr("account.standard"))
                                      + (modelData.logged_in && !modelData.current ? " · " + page.tr("account.loggedIn") : "")
                                      + " · " + modelData.home
                            }
                        }
                        Tools.SystemToolsButton {
                            id: delButton
                            settingsMenu: page.settingsMenu
                            anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                            enabled: !page.busy && modelData.deletable
                            visible: !modelData.current
                            text: modelData.deletable ? page.tr("account.delete")
                                  : (modelData.reason === "last_admin" ? page.tr("account.lastAdmin") : page.tr("account.loggedIn"))
                            onClicked: { page.deleteHome = false; page.deleteTarget = modelData }
                        }
                    }
                }
                Note { visible: page.accountList.length === 0; text: page.tr("account.none") }

                // Confirmation: the personal files stay unless the box is ticked.
                Rectangle {
                    visible: page.deleteTarget !== null
                    width: parent.width; height: confirmColumn.implicitHeight + 24
                    radius: settingsMenu ? settingsMenu.borderRadius : 10
                    color: page.dark ? "#2a1b1b" : "#fbeaea"
                    border.width: 1; border.color: "#e65555"
                    Column {
                        id: confirmColumn; x: 12; y: 12; width: parent.width - 24; spacing: 8
                        Text {
                            width: parent.width; wrapMode: Text.Wrap; color: page.foreground; font.pixelSize: UiI.UiScale.px(14); font.bold: true
                            text: page.deleteTarget ? page.tr("account.confirmTitle").replace("%1", page.deleteTarget.name) : ""
                        }
                        Note { text: page.tr("account.confirmHint") }
                        CheckBox {
                            id: homeBox
                            checked: page.deleteHome
                            onToggled: page.deleteHome = checked
                            text: page.deleteTarget ? page.tr("account.removeHome").replace("%1", page.deleteTarget.home) : ""
                            contentItem: Text { leftPadding: homeBox.indicator.width + 8; text: homeBox.text; wrapMode: Text.Wrap; color: page.foreground; font.pixelSize: UiI.UiScale.px(13); verticalAlignment: Text.AlignVCenter }
                        }
                        Note { visible: page.deleteHome; color: "#e65555"; text: page.tr("account.removeHomeWarning") }
                        Row {
                            spacing: 10
                            Tools.SystemToolsButton { settingsMenu: page.settingsMenu; text: page.tr("account.cancel"); onClicked: { page.deleteTarget = null; page.deleteHome = false } }
                            Tools.SystemToolsButton { settingsMenu: page.settingsMenu; primary: true; enabled: !page.busy; text: page.tr("account.confirmDelete"); onClicked: page.startDelete() }
                        }
                    }
                }
            }
        }

        Component {
            id: avatarContentComponent
            Row {
                width: parent.width; spacing: 12
                // Current picture; without one, a neutral tile with the initial of the user.
                Rectangle {
                        width: 64; height: 64
                        radius: settingsMenu ? settingsMenu.borderRadius : 10
                        clip: true
                        color: page.dark ? "#2a2a2a" : "#e0e0e0"
                        border.width: 1; border.color: page.lineColor
                        Image {
                            id: avatarPreview
                            anchors.fill: parent
                            source: page.avatarSource
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                            cache: false
                            visible: status === Image.Ready
                        }
                        Text {
                            anchors.centerIn: parent
                            visible: avatarPreview.status !== Image.Ready
                            text: page.userName.length > 0 ? page.userName.charAt(0).toUpperCase() : "?"
                            font.pixelSize: UiI.UiScale.px(24); font.bold: true
                            color: page.foreground
                        }
                }
                Column {
                    width: parent.width - 76; spacing: 5
                    Text { width: parent.width; text: page.tr("account.avatarTitle"); color: page.foreground; font.pixelSize: UiI.UiScale.px(14); font.bold: true; elide: Text.ElideRight }
                    Note { text: page.tr("account.avatarHint"); font.pixelSize: UiI.UiScale.px(12) }
                    Tools.SystemToolsButton {
                        settingsMenu: page.settingsMenu
                        enabled: !page.busy
                        text: page.tr("account.avatarAction")
                        onClicked: {
                            page.settingsMenu.fileDialogOpen = true
                            avatarPicker.open()
                        }
                    }
                }
            }
        }

        Tools.SettingsSpinner { width: 32; height: 32; running: page.busy; visible: running; color: page.accent }

        Tools.ExportSystem { settingsMenu: page.settingsMenu }
    }
}
