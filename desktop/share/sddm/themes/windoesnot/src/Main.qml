// qmllint disable unqualified
import QtQuick 2.15
import QtQuick.Window 2.15
import QtQuick.Layouts 1.15
import QtQuick.Controls 2.15
import Qt5Compat.GraphicalEffects
import SddmComponents 2.0 as SDDM

import "components/clock"
import "components/inputs"
import "components/buttons"
import "layouts"
import "effects"
import "ui"

Pane {
    id: root
    readonly property var systemLocale: greeterLocale
    SystemLocale { id: greeterLocale }
    height: Screen.height
    width: Screen.width
    padding: 0

    readonly property var cfg: (typeof config !== "undefined" && config) ? config : ({})
    readonly property string formPos: String(cfg.FormPosition || "center")
    readonly property bool dusk: cfg.Layout === "dusk"
    readonly property var sddmApi: (typeof sddm !== "undefined" && sddm) ? sddm : null
    // ---- login state shared by both layouts -------------------------------
    property bool loginBusy: false      // submitted, waiting for SDDM (no double submit)
    property bool loginError: false     // last attempt failed; cleared as soon as the user types
    readonly property bool fingerprintHint: cfg.FingerprintHint === "true"
    readonly property bool capsLockOn: cfg.CapsLockWarning !== "false" && typeof keyboard !== "undefined" && keyboard && keyboard.capsLock === true
    readonly property color errorColor: cfg.ErrorTextColor || cfg.HoverLoginButtonBackgroundColor || "#ffffff"
    readonly property string statusMessage: loginError ? systemLocale.text("loginFailed")
        : capsLockOn ? systemLocale.text("capsLock")
        : (fingerprintHint && !loginBusy) ? systemLocale.text("fingerprintHint") : ""
    readonly property color startupColor: (cfg.StartupBackgroundColor && cfg.StartupBackgroundColor !== "") ? cfg.StartupBackgroundColor : "#000000"

    // SDDM creates one instance of this theme per physical screen. Only the
    // screen X11/RandR calls "primary" (set to match Hyprland's main monitor
    // by the greeter's Xsetup script) should offer the login form; the rest
    // just show the background. Falls open to "show the form" whenever the
    // screen model isn't available (e.g. a single-screen setup, or an older
    // SDDM), which is today's behavior on every screen.
    readonly property bool isPrimaryScreen: {
        // SDDM gives every per-screen greeter its own one-row screenModel;
        // screenModel.primary is 0 when this screen is X11's primary output
        // and -1 when it is not (verified with sddm-greeter-qt6 --test-mode).
        // Fail open to "primary" if the model is missing or unusable.
        if (typeof screenModel === "undefined" || !screenModel)
            return true;
        try {
            if (screenModel.rowCount() < 1)
                return true;
            return screenModel.primary >= 0;
        } catch (e) {
            return true;
        }
    }

    // SDDM only reports loginFailed(); it cannot tell a wrong password from other
    // PAM failures, so the message covers both. Clears the field and keeps focus.
    function handleLoginFailed() {
        console.log("[sddm-theme] login failed");
        loginBusy = false;
        loginError = true;
        if (dusk) {
            duskPassword.text = "";
            duskLayout.shake();
            duskPassword.forceActiveFocus();
        } else {
            passwordInput.password.text = "";
            passwordInput.shake();
            passwordInput.password.forceActiveFocus();
        }
    }

    // Prefer the WinDoesNot/Hyprland session when SDDM has no remembered session
    // (it then reports index 0). DefaultSession is a case-insensitive regexp on the session name.
    function preferredSessionIndex(model, current) {
        if (!model || typeof model.count === "undefined" || model.count < 2 || current > 0)
            return current;
        let pattern;
        try {
            pattern = new RegExp(String(cfg.DefaultSession || "windoesnot|hyprland"), "i");
        } catch (e) {
            return current;
        }
        for (let i = 0; i < model.count; ++i) {
            if (pattern.test(String(model.data(model.index(i, 0), 260) || "")))
                return i;
        }
        return current;
    }

    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true

    palette.buttonText: cfg.HoverSystemButtonsIconsColor || "#ffffff"

    background: Rectangle {
        color: root.startupColor
    }

    font {
        family: cfg.Font || font.family
        pointSize: (cfg.FontSize !== "" && typeof cfg.FontSize !== "undefined") ? parseInt(cfg.FontSize) : (parseInt(height / 80) || 13)
        weight: Font.Medium
    }

    focus: true

    // SDDM's own greeter view re-asserts focus on the root item after the
    // theme finishes loading, which can steal it back from the password
    // field's static `focus: true`. Grab it again once the event loop
    // settles, and keep a fallback so the very first Tab/Return/Space the
    // user presses always lands somewhere useful instead of being dropped.
    function focusLoginField() {
        if (root.dusk) {
            duskPassword.forceActiveFocus();
            return;
        }
        if (typeof userModel !== "undefined" && userModel && userModel.count > 0) {
            passwordInput.password.forceActiveFocus();
        } else {
            usernameInput.username.forceActiveFocus();
        }
    }

    // Each screen is its own window and only the active window receives key
    // events. The primary screen's window asks the window system for input
    // focus (repeatedly for a short while, because the greeter creates its
    // windows one after another and the last one would otherwise win).
    function activatePrimaryWindow() {
        if (!root.isPrimaryScreen)
            return;
        if (root.Window.window)
            root.Window.window.requestActivate();
        focusLoginField();
    }

    Timer {
        id: activateTimer
        interval: 250
        repeat: true
        running: root.isPrimaryScreen
        property int runs: 0
        onTriggered: {
            root.activatePrimaryWindow();
            if (++runs >= 12)
                stop();
        }
    }

    Component.onCompleted: {
        if (root.isPrimaryScreen)
            Qt.callLater(activatePrimaryWindow);
    }

    Keys.onPressed: function (event) {
        if (!root.isPrimaryScreen)
            return;
        if (usernameInput.username.activeFocus || passwordInput.password.activeFocus || duskPassword.activeFocus)
            return;

        if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab || event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
            root.focusLoginField();
            event.accepted = true;
        }
    }

    Item {
        id: fxVisual
        anchors.fill: parent

        Background {
            id: bg
            config: root.cfg
            fallbackColor: root.startupColor
        }

        Rectangle {
            anchors.fill: parent
            color: "#32081724"
            visible: root.dusk
        }

        BlurEffect {
            id: blurOverlay
            sourceItem: bg.imageItem
            config: root.cfg
        }

        Rectangle {
            id: formBackground
            anchors.fill: form
            anchors.centerIn: form
            z: 0.9
            color: root.cfg.FormBackgroundColor || "transparent"
            visible: false
            opacity: 1
        }

        ColumnLayout {
            id: form
            z: 1
            visible: root.isPrimaryScreen && !root.dusk

            anchors.top: parent.top
            anchors.bottom: parent.bottom
            y: parent.height * 0.003

            width: parent.width / 2.5

            x: {
                if (root.formPos === "left")
                    return 0;
                if (root.formPos === "right")
                    return parent.width - width;
                return (parent.width - width) / 2;
            }

            SDDM.TextConstants {
                id: textConstants
            }

            // WinDoesNot wordmark above the clock
            Image {
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: root.font.pointSize * 3
                Layout.preferredHeight: root.font.pointSize * 3.2
                Layout.preferredWidth: root.font.pointSize * 3.2 * 5.33
                source: "../img/windoesnot-logo.png"
                sourceSize.width: Math.ceil(Layout.preferredWidth * Screen.devicePixelRatio)
                fillMode: Image.PreserveAspectFit
                smooth: true
                mipmap: true
                visible: root.cfg.ShowLogo !== "false"
            }

            Clock {
                rootItem: root
                config: root.cfg
            }

            Item {
                Layout.preferredHeight: root.font.pointSize * 1
            }

            Column {
                id: inputContainer
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredHeight: -1
                Layout.leftMargin: 0
                Layout.fillWidth: true
                spacing: UiTokens.spacing_xs

                UserPicker {
                    id: userPicker
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width
                    currentName: usernameInput.username.text
                    busy: root.loginBusy
                    onUserChosen: function (name) {
                        usernameInput.setUser(name);
                        passwordInput.password.forceActiveFocus();
                    }
                    onOtherUserChosen: usernameInput.otherUser()
                }

                UsernameInput {
                    id: usernameInput
                    busy: root.loginBusy
                    nextDown: passwordInput.password
                }

                PasswordField {
                    id: passwordInput
                    busy: root.loginBusy
                    nextDown: loginButton.authenticateBtn
                }

                Connections {
                    target: passwordInput.password
                    function onTextChanged() {
                        if (passwordInput.password.text !== "")
                            root.loginError = false;
                    }
                }

                LoginButton {
                    id: loginButton
                    usernameField: usernameInput.username
                    passwordField: passwordInput.password
                    environmentIndex: environmentButton.currentIndex
                }

                // One line for failure / Caps Lock / fingerprint hint (fixed height: no layout jumps).
                Item {
                    width: parent.width / 2
                    anchors.horizontalCenter: parent.horizontalCenter
                    height: root.font.pointSize * 2.6
                    Text {
                        anchors.centerIn: parent
                        width: parent.width
                        text: root.statusMessage
                        visible: text !== ""
                        wrapMode: Text.WordWrap
                        horizontalAlignment: Text.AlignHCenter
                        color: root.loginError ? root.errorColor : root.cfg.EnvironmentButtonTextColor
                        font.pointSize: root.font.pointSize * 0.85
                        font.family: root.font.family
                        Accessible.role: Accessible.AlertMessage
                        Accessible.name: text
                    }
                }
            }

            Connections {
                target: root.sddmApi
                function onLoginSucceeded() {
                    console.log("[sddm-theme] login succeeded");
                }
                function onLoginFailed() {
                    root.handleLoginFailed();
                }
            }

            LayoutButton {
                id: layoutButton
            }

            SystemButtonsLayout {}

            Item {
                Layout.preferredHeight: root.font.pointSize * 0.5
            }

            EnvironmentButton {
                id: environmentButton
            }
        }

        Item {
            id: duskLayout
            anchors.fill: parent
            visible: root.dusk && root.isPrimaryScreen

            SDDM.TextConstants { id: duskText }
            property string locale: root.systemLocale.german ? "de" : "en"
            property int actionMenu: -1
            property bool highContrast: false
            property bool manualUser: false
            readonly property bool multiUser: typeof userModel !== "undefined" && userModel && userModel.count > 1 && root.cfg.ShowUserList !== "false"
            readonly property string userName: manualUser ? duskManualUser.text : duskUser.currentText
            function shake() { duskShake.restart(); }
            Rectangle { anchors.fill: parent; color: "#77000000"; visible: duskLayout.highContrast }

            Column {
                anchors.horizontalCenter: parent.horizontalCenter
                y: parent.height * 0.095
                spacing: 0
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: root.systemLocale.locale.toString(new Date(), duskLayout.locale === "de" ? "dddd, d. MMMM" : "dddd, d MMMM")
                    color: "white"
                    font.family: root.font.family
                    font.pixelSize: Math.max(17, root.height * 0.024)
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Qt.formatTime(new Date(), "HH:mm")
                    color: "white"
                    font.family: root.font.family
                    font.weight: Font.Light
                    font.pixelSize: Math.max(76, root.height * 0.14)
                    Timer { interval: 10000; repeat: true; running: true; onTriggered: parent.text = Qt.formatTime(new Date(), "HH:mm") }
                }
            }

            Column {
                anchors.horizontalCenter: parent.horizontalCenter
                y: parent.height * 0.54
                width: Math.min(340, parent.width * 0.55)
                spacing: 12

                Item {
                    id: duskAvatar
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 82; height: 82
                    // SDDM user model: Qt.UserRole + 4 is the icon path (~/.face.icon or the AccountsService icon)
                    property string iconPath: (root.cfg.DuskPreview === "true" || typeof userModel === "undefined" || !userModel) ? "" : String(userModel.data(userModel.index(Math.max(0, duskUser.currentIndex), 0), 260) || "")
                    Rectangle { anchors.fill: parent; radius: 41; color: "#354450"; border.color: "#ccffffff"; border.width: 2 }
                    Image { anchors.centerIn: parent; width: 46; height: 46; sourceSize.width: 92; sourceSize.height: 92; fillMode: Image.PreserveAspectFit; smooth: true
                            visible: photo.status !== Image.Ready; source: Qt.resolvedUrl("../icons/dusk-user.svg") }
                    Image {
                        id: photo
                        anchors.fill: parent; anchors.margins: 2
                        sourceSize.width: 164; sourceSize.height: 164
                        fillMode: Image.PreserveAspectCrop; smooth: true; visible: false
                        source: duskAvatar.iconPath !== "" ? (duskAvatar.iconPath.indexOf("file:") === 0 ? duskAvatar.iconPath : "file://" + duskAvatar.iconPath) : ""
                    }
                    OpacityMask {
                        anchors.fill: photo; source: photo; visible: photo.status === Image.Ready
                        maskSource: Rectangle { width: photo.width; height: photo.height; radius: width / 2; visible: false }
                    }
                }
                ComboBox {
                    id: duskUser
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width
                    visible: !duskLayout.manualUser
                    enabled: !root.loginBusy
                    activeFocusOnTab: true
                    onActivated: console.log("[sddm-theme] user selected: " + currentText)
                    model: userModel
                    textRole: "name"
                    currentIndex: model.lastIndex
                    background: Rectangle { color: "transparent" }
                    contentItem: Text { text: root.cfg.DuskPreview === "true" ? root.systemLocale.text("userName") : duskUser.currentText; color: "white"; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 18; font.family: root.font.family }
                }
                TextInput {
                    id: duskManualUser
                    visible: duskLayout.manualUser
                    width: parent.width; height: 32
                    horizontalAlignment: TextInput.AlignHCenter; verticalAlignment: TextInput.AlignVCenter
                    color: "white"; font.pixelSize: 18; font.family: root.font.family
                    activeFocusOnTab: true
                    enabled: !root.loginBusy
                    onAccepted: duskPassword.forceActiveFocus()
                    Text { anchors.fill: parent; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; text: root.systemLocale.text("enterUser"); color: "#bbbbbb"; font.pixelSize: 15; visible: duskManualUser.text === "" }
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: duskLayout.multiUser
                    text: duskLayout.manualUser ? root.systemLocale.text("chooseUser") : root.systemLocale.text("otherUser")
                    color: "white"; font.pixelSize: 12; font.family: root.font.family
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: text
                    function toggle() {
                        duskLayout.manualUser = !duskLayout.manualUser;
                        console.log("[sddm-theme] other user mode: " + duskLayout.manualUser);
                        if (duskLayout.manualUser) duskManualUser.forceActiveFocus(); else duskPassword.forceActiveFocus();
                    }
                    Keys.onReturnPressed: toggle()
                    Keys.onSpacePressed: toggle()
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: parent.toggle() }
                }
                Rectangle {
                    id: duskField
                    width: parent.width; height: 48; radius: 24
                    color: "#dd111921"
                    transform: Translate { id: duskShakeOffset }
                    SequentialAnimation {
                        id: duskShake
                        NumberAnimation { target: duskShakeOffset; property: "x"; to: -12; duration: 50 }
                        NumberAnimation { target: duskShakeOffset; property: "x"; to: 12; duration: 70 }
                        NumberAnimation { target: duskShakeOffset; property: "x"; to: -8; duration: 60 }
                        NumberAnimation { target: duskShakeOffset; property: "x"; to: 8; duration: 60 }
                        NumberAnimation { target: duskShakeOffset; property: "x"; to: 0; duration: 50 }
                    }
                    TextInput {
                        id: duskPassword
                        anchors.left: parent.left; anchors.right: duskReveal.left
                        anchors.leftMargin: 20; anchors.rightMargin: 8
                        enabled: !root.loginBusy
                        focus: true
                        onTextChanged: if (text !== "") root.loginError = false
                        anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: -1
                        height: parent.height; verticalAlignment: TextInput.AlignVCenter
                        color: "white"; font.pixelSize: 15
                        echoMode: duskReveal.revealed ? TextInput.Normal : TextInput.Password
                        activeFocusOnTab: true
                        onAccepted: duskLayout.login()
                        Text { anchors.fill: parent; verticalAlignment: Text.AlignVCenter; text: root.systemLocale.text("password"); color: "#bbbbbb"; font.pixelSize: 15; visible: duskPassword.text === "" }
                    }
                    Text {
                        id: duskReveal
                        property bool revealed: false
                        visible: root.cfg.ShowPasswordToggle !== "false"
                        anchors.right: duskArrow.left; anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: revealed ? root.systemLocale.text("hideShort") : root.systemLocale.text("showShort")
                        color: "#bbbbbb"; font.pixelSize: 12; font.family: root.font.family
                        activeFocusOnTab: visible
                        Accessible.role: Accessible.Button
                        Accessible.name: revealed ? root.systemLocale.text("hidePassword") : root.systemLocale.text("showPassword")
                        Keys.onReturnPressed: revealed = !revealed
                        Keys.onSpacePressed: revealed = !revealed
                        Rectangle { anchors.fill: parent; anchors.margins: -4; radius: 6; color: "transparent"; border.width: parent.activeFocus ? 2 : 0; border.color: "#fe6f2d" }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { duskReveal.revealed = !duskReveal.revealed; duskPassword.forceActiveFocus() } }
                    }
                    Rectangle {
                        id: duskArrow
                        anchors.right: parent.right; anchors.rightMargin: 5
                        anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: 0
                        width: 38; height: 38; radius: 19; color: "#fe6f2d"
                        opacity: root.loginBusy ? 0.5 : 1
                        activeFocusOnTab: true
                        border.width: activeFocus ? 2 : 0; border.color: "white"
                        Accessible.role: Accessible.Button
                        Accessible.name: root.loginBusy ? root.systemLocale.text("loggingIn") : root.systemLocale.text("login")
                        Keys.onReturnPressed: duskLayout.login()
                        Keys.onSpacePressed: duskLayout.login()
                        Image { anchors.centerIn: parent; width: 20; height: 20; sourceSize.width: 40; sourceSize.height: 40; fillMode: Image.PreserveAspectFit; smooth: true; source: Qt.resolvedUrl("../icons/dusk-arrow.svg") }
                        MouseArea { anchors.fill: parent; enabled: !root.loginBusy; onClicked: duskLayout.login() }
                    }
                }
                // failure / Caps Lock / fingerprint hint / busy state
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: root.loginBusy ? root.systemLocale.text("loggingIn") : root.statusMessage
                    visible: text !== ""
                    color: root.loginError ? root.errorColor : "white"
                    font.pixelSize: 13; font.family: root.font.family
                    Accessible.role: Accessible.AlertMessage
                    Accessible.name: text
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: duskLayout.locale === "de" ? "Anmeldeoptionen" : "Sign-in options"
                    color: "white"; font.pixelSize: 13
                    MouseArea { anchors.fill: parent; onClicked: duskOptions.visible = !duskOptions.visible }
                }
                Column {
                    id: duskOptions
                    visible: false
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 6
                    ComboBox {
                        id: duskSession; width: 240; model: sessionModel; textRole: "name"; currentIndex: model.lastIndex
                        visible: root.cfg.ShowSessionChooser !== "false"
                        enabled: !root.loginBusy
                        Component.onCompleted: currentIndex = root.preferredSessionIndex(model, model.lastIndex)
                        onActivated: console.log("[sddm-theme] session changed: " + currentText + " (index " + currentIndex + ")")
                    }
                    Button {
                        visible: duskLayout.layoutCount > 1
                        text: root.systemLocale.text("keyboardLayout") + " (" + duskLayout.layoutName + ")"
                        onClicked: duskLayout.nextLayout()
                    }
                    Text { text: duskLayout.locale === "de" ? "Benutzer und Sitzung wählen" : "Choose user and session"; color: "white"; font.pixelSize: 12 }
                }
            }
            readonly property int layoutCount: (root.cfg.ShowLayoutSwitcher !== "false" && typeof keyboard !== "undefined" && keyboard && keyboard.layouts) ? keyboard.layouts.length : 0
            readonly property string layoutName: (layoutCount > 0 && keyboard.currentLayout >= 0 && keyboard.currentLayout < layoutCount) ? String(keyboard.layouts[keyboard.currentLayout].shortName || "").toUpperCase() : ""
            function nextLayout() {
                if (layoutCount < 2)
                    return;
                keyboard.currentLayout = (keyboard.currentLayout + 1) % layoutCount;
                console.log("[sddm-theme] layout changed: " + layoutName);
            }
            function login() {
                // FingerprintHint=true: an empty password starts the PAM fingerprint attempt.
                if (root.loginBusy || !userName || (!duskPassword.text && !root.fingerprintHint))
                    return;
                root.loginBusy = true;
                root.loginError = false;
                sddm.login(userName, duskPassword.text, duskSession.currentIndex);
            }

            Rectangle {
                anchors.left: parent.left; anchors.bottom: parent.bottom
                anchors.margins: 28
                width: badgeText.implicitWidth + 26; height: 38; radius: 19
                color: "#d9111921"
                visible: root.cfg.RootEncrypted === "true"
                Text { id: badgeText; anchors.centerIn: parent; text: duskLayout.locale === "de" ? "Festplatte verschlüsselt" : "Disk encrypted"; color: "white"; font.pixelSize: 12 }
            }
            Row {
                anchors.right: parent.right; anchors.bottom: parent.bottom
                anchors.margins: 28; spacing: 12
                Rectangle {
                    visible: duskLayout.layoutCount > 1
                    width: layoutText.implicitWidth + 26; height: 42; radius: 21; color: "#d9111921"
                    activeFocusOnTab: true
                    border.width: activeFocus ? 2 : 0; border.color: "white"
                    Accessible.role: Accessible.Button
                    Accessible.name: root.systemLocale.text("keyboardLayout") + ": " + duskLayout.layoutName
                    Keys.onReturnPressed: duskLayout.nextLayout()
                    Keys.onSpacePressed: duskLayout.nextLayout()
                    Text { id: layoutText; anchors.centerIn: parent; text: duskLayout.layoutName; color: "white"; font.pixelSize: 13; font.weight: Font.Bold; font.family: root.font.family }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: duskLayout.nextLayout() }
                }
                Repeater {
                    model: root.cfg.ShowPowerButtons === "false" ? ["dusk-network.svg", "dusk-access.svg"] : ["dusk-network.svg", "dusk-access.svg", "dusk-power.svg"]
                    Rectangle {
                        activeFocusOnTab: true
                        border.width: activeFocus ? 2 : 0; border.color: "white"
                        Keys.onReturnPressed: duskLayout.actionMenu = duskLayout.actionMenu === index ? -1 : index
                        Keys.onSpacePressed: duskLayout.actionMenu = duskLayout.actionMenu === index ? -1 : index
                        width: 42; height: 42; radius: 21; color: "#d9111921"
                        Image { anchors.centerIn: parent; width: 22; height: 22; sourceSize.width: 44; sourceSize.height: 44; fillMode: Image.PreserveAspectFit; smooth: true; source: Qt.resolvedUrl("../icons/" + modelData) }
                        MouseArea { anchors.fill: parent; onClicked: duskLayout.actionMenu = duskLayout.actionMenu === index ? -1 : index }
                    }
                }
            }
            Column {
                id: duskActions
                visible: duskLayout.actionMenu >= 0
                anchors.right: parent.right; anchors.bottom: parent.bottom
                anchors.rightMargin: 28; anchors.bottomMargin: 78
                spacing: 8
                Text { visible: duskLayout.actionMenu === 0; text: duskLayout.locale === "de" ? "Netzwerk über NetworkManager" : "Network via NetworkManager"; color: "white" }
                Button { visible: duskLayout.actionMenu === 1; text: duskLayout.locale === "de" ? "Höherer Kontrast" : "Higher contrast"; onClicked: duskLayout.highContrast = !duskLayout.highContrast }
                // only the actions this SDDM/system allows; canHibernate is missing in older SDDM
                Button { visible: duskLayout.actionMenu === 2 && typeof sddm.canSuspend !== "undefined" && sddm.canSuspend; text: root.systemLocale.text("suspend"); onClicked: sddm.suspend() }
                Button { visible: duskLayout.actionMenu === 2 && typeof sddm.canHibernate !== "undefined" && sddm.canHibernate; text: root.systemLocale.text("hibernate"); onClicked: sddm.hibernate() }
                Button { visible: duskLayout.actionMenu === 2 && typeof sddm.canReboot !== "undefined" && sddm.canReboot; text: duskLayout.locale === "de" ? "Neustart" : "Restart"; onClicked: sddm.reboot() }
                Button { visible: duskLayout.actionMenu === 2 && typeof sddm.canPowerOff !== "undefined" && sddm.canPowerOff; text: duskLayout.locale === "de" ? "Ausschalten" : "Power off"; onClicked: sddm.powerOff() }
            }
        }

        MouseArea {
            anchors.fill: parent
            onClicked: parent.forceActiveFocus()
        }
    }
}
