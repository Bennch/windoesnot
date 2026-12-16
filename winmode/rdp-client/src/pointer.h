#pragma once

#include <QCursor>
#include <QImage>
#include <QPoint>

// Windows' pointer, drawn at Windows' pixels, as a cursor the right size on
// a screen at the given scale.
QCursor pointerCursor(const QImage &image, const QPoint &hotspot, double scale);
