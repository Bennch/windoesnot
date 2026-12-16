#include "desktopwindow.h"

#include "client.h"
#include "desktop.h"
#include "input.h"
#include "pointer.h"

#include <QCursor>
#include <QFontMetricsF>
#include <QGuiApplication>
#include <QPainterPath>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QPainter>
#include <QScreen>
#include <QWheelEvent>

#include <algorithm>
#include <cstring>

DesktopWindow::DesktopWindow(const QString &title)
    : m_session(new DesktopSession(this))
{
    setTitle(title);
    setSurfaceType(QSurface::RasterSurface);
    m_store = std::make_unique<QBackingStore>(this);

    // Windows lays the desktop out again once the size has settled, not for
    // every step of a drag.
    m_resize.setSingleShot(true);
    m_resize.setInterval(300);
    connect(&m_resize, &QTimer::timeout, this, [this] {
        if (m_connected) {
            m_session->resize(physicalSize(), devicePixelRatio());
        }
    });

    m_barHide.setSingleShot(true);
    connect(&m_barHide, &QTimer::timeout, this, [this] {
        m_bar = false;
        requestUpdate();
    });

    connect(m_session, &DesktopSession::certificateNeeded, this, [this](const QVariantMap &, bool changed) {
        m_session->answerCertificate(!changed, true);
    });
    connect(m_session, &DesktopSession::credentialsNeeded, this, [this](const QString &, const QString &, const QString &) {
        // The password comes with the arguments; asked for again means
        // Windows refused it, and the agent sets a new one next time.
        m_session->answerCredentials(false, {}, {}, {});
    });
    connect(m_session, &DesktopSession::connected, this, [this] {
        m_connected = true;
        m_session->resize(physicalSize(), devicePixelRatio());
    });
    connect(m_session, &DesktopSession::frameChanged, this, &DesktopWindow::damaged);
    connect(m_session, &DesktopSession::pointerImage, this, [this](const QImage &image, const QPoint &hotspot) {
        // Windows sends the pointer at its own pixels; the screen's scale
        // makes it the right size here.
        setCursor(pointerCursor(image, hotspot, devicePixelRatio()));
    });
    connect(m_session, &DesktopSession::pointerHidden, this, [this] { setCursor(Qt::BlankCursor); });
    connect(m_session, &DesktopSession::pointerDefault, this, [this] { setCursor(Qt::ArrowCursor); });
    connect(m_session, &DesktopSession::finished, this, [this](const QString &code, bool authFailed) {
        m_connected = false;
        if (authFailed) {
            // Windows mode's agent reads its log for this word, and sets a
            // new password next time.
            qWarning("windoesnot-rdp: LOGON_FAILURE, Windows refused the password");
        }
        Q_EMIT ended(code);
    });
}

DesktopWindow::~DesktopWindow()
{
    // The connection thread is joined before anything it uses goes.
    m_session->stop();
}

bool DesktopWindow::start(const QList<QByteArray> &args, QString *error)
{
    if (!m_session->configure(args, error)) {
        return false;
    }
    // A window a little smaller than the screen, as Remote opens one.
    QScreen *screen = QGuiApplication::primaryScreen();
    const QSize logical = screen ? screen->availableSize() * 0.8 : QSize(1280, 800);
    resize(logical);
    const double dpr = screen ? screen->devicePixelRatio() : 1.0;
    m_session->setDisplay(logical * dpr, dpr);
    show();
    m_session->start();
    return true;
}

QSize DesktopWindow::physicalSize() const
{
    return (QSizeF(size()) * devicePixelRatio()).toSize();
}

void DesktopWindow::damaged(const QRegion &region)
{
    m_session->client()->withPrimary([this, &region](const uchar *data, int stride, QSize size) {
        if (m_image.size() != size) {
            // A new desktop size: the whole picture again.
            m_image = QImage(data, size.width(), size.height(), stride, QImage::Format_RGB32).copy();
            return;
        }
        for (const QRect &r : region) {
            const QRect c = r.intersected(QRect(QPoint(0, 0), size));
            for (int y = c.top(); y <= c.bottom(); ++y) {
                std::memcpy(m_image.scanLine(y) + qsizetype(c.left()) * 4, data + qsizetype(y) * stride + qsizetype(c.left()) * 4,
                            size_t(c.width()) * 4);
            }
        }
    });
    requestUpdate();
}

QRectF DesktopWindow::pictureRect() const
{
    if (m_image.isNull() || width() <= 0 || height() <= 0) {
        return {};
    }
    const double s = std::min(double(width()) / m_image.width(), double(height()) / m_image.height());
    const QSizeF shown(m_image.width() * s, m_image.height() * s);
    return QRectF(QPointF((width() - shown.width()) / 2, (height() - shown.height()) / 2), shown);
}

QPoint DesktopWindow::toRemote(const QPointF &local) const
{
    const QRectF pic = pictureRect();
    if (pic.isEmpty()) {
        return {};
    }
    const double x = (local.x() - pic.x()) / pic.width() * m_image.width();
    const double y = (local.y() - pic.y()) / pic.height() * m_image.height();
    return QPoint(std::clamp(int(x), 0, m_image.width() - 1), std::clamp(int(y), 0, m_image.height() - 1));
}

void DesktopWindow::render()
{
    if (!isExposed()) {
        return;
    }
    const QRect all(QPoint(0, 0), size());
    m_store->beginPaint(all);
    {
        QPainter p(m_store->paintDevice());
        p.fillRect(all, Qt::black);
        if (!m_image.isNull()) {
            p.setRenderHint(QPainter::SmoothPixmapTransform);
            p.drawImage(pictureRect(), m_image);
        }
        if (m_bar && fullScreen()) {
            drawBar(p);
        }
    }
    m_store->endPaint();
    m_store->flush(all);
}

