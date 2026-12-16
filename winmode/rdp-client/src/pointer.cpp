#include "pointer.h"

#include <QPixmap>

#include <algorithm>
#include <cmath>

QCursor pointerCursor(const QImage &image, const QPoint &hotspot, double scale)
{
    if (scale >= 1.0) {
        QPixmap pixmap = QPixmap::fromImage(image);
        pixmap.setDevicePixelRatio(scale);
        return QCursor(pixmap, int(std::lround(hotspot.x() / scale)), int(std::lround(hotspot.y() / scale)));
    }
    // Wayland takes only whole buffer scales, and Qt turns a pixmap's ratio
    // below 1 into a scale of 0, which KWin answers by closing the
    // connection (screens below 100%). The picture is enlarged instead.
    const QSize size(std::max(1, int(std::lround(image.width() / scale))), std::max(1, int(std::lround(image.height() / scale))));
    const QPixmap pixmap = QPixmap::fromImage(image.scaled(size, Qt::IgnoreAspectRatio, Qt::SmoothTransformation));
    return QCursor(pixmap, int(std::lround(hotspot.x() / scale)), int(std::lround(hotspot.y() / scale)));
}
