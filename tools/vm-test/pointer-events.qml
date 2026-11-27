import QtQuick
import QtQuick.Window

Window {
    width: 640
    height: 420
    visible: true
    title: "Pointer event probe"
    color: "#303030"

    Text {
        anchors.centerIn: parent
        color: "white"
        text: "Click here after restoring this window"
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        onEntered: console.log("pointer enter")
        onExited: console.log("pointer leave")
        onPressed: mouse => console.log("button down", mouse.button, mouse.x, mouse.y)
        onReleased: mouse => console.log("button up", mouse.button, mouse.x, mouse.y)
        onCanceled: console.log("button cancel")
    }
}
