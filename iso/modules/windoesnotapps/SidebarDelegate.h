// SPDX-License-Identifier: GPL-3.0-or-later
// Installer step list in the look of the WinDoesNot apps (Settings, Move, Store): left-aligned steps, the current
// one on a rounded grey row with a short accent bar on the left. Header-only so tests/ can render it without
// Calamares; the includer defines WDN_SIDEBAR_CURRENT_ROLE (the item role that holds the current step index).
#pragma once
#include <QApplication>
#include <QPainter>
#include <QPainterPath>
#include <QPalette>
#include <QStyledItemDelegate>

class SidebarDelegate : public QStyledItemDelegate {
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    static QFont stepFont() { auto font = qApp->font(); font.setPointSizeF(font.pointSizeF() + 2); return font; }
    void paint(QPainter* painter, const QStyleOptionViewItem& option, const QModelIndex& index) const override {
        const int current = index.data(WDN_SIDEBAR_CURRENT_ROLE).toInt();
        const bool selected = index.row() == current;
        const QPalette palette = qApp->palette();
        const bool dark = palette.color(QPalette::Window).lightness() < 128;
        painter->save();
        painter->setRenderHint(QPainter::Antialiasing);
        painter->fillRect(option.rect, palette.color(QPalette::Window));
        const QRectF row = QRectF(option.rect).adjusted(8, 2, -8, -2);
        const bool hover = (option.state & QStyle::State_MouseOver) && !selected;
        if (selected || hover) {
            QPainterPath path; path.addRoundedRect(row, 6, 6);
            painter->fillPath(path, QColor(dark ? (selected ? "#38383d" : "#2c2c31") : (selected ? "#e2e2e6" : "#ebebee")));
        }
        if (selected) {
            const qreal h = 16;
            QPainterPath bar; bar.addRoundedRect(QRectF(row.left() + 4, row.center().y() - h / 2, 3, h), 1.5, 1.5);
            painter->fillPath(bar, palette.color(QPalette::Highlight));
        }
        QColor text = palette.color(QPalette::WindowText);
        if (!selected && index.row() > current) text.setAlphaF(0.62);   // steps still ahead stay a little quieter
        painter->setPen(text);
        painter->setFont(stepFont());
        const QRectF textRect = row.adjusted(18, 0, -8, 0);
        painter->drawText(textRect, Qt::AlignLeft | Qt::AlignVCenter,
                          painter->fontMetrics().elidedText(index.data().toString(), Qt::ElideRight, int(textRect.width())));
        painter->restore();
    }
    QSize sizeHint(const QStyleOptionViewItem&, const QModelIndex&) const override {
        return QSize(0, QFontMetrics(stepFont()).height() + 18);
    }
};
