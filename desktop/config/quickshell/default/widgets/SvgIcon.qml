import QtQuick
import QtQuick.Effects

// A single-colour symbolic icon from the icon set, painted in any colour (no emoji or text glyphs as icons).
Item {
    id: icon
    property string name: ""          // file name without ".svg", from img/Win11-dark/actions/symbolic
    property color tint: "#ffffff"
    property int size: 16
    width: size
    height: size
    Image {
        anchors.fill: parent
        source: icon.name !== "" ? Qt.resolvedUrl("../img/Win11-dark/actions/symbolic/" + icon.name + ".svg") : ""
        sourceSize: Qt.size(icon.size * 2, icon.size * 2)
        smooth: true
        layer.enabled: true
        layer.effect: MultiEffect { colorization: 1.0; colorizationColor: icon.tint }
    }
}
