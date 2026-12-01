import QtQuick 2.15
import QtMultimedia

Item {
    id: background
    anchors.fill: parent

    property var config: ({})
    property color fallbackColor: "#000000"
    property alias imageItem: backgroundImage

    readonly property string backgroundPath: (config.Background && config.Background !== "") ? String(config.Background) : ""
    readonly property string backgroundExtension: backgroundPath !== "" ? backgroundPath.split(".").pop().toLowerCase() : ""
    readonly property bool hasBackground: backgroundPath !== ""
    readonly property bool isVideo: ["avi", "mp4", "mov", "mkv", "m4v", "webm"].indexOf(backgroundExtension) !== -1
    readonly property bool hasImage: hasBackground && !isVideo
    readonly property bool hasVideo: hasBackground && isVideo
    readonly property bool useLoginWallpaper: config.LoginWallpaper === "true"
    // WinDoesNot: absolute paths reuse the shared wallpapers in /usr/share/backgrounds/windoesnot.
    readonly property url backgroundUrl: !hasBackground ? "" : (backgroundPath.charAt(0) === "/" ? "file://" + backgroundPath : Qt.resolvedUrl("../../" + backgroundPath))

    Rectangle {
        anchors.fill: parent
        color: background.fallbackColor
    }

    Image {
        id: backgroundImage
        anchors.fill: parent

        source: background.hasImage ? background.backgroundUrl : ""
        asynchronous: false
        cache: true
        clip: true
        mipmap: false

        horizontalAlignment: Image.AlignHCenter
        verticalAlignment: Image.AlignVCenter
        fillMode: Image.PreserveAspectCrop
        visible: background.hasImage && status === Image.Ready && (!background.useLoginWallpaper || loginImage.status !== Image.Ready)
    }

    Image {
        id: loginImage
        anchors.fill: parent
        source: background.useLoginWallpaper ? "file:///var/lib/windoesnot/sddm-wallpaper/current.jpg" : ""
        fillMode: Image.PreserveAspectCrop
        visible: background.useLoginWallpaper && status === Image.Ready
        asynchronous: false
    }

    VideoOutput {
        id: videoOutput
        anchors.fill: parent
        visible: background.hasVideo && (!background.useLoginWallpaper || loginImage.status !== Image.Ready)
        fillMode: VideoOutput.PreserveAspectCrop
    }

    MediaPlayer {
        id: player
        videoOutput: videoOutput
        autoPlay: background.hasVideo && (!background.useLoginWallpaper || loginImage.status !== Image.Ready)
        loops: -1
        source: background.hasVideo ? background.backgroundUrl : ""
    }
}
