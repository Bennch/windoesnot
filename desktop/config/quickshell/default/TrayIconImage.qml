import QtQuick

// Adjust the icon's mean brightness for the current taskbar theme.
Item {
    id: root
    property url source
    property int iconSize: 20
    property bool darkBar: true
    property bool autoContrast: true
    property url fallbackSource: ""

    // Some StatusNotifier items supply an icon name and directory that the
    // system icon provider cannot resolve. Try that directory on load failure.
    function iconFallback(url) {
        var match = String(url).match(/^image:\/\/icon\/([^?\/]+)\?path=([^&]+)/)
        if (!match) return ""
        var name = decodeURIComponent(match[1])
        var directory = decodeURIComponent(match[2])
        if (!directory.startsWith("/") || name.indexOf("/") !== -1) return ""
        return "file://" + directory + "/" + name + ".png"
    }
    onSourceChanged: fallbackSource = ""

    implicitWidth: iconSize
    implicitHeight: iconSize
    width: iconSize
    height: iconSize

    Image {
        anchors.fill: parent
        source: String(root.fallbackSource) !== "" ? root.fallbackSource : root.source
        onStatusChanged: {
            if (status === Image.Error && String(root.fallbackSource) === "")
                root.fallbackSource = root.iconFallback(root.source)
        }
        sourceSize.width: root.iconSize * 2
        sourceSize.height: root.iconSize * 2
        fillMode: Image.PreserveAspectFit
        smooth: true
        antialiasing: true
        mipmap: true
        // The contrast shader does not run in Qt Quick's software renderer (Lite Mode on old graphics): the layer would draw the icon
        // as nothing at all. Without it the icon stays visible, only the brightness adjustment is missing.
        layer.enabled: root.autoContrast && GraphicsInfo.api !== GraphicsInfo.Software
        layer.smooth: true
        layer.effect: ShaderEffect {
            property variant source
            property real darkBar: root.darkBar ? 1.0 : 0.0
            fragmentShader: Qt.resolvedUrl("shaders/tray-contrast.frag.qsb")
        }
    }
}
