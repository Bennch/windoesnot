pragma Singleton
import QtQuick
import Quickshell

// Opacity of menu, popup and window backgrounds (Settings > Appearance > Glass). The shell blurs what lies behind them
// (Hyprland blur), so a lower value shows more of it. Settings.qml sets `alpha`; every panel reads it.
Singleton {
    property real alpha: 0.62                              // dark theme
    // Adaptive glass (Settings > Appearance): panels raise their opacity over a bright backdrop so weak text stays readable
    // (BackdropContrast). `memory` keeps what each panel measured last, so it opens at the right opacity straight away.
    property bool adaptive: true
    property var memory: ({})
    // Light themes need a little more body: dark text on a see-through light panel loses contrast against a colourful wallpaper.
    // (More than this hides the blur; the weak grey text colours are darkened instead.)
    readonly property real light: Math.min(1.0, alpha + 0.10)

    // Hover / active highlight of menu rows: the accent colour at 35 %, like the desktop context menu (hyprdesk.py context_menu_css).
    function hover(accent) {
        var c = Qt.color(String(accent))
        return Qt.rgba(c.r, c.g, c.b, 0.35)
    }
}
