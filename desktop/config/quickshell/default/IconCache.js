.pragma library
// Shared by every AppIcon: one place that knows when the shell started and which icon paths were found.
// Right after login the icon theme can still be settling, so nothing is remembered during the first seconds;
// after that every icon name is looked up in the theme once and later icons (start menu, taskbar) reuse it.
// This keeps the start menu from reloading all icons on every open (flicker, crash in the image loader, 22.12.2026).
var started = Date.now();
var settleMs = 12000;
var paths = ({});

function settled() {
    return Date.now() - started >= settleMs;
}

function remaining() {
    return Math.max(1, settleMs - (Date.now() - started));
}
