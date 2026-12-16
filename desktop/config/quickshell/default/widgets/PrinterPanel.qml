import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Taskbar popup for the print queue. Same structure as the controller panel:
// header, one card per printer with its jobs, quick action at the bottom
// (Printer Settings, system-config-printer).
Item {
    id: printerPanel
    width: 340
    height: 420

    // printer_status.py: [{name, info, state, accepting, message, reasons, default, jobs: [...]}]
    property var printers: []
    property int jobCount: 0
    property color accentColor: "#FE6F2D"
    property int borderRadius: 12
    property bool darkMode: true
    property string uiLanguage: "de"
    // Jobs asked to be cancelled; the button waits until the job leaves the queue.
    property var cancelling: ({})
    signal cancelRequested(int jobId)
    signal openAppRequested()

    clip: true

    function tr(key) { return Lang.get(key, printerPanel.uiLanguage) }

    // A printer's condition in a few words: what it reports wrong first, else its state.
    function printerStatus(p) {
        var known = [
            ["media-jam", "printer.reason.jam"], ["media-empty", "printer.reason.paper"],
            ["media-needed", "printer.reason.paper"], ["marker-supply-empty", "printer.reason.inkEmpty"],
            ["toner-empty", "printer.reason.inkEmpty"], ["marker-supply-low", "printer.reason.inkLow"],
            ["toner-low", "printer.reason.inkLow"], ["door-open", "printer.reason.open"],
            ["cover-open", "printer.reason.open"], ["offline", "printer.reason.offline"],
            ["connecting-to-device", "printer.reason.connecting"]
        ]
        var reasons = p.reasons || []
        for (var k = 0; k < known.length; k++)
            for (var r = 0; r < reasons.length; r++)
                if (reasons[r].indexOf(known[k][0]) === 0) return tr(known[k][1])
        if (p.state === "stopped") return tr("printer.state.stopped")
        if (!p.accepting) return tr("printer.state.rejecting")
        if (p.state === "printing") return tr("printer.state.printing")
        return tr("printer.state.idle")
    }

    function printerTrouble(p) {
        if (p.state === "stopped" || !p.accepting) return true
        var reasons = p.reasons || []
        for (var r = 0; r < reasons.length; r++)
            if (/-error$/.test(reasons[r]) || reasons[r].indexOf("offline") === 0) return true
        return false
    }

    function jobLine(job) {
        var parts = [tr("printer.job." + job.state)]
        if (job.kb > 0) parts.push(job.kb >= 1024 ? (job.kb / 1024).toFixed(1) + " MB" : job.kb + " KB")
        if (job.created > 0) parts.push(Qt.formatTime(new Date(job.created * 1000), "hh:mm"))
        if (!job.mine && job.user) parts.push(job.user)
        return parts.join(" • ")
    }

    onPrintersChanged: {
        // Forget cancel requests for jobs that are gone.
        var still = {}
        for (var i = 0; i < printers.length; i++)
            for (var j = 0; j < printers[i].jobs.length; j++)
                if (cancelling[printers[i].jobs[j].id]) still[printers[i].jobs[j].id] = true
        cancelling = still
    }

    Rectangle {
        anchors.fill: parent
        // Opacity follows what is behind the panel so weak text stays readable (BackdropContrast, as in Settings).
        UiI.BackdropContrast { id: bdPrinter; title: "quickshell-printer"; active: Window.window ? Window.window.visible : false; darkMode: printerPanel.darkMode; baseAlpha: printerPanel.darkMode ? UiI.Glass.alpha : UiI.Glass.light }
        color: printerPanel.darkMode ? Qt.rgba(0.125, 0.125, 0.125, bdPrinter.alpha) : Qt.rgba(0.95, 0.95, 0.95, bdPrinter.alpha)
        border.color: printerPanel.darkMode ? "#3a3a3f" : "#c0c0c0"
        border.width: 1
        topLeftRadius: printerPanel.borderRadius
        topRightRadius: printerPanel.borderRadius
        bottomLeftRadius: 0
        bottomRightRadius: 0
    }

    Item {
        anchors.fill: parent
        anchors.margins: 15

        Column {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            spacing: 15

            Item {
                width: parent.width
                height: 30
                Text {
                    text: printerPanel.tr("printer.title")
                    font.pixelSize: UiI.UiScale.px(16)
                    font.weight: Font.DemiBold
                    color: printerPanel.darkMode ? "#ffffff" : "#000000"
                    renderType: Text.NativeRendering
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: printerPanel.jobCount === 1 ? printerPanel.tr("printer.oneJob")
                        : printerPanel.tr("printer.jobs").replace("%1", printerPanel.jobCount)
                    font.pixelSize: UiI.UiScale.px(12)
                    color: printerPanel.jobCount > 0 ? printerPanel.accentColor : (printerPanel.darkMode ? "#999999" : "#666666")
                }
            }

            Rectangle {
                width: parent.width
                height: 1
                color: printerPanel.darkMode ? "#3a3a3a" : "#d0d0d0"
            }

            Column {
                width: parent.width
                spacing: 10

                Text {
                    text: printerPanel.tr("printer.queue")
                    font.pixelSize: UiI.UiScale.px(13)
                    color: printerPanel.darkMode ? "#999999" : "#666666"
                }

                Rectangle {
                    width: parent.width
                    height: 255
                    radius: 8
                    color: printerPanel.darkMode ? Qt.rgba(0.1, 0.1, 0.1, 0.5) : Qt.rgba(0.9, 0.9, 0.9, 0.8)
                    border.width: 1
                    border.color: printerPanel.darkMode ? Qt.rgba(0.23, 0.23, 0.23, 0.5) : Qt.rgba(0.7, 0.7, 0.7, 0.8)
                    clip: true

                    Text {
                        visible: printerPanel.printers.length === 0
                        anchors.centerIn: parent
                        width: parent.width - 30
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        text: printerPanel.tr("printer.none")
                        font.pixelSize: UiI.UiScale.px(12)
                        color: printerPanel.darkMode ? "#666666" : "#444444"
                    }

                    ListView {
                        id: printerList
                        anchors.fill: parent
                        anchors.margins: 5
                        spacing: 5
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: printerPanel.printers

                        delegate: Rectangle {
                            id: card
                            required property var modelData
                            readonly property bool busy: modelData.jobs.length > 0
                            readonly property bool trouble: printerPanel.printerTrouble(modelData)
                            width: printerList.width
                            height: cardColumn.implicitHeight + 20
                            radius: 6
                            color: busy
                                ? Qt.rgba(printerPanel.accentColor.r, printerPanel.accentColor.g, printerPanel.accentColor.b, 0.3)
                                : (printerPanel.darkMode ? Qt.rgba(1, 1, 1, 0.04) : Qt.rgba(0, 0, 0, 0.04))
                            border.width: 1
                            border.color: busy ? printerPanel.accentColor
                                : (printerPanel.darkMode ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.1))

                            Column {
                                id: cardColumn
                                x: 10
                                y: 10
                                width: parent.width - 20
                                spacing: 8

                                Row {
                                    width: parent.width
                                    spacing: 12

                                    ProjectIcon {
                                        name: "printer"
                                        font.pixelSize: UiI.UiScale.px(24)
                                        anchors.verticalCenter: parent.verticalCenter
                                    }

                                    Column {
                                        anchors.verticalCenter: parent.verticalCenter
                                        spacing: 3
                                        width: parent.width - 36

                                        Text {
                                            text: card.modelData.info
                                            width: parent.width
                                            font.pixelSize: UiI.UiScale.px(13)
                                            color: printerPanel.darkMode ? "#ffffff" : "#000000"
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            width: parent.width
                                            elide: Text.ElideRight
                                            font.pixelSize: UiI.UiScale.px(11)
                                            color: card.trouble ? (printerPanel.darkMode ? "#ff8a80" : "#c62828")
                                                : (card.busy ? printerPanel.accentColor : (printerPanel.darkMode ? "#999999" : "#666666"))
                                            text: {
                                                var parts = [printerPanel.printerStatus(card.modelData)]
                                                if (card.modelData.default) parts.push(printerPanel.tr("printer.default"))
                                                return parts.join(" • ")
                                            }
                                        }
                                    }
                                }

                                Repeater {
                                    model: card.modelData.jobs
                                    delegate: Rectangle {
                                        id: jobRow
                                        required property var modelData
                                        readonly property bool waiting: printerPanel.cancelling[modelData.id] === true
                                        width: cardColumn.width
                                        height: 42
                                        radius: 4
                                        color: printerPanel.darkMode ? Qt.rgba(0, 0, 0, 0.25) : Qt.rgba(1, 1, 1, 0.55)

                                        Column {
                                            anchors.left: parent.left
                                            anchors.leftMargin: 10
                                            anchors.right: cancelButton.left
                                            anchors.rightMargin: 8
                                            anchors.verticalCenter: parent.verticalCenter
                                            spacing: 2

                                            Text {
                                                width: parent.width
                                                elide: Text.ElideMiddle
                                                text: jobRow.modelData.title || printerPanel.tr(jobRow.modelData.mine ? "printer.untitled" : "printer.otherUser")
                                                font.pixelSize: UiI.UiScale.px(12)
                                                color: printerPanel.darkMode ? "#ffffff" : "#000000"
                                            }
                                            Text {
                                                width: parent.width
                                                elide: Text.ElideRight
                                                text: printerPanel.jobLine(jobRow.modelData)
                                                font.pixelSize: UiI.UiScale.px(11)
                                                color: printerPanel.darkMode ? "#aaaaaa" : "#555555"
                                            }
                                        }

                                        Rectangle {
                                            id: cancelButton
                                            visible: jobRow.modelData.mine
                                            anchors.right: parent.right
                                            anchors.rightMargin: 8
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: 84
                                            height: 24
                                            radius: 4
                                            opacity: jobRow.waiting ? 0.6 : 1
                                            color: printerPanel.darkMode
                                                ? (cancelArea.containsMouse && !jobRow.waiting ? "#5a5a5a" : "#4a4a4a")
                                                : (cancelArea.containsMouse && !jobRow.waiting ? "#c0c0c0" : "#d0d0d0")

                                            Text {
                                                anchors.centerIn: parent
                                                text: printerPanel.tr(jobRow.waiting ? "printer.cancelling" : "printer.cancel")
                                                font.pixelSize: UiI.UiScale.px(11)
                                                color: printerPanel.darkMode ? "#ffffff" : "#000000"
                                            }

                                            MouseArea {
                                                id: cancelArea
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                cursorShape: jobRow.waiting ? Qt.ArrowCursor : Qt.PointingHandCursor
                                                onClicked: {
                                                    if (jobRow.waiting) return
                                                    var next = Object.assign({}, printerPanel.cancelling)
                                                    next[jobRow.modelData.id] = true
                                                    printerPanel.cancelling = next
                                                    printerPanel.cancelRequested(jobRow.modelData.id)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 32
                radius: 6
                color: printerPanel.darkMode
                    ? (openAppArea.containsMouse ? "#5a5a5a" : "#4a4a4a")
                    : (openAppArea.containsMouse ? "#c0c0c0" : "#d0d0d0")
                Text {
                    anchors.centerIn: parent
                    text: printerPanel.tr("printer.openApp")
                    font.pixelSize: UiI.UiScale.px(12)
                    color: printerPanel.darkMode ? "#ffffff" : "#000000"
                }
                MouseArea {
                    id: openAppArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: printerPanel.openAppRequested()
                }
            }
        }
    }
}
