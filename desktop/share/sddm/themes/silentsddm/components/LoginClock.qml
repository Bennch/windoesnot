import QtQuick
import QtQuick.Window
import QtQuick.Layouts

// Compact clock and date at the top of the login screen (format, locale, fonts and
// colours come from the [LockScreen.Clock]/[LockScreen.Date] options; switch: show-login-clock).
Item {
    id: loginClock
    visible: Config.showLoginClock && (Config.clockDisplay || Config.dateDisplay)
    width: column.width
    height: column.height

    Column {
        id: column
        spacing: 2
        Text {
            id: timeText
            anchors.horizontalCenter: parent.horizontalCenter
            visible: Config.clockDisplay
            font.pixelSize: Config.clockFontSize * 0.5 * Config.automaticScale(Screen.devicePixelRatio)
            font.weight: Config.clockFontWeight
            font.family: Config.clockFontFamily
            color: Config.clockColor
        }
        Text {
            id: dateText
            anchors.horizontalCenter: parent.horizontalCenter
            visible: Config.dateDisplay
            font.pixelSize: Config.dateFontSize * Config.automaticScale(Screen.devicePixelRatio)
            font.family: Config.dateFontFamily
            font.weight: Config.dateFontWeight
            color: Config.dateColor
        }
    }

    function refresh() {
        const now = new Date();
        // the shipped default locale is en_US: follow the system language (German) unless the config chose another one
        const locale = Qt.locale(Strings.german && Config.dateLocale === "en_US" ? "de_DE" : Config.dateLocale);
        timeText.text = now.toLocaleString(locale, Config.clockFormat);
        dateText.text = now.toLocaleString(locale, Config.dateFormat);
    }

    Timer {
        interval: 1000
        repeat: true
        running: loginClock.visible
        triggeredOnStart: true
        onTriggered: loginClock.refresh()
    }
}
