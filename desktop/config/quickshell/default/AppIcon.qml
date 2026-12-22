import QtQuick
import Quickshell
import Quickshell.Io
import "IconCache.js" as IconCache

// Icon component with intelligent fallback handling
Image {
    id: root

    property string iconName: ""
    property bool isCustomIcon: false
    // Programs that run in Windows mode carry a small Windows tile at the corner.
    property bool windowsApp: false
    property string fallbackIcon: appReplace ? appReplace.fallbackIcon : "img/console.svg"
    property int fallbackAttempt: 0
    property var iconCandidates: []

    // List of known broken/generic icon names that should use fallback
    property var brokenIconNames: [
        "network-wired",
        "preferences-desktop-theme",
        "/usr/share/icons/Humanity/devices/48/printer.svg",
        "printer",
        "protontricks.png",
        "utilities-terminal",
        "network-server",
        "preferences-system-network",
        "preferences-system-network-server-share",
        "avahi",
        "applications-system",
        "applications-system-symbolic"
    ]

    // Apps whose .desktop icon ships in no installed theme: use a close stand-in
    property var iconAliases: ({
        "eog": ["org.gnome.Loupe", "image-x-generic"],
        "org.gnome.eog": ["org.gnome.Loupe", "image-x-generic"],
        "hwloc": ["cpu", "computer"],
        "lstopo": ["cpu", "computer"]
    })

    // First candidate the icon theme really has; the "icon" provider would
    // otherwise answer with a magenta placeholder instead of an error.
    function resolveIcon(name) {
        var settled = IconCache.settled();
        if (settled && IconCache.paths.hasOwnProperty(name))
            return IconCache.paths[name];
        var candidates = generateCandidates(name).concat(iconAliases[name] || []);
        var result = "";
        for (var i = 0; i < candidates.length; i++) {
            var found = Quickshell.iconPath(candidates[i], true);
            if (found !== "") {
                result = found;
                break;
            }
        }
        // Remembered only once the theme has settled, so an early miss is not kept.
        if (settled)
            IconCache.paths[name] = result;
        return result;
    }

    // Generate fallback candidates for an icon name
    function generateCandidates(name) {
        var candidates = [name];

        // For dotted names (org.foo.Bar), try variations
        if (name.indexOf(".") > -1) {
            var parts = name.split(".");
            var lastPart = parts[parts.length - 1];
            candidates.push(lastPart);  // org.foo.Bar -> Bar
            candidates.push(lastPart.toLowerCase());  // org.foo.Bar -> bar

            // Try without first segment: com.foo.bar -> foo.bar
            if (parts.length > 2) {
                candidates.push(parts.slice(1).join("."));
            }
        }

        return candidates;
    }

    // Right after the first login the icon theme / desktop entries can still be
    // settling: an icon looked up too early stayed a magenta placeholder until the
    // shell restarted (Firefox, VM 19.12.2026). Icons created in the first seconds
    // after the shell started are looked up once more when that time is over.
    // Icons created later (every start menu open, scrolling) load straight from the
    // cache: re-looking them up each time made the menu flicker and crashed the
    // image loader while scrolling (host, 22.12.2026).
    property int lookupPass: IconCache.settled() ? 2 : 0
    // Pass 1 empties the source for one tick so the image really loads again.
    Timer { interval: IconCache.remaining(); running: root.lookupPass === 0; repeat: false
            onTriggered: { root.lookupPass = 1; Qt.callLater(function() { root.lookupPass = 2 }) } }

    source: {
        if (lookupPass === 1) return ""
        if (isCustomIcon) {
            return iconName
        }

        // Check if in broken icons list
        for (var i = 0; i < brokenIconNames.length; i++) {
            if (iconName === brokenIconNames[i]) {
                return fallbackIcon
            }
        }

        if (iconName.startsWith("img/") || iconName.startsWith("/")) {
            return iconName
        }

        // Try primary icon name first, with fallback candidates
        iconCandidates = generateCandidates(iconName);
        fallbackAttempt = 0;

        var resolved = resolveIcon(iconName);
        return resolved !== "" ? resolved : fallbackIcon
    }

    // When image fails to load, try next candidate
    onStatusChanged: {
        // The empty source of the second lookup pass is no failed icon.
        if (lookupPass === 1) return
        // Try next candidate if available
        if (status === Image.Error && fallbackAttempt < iconCandidates.length - 1) {
            fallbackAttempt++;
            source = "image://icon/" + iconCandidates[fallbackAttempt];
        }
        // All candidates failed or status is Null/Error - use fallback
        else if ((status === Image.Error || status === Image.Null) && fallbackAttempt >= iconCandidates.length - 1) {
            if (!source.toString().startsWith("img/") && !source.toString().startsWith("/")) {
                source = fallbackIcon;
            }
        }
    }

    // Request appropriate icon size (64x64 should be available in most themes)
    sourceSize: Qt.size(64, 64)

    asynchronous: true
    // A placeholder from a too-early lookup must not stick in the pixmap cache.
    cache: lookupPass === 2
    smooth: true
    antialiasing: true
    mipmap: true
    fillMode: Image.PreserveAspectFit
    layer.enabled: true
    layer.smooth: true

    Rectangle {
        visible: root.windowsApp
        width: Math.round(root.width * 0.46); height: width; radius: Math.max(3, width / 4)
        anchors.right: parent.right; anchors.bottom: parent.bottom
        // Inside the icon: the layer clips anything past its edges.
        color: "#0078d4"
        border.width: 1.5; border.color: Qt.rgba(0, 0, 0, 0.35)
        Grid {
            anchors.centerIn: parent
            columns: 2; spacing: Math.max(1, Math.round(parent.width / 14))
            Repeater {
                model: 4
                Rectangle { width: Math.round(parent.parent.width * 0.26); height: width; color: "#ffffff"; radius: 0.5 }
            }
        }
    }
}
