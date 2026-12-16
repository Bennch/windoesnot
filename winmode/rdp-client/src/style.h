#pragma once

#include <QColor>

// The few style tokens the loading window needs, read from the desktop's
// Settings (WinDoesNot; Wild OS read kdeglobals and its theme JSON), so the
// window matches the rest of the desktop without loading QML.
struct Style {
    bool dark = true;
    bool contrast = false;
    bool reducedMotion = false;
    // Style.glassWindow, Style.borderGlass and Style.ink.
    QColor glass;
    QColor border;
    QColor ink;
    QColor accent;

    static Style read();
};
