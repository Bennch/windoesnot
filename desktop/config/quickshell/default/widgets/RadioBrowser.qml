import QtQuick
import Quickshell.Io
import "../i18n/Lang.js" as Lang
import "../i18n" as UiI

// Internet radio for the media window: genres, search, favourites. The stations come from the community directory
// radio-browser.info (widgets/radio_directory.py); playing is done by widgets/radio_player.py, a background player that shows
// up as a normal media player, so the top bar and the player in this window show the station and the song on air.
Item {
    id: radio
    property color accentColor: "#FE6F2D"
    property string uiLanguage: "de"
    // True while the box is on screen
    property bool active: false
    // True while the radio is the player that is playing (the highlight of the station on air follows it)
    property bool radioPlaying: false
    signal played()

    readonly property string directoryScript: Qt.resolvedUrl("radio_directory.py").toString().replace("file://", "")
    readonly property string playerScript: Qt.resolvedUrl("radio_player.py").toString().replace("file://", "")
    readonly property string country: {
        var parts = Qt.locale().name.split("_")
        return parts.length > 1 ? parts[1].toUpperCase() : ""
    }

    // What is listed: "top" (most voted), "fav" (starred) or a genre id; localOnly narrows the lists to the user's country
    property string genre: "cliamp"      // the curated cliamp channels come first
    property bool localOnly: country !== ""
    property string query: ""
    property var stations: []
    property var favoriteIds: ({})
    property string nowPlayingId: ""
    property bool loading: false
    property string problem: ""
    property bool dirty: false

    readonly property var genres: [
        { id: "cliamp", tag: "" }, { id: "top", tag: "" }, { id: "fav", tag: "" },
        { id: "pop", tag: "pop" }, { id: "rock", tag: "rock" }, { id: "hiphop", tag: "hip hop" },
        { id: "electronic", tag: "electronic" }, { id: "dance", tag: "dance" }, { id: "house", tag: "house" },
        { id: "techno", tag: "techno" }, { id: "chillout", tag: "chillout" }, { id: "lofi", tag: "lofi" },
        { id: "ambient", tag: "ambient" }, { id: "jazz", tag: "jazz" }, { id: "classical", tag: "classical" },
        { id: "blues", tag: "blues" }, { id: "soul", tag: "soul" }, { id: "reggae", tag: "reggae" },
        { id: "latin", tag: "latin" }, { id: "country", tag: "country" }, { id: "folk", tag: "folk" },
        { id: "metal", tag: "metal" }, { id: "indie", tag: "indie" }, { id: "oldies", tag: "oldies" },
        { id: "eighties", tag: "80s" }, { id: "nineties", tag: "90s" }, { id: "schlager", tag: "schlager" },
        { id: "news", tag: "news" }
    ]

    onActiveChanged: if (active) { loadFavoriteIds(); reload() }
    onGenreChanged: reload()
    onLocalOnlyChanged: reload()
    onQueryChanged: { if (query.trim() !== "" && genre === "cliamp") genre = "top"; searchDelay.restart() }
    // A search results in a list of the whole directory; emptying it brings back the channel list

    Timer { id: searchDelay; interval: 450; onTriggered: radio.reload() }

    function tagOf(id) {
        for (var i = 0; i < genres.length; i++) if (genres[i].id === id) return genres[i].tag
        return ""
    }
    function reload() {
        if (!active) return
        if (listProc.running) { dirty = true; return }
        dirty = false
        problem = ""
        loading = true
        var cmd = ["/usr/bin/python3", "-I", directoryScript]
        if (genre === "fav" && query.trim() === "") cmd.push("favorites")
        else if (genre === "cliamp") cmd.push("cliamp")
        else {
            cmd = cmd.concat(["search", "--limit", "80"])
            if (genre !== "fav" && genre !== "cliamp" && tagOf(genre) !== "") cmd = cmd.concat(["--tag", tagOf(genre)])
            if (query.trim() !== "") cmd = cmd.concat(["--name", query.trim()])
            // a name search looks worldwide (a station abroad would otherwise never turn up); lists follow the country switch
            if (localOnly && country !== "" && query.trim() === "") cmd = cmd.concat(["--country", country])
        }
        listProc.command = cmd
        listProc.running = true
    }
    function loadFavoriteIds() {
        if (!favoritesProc.running) favoritesProc.running = true
    }
    function play(station) {
        nowPlayingId = station.id
        var payload = { name: station.name, url: station.url, favicon: station.favicon, tags: station.tags || station.country,
                        errorText: Lang.get("radio.unreachable", uiLanguage) }
        playPayload = JSON.stringify(payload)
        if (playProc.running) return
        playProc.running = true
        clickId = station.id
        clickProc.running = true
        played()
    }
    function toggleFavorite(station) {
        if (favoriteIds[station.id]) {
            favoriteProc.command = ["/usr/bin/python3", "-I", directoryScript, "favorite-remove", station.id]
            favoritePayload = ""
        } else {
            favoriteProc.command = ["/usr/bin/python3", "-I", directoryScript, "favorite-add"]
            favoritePayload = JSON.stringify(station)
        }
        var ids = Object.assign({}, favoriteIds)
        if (ids[station.id]) delete ids[station.id]; else ids[station.id] = true     // the star follows the click at once
        favoriteIds = ids
        if (!favoriteProc.running) favoriteProc.running = true
    }

    property string playPayload: "{}"
    property string clickId: ""
    property string favoritePayload: ""

    Process {
        id: listProc
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                radio.loading = false
                try {
                    var data = JSON.parse(this.text)
                    if (data.ok) { radio.stations = data.stations || []; radio.problem = "" }
                    else { radio.stations = []; radio.problem = data.error === "network" ? "offline" : "failed" }
                } catch (error) { radio.stations = []; radio.problem = "failed" }
                if (radio.dirty) radio.reload()
            }
        }
    }
    Process {
        id: favoritesProc
        command: ["/usr/bin/python3", "-I", radio.directoryScript, "favorites"]
        running: false
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var ids = {}
                    var list = JSON.parse(this.text).stations || []
                    for (var i = 0; i < list.length; i++) ids[list[i].id] = true
                    radio.favoriteIds = ids
                } catch (error) {}
            }
        }
    }
    Process {
        id: favoriteProc
        running: false
        stdinEnabled: true
        onStarted: { write(radio.favoritePayload); stdinEnabled = false }
        onExited: {
            stdinEnabled = true
            if (radio.genre === "fav") radio.reload()
        }
    }
    // The player gets the station through stdin (the address and name can be anything)
    Process {
        id: playProc
        command: ["/usr/bin/python3", "-I", radio.playerScript, "play"]
        running: false
        stdinEnabled: true
        onStarted: { write(radio.playPayload); stdinEnabled = false }
        onExited: stdinEnabled = true
    }
    Process {
        id: clickProc
        command: ["/usr/bin/python3", "-I", radio.directoryScript, "click", radio.clickId]
        running: false
    }

    // Scrolling here scrolls the list; it must never reach the volume wheel of the window behind
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        onWheel: function(wheel) { wheel.accepted = true }
    }

    // ── search + country switch ──
    Rectangle {
        id: searchBox
        anchors { top: parent.top; left: parent.left; right: parent.right }
        height: 32; radius: 8
        color: Qt.rgba(1, 1, 1, 0.1)
        border.width: 1
        border.color: searchInput.activeFocus ? radio.accentColor : Qt.rgba(1, 1, 1, 0.12)
        TextInput {
            id: searchInput
            objectName: "radioSearch"
            anchors { left: parent.left; right: scope.left; verticalCenter: parent.verticalCenter; leftMargin: 10; rightMargin: 6 }
            color: "#ffffff"; clip: true; selectByMouse: true
            font.pixelSize: UiI.UiScale.px(13)
            onTextChanged: radio.query = text
            Text {
                anchors.fill: parent; verticalAlignment: Text.AlignVCenter
                visible: searchInput.text === "" && !searchInput.activeFocus
                text: Lang.get("radio.search", radio.uiLanguage)
                color: Qt.rgba(1, 1, 1, 0.5); font.pixelSize: UiI.UiScale.px(13)
            }
        }
        // Country of the user / the whole world
        Rectangle {
            id: scope
            visible: radio.country !== ""
            anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
            width: visible ? 40 : 0; height: 24; radius: 6
            color: scopeMouse.containsMouse ? Qt.rgba(1, 1, 1, 0.18) : Qt.rgba(1, 1, 1, 0.1)
            Text {
                anchors.centerIn: parent
                visible: radio.localOnly
                text: radio.country
                color: "#ffffff"; font.pixelSize: UiI.UiScale.px(12); font.bold: true
            }
            SvgIcon { anchors.centerIn: parent; visible: !radio.localOnly; name: "globe-symbolic"; size: 16; tint: "#ffffff" }
            MouseArea {
                id: scopeMouse
                objectName: "radioScope"
                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: radio.localOnly = !radio.localOnly
            }
        }
    }

    // ── genres: one row, scrolls sideways ──
    Flickable {
        id: genreStrip
        anchors { top: searchBox.bottom; topMargin: 8; left: parent.left; right: parent.right }
        height: 30
        contentWidth: genreRow.width
        contentHeight: height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.HorizontalFlick
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.NoButton
            onWheel: function(wheel) {
                genreStrip.contentX = Math.max(0, Math.min(genreStrip.contentWidth - genreStrip.width,
                                                           genreStrip.contentX - (wheel.angleDelta.y + wheel.angleDelta.x)))
                wheel.accepted = true
            }
        }
        Row {
            id: genreRow
            spacing: 6
            Repeater {
                model: radio.genres
                Rectangle {
                    height: 28; radius: 14
                    width: chipContent.implicitWidth + 24
                    color: radio.genre === modelData.id ? radio.accentColor : (chipMouse.containsMouse ? Qt.rgba(1, 1, 1, 0.18) : Qt.rgba(1, 1, 1, 0.1))
                    Behavior on color { ColorAnimation { duration: 100 } }
                    Row {
                        id: chipContent
                        anchors.centerIn: parent
                        spacing: 5
                        SvgIcon { visible: modelData.id === "fav"; width: visible ? 13 : 0; anchors.verticalCenter: parent.verticalCenter; name: "ephy-starred-symbolic"; size: 13; tint: "#ffffff" }
                        Text {
                            id: chipText
                            anchors.verticalCenter: parent.verticalCenter
                            text: Lang.get("radio.genre." + modelData.id, radio.uiLanguage)
                            color: "#ffffff"; font.pixelSize: UiI.UiScale.px(12)
                            font.bold: radio.genre === modelData.id
                        }
                    }
                    MouseArea {
                        id: chipMouse
                        objectName: "genre_" + modelData.id
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: radio.genre = modelData.id
                    }
                }
            }
        }
    }

    // ── stations ──
    ListView {
        id: list
        objectName: "stationList"
        anchors { top: genreStrip.bottom; topMargin: 10; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        spacing: 4
        boundsBehavior: Flickable.StopAtBounds
        model: radio.stations
        delegate: Rectangle {
            width: list.width; height: 52; radius: 10
            readonly property bool onAir: radio.radioPlaying && radio.nowPlayingId === modelData.id
            color: onAir ? Qt.rgba(radio.accentColor.r, radio.accentColor.g, radio.accentColor.b, 0.35)
                         : (rowMouse.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(1, 1, 1, 0.06))
            border.width: onAir ? 1 : 0
            border.color: radio.accentColor
            MouseArea {
                id: rowMouse
                objectName: "station_" + index
                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: radio.play(modelData)
            }
            Rectangle {
                id: logo
                anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                width: 36; height: 36; radius: 8
                color: Qt.rgba(1, 1, 1, 0.1)
                clip: true
                SvgIcon { anchors.centerIn: parent; name: onAir ? "media-playback-start-symbolic" : "music-note-symbolic"; size: 18; tint: Qt.rgba(1, 1, 1, 0.75) }
                Image {
                    anchors.fill: parent
                    source: modelData.favicon || ""
                    asynchronous: true; cache: true
                    fillMode: Image.PreserveAspectCrop
                    sourceSize: Qt.size(72, 72)
                    visible: status === Image.Ready
                }
            }
            Column {
                anchors { left: logo.right; leftMargin: 10; right: star.left; rightMargin: 6; verticalCenter: parent.verticalCenter }
                spacing: 2
                Text {
                    width: parent.width; elide: Text.ElideRight
                    text: modelData.name; color: "#ffffff"
                    font.pixelSize: UiI.UiScale.px(13); font.bold: true
                }
                Text {
                    width: parent.width; elide: Text.ElideRight
                    text: (modelData.tags ? modelData.tags : modelData.country) + (modelData.bitrate > 0 ? "  ·  " + modelData.bitrate + " kbit/s " + modelData.codec : "")
                    color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: UiI.UiScale.px(11)
                }
            }
            SvgIcon {
                id: star
                anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                name: radio.favoriteIds[modelData.id] ? "ephy-starred-symbolic" : "non-starred-symbolic"
                tint: radio.favoriteIds[modelData.id] ? radio.accentColor : Qt.rgba(1, 1, 1, 0.6)
                size: 18
                MouseArea {
                    objectName: "star_" + index
                    anchors.fill: parent; anchors.margins: -8
                    cursorShape: Qt.PointingHandCursor
                    onClicked: radio.toggleFavorite(modelData)
                }
            }
        }
    }

    // ── empty states ──
    Text {
        anchors { centerIn: list; left: list.left; right: list.right }
        width: list.width - 20
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        visible: radio.stations.length === 0
        color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: UiI.UiScale.px(13)
        text: radio.loading ? Lang.get("radio.loading", radio.uiLanguage)
            : radio.problem === "offline" ? Lang.get("radio.offline", radio.uiLanguage)
            : radio.problem === "failed" ? Lang.get("radio.failed", radio.uiLanguage)
            : radio.genre === "fav" && radio.query.trim() === "" ? Lang.get("radio.noFavorites", radio.uiLanguage)
            : Lang.get("radio.none", radio.uiLanguage)
    }
}
