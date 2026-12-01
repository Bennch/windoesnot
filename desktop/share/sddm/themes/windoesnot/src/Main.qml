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

                UsernameInput {
                    id: usernameInput
                    nextDown: passwordInput.password
                }

                PasswordField {
                    id: passwordInput
                    nextDown: loginButton.authenticateBtn
                }

                LoginButton {
                    id: loginButton
                    usernameField: usernameInput.username
                    passwordField: passwordInput.password
                    environmentIndex: environmentButton.currentIndex
                }

                Connections {
                    target: root.sddmApi
                    function onLoginSucceeded() {
                    }
                    function onLoginFailed() {
                    }
                }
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
                    model: userModel
                    textRole: "name"
                    currentIndex: model.lastIndex
                    background: Rectangle { color: "transparent" }
                    contentItem: Text { text: root.cfg.DuskPreview === "true" ? root.systemLocale.text("userName") : duskUser.currentText; color: "white"; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 18; font.family: root.font.family }
                }
                Rectangle {
                    width: parent.width; height: 48; radius: 24
                    color: "#dd111921"
                    TextInput {
                        id: duskPassword
                        anchors.left: parent.left; anchors.right: duskArrow.left
                        anchors.leftMargin: 20; anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: -1
                        height: parent.height; verticalAlignment: TextInput.AlignVCenter
                        color: "white"; font.pixelSize: 15
                        echoMode: TextInput.Password
                        activeFocusOnTab: true
                        onAccepted: duskLayout.login()
                        Text { anchors.fill: parent; verticalAlignment: Text.AlignVCenter; text: duskLayout.locale === "de" ? "Passwort" : "Password"; color: "#bbbbbb"; font.pixelSize: 15; visible: duskPassword.text === "" }
                    }
                    Rectangle {
                        id: duskArrow
                        anchors.right: parent.right; anchors.rightMargin: 5
                        anchors.verticalCenter: parent.verticalCenter; anchors.verticalCenterOffset: 0
                        width: 38; height: 38; radius: 19; color: "#fe6f2d"
                        Image { anchors.centerIn: parent; width: 20; height: 20; sourceSize.width: 40; sourceSize.height: 40; fillMode: Image.PreserveAspectFit; smooth: true; source: Qt.resolvedUrl("../icons/dusk-arrow.svg") }
                        MouseArea { anchors.fill: parent; onClicked: duskLayout.login() }
                    }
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
                    ComboBox { id: duskSession; width: 240; model: sessionModel; textRole: "name"; currentIndex: model.lastIndex }
                    Button {
                        text: duskLayout.locale === "de" ? "Tastaturlayout wechseln" : "Change keyboard layout"
                        onClicked: {
                            if (keyboard && keyboard.layouts && keyboard.layouts.length > 1)
                                keyboard.currentLayout = (keyboard.currentLayout + 1) % keyboard.layouts.length;
                        }
                    }
                    Text { text: duskLayout.locale === "de" ? "Benutzer und Sitzung wählen" : "Choose user and session"; color: "white"; font.pixelSize: 12 }
                }
            }
            function login() {
                if (duskUser.currentText && duskPassword.text)
                    sddm.login(duskUser.currentText, duskPassword.text, duskSession.currentIndex);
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
                Repeater {
                    model: ["dusk-network.svg", "dusk-access.svg", "dusk-power.svg"]
                    Rectangle {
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
                Button { visible: duskLayout.actionMenu === 2; text: duskLayout.locale === "de" ? "Neustart" : "Restart"; onClicked: sddm.reboot() }
                Button { visible: duskLayout.actionMenu === 2; text: duskLayout.locale === "de" ? "Ausschalten" : "Power off"; onClicked: sddm.powerOff() }
            }
        }

        MouseArea {
            anchors.fill: parent
            onClicked: parent.forceActiveFocus()
        }
    }
}
