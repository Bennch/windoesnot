pragma Singleton
import QtQuick
import Quickshell

// Opacity of menu, popup and window backgrounds (Settings > Appearance > Glass). The shell blurs what lies behind them
// (Hyprland blur), so a lower value shows more of it. Settings.qml sets `alpha`; every panel reads it.
Singleton {
    property real alpha: 0.62                              // dark theme
    // Light themes need a little more body: dark text on a see-through light panel loses contrast against a colourful wallpaper.
    // (More than this hides the blur; the weak grey text colours are darkened instead.)
    readonly property real light: Math.min(1.0, alpha + 0.10)
}
