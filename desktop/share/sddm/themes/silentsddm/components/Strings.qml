pragma Singleton

import QtQuick
import QtCore

/*
    German/English strings for everything the WinDoesNot login additions show.
    The language follows /etc/locale.conf (same mechanism as the windoesnot
    theme's SystemLocale.qml); anything else falls back to English.
    Labels SDDM already translates itself (textConstants.*) are not repeated here.
*/
QtObject {
    id: strings
    property string name: "en_US"
    readonly property bool german: name.indexOf("de") === 0
    property Settings reader: Settings {
        location: "file:///etc/locale.conf"
    }

    function refresh() {
        reader.sync();
        const selected = String(reader.value("LC_MESSAGES", "")) || String(reader.value("LANG", "en_US.UTF-8"));
        name = /^(de|en)([_\.\-]|$)/.test(selected) ? selected.split(".")[0] : "en_US";
    }

    readonly property var de: ({
            loginFailed: "Falsches Passwort oder Anmeldung fehlgeschlagen. Bitte erneut versuchen.",
            loggingIn: "Anmeldung läuft …",
            showPassword: "Passwort anzeigen",
            hidePassword: "Passwort verbergen",
            capsLock: "Feststelltaste ist aktiv",
            fingerprintHint: "Fingerabdruckleser berühren oder Passwort eingeben",
            otherUser: "Anderer Benutzer …",
            backToUsers: "Zurück zur Benutzerliste",
            enterUser: "Benutzernamen eingeben",
            hibernate: "Hibernieren",
            changeSession: "Sitzung wechseln",
            changeLayout: "Tastaturlayout wechseln",
            toggleKeyboard: "Bildschirmtastatur ein/aus",
            powerOptions: "Energie-Optionen",
            selectUser: "Benutzer wählen",
            closeUserSelection: "Benutzerauswahl schließen"
        })
    readonly property var en: ({
            loginFailed: "Wrong password or login failed. Please try again.",
            loggingIn: "Logging in…",
            showPassword: "Show password",
            hidePassword: "Hide password",
            capsLock: "Caps Lock is on",
            fingerprintHint: "Touch the fingerprint reader or enter your password",
            otherUser: "Other user…",
            backToUsers: "Back to the user list",
            enterUser: "Enter your username",
            hibernate: "Hibernate",
            changeSession: "Change session",
            changeLayout: "Change keyboard layout",
            toggleKeyboard: "Toggle virtual keyboard",
            powerOptions: "Power options",
            selectUser: "Select user",
            closeUserSelection: "Close user selection"
        })

    function t(key) {
        return (german ? de : en)[key] || en[key] || key;
    }

    Component.onCompleted: refresh()
}
