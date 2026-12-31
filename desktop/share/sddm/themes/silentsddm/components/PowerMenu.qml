import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    id: selector
    width: Config.powerPopupWidth * Config.automaticScale(Screen.devicePixelRatio)
    spacing: 2

    signal close

    // An action is only offered when SDDM/logind allow it (hidden items are skipped by KeyNavigation).
    // canHibernate does not exist in older SDDM, hence the typeof guards.
    readonly property bool canSuspend: typeof sddm.canSuspend !== "undefined" && sddm.canSuspend
    readonly property bool canHibernate: Config.showHibernate && typeof sddm.canHibernate !== "undefined" && sddm.canHibernate
    readonly property bool canReboot: typeof sddm.canReboot !== "undefined" && sddm.canReboot
    readonly property bool canPowerOff: typeof sddm.canPowerOff !== "undefined" && sddm.canPowerOff

    KeyNavigation.up: shutdownButton
    KeyNavigation.down: suspendButton

    IconButton {
        id: hibernateButton

        preferredWidth: Layout.preferredWidth
        Layout.preferredHeight: Config.menuAreaPopupsItemHeight * Config.automaticScale(Screen.devicePixelRatio)
        Layout.preferredWidth: Config.powerPopupWidth * Config.automaticScale(Screen.devicePixelRatio)

        visible: selector.canHibernate
        focus: selector.visible && !suspendButton.visible
        width: Layout.preferredWidth
        enabled: selector.canHibernate
        icon: Config.getIcon("power-suspend.svg")
        contentColor: Config.menuAreaPopupsContentColor
        activeContentColor: Config.menuAreaPopupsActiveContentColor
        fontFamily: Config.menuAreaPopupsFontFamily
        backgroundColor: "transparent"
        activeBackgroundColor: Config.menuAreaPopupsActiveOptionBackgroundColor
        activeBackgroundOpacity: Config.menuAreaPopupsActiveOptionBackgroundOpacity
        iconSize: Config.menuAreaPopupsIconSize
        fontSize: Config.menuAreaPopupsFontSize
        onClicked: {
            selector.close();
            if (typeof sddm.hibernate === "function")
                sddm.hibernate();
        }
        label: Strings.t("hibernate")

        KeyNavigation.up: shutdownButton
        KeyNavigation.down: suspendButton
    }

    IconButton {
        id: suspendButton

        preferredWidth: Layout.preferredWidth
        Layout.preferredHeight: Config.menuAreaPopupsItemHeight * Config.automaticScale(Screen.devicePixelRatio)
        Layout.preferredWidth: Config.powerPopupWidth * Config.automaticScale(Screen.devicePixelRatio)

        visible: selector.canSuspend
        focus: selector.visible
        width: Layout.preferredWidth
        enabled: selector.canSuspend
        icon: Config.getIcon("power-suspend.svg")
        contentColor: Config.menuAreaPopupsContentColor
        activeContentColor: Config.menuAreaPopupsActiveContentColor
        fontFamily: Config.menuAreaPopupsFontFamily
        backgroundColor: "transparent"
        activeBackgroundColor: Config.menuAreaPopupsActiveOptionBackgroundColor
        activeBackgroundOpacity: Config.menuAreaPopupsActiveOptionBackgroundOpacity
        iconSize: Config.menuAreaPopupsIconSize
        fontSize: Config.menuAreaPopupsFontSize
        onClicked: {
            selector.close();
            sddm.suspend();
        }
        label: textConstants.suspend

        KeyNavigation.up: hibernateButton
        KeyNavigation.down: rebootButton
    }

    IconButton {
        id: rebootButton

        preferredWidth: Layout.preferredWidth
        Layout.preferredHeight: Config.menuAreaPopupsItemHeight * Config.automaticScale(Screen.devicePixelRatio)
        Layout.preferredWidth: Config.powerPopupWidth * Config.automaticScale(Screen.devicePixelRatio)

        visible: selector.canReboot
        focus: selector.visible
        width: Layout.preferredWidth
        enabled: selector.canReboot
        icon: Config.getIcon("power-reboot.svg")
        contentColor: Config.menuAreaPopupsContentColor
        activeContentColor: Config.menuAreaPopupsActiveContentColor
        fontFamily: Config.menuAreaPopupsFontFamily
        backgroundColor: "transparent"
        activeBackgroundColor: Config.menuAreaPopupsActiveOptionBackgroundColor
        activeBackgroundOpacity: Config.menuAreaPopupsActiveOptionBackgroundOpacity
        iconSize: Config.menuAreaPopupsIconSize
        fontSize: Config.menuAreaPopupsFontSize
        onClicked: {
            selector.close();
            sddm.reboot();
        }
        label: textConstants.reboot

        KeyNavigation.up: suspendButton
        KeyNavigation.down: shutdownButton
    }

    IconButton {
        id: shutdownButton

        preferredWidth: Layout.preferredWidth
        Layout.preferredHeight: Config.menuAreaPopupsItemHeight * Config.automaticScale(Screen.devicePixelRatio)
        Layout.preferredWidth: Config.powerPopupWidth * Config.automaticScale(Screen.devicePixelRatio)

        visible: selector.canPowerOff
        focus: selector.visible
        width: Layout.preferredWidth
        enabled: selector.canPowerOff
        icon: Config.getIcon("power.svg")
        contentColor: Config.menuAreaPopupsContentColor
        activeContentColor: Config.menuAreaPopupsActiveContentColor
        fontFamily: Config.menuAreaPopupsFontFamily
        backgroundColor: "transparent"
        activeBackgroundColor: Config.menuAreaPopupsActiveOptionBackgroundColor
        activeBackgroundOpacity: Config.menuAreaPopupsActiveOptionBackgroundOpacity
        iconSize: Config.menuAreaPopupsIconSize
        fontSize: Config.menuAreaPopupsFontSize
        onClicked: {
            selector.close();
            sddm.powerOff();
        }
        label: textConstants.shutdown

        KeyNavigation.up: rebootButton
        KeyNavigation.down: hibernateButton
    }

    Keys.onPressed: function (event) {
        if (event.key == Qt.Key_Return || event.key == Qt.Key_Enter || event.key === Qt.Key_Space) {
            selector.close();
        } else if (event.key === Qt.Key_CapsLock) {
            if (typeof keyboard === "undefined" || !keyboard || typeof keyboard.capsLock === "undefined")
                root.capsLockOn = !root.capsLockOn;
        }
    }
}
