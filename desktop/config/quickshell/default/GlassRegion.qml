import QtQuick
import Quickshell

// Blur region of a popup window (ext-background-effect). Without it the compositor blurs the whole window rectangle,
// and the square corners of the blur show behind the rounded corners the window draws itself. The top corners follow
// the window's own radius; the bottom edge is flat because the popup sits on the taskbar (`bottomRadius` for the rest).
//   BackgroundEffect.blurRegion: GlassRegion { window: myFloatingWindow; radius: settingsMenu.borderRadius }
Region {
    required property var window
    property real radius: 10
    property real bottomRadius: 0
    x: 0
    y: 0
    width: window.width
    height: window.height
    topLeftRadius: radius
    topRightRadius: radius
    bottomLeftRadius: bottomRadius
    bottomRightRadius: bottomRadius
}