bool DesktopWindow::event(QEvent *event)
{
    if (event->type() == QEvent::UpdateRequest) {
        render();
        return true;
    }
    if (event->type() == QEvent::Leave && m_bar && !m_barHide.isActive()) {
        m_barHide.start(600);
    }
    return QWindow::event(event);
}

void DesktopWindow::exposeEvent(QExposeEvent *)
{
    render();
}

void DesktopWindow::resizeEvent(QResizeEvent *event)
{
    m_store->resize(event->size());
    m_resize.start();
    requestUpdate();
}

void DesktopWindow::mousePressEvent(QMouseEvent *event)
{
    if (m_bar && fullScreen() && barRect().contains(event->position())) {
        m_barPressed = true;
        return;
    }
    rdpinput::button(m_session->client(), event->button(), true, toRemote(event->position()));
}

void DesktopWindow::mouseReleaseEvent(QMouseEvent *event)
{
    if (m_barPressed) {
        m_barPressed = false;
        if (barRect().contains(event->position())) {
            toggleFullScreen();
        }
        return;
    }
    rdpinput::button(m_session->client(), event->button(), false, toRemote(event->position()));
}

void DesktopWindow::mouseMoveEvent(QMouseEvent *event)
{
    if (fullScreen()) {
        // The very top row brings the bar down, as Remote Desktop's
        // connection bar does; it goes again once the pointer has left it.
        const bool overBar = m_bar && barRect().adjusted(-24, 0, 24, 24).contains(event->position());
        if (event->position().y() < 2 || overBar) {
            if (!m_bar) {
                m_bar = true;
                requestUpdate();
            }
            m_barHide.stop();
        } else if (m_bar && !m_barHide.isActive()) {
            m_barHide.start(600);
        }
        if (m_barPressed || (m_bar && barRect().contains(event->position()))) {
            return;
        }
    }
    rdpinput::move(m_session->client(), toRemote(event->position()));
}

bool DesktopWindow::fullScreen() const
{
    return windowStates() & Qt::WindowFullScreen;
}

void DesktopWindow::toggleFullScreen()
{
    // Ctrl and Alt already went to Windows; let them go there now so
    // neither stays held after the switch.
    rdpinput::releaseAll(m_session->client(), m_keysDown);
    m_barPressed = false;
    if (fullScreen()) {
        m_bar = false;
        m_barHide.stop();
        showNormal();
    } else {
        showFullScreen();
        // Shown for a moment on the way in, so the way out is known.
        showBar(3000);
    }
}

void DesktopWindow::showBar(int ms)
{
    m_bar = true;
    m_barHide.start(ms);
    requestUpdate();
}

static QFont barFont()
{
    QFont f(QStringLiteral("Albert Sans"));
    f.setPixelSize(14);
    return f;
}

static const QString barTitle = QStringLiteral("Leave full screen");
static const QString barKeys = QStringLiteral("Ctrl+Alt+Break");

QRectF DesktopWindow::barRect() const
{
    const QFontMetricsF m(barFont());
    const double w = 20 + m.horizontalAdvance(barTitle) + 16 + m.horizontalAdvance(barKeys) + 20;
    return QRectF((width() - w) / 2, 0, w, 40);
}

void DesktopWindow::drawBar(QPainter &p) const
{
    const QRectF r = barRect();
    p.setRenderHint(QPainter::Antialiasing);
    // Square along the screen edge, rounded below, hanging from the top.
    QPainterPath path;
    path.addRoundedRect(r.adjusted(0, -12, 0, 0), 12, 12);
    p.fillPath(path, QColor(32, 32, 32, 235));
    p.setPen(QColor(255, 255, 255, 30));
    p.drawPath(path);
    const QFont f = barFont();
    const QFontMetricsF m(f);
    p.setFont(f);
    QRectF text = r.adjusted(20, 0, -20, 0);
    p.setPen(QColor(255, 255, 255));
    p.drawText(text, Qt::AlignLeft | Qt::AlignVCenter, barTitle);
    p.setPen(QColor(255, 255, 255, 150));
    p.drawText(text, Qt::AlignRight | Qt::AlignVCenter, barKeys);
}

void DesktopWindow::wheelEvent(QWheelEvent *event)
{
    rdpinput::wheel(m_session->client(), event->angleDelta(), toRemote(event->position()), m_wheelX, m_wheelY);
}

void DesktopWindow::keyPressEvent(QKeyEvent *event)
{
    // Pause/Break, Enter and the keypad's Enter, by evdev code.
    const quint32 native = event->nativeScanCode();
    const quint32 evdev = native > 8 ? native - 8 : 0;
    const auto mods = event->modifiers() & (Qt::ControlModifier | Qt::AltModifier | Qt::ShiftModifier | Qt::MetaModifier);
    if (mods == (Qt::ControlModifier | Qt::AltModifier) && !event->isAutoRepeat()
        && (evdev == 119 || evdev == 28 || evdev == 96 || event->key() == Qt::Key_Pause)) {
        toggleFullScreen();
        return;
    }
    rdpinput::key(m_session->client(), event, true, m_keysDown);
}

void DesktopWindow::keyReleaseEvent(QKeyEvent *event)
{
    rdpinput::key(m_session->client(), event, false, m_keysDown);
}

void DesktopWindow::focusOutEvent(QFocusEvent *)
{
    rdpinput::releaseAll(m_session->client(), m_keysDown);
}
