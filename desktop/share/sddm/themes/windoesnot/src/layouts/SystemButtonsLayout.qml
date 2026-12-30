// qmllint disable unqualified

import QtQuick 2.15
import QtQuick.Layouts 1.15
import SddmComponents 2.0 as SDDM
import "../components/buttons"

RowLayout {
    id: systemButtons
    Layout.alignment: Qt.AlignHCenter
    Layout.preferredHeight: root.height / 8
    Layout.maximumHeight: root.height / 8

    property string a2: config.FormPosition
    Layout.leftMargin: 0

    spacing: root.font.pointSize * 5

    SDDM.TextConstants {
        id: textConstants
    }

    // Each action only appears when this SDDM version/the system allows it;
    // canHibernate does not exist in older SDDM, hence the typeof guard.
    readonly property bool powerEnabled: config.ShowPowerButtons !== "false"
    property var shutdown: [root.systemLocale.text("shutdown"), powerEnabled && typeof sddm.canPowerOff !== "undefined" && sddm.canPowerOff]
    property var restart: [root.systemLocale.text("reboot"), powerEnabled && typeof sddm.canReboot !== "undefined" && sddm.canReboot]
    property var sleep: [root.systemLocale.text("suspend"), powerEnabled && typeof sddm.canSuspend !== "undefined" && sddm.canSuspend]
    property var hibernate: [root.systemLocale.text("hibernate"), powerEnabled && typeof sddm.canHibernate !== "undefined" && sddm.canHibernate]

    enabled: !root.loginBusy

    Repeater {
        model: [systemButtons.shutdown, systemButtons.restart, systemButtons.sleep, systemButtons.hibernate]

        SystemButton {
            text: modelData[0]
            idx: index
            visible: modelData[1]
        }
    }
}
