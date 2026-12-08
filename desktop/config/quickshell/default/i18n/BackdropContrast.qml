import QtQuick
import Quickshell.Io

// Keeps text on a glass panel readable when something bright (a white page, a light wallpaper area) lies behind it.
//
// Hyprland blurs the backdrop, so QML cannot look at it. This reads back the panel's own region now and then
// (tools/backdrop-probe.py, only while the panel is shown), works out how bright the backdrop behind the tint is,
// and raises the panel's opacity just far enough for the text contrast; the blur and the design stay as they are.
// The result is `alpha`: use it instead of Glass.alpha / Glass.light in the panel's background colour.
//
//   BackdropContrast { id: contrast; title: "quickshell-settings"; active: visible; darkMode: dark; baseAlpha: Glass.alpha }
//   color: Qt.rgba(0.125, 0.125, 0.125, contrast.alpha)
Item {
    id: root
    visible: false

    property string title: ""        // Hyprland window title of the panel
    property bool active: false      // measure only while the panel is shown
    property bool darkMode: true
    property real baseAlpha: 0.62    // the user's glass setting; never goes below it
    property real maxAlpha: 0.95
    property int ticks: 0                          // measurements since the panel opened: quick at first, then relaxed
    readonly property bool enabled: Glass.adaptive // Settings > Appearance > Adaptive glass
    // Lite Mode (Qt Quick software renderer, old graphics): no fade, and measured less often. The change may be abrupt there.
    readonly property bool lite: GraphicsInfo.api === GraphicsInfo.Software
    property bool instant: false                   // set alpha without the fade (panel just opened or closed)
    property bool fresh: true                      // the first measurement after opening replaces what was remembered
    property bool debug: false

    // Encoded (sRGB) luma 0..1. The panel colour, and the dimmest text on it (hints, disabled rows: #888 on dark, #6e6e6e on
    // light). That weak text sets the bar: it needs `ratio`:1 against what is behind it (3:1 is the WCAG minimum for UI text).
    readonly property real panelLuma: darkMode ? 0.125 : 0.95
    property real weakText: darkMode ? 0.53 : 0.43
    property real ratio: 3.0
    function lin(c) { return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4) }
    function enc(l) { return l <= 0.0031308 ? 12.92 * l : 1.055 * Math.pow(l, 1 / 2.4) - 0.055 }
    // Dark panel: the backdrop must stay at or below `limit`; light panel: at or above it.
    readonly property real limit: darkMode
        ? enc(Math.max(0, (lin(weakText) + 0.05) / ratio - 0.05))
        : enc(Math.min(1, ratio * (lin(weakText) + 0.05) - 0.05))

    // Estimated brightness behind the tint, smoothed; -1 = unknown. One value for every panel (Glass.backdropLuma): what any
    // panel measures, all of them use, until a later measurement says otherwise, so they do not each have to switch on their own.
    readonly property real backdropLuma: Glass.backdropLuma
    readonly property real needed: {
        if (backdropLuma < 0 || !active || !enabled) return 0
        var bad = darkMode ? backdropLuma > limit : backdropLuma < limit
        return bad ? (limit - backdropLuma) / (panelLuma - backdropLuma) : 0
    }
    // Hysteresis: small changes of the target are ignored so the panel does not breathe.
    property real target: baseAlpha
    property real alpha: baseAlpha

    function retarget() {
        var wanted = Math.min(maxAlpha, Math.max(baseAlpha, needed))
        if (Math.abs(wanted - target) > 0.04 || wanted === baseAlpha) target = wanted
    }
    onNeededChanged: retarget()
    onBaseAlphaChanged: retarget()
    onTargetChanged: alpha = target
    onEnabledChanged: if (!enabled) { instant = true; target = baseAlpha; alpha = baseAlpha; instant = false }
    onActiveChanged: {
        ticks = 0
        instant = true
        if (!active) {
            target = baseAlpha; alpha = baseAlpha
        } else {
            // Open at the opacity the last measurement (of any panel) asked for: nothing changes while the panel appears.
            fresh = true
            retarget(); alpha = target
        }
        instant = false
    }

    Behavior on alpha {
        enabled: !root.instant && !root.lite
        // Detected quickly (probe every 400 ms at first), faded in slowly so the change is gentle rather than abrupt.
        NumberAnimation { duration: root.target > root.alpha ? 700 : 1200; easing.type: Easing.InOutCubic }
    }

    Timer {
        interval: (root.lite || root.ticks >= 6) ? 1500 : 400
        running: root.active && root.enabled && root.title !== ""
        repeat: true
        triggeredOnStart: true
        onTriggered: { root.ticks++; if (!probe.running) probe.running = true }
    }

    Process {
        id: probe
        running: false
        command: ["python3", Qt.resolvedUrl("../tools/backdrop-probe.py").toString().replace(/^file:\/\//, ""), root.title]
        stdout: StdioCollector {
            onStreamFinished: {
                var reply = null
                try { reply = JSON.parse(this.text.trim().split("\n").pop()) } catch (e) { reply = null }
                if (!reply || !reply.ok) return
                // observed = a * panel + (1 - a) * backdrop  ->  backdrop. Above 0.9 the division blows noise up: keep the last value.
                var applied = root.alpha
                if (applied < 0.9) {
                    var backdrop = (reply.p50 - applied * root.panelLuma) / (1 - applied)
                    backdrop = Math.max(0, Math.min(1, backdrop))
                    Glass.backdropLuma = (Glass.backdropLuma < 0 || root.fresh) ? backdrop : 0.5 * Glass.backdropLuma + 0.5 * backdrop
                    root.fresh = false
                }
                if (root.debug)
                    console.log("[backdrop] " + root.title + " observed p50=" + reply.p50 + " p75=" + reply.p75
                                + " alpha=" + applied.toFixed(2) + " backdrop~" + root.backdropLuma.toFixed(2) + " limit=" + root.limit.toFixed(2)
                                + " target=" + root.target.toFixed(2) + " probe=" + reply.ms + "ms")
            }
        }
    }
}
