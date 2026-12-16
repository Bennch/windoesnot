#include "style.h"

#include <QFile>
#include <QHash>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>

#include <algorithm>

namespace
{
const QColor glacier(0x8f, 0xb4, 0xff);
const QColor darkReference = QColor::fromRgbF(24 / 255.0, 26 / 255.0, 34 / 255.0, 0.95);
const QColor lightReference = QColor::fromRgbF(243 / 255.0, 243 / 255.0, 243 / 255.0, 0.96);

QColor parseColour(const QString &value)
{
    const QStringList parts = value.split(QLatin1Char(','));
    if (parts.size() >= 3) {
        return QColor(parts[0].trimmed().toInt(), parts[1].trimmed().toInt(), parts[2].trimmed().toInt());
    }
    return value.isEmpty() ? QColor() : QColor(value);
}

[[maybe_unused]] QColor jsonColour(const QJsonValue &value)
{
    if (value.isString()) {
        return QColor(value.toString());
    }
    const QJsonObject object = value.toObject();
    QColor colour(object.value(QStringLiteral("colour")).toString());
    if (colour.isValid()) {
        colour.setAlphaF(object.value(QStringLiteral("alpha")).toDouble(1.0));
    }
    return colour;
}

// Style.tinted: each channel scaled by the theme's share of the reference
// glass, the alpha moved by the theme's difference.
QColor tinted(const QColor &tint, const QColor &ref, int r, int g, int b, double a)
{
    return QColor::fromRgbF(std::min(1.0, r / 255.0 * tint.redF() / ref.redF()), std::min(1.0, g / 255.0 * tint.greenF() / ref.greenF()),
                            std::min(1.0, b / 255.0 * tint.blueF() / ref.blueF()),
                            std::clamp(a + tint.alphaF() - ref.alphaF(), 0.0, 1.0));
}
}

Style Style::read()
{
    // WinDoesNot: the desktop's own Settings (light/dark, accent colour),
    // the file the shell and every app read.
    Style s;
    QHash<QString, QString> settings;
    QFile file(QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/quickshell/default/settings.txt"));
    if (file.open(QIODevice::ReadOnly)) {
        for (const QByteArray &raw : file.readAll().split('\n')) {
            const QString line = QString::fromUtf8(raw);
            const int eq = line.indexOf(u'=');
            if (eq > 0) {
                settings.insert(line.left(eq).trimmed(), line.mid(eq + 1).trimmed());
            }
        }
    }
    s.accent = parseColour(settings.value(QStringLiteral("accentColor")));
    if (!s.accent.isValid()) {
        s.accent = glacier;
    }
    s.dark = settings.value(QStringLiteral("darkMode"), QStringLiteral("true")).toLower() != QLatin1String("false");
    const QColor ref = s.dark ? darkReference : lightReference;
    if (s.dark) {
        s.glass = tinted(ref, ref, 24, 26, 34, 0.95);
        s.border = QColor::fromRgbF(1, 1, 1, 0.093);
        s.ink = Qt::white;
    } else {
        s.glass = tinted(ref, ref, 243, 243, 243, 0.96);
        s.border = QColor::fromRgbF(0, 0, 0, 0.073);
        s.ink = QColor::fromRgbF(0, 0, 0, 0.896);
    }
    return s;
}
