import QtQuick
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Sound effects of the WinDoesNot audio app (an Easy Effects fork): switch for its service and the preset list.
// Used by the volume panel's sound tab and by the media player window; widgets/audio_effects.py does the work.
Rectangle {
    id: effects
    property color accentColor: "#FE6F2D"
    property bool darkMode: true
    property string uiLanguage: "de"
    // True while the box is on screen: it asks the service for its state then
    property bool active: false
    onActiveChanged: if (active) fxRefresh()
    Component.onCompleted: if (active) fxRefresh()

    // Scrolling here scrolls the list; it must never reach the volume wheel of the panel or window behind
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        onWheel: function(wheel) { wheel.accepted = true }
    }

    // Sound effects (the audio app = Easy Effects fork): helper widgets/audio_effects.py talks to its service
    property bool fxInstalled: true
    property bool fxRunning: false
    property bool fxEnabled: false
    property bool fxBusy: false
    property string fxMessage: ""
    property var fxPresets: ({ output: [], input: [] })
    property var fxCurrent: ({ output: "", input: "" })
    readonly property string fxScript: Qt.resolvedUrl("audio_effects.py").toString().replace("file://", "")
    // One flat list for the view: section headers and presets of both pipelines
    readonly property var fxRows: {
        var rows = []
        var pipes = [ { key: "output", label: "audio.playback" }, { key: "input", label: "audio.microphone" } ]
        for (var i = 0; i < pipes.length; i++) {
            var names = (fxPresets && fxPresets[pipes[i].key]) || []
            if (names.length === 0) continue
            rows.push({ header: true, label: pipes[i].label, name: "", pipeline: pipes[i].key })
            for (var j = 0; j < names.length; j++)
                rows.push({ header: false, label: "", name: names[j], pipeline: pipes[i].key })
        }
        return rows
    }
    function fxRefresh() {
        if (!fxStatusProc.running) fxStatusProc.running = true
    }
    function fxRun(args) {
        if (fxActionProc.running) return
        fxBusy = true
        fxMessage = ""
        // The switch follows the click at once; the answer of the helper corrects it if it did not work
        if (args[0] === "enable") fxRunning = true
        else if (args[0] === "disable") { fxRunning = false; fxEnabled = false }
        fxActionProc.command = ["/usr/bin/python3", "-I", fxScript].concat(args)
        fxActionProc.running = true
    }

    Process {
        id: fxStatusProc
        command: ["/usr/bin/python3", "-I", effects.fxScript, "status"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var data = JSON.parse(this.text)
                    effects.fxInstalled = !!data.installed
                    effects.fxRunning = !!data.running
                    effects.fxEnabled = !!data.enabled
                    effects.fxPresets = data.presets || { output: [], input: [] }
                    effects.fxCurrent = data.current || { output: "", input: "" }
                } catch (error) {}
            }
        }
    }
    Process {
        id: fxActionProc
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var data = JSON.parse(this.text)
                    effects.fxMessage = data.ok === false ? (data.error === "start-failed" ? "audio.effectsStartFailed" : "audio.effectsFailed") : ""
                } catch (error) { effects.fxMessage = "audio.effectsFailed" }
            }
        }
        onExited: { effects.fxBusy = false; effects.fxRefresh() }
    }

    color: darkMode ? Qt.rgba(0.1, 0.1, 0.1, 0.5) : Qt.rgba(0.9, 0.9, 0.9, 0.8)
    border.width: 1
    border.color: darkMode ? Qt.rgba(0.23, 0.23, 0.23, 0.5) : Qt.rgba(0.7, 0.7, 0.7, 0.8)
    clip: true

    // Header row: label, state and the switch
    Item {
        id: fxHeader
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 12
        height: 40
        visible: effects.fxInstalled

        Column {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Text {
                text: Lang.get("audio.effects", uiLanguage)
                font.pixelSize: UiI.UiScale.px(13)
                font.weight: Font.DemiBold
                color: darkMode ? "#ffffff" : "#202124"
            }
            Text {
                text: effects.fxBusy ? "…" : (effects.fxRunning ? Lang.get("audio.effectsOn", uiLanguage) : Lang.get("audio.effectsOff", uiLanguage))
                font.pixelSize: UiI.UiScale.px(11)
                color: effects.fxRunning ? effects.accentColor : (darkMode ? "#999999" : "#666666")
            }
        }

        Rectangle {
            id: fxSwitch
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 42
            height: 22
            radius: 11
            opacity: effects.fxBusy ? 0.6 : 1
            color: effects.fxRunning ? effects.accentColor : (darkMode ? Qt.rgba(0.3, 0.3, 0.3, 0.9) : Qt.rgba(0.7, 0.7, 0.7, 0.9))
            Behavior on color { ColorAnimation { duration: 150 } }
            Rectangle {
                width: 16
                height: 16
                radius: 8
                y: 3
                x: effects.fxRunning ? parent.width - width - 3 : 3
                color: "#ffffff"
                Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                enabled: !effects.fxBusy
                onClicked: effects.fxRun([effects.fxRunning ? "disable" : "enable"])
            }
        }
    }

    Text {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: fxHeader.visible ? fxHeader.bottom : parent.top
        anchors.margins: 12
        anchors.topMargin: fxHeader.visible ? 4 : 12
        visible: text !== ""
        wrapMode: Text.WordWrap
        font.pixelSize: UiI.UiScale.px(11)
        color: effects.fxMessage !== "" ? "#e5534b" : (darkMode ? "#999999" : "#666666")
        text: !effects.fxInstalled ? Lang.get("audio.effectsMissing", uiLanguage)
              : effects.fxMessage !== "" ? Lang.get(effects.fxMessage, uiLanguage)
              : !effects.fxRunning ? Lang.get("audio.effectsHint", uiLanguage)
              : effects.fxRows.length === 0 ? Lang.get("audio.effectsNoPresets", uiLanguage) : ""
    }

    ListView {
        id: fxList
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.top: fxHeader.bottom
        anchors.margins: 8
        anchors.topMargin: 10
        visible: effects.fxInstalled && effects.fxRunning && effects.fxRows.length > 0
        clip: true
        spacing: 3
        model: effects.fxRows
        boundsBehavior: Flickable.StopAtBounds

        // Show the loaded preset instead of the top of a long list
        function showCurrent() {
            for (var i = 0; i < effects.fxRows.length; i++) {
                var row = effects.fxRows[i]
                if (!row.header && effects.fxCurrent[row.pipeline] === row.name) {
                    positionViewAtIndex(i, ListView.Contain)
                    return
                }
            }
        }
        onModelChanged: Qt.callLater(showCurrent)
        onVisibleChanged: if (visible) Qt.callLater(showCurrent)
        Connections {
            target: effects
            function onFxCurrentChanged() { Qt.callLater(fxList.showCurrent) }
        }

        delegate: Item {
            width: fxList.width
            height: modelData.header ? 26 : 32
            property bool current: !modelData.header && effects.fxCurrent[modelData.pipeline] === modelData.name

            Text {
                visible: modelData.header
                anchors.left: parent.left
                anchors.leftMargin: 4
                anchors.bottom: parent.bottom
                text: modelData.header ? Lang.get(modelData.label, uiLanguage) : ""
                font.pixelSize: UiI.UiScale.px(11)
                font.weight: Font.DemiBold
                color: darkMode ? "#999999" : "#666666"
            }

            Rectangle {
                visible: !modelData.header
                anchors.fill: parent
                radius: 6
                color: current ? Qt.rgba(Qt.color(effects.accentColor).r, Qt.color(effects.accentColor).g, Qt.color(effects.accentColor).b, 0.18)
                               : (presetMouse.containsMouse ? (darkMode ? Qt.rgba(1, 1, 1, 0.07) : Qt.rgba(0, 0, 0, 0.06)) : "transparent")
                border.width: current ? 1 : 0
                border.color: effects.accentColor

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 10
                    anchors.right: check.left
                    anchors.rightMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideRight
                    text: modelData.name
                    font.pixelSize: UiI.UiScale.px(12)
                    font.weight: current ? Font.DemiBold : Font.Normal
                    color: darkMode ? "#ffffff" : "#202124"
                }
                Text {
                    id: check
                    anchors.right: parent.right
                    anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    visible: current
                    text: "✓"
                    font.pixelSize: UiI.UiScale.px(13)
                    color: effects.accentColor
                }
                MouseArea {
                    id: presetMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    enabled: !effects.fxBusy
                    onClicked: effects.fxRun(["load", modelData.name, modelData.pipeline])
                }
            }
        }
    }
}
