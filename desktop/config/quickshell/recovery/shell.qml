//@ pragma Env QT_QUICK_CONTROLS_STYLE=Basic
//@ pragma Env QT_QPA_PLATFORMTHEME=

// Start-up recovery screen, shown full screen in the recovery system after the start failed more than once.
// Started by windoesnot-recovery-boot (`qs -c recovery`). It only talks to the root helper
// `windoesnot-recovery-env` (one line of JSON per call, see docs/dev/codex-20261130/MISSION-BOOT-RECOVERY.md).
// WINDOESNOT_RECOVERY_DEMO=1 uses built-in sample data and changes nothing.

import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root

    // ---- data
    property var info: ({ ok: false, reason: "failed_boots", tries: 2, kernel: "", version: "", keyboard: "", restore_points: [], recommended: null, can: {} })
    property bool demo: Quickshell.env("WINDOESNOT_RECOVERY_DEMO") === "1"
    property string lang: ((Quickshell.env("LANG") || "en").substring(0, 2) === "de") ? "de" : "en"
    function tr(de, en) { return lang === "de" ? de : en }

    // ---- state
    property string page: "main"          // main | more | busy | done
    property int current: 0               // keyboard selection
    property int countdown: 20            // seconds until the recommended action starts by itself (0 = stopped)
    property bool counting: true
    property string busyText: ""
    property string resultText: ""
    readonly property string recommendedId: info.recommended || ""
    readonly property bool hasRecommended: recommendedId !== ""
    readonly property var recommendedPoint: {
        var p = info.restore_points || []
        for (var i = 0; i < p.length; i++) if (p[i].id === recommendedId) return p[i]
        return null
    }

    function stopCountdown() { counting = false }
    function triesWord(german) {
        var n = info.tries || 0
        if (german) return n === 2 ? "zweimal" : n === 3 ? "dreimal" : "mehrfach"
        return n === 2 ? "twice" : n === 3 ? "three times" : "several times"
    }
    function pad(n) { return (n < 10 ? "0" : "") + n }
    function parseDate(text) {
        if (!text) return null
        var d = new Date(String(text).replace(" ", "T"))
        return isNaN(d.getTime()) ? null : d
    }
    // "heute, 08:14" / "gestern, 10:15" / "28.11.2026, 10:15"
    function whenText(text) {
        var d = parseDate(text)
        if (!d) return ""
        var now = new Date(), clock = pad(d.getHours()) + ":" + pad(d.getMinutes())
        var days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000)
        if (days === 0) return tr("heute, ", "today, ") + clock
        if (days === 1) return tr("gestern, ", "yesterday, ") + clock
        return (lang === "de" ? pad(d.getDate()) + "." + pad(d.getMonth() + 1) + "." + d.getFullYear() : d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate())) + ", " + clock
    }
    function kindText(p) {
        if (!p) return ""
        if (p.kind === "update") return tr("Vor einem Update", "Before an update")
        if (p.kind === "manual") return tr("Von dir erstellt", "Created by you")
        if (p.kind === "boot") return tr("Beim Start erstellt", "Created at start-up")
        return p.description || ""
    }
    // second line of a restore point: what it is and when it was made, e.g. "Vor einem Update · gestern, 10:15"
    function pointSub(p) {
        if (!p) return ""
        var parts = [kindText(p), whenText(p.date)].filter(function(x) { return x !== "" })
        return parts.length ? parts.join(" · ") : (p.label || "")
    }
    function formatLabel(p) { return pointSub(p) }

    // Rows of the main page, in order. The first row is the recommended one when there is a restore point.
    readonly property var mainRows: {
        var rows = []
        if (hasRecommended)
            rows.push({ id: "goback", icon: "history", recommended: true,
                        title: tr("Frühere Version starten", "Start the earlier version"),
                        sub: recommendedPoint ? (recommendedPoint.date ? pointSub(recommendedPoint) : (recommendedPoint.label || "")) : "" })
        rows.push({ id: "again", icon: "refresh", recommended: false,
                    title: tr("Nochmal versuchen", "Try again"),
                    sub: tr("Normal starten, als wäre nichts passiert", "Start normally, as if nothing happened") })
        rows.push({ id: "more", icon: "tools", recommended: false, chevron: true,
                    title: tr("Weitere Optionen", "More options"),
                    sub: tr("Abgesicherter Modus, Datenträger prüfen, Problem melden", "Safe mode, check the disk, report a problem") })
        return rows
    }
    readonly property var moreRows: {
        var rows = []
        var can = info.can || {}
        if ((info.restore_points || []).length > 1) rows.push({ id: "points", icon: "history", chevron: true, title: tr("Anderen Wiederherstellungspunkt wählen", "Choose another restore point"), sub: tr(info.restore_points.length + " Wiederherstellungspunkte vorhanden", info.restore_points.length + " restore points available") })
        if (can.safe_mode !== false) rows.push({ id: "safe", icon: "shield", title: tr("Abgesicherter Modus", "Safe mode"), sub: tr("Startet ohne Programme, die sich selbst starten", "Starts without programs that open by themselves") })
        if (can.check_disk !== false) rows.push({ id: "disk", icon: "disk", title: tr("Datenträger prüfen", "Check the disk"), sub: tr("Sucht Fehler, ohne etwas zu verändern", "Looks for errors without changing anything") })
        if (can.report !== false) rows.push({ id: "report", icon: "report", title: tr("Problem melden", "Report a problem"), sub: tr("Erstellt einen Bericht ohne persönliche Daten", "Creates a report without personal data") })
        rows.push({ id: "back", icon: "back", title: tr("Zurück", "Back"), sub: "" })
        return rows
    }
    readonly property var pointRows: {
        var rows = [], p = info.restore_points || []
        for (var i = 0; i < p.length; i++)
            rows.push({ id: "pt:" + p[i].id, icon: "history", recommended: p[i].id === recommendedId,
                        title: whenText(p[i].date) || p[i].label || p[i].id, sub: kindText(p[i]) })
        rows.push({ id: "backmore", icon: "back", title: tr("Zurück", "Back"), sub: "" })
        return rows
    }
    readonly property var rows: page === "points" ? pointRows : page === "more" ? moreRows : mainRows

    // ---- helper calls
    Process {
        id: infoProc
        command: ["sudo", "-n", "windoesnot-recovery-env", "info"]
        stdout: StdioCollector { id: infoOut }
        onExited: {
            try { var d = JSON.parse(infoOut.text); if (d.ok !== false) { root.info = d; root.current = 0 } } catch (e) {}
        }
    }
    Process {
        id: actProc
        stdout: StdioCollector { id: actOut }
        onExited: function(code) {
            var ok = false, err = ""
            try { var d = JSON.parse(actOut.text); ok = d.ok === true; err = d.error || "" } catch (e) { err = "" }
            root.busyText = ""
            root.page = "done"
            root.resultText = ok ? root.tr("Fertig. Der Rechner startet neu …", "Done. The computer is restarting …")
                                 : root.tr("Das hat nicht geklappt", "That did not work") + (err ? " (" + err + ")" : "")
            if (ok && !root.demo) rebootTimer.start()
            if (!ok) doneTimer.start()
        }
    }
    Timer { id: rebootTimer; interval: 2500; onTriggered: runHelper(["reboot"], false) }
    Timer { id: doneTimer; interval: 4000; onTriggered: { root.page = "main"; root.current = 0 } }

    function runHelper(args, showBusy) {
        if (demo) { if (showBusy) { busyText = tr("Demo: nichts wird verändert", "Demo: nothing is changed"); demoTimer.start() } return }
        actProc.command = ["sudo", "-n", "windoesnot-recovery-env"].concat(args)
        actProc.running = true
    }
    Timer { id: demoTimer; interval: 1500; onTriggered: { busyText = ""; page = "main" } }

    function activate(row) {
        stopCountdown()
        if (row.id === "goback") { page = "busy"; busyText = tr("Frühere Version wird wiederhergestellt …", "Restoring the earlier version …"); runHelper(["go-back", recommendedId], true) }
        else if (row.id === "again") { page = "busy"; busyText = tr("Wird gestartet …", "Starting …"); runHelper(["try-again"], true) }
        else if (row.id === "more") { page = "more"; current = 0 }
        else if (row.id === "points") { page = "points"; current = 0 }
        else if (row.id === "backmore") { page = "more"; current = 0 }
        else if (row.id.indexOf("pt:") === 0) { page = "busy"; busyText = tr("Wiederherstellungspunkt wird wiederhergestellt …", "Restoring the restore point …"); runHelper(["go-back", row.id.substring(3)], true) }
        else if (row.id === "back") { page = "main"; current = 0 }
        else if (row.id === "safe") { page = "busy"; busyText = tr("Abgesicherter Modus wird gestartet …", "Starting safe mode …"); runHelper(["safe-mode"], true) }
        else if (row.id === "disk") { page = "busy"; busyText = tr("Datenträger wird geprüft …", "Checking the disk …"); runHelper(["check-disk"], true) }
        else if (row.id === "report") { page = "busy"; busyText = tr("Bericht wird erstellt …", "Creating the report …"); runHelper(["report"], true) }
    }

    Timer {
        interval: 1000; repeat: true; running: root.counting && root.page === "main" && root.hasRecommended
        onTriggered: { root.countdown -= 1; if (root.countdown <= 0) { root.counting = false; root.activate(root.mainRows[0]) } }
    }

    Component.onCompleted: { if (!demo) infoProc.running = true; else root.info = demoInfo }

    function iso(daysAgo, h, m) { var d = new Date(); d.setDate(d.getDate() - daysAgo); d.setHours(h, m, 0, 0); return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":00" }
    readonly property var demoInfo: ({ ok: true, reason: "failed_boots", tries: 2, kernel: "7.3.6-cachyos", version: "0.1.0-34", keyboard: "de",
        restore_points: [{ id: "d4", date: iso(0, 7, 58), kind: "update", description: "pacman -Syu" }, { id: "d3", date: iso(1, 18, 20), kind: "manual", description: "" },
                         { id: "d2", date: iso(4, 10, 15), kind: "update", description: "pacman -Syu" }, { id: "d1", date: iso(9, 21, 2), kind: "boot", description: "" }],
        recommended: "d4", can: { safe_mode: true, check_disk: true, report: true } })


    // ---- windows: full screen layer-shell window in the recovery system; WINDOESNOT_RECOVERY_WINDOW=floating for tests
    readonly property bool floating: Quickshell.env("WINDOESNOT_RECOVERY_WINDOW") === "floating"
    PanelWindow {
        visible: !root.floating
        anchors { top: true; bottom: true; left: true; right: true }
        color: "#000000"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
        WlrLayershell.exclusionMode: ExclusionMode.Ignore
        Scene { r: root }
    }
    FloatingWindow {
        visible: root.floating
        title: "windoesnot-recovery-test"
        implicitWidth: 1440; implicitHeight: 900
        color: "#000000"
        Scene { r: root }
    }

    // The screen itself, used by the full screen window and by the test window.
    readonly property color accent: "#fe6f2d"
    readonly property string family: "Plus Jakarta Sans"
    component Scene: Item {
        id: scene
        property var r: null
        anchors.fill: parent
        focus: true
        Keys.onPressed: function(event) {
            r.stopCountdown()
            if (r.page === "busy") { event.accepted = true; return }
            if (event.key === Qt.Key_Down) { r.current = Math.min(r.rows.length - 1, r.current + 1); event.accepted = true }
            else if (event.key === Qt.Key_Up) { r.current = Math.max(0, r.current - 1); event.accepted = true }
            else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) { r.activate(r.rows[r.current]); event.accepted = true }
            else if (event.key === Qt.Key_Escape && r.page === "points") { r.page = "more"; r.current = 0; event.accepted = true }
            else if (event.key === Qt.Key_Escape && r.page === "more") { r.page = "main"; r.current = 0; event.accepted = true }
        }
        MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton; onPositionChanged: r.stopCountdown() }

        ColumnLayout {
            id: column
            anchors.horizontalCenter: parent.horizontalCenter
            y: Math.max(40, parent.height * 0.5 - implicitHeight * 0.55)
            width: Math.min(parent.width - 48, 580)
            spacing: 0

            // logo: the WinDoesNot wordmark (light version for dark backgrounds)
            Image {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 230; Layout.preferredHeight: 43
                sourceSize.width: 460; fillMode: Image.PreserveAspectFit; smooth: true
                source: Qt.resolvedUrl("logo.png")
            }

            Text {
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 30
                horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true; wrapMode: Text.WordWrap
                color: "#ffffff"; font.family: r.family; font.pixelSize: 30; font.weight: Font.DemiBold
                text: r.page === "points" ? r.tr("Wiederherstellungspunkt wählen", "Choose a restore point")
                    : r.page === "more" ? r.tr("Weitere Optionen", "More options")
                    : r.page === "busy" ? r.busyText
                    : r.page === "done" ? r.resultText
                    : r.tr("Das System ist nicht richtig gestartet", "Your system didn't start properly")
            }
            Text {
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 14; Layout.fillWidth: true; Layout.maximumWidth: 480
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                visible: r.page === "main" || r.page === "more" || r.page === "points"
                color: "#a4a4ad"; font.family: r.family; font.pixelSize: 16; lineHeight: 1.25
                text: r.page === "points"
                    ? r.tr("Dein Rechner geht auf den Stand des gewählten Punktes zurück. Deine Dateien im Home-Ordner bleiben unverändert.", "Your computer goes back to the state of the chosen point. The files in your home folder are not changed.")
                    : r.page === "more"
                    ? r.tr("Wähle, wie es weitergehen soll. Deine Dateien werden dabei nicht verändert.", "Choose how to continue. Your files are not changed.")
                    : r.tr("Das System hat sich beim Starten " + r.triesWord(true) + " beendet. Meist passt dann das letzte Update nicht zu diesem Rechner. Deine Dateien sind sicher.",
                              "It stopped " + r.triesWord(false) + " while starting, which usually means the last update didn't agree with this PC. Your files are safe.")
            }

            // busy spinner
            Item {
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 36; width: 36; height: 36; visible: r.page === "busy"
                Rectangle { anchors.fill: parent; radius: 18; color: "transparent"; border.width: 3; border.color: "#2a2a30" }
                Rectangle {
                    id: spin; anchors.fill: parent; radius: 18; color: "transparent"; border.width: 3; border.color: "transparent"
                    Rectangle { width: 9; height: 9; radius: 5; color: r.accent; x: 13.5; y: -3 }
                    RotationAnimation on rotation { from: 0; to: 360; duration: 1100; loops: Animation.Infinite; running: r.page === "busy" }
                }
            }

            // option rows
            Repeater {
                model: r.page === "main" || r.page === "more" || r.page === "points" ? r.rows : []
                delegate: Rectangle {
                    id: rowItem
                    required property var modelData
                    required property int index
                    readonly property bool selected: r.current === index
                    Layout.fillWidth: true
                    Layout.topMargin: index === 0 ? 36 : 12
                    Layout.preferredHeight: 74
                    radius: 14
                    color: selected ? "#16110e" : "#0d0d10"
                    border.width: selected ? 2 : 1
                    border.color: selected ? r.accent : "#222228"
                    Behavior on border.color { ColorAnimation { duration: 120 } }
                    Behavior on color { ColorAnimation { duration: 120 } }

                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 20; anchors.rightMargin: 20; spacing: 18
                        Icon { kind: rowItem.modelData.icon; size: 24; color: rowItem.selected ? "#ffffff" : "#d4d4da" }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 4
                            RowLayout {
                                spacing: 10
                                Text { text: rowItem.modelData.title; color: "#ffffff"; font.family: r.family; font.pixelSize: 17; font.weight: Font.DemiBold }
                                Rectangle {
                                    visible: rowItem.modelData.recommended === true
                                    implicitWidth: recText.implicitWidth + 18; implicitHeight: 22; radius: 11; color: "#33190d"
                                    Text { id: recText; anchors.centerIn: parent; text: r.tr("Empfohlen", "Recommended"); color: "#ff9d6e"; font.family: r.family; font.pixelSize: 12; font.weight: Font.Medium }
                                }
                            }
                            Text { visible: text !== ""; Layout.fillWidth: true; elide: Text.ElideRight; text: rowItem.modelData.sub; color: "#9a9aa4"; font.family: r.family; font.pixelSize: 14 }
                        }
                        Icon { visible: rowItem.modelData.chevron === true; kind: "chevron"; size: 18; color: "#8a8a94" }
                    }
                    MouseArea {
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: { r.current = rowItem.index; r.stopCountdown() }
                        onClicked: r.activate(rowItem.modelData)
                    }
                }
            }

            // hint line with the countdown
            RowLayout {
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 30; spacing: 10
                visible: r.page === "main" || r.page === "more" || r.page === "points"
                KeyboardGlyph { glyphColor: "#8a8a94"; scale: 0.8 }
                Text {
                    color: "#8a8a94"; font.family: r.family; font.pixelSize: 14
                    text: r.tr("Pfeiltasten wählen, Eingabe startet.", "Arrow keys to choose, Enter to start.")
                          + (r.page === "main" && r.counting && r.hasRecommended
                             ? " " + r.tr("Die frühere Version startet in " + r.countdown + " Sekunden.", "Starting the earlier version in " + r.countdown + " seconds.") : "")
                }
            }
        }

        // bottom left: keyboard layout
        Rectangle {
            anchors.left: parent.left; anchors.bottom: parent.bottom; anchors.margins: 28
            height: 40; width: kbRow.implicitWidth + 28; radius: 20; color: "#101014"; border.width: 1; border.color: "#1e1e24"
            visible: r.info.keyboard !== undefined && r.info.keyboard !== ""
            RowLayout {
                id: kbRow; anchors.centerIn: parent; spacing: 9
                KeyboardGlyph { glyphColor: "#cfcfd6" }
                Text { text: r.tr("Tastatur: ", "Keyboard: ") + String(r.info.keyboard).toUpperCase(); color: "#cfcfd6"; font.family: r.family; font.pixelSize: 14 }
            }
        }

        // bottom right: accessibility (high contrast / larger text is up to the session) and power
        Row {
            anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 28; spacing: 12
            Rectangle {
                width: 44; height: 44; radius: 22; color: accMouse.containsMouse ? "#1b1b21" : "#101014"; border.width: 1; border.color: "#1e1e24"
                Icon { anchors.centerIn: parent; kind: "access"; size: 20; color: "#e6e6ec" }
                MouseArea { id: accMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { r.stopCountdown(); r.runHelper(["accessibility"], false) } }
            }
            Rectangle {
                width: 44; height: 44; radius: 22; color: powMouse.containsMouse ? "#1b1b21" : "#101014"; border.width: 1; border.color: "#1e1e24"
                Icon { anchors.centerIn: parent; kind: "power"; size: 20; color: "#e6e6ec" }
                MouseArea { id: powMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { r.stopCountdown(); powerMenu.visible = !powerMenu.visible } }
                Rectangle {
                    id: powerMenu; visible: false
                    width: 190; height: 96; radius: 14; color: "#14141a"; border.width: 1; border.color: "#2a2a32"
                    anchors.right: parent.right; anchors.bottom: parent.top; anchors.bottomMargin: 10
                    Column {
                        anchors.fill: parent; anchors.margins: 6
                        Repeater {
                            model: [ { t: r.tr("Neu starten", "Restart"), a: "reboot" }, { t: r.tr("Ausschalten", "Shut down"), a: "poweroff" } ]
                            delegate: Rectangle {
                                required property var modelData
                                width: parent.width; height: 40; radius: 9; color: pm.containsMouse ? "#22222b" : "transparent"
                                Text { anchors.verticalCenter: parent.verticalCenter; x: 14; text: modelData.t; color: "#ffffff"; font.family: r.family; font.pixelSize: 15 }
                                MouseArea { id: pm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { powerMenu.visible = false; r.runHelper([modelData.a], false) } }
                            }
                        }
                    }
                }
            }
        }
    }

    // a small keyboard drawn from rectangles (the theme's keyboard icon looks like a command key)
    component KeyboardGlyph: Item {
        property color glyphColor: "#ffffff"
        width: 22; height: 16
        Rectangle { anchors.fill: parent; radius: 3; color: "transparent"; border.width: 1.5; border.color: parent.glyphColor }
        Repeater {
            model: 4
            Rectangle { width: 2.5; height: 2.5; radius: 0.6; color: parent.glyphColor; x: 3.5 + index * 4.5; y: 3.5 }
        }
        Repeater {
            model: 4
            Rectangle { width: 2.5; height: 2.5; radius: 0.6; color: parent.glyphColor; x: 3.5 + index * 4.5; y: 7.5 }
        }
        Rectangle { width: 10; height: 2.2; radius: 0.8; color: parent.glyphColor; x: 6; y: 11 }
    }

    // icons from the theme, copied into this config (the recovery system needs nothing else); drawn in the requested colour
    component Icon: Image {
        id: ic
        property string kind: ""
        property int size: 24
        property color color: "#ffffff"
        width: size; height: size
        sourceSize.width: size * 2; sourceSize.height: size * 2
        source: kind === "" ? "" : Qt.resolvedUrl("icons/" + kind + ".svg")
        fillMode: Image.PreserveAspectFit; smooth: true
        layer.enabled: true
        layer.effect: MultiEffect { colorization: 1.0; colorizationColor: ic.color }
    }
}
