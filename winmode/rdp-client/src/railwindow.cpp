#include "railwindow.h"
#include "style.h"
#include "wayland.h"
#include "client.h"
#include "input.h"
#include "kwin.h"
#include "rail.h"

#include <KWindowEffects>

#include <QCoreApplication>
#include <QDir>
#include <QtWaylandClient/private/qwaylandwindow_p.h>
#include <QFileInfo>
#include <QGuiApplication>
#include <QProcess>
#include <QPainter>
#include <QPainterPath>
#include <QResizeEvent>
#include <QScreen>
#include <QTimer>

#include <freerdp/input.h>
#include <freerdp/rail.h>
#include <freerdp/window.h>

#include <cmath>
#include <cstring>

namespace
{
bool underHyprland()
{
    static const bool hyprland = qEnvironmentVariableIsSet("HYPRLAND_INSTANCE_SIGNATURE");
    return hyprland;
}
}

namespace
{
constexpr quint32 stateMinimized = 0x02;
constexpr quint32 stateMaximized = 0x03;
// The largest size a window can have, Qt's own limit for "none".
constexpr int sizeLimit = (1 << 24) - 1;
constexpr quint32 stateHidden = 0x00;
constexpr qreal cornerRadius = 12;
// Once the app has drawn, how long it may take to come to the loading
// window's size before it is shown at the size Windows gave it.
constexpr int handoffResizeMs = 400;
// An app window that has drawn nothing by then is shown anyway: Windows
// says it is open, so the loading window has nothing left to wait for.
constexpr int handoffBlankMs = 4000;
// An edge drag paused this long is taken as done: the compositor never says
// when it lets go, and the pointer often ends off the window.
constexpr int sizeSettleMs = 200;
// How long Windows has to leave a window's size alone before the window
// here is made to match it.
constexpr int frameSettleMs = 800;
// How long the loading window takes to fade into the app (board 9.11's
// closing sequence, wlcomplete to wlapp).
constexpr int finishMs = 1760;

QRect deviceRect(const QRect &logical, qreal dpr, const QSize &bounds)
{
    const int x0 = int(std::floor(logical.left() * dpr));
    const int y0 = int(std::floor(logical.top() * dpr));
    const int x1 = int(std::ceil((logical.left() + logical.width()) * dpr));
    const int y1 = int(std::ceil((logical.top() + logical.height()) * dpr));
    return QRect(x0, y0, x1 - x0, y1 - y0).intersected(QRect(QPoint(0, 0), bounds));
}

QRect logicalRect(const QRect &device, qreal dpr)
{
    const int x0 = int(std::floor(device.left() / dpr));
    const int y0 = int(std::floor(device.top() / dpr));
    const int x1 = int(std::ceil((device.left() + device.width()) / dpr));
    const int y1 = int(std::ceil((device.top() + device.height()) / dpr));
    return QRect(x0, y0, x1 - x0, y1 - y0);
}

QPainterPath roundedPath(const QSizeF &size)
{
    QPainterPath path;
    path.addRoundedRect(QRectF(QPointF(0, 0), size).adjusted(0.5, 0.5, -0.5, -0.5), cornerRadius, cornerRadius);
    return path;
}

Qt::Edges edgesFor(quint16 type)
{
    switch (type) {
    case RAIL_WMSZ_LEFT: return Qt::LeftEdge;
    case RAIL_WMSZ_RIGHT: return Qt::RightEdge;
    case RAIL_WMSZ_TOP: return Qt::TopEdge;
    case RAIL_WMSZ_TOPLEFT: return Qt::TopEdge | Qt::LeftEdge;
    case RAIL_WMSZ_TOPRIGHT: return Qt::TopEdge | Qt::RightEdge;
    case RAIL_WMSZ_BOTTOM: return Qt::BottomEdge;
    case RAIL_WMSZ_BOTTOMLEFT: return Qt::BottomEdge | Qt::LeftEdge;
    case RAIL_WMSZ_BOTTOMRIGHT: return Qt::BottomEdge | Qt::RightEdge;
    default: return {};
    }
}
}

RailWindow::RailWindow(Rail *rail, Client *client, const QString &appId)
    : m_rail(rail)
    , m_client(client)
    , m_appId(appId)
{
    static quint64 nextPlaceKey = 1;
    m_placeKey = nextPlaceKey++;
    setSurfaceType(QSurface::RasterSurface);
    QSurfaceFormat format;
    format.setAlphaBufferSize(8);
    setFormat(format);
    setFlags(Qt::Window | Qt::FramelessWindowHint);
    m_store = std::make_unique<QBackingStore>(this);
    setCursor(rail->cursor());
    m_handoffTimer.setSingleShot(true);
    connect(&m_handoffTimer, &QTimer::timeout, this, [this] {
        if (m_handoffResizing && !m_hasSurface && !m_primary) {
            // Nothing drawn yet: whatever comes first is shown, at any size.
            m_handoffResizing = false;
            m_handoffTimer.start(handoffBlankMs);
            return;
        }
        appReady();
    });
    m_followSettle.setSingleShot(true);
    connect(&m_followSettle, &QTimer::timeout, this, &RailWindow::followSettled);
    // A window dragged across screens can change screen more than once on
    // the way; Windows hears where it ended up.
    m_screenSettle.setSingleShot(true);
    m_screenSettle.setInterval(300);
    connect(&m_screenSettle, &QTimer::timeout, this, &RailWindow::followScreen);
    connect(this, &QWindow::screenChanged, this, [this] { m_screenSettle.start(); });
    m_maximiseTimer.setSingleShot(true);
    connect(&m_maximiseTimer, &QTimer::timeout, this, &RailWindow::maximiseTimeout);
    m_sizeSettle.setSingleShot(true);
    m_sizeSettle.setInterval(sizeSettleMs);
    connect(&m_sizeSettle, &QTimer::timeout, this, &RailWindow::sizeSettled);
    m_frameSettle.setSingleShot(true);
    m_frameSettle.setInterval(frameSettleMs);
    connect(&m_frameSettle, &QTimer::timeout, this, &RailWindow::frameSettled);
    m_relayout.setSingleShot(true);
    m_relayout.setInterval(1000);
    connect(&m_relayout, &QTimer::timeout, this, [this] {
        if (!m_id || m_loading || m_moveSize || !m_frame.isValid() || !tiledHere()) {
            return;
        }
        m_nudged.start();
        const QSize remote(int(std::lround(width() * scale())), int(std::lround(height() * scale())));
        m_client->moveWindow(m_id, QRect(placeThere(), remote - QSize(1, 0)));
        QTimer::singleShot(100, this, [this] {
            if (m_id && !m_moveSize && m_frame.isValid()) {
                const QSize remote(int(std::lround(width() * scale())), int(std::lround(height() * scale())));
                m_client->moveWindow(m_id, QRect(placeThere(), remote));
            }
        });
    });
}

RailWindow::~RailWindow()
{
    releaseKeys();
}

double RailWindow::scale() const
{
    if (m_id && m_frame.isValid()) {
        return m_rail->scaleFor(m_frame);
    }
    return m_rail->scaleForScreen(screen());
}

void RailWindow::followScreen()
{
    const QList<Monitor> &layout = m_rail->layout();
    if (!m_id || m_loading || m_popup || !isVisible() || (windowStates() & Qt::WindowMinimized) || !m_frame.isValid() || layout.size() < 2) {
        return;
    }
    // Rail::relayout calls this again once Windows has the new layout.
    if (!m_rail->layoutCurrent()) {
        return;
    }
    const int to = m_rail->monitorFor(screen());
    const int from = monitors::at(layout, m_frame);
    if (to < 0 || to == from || m_follow.monitor == to) {
        return;
    }
    moveToMonitor(to, size());
}

QRect RailWindow::placeOn(int from, int to, const QSize &size) const
{
    const QList<Monitor> &layout = m_rail->layout();
    const QRect b = layout[to].rect;
    QPoint at = b.topLeft() + QPoint((b.width() - size.width()) / 2, (b.height() - size.height()) / 2);
    if (from >= 0) {
        // The same place in proportion to the monitor.
        const QRect a = layout[from].rect;
        const QPoint rel = m_frame.topLeft() - a.topLeft();
        at = QPoint(b.left() + int(std::lround(double(rel.x()) * b.width() / a.width())), b.top() + int(std::lround(double(rel.y()) * b.height() / a.height())));
    }
    at.setX(qBound(b.left(), at.x(), std::max(b.left(), b.left() + b.width() - size.width())));
    at.setY(qBound(b.top(), at.y(), std::max(b.top(), b.top() + b.height() - size.height())));
    return QRect(at, size);
}

void RailWindow::moveToMonitor(int to, const QSize &logical)
{
    const QList<Monitor> &layout = m_rail->layout();
    const Monitor &target = layout[to];
    const int from = monitors::at(layout, m_frame);
    const double ratio = from >= 0 ? target.scale / layout[from].scale : 1.0;
    const bool maximized = (windowStates() & Qt::WindowMaximized) || m_showState == stateMaximized;
    const QSize wanted(int(std::lround(logical.width() * target.scale)), int(std::lround(logical.height() * target.scale)));
    QRect rect;
    if (maximized) {
        // Maximised on the screen here: it fills the same space there.
        rect = QRect(target.rect.topLeft(), wanted).intersected(target.rect);
    } else if (m_loading && (m_style & WS_THICKFRAME)) {
        // The app is still being handed its loading window: it is asked for
        // the loading window's size as well.
        rect = placeOn(from, to, wanted);
    } else {
        // Moved at its own size, which Windows rescales for the monitor's
        // scale as it arrives, as it does when a window is dragged across.
        const QSize expected(int(std::lround(m_frame.width() * ratio)), int(std::lround(m_frame.height() * ratio)));
        rect = QRect(placeOn(from, to, expected).topLeft(), m_frame.size());
    }
    m_follow = Follow();
    m_follow.monitor = to;
    m_follow.logical = logical;
    m_follow.since.start();
    qInfo("windoesnot-rdp: window %08x goes to Windows' monitor %s (scale %.2f) at %d,%d %dx%d", m_id, qPrintable(target.name), target.scale,
          rect.x(), rect.y(), rect.width(), rect.height());
    m_client->moveWindow(m_id, rect);
    // Windows may be slow to move a busy app; the first frame from it
    // shortens this.
    m_followSettle.start(1500);
}

bool RailWindow::followFrame()
{
    if (m_follow.monitor < 0) {
        return false;
    }
    m_followSettle.start(400);
    return true;
}

void RailWindow::followSettled()
{
    if (m_follow.monitor < 0) {
        return;
    }
    const QList<Monitor> &layout = m_rail->layout();
    const bool there = monitors::at(layout, m_frame) == m_follow.monitor;
    const QSize got = logicalSize(m_frame.size());
    const bool off = std::abs(got.width() - m_follow.logical.width()) > 2 || std::abs(got.height() - m_follow.logical.height()) > 2;
    const bool maximized = maximisedHere();
    if (there && off && ((m_style & WS_THICKFRAME) || maximized) && !m_follow.corrected && m_follow.since.elapsed() < 4000) {
        // It arrived at another size than it has here: rescaled twice, or
        // not at all. Asked once more for its size; an app that insists on
        // its own keeps it.
        m_follow.corrected = true;
        const QSize wanted(int(std::lround(m_follow.logical.width() * scale())), int(std::lround(m_follow.logical.height() * scale())));
        qInfo("windoesnot-rdp: window %08x arrived at %dx%d; asked for %dx%d", m_id, m_frame.width(), m_frame.height(), wanted.width(), wanted.height());
        m_client->moveWindow(m_id, QRect(m_frame.topLeft(), wanted));
        m_followSettle.start(600);
        return;
    }
    m_follow.monitor = -1;
    if (!there) {
        qInfo("windoesnot-rdp: window %08x stayed on its monitor in Windows", m_id);
    }
    if (off && !m_loading && !maximized) {
        resize(got);
    }
}

QSize RailWindow::logicalSize(const QSize &remote) const
{
    return QSize(std::max(1, int(std::lround(remote.width() / scale()))), std::max(1, int(std::lround(remote.height() / scale()))));
}

bool RailWindow::remoteVisible() const
{
    return m_id != 0 && m_showState != stateHidden && m_frame.width() > 0 && m_frame.height() > 0;
}

void RailWindow::startLoading(const QString &title, const QIcon &icon, const QSize &size)
{
    m_loading = true;
    setTitle(title);
    resize(size);
    m_view.start(title, icon, Style::read().reducedMotion);
    KWindowEffects::enableBlurBehind(this, true, QRegion(roundedPath(size).toFillPolygon().toPolygon()));
}

void RailWindow::stopLoading()
{
    if (!m_loading) {
        return;
    }
    m_loading = false;
    m_handoffTimer.stop();
    KWindowEffects::enableBlurBehind(this, false);
    const QString title = property("remoteTitle").toString();
    if (!title.isEmpty()) {
        setTitle(title);
    }
    if (restoreUnlessMaximisedHere()) {
        // The size comes with the restore; frameSettled() follows the tile.
    } else if (m_frame.isValid() && logicalSize(m_frame.size()) != intendedSize() && !tiledHere()) {
        resizeAroundCentre(logicalSize(m_frame.size()));
    }
    m_damage = QRect(QPoint(0, 0), m_hasSurface ? m_surfaceSize : m_frame.size());
    m_fullRepaint = true;
    requestUpdate();
    // The app is where its loading window was: Windows hears so, and the
    // app saves that place as its own.
    m_rail->syncPosition(this);
    m_rail->pokePlaces();
    m_frameSettle.start();
}

QSize RailWindow::intendedSize() const
{
    return m_targetSize.isValid() ? m_targetSize : size();
}

void RailWindow::resizeAroundCentre(const QSize &to)
{
    if (to == intendedSize()) {
        return;
    }
    m_targetSize = to;
    if (!KWinPlace::resizeAroundCentre(this, m_appId, to)) {
        resize(to);
        return;
    }
    QTimer::singleShot(400, this, [this, to] {
        if (m_targetSize == to && size() != to) {
            // KWin did not do it: the size matters more than the place.
            resize(to);
        }
    });
}

void RailWindow::setLoadingStage(LoadingView::Stage stage)
{
    m_view.setStage(stage);
}

void RailWindow::setLoadingEnded()
{
    m_view.setEnded();
    m_fullRepaint = true;
    requestUpdate();
}

void RailWindow::setLoadingReason(const QString &reason, int percent, const QString &progress)
{
    m_view.setReason(reason, percent, progress);
    m_fullRepaint = true;
}

void RailWindow::beginHandoff()
{
    m_view.setStage(LoadingView::Stage::AlmostReady);
    m_view.arrive();
    // Nothing moves or resizes once the app shows. A resizable app is asked
    // to take this window's size; one Windows will not resize (a fixed
    // dialog such as Character Map) gives this window its own size now,
    // before its picture comes. The app is shown as soon as it has drawn,
    // whether or not it took the size: the handoff never waits on the app
    // agreeing to it.
    const QSize wanted(int(std::lround(width() * scale())), int(std::lround(height() * scale())));
    m_handoffSize = m_frame.size();
    m_handoffResizing = false;
    const QList<Monitor> &layout = m_rail->layout();
    const int to = layout.size() > 1 ? m_rail->monitorFor(screen()) : -1;
    const int from = monitors::at(layout, m_frame);
    if (to >= 0 && from >= 0 && to != from && m_frame.isValid() && !(m_style & WS_MAXIMIZE)) {
        // The app opened on another of Windows' monitors than the screen its
        // loading window is on: it moves to this screen's, and is drawn at
        // its scale.
        const double target = layout[to].scale;
        const QSize logical = (m_style & WS_THICKFRAME) ? size() : logicalSize(m_frame.size());
        m_handoffSize = QSize(int(std::lround(logical.width() * target)), int(std::lround(logical.height() * target)));
        m_handoffResizing = true;
        if (logical != intendedSize()) {
            resizeAroundCentre(logical);
            m_fullRepaint = true;
            requestUpdate();
        }
        moveToMonitor(to, logical);
    } else if ((m_style & WS_THICKFRAME) && m_frame.isValid() && m_frame.size() != wanted && !(m_style & WS_MAXIMIZE)) {
        m_handoffSize = wanted;
        m_handoffResizing = true;
        m_client->moveWindow(m_id, QRect(m_frame.topLeft(), wanted));
    } else if (m_frame.isValid() && !(m_style & WS_MAXIMIZE) && logicalSize(m_frame.size()) != intendedSize()) {
        resizeAroundCentre(logicalSize(m_frame.size()));
        m_fullRepaint = true;
        requestUpdate();
    }
    // A move to another monitor takes Windows longer: the app rescales too.
    m_handoffTimer.start(m_handoffResizing ? handoffResizeMs * (m_follow.monitor >= 0 ? 6 : 3) : handoffBlankMs);
    if (m_hasSurface || m_primary) {
        handoffContent(m_hasSurface ? m_surfaceSize : m_frame.size());
    }
}

void RailWindow::handoffContent(const QSize &drawn)
{
    if (!m_loading || !m_id || m_view.finishing() || !m_handoffSize.isValid()) {
        return;
    }
    // A pixel or two either way is rounding in Windows' rescaling.
    if (!m_handoffResizing || (std::abs(drawn.width() - m_handoffSize.width()) <= 2 && std::abs(drawn.height() - m_handoffSize.height()) <= 2)) {
        appReady();
        return;
    }
    // Drawn, but not at the size asked for yet: it is given a moment.
    if (m_follow.monitor < 0 && (!m_handoffTimer.isActive() || m_handoffTimer.remainingTime() > handoffResizeMs)) {
        m_handoffTimer.start(handoffResizeMs);
    }
}

void RailWindow::appReady()
{
    if (!m_loading || m_view.finishing()) {
        return;
    }
    m_handoffTimer.stop();
    if (m_frame.isValid() && logicalSize(m_frame.size()) != intendedSize() && !tiledHere()) {
        // Windows kept its own size (the app did not take this window's):
        // the window takes Windows', once, as the app comes in. A tiled
        // window keeps the compositor's size even while an older Windows
        // resize answer is still in flight at the handoff.
        resizeAroundCentre(logicalSize(m_frame.size()));
    }
    m_view.finish();
    m_fullRepaint = true;
    requestUpdate();
    // The fade is paced by the compositor's frames; if one never comes (a
    // frame lost around a resize), the window would be left half faded
    // into the loading window. It is finished by the clock as well.
    for (int at : {finishMs + 100, finishMs + 1000}) {
        QTimer::singleShot(at, this, [this] {
            if (m_loading && m_view.done()) {
                render();
            }
        });
    }
}

void RailWindow::adopt(quint32 id)
{
    m_id = id;
    // Windows sends a new window's picture straight away; if it has not
    // come (a window Windows had drawn before this connection), it is asked
    // for again.
    for (int delay : {800, 2500}) {
        QTimer::singleShot(delay, this, [this] {
            if (m_loading && !m_hasSurface && !m_primary && m_frame.isValid()) {
                m_client->refresh(m_frame);
            }
        });
    }
}

void RailWindow::unadopt()
{
    m_id = 0;
    m_hasSurface = false;
    m_primary = false;
    m_hasContent = false;
    m_surfaceId = 0;
    m_surfaceSize = QSize();
    m_frame = QRect();
    m_damage = QRegion();
    m_handoffTimer.stop();
    m_handoffSize = QSize();
    m_handoffResizing = false;
    m_view.unarrive();
    m_fullRepaint = true;
    requestUpdate();
}

void RailWindow::setRemoteState(quint32 id, quint32 style, quint32 exStyle, bool popup)
{
    m_id = id;
    m_style = style;
    m_exStyle = exStyle;
    m_layered = (exStyle & WS_EX_LAYERED) && popup;
    // A see-through window Windows passes clicks through (an app's overlay,
    // a dimmed backdrop) does the same here. Taking the clicks, one that
    // covered the screen left nothing under it usable, Wild OS's own apps
    // included (issue 92).
    const bool clickThrough = (exStyle & WS_EX_TRANSPARENT) && (exStyle & WS_EX_LAYERED);
    if (clickThrough != flags().testFlag(Qt::WindowTransparentForInput)) {
        setFlag(Qt::WindowTransparentForInput, clickThrough);
    }
    if (popup != m_popup && !handle()) {
        m_popup = popup;
        // Menus and tooltips are popups of the window they belong to; they
        // never take the keyboard from it, which Windows keeps routing.
        setFlags(popup ? (Qt::ToolTip | Qt::FramelessWindowHint | Qt::WindowDoesNotAcceptFocus) : (Qt::Window | Qt::FramelessWindowHint));
    }
}

bool RailWindow::setRemoteFullScreen(bool full, QScreen *screen)
{
    if (full == m_fullScreen) {
        return false;
    }
    m_fullScreen = full;
    if (full && m_popup) {
        // Shown as a popup until now (a borderless window that then grew to
        // cover its monitor). A popup stays above every other window on the
        // desktop and can never be full screen, so it is made again as a
        // window of its own.
        const bool shown = isVisible();
        destroy();
        m_popup = false;
        setTransientParent(nullptr);
        setFlags(Qt::Window | Qt::FramelessWindowHint);
        m_store = std::make_unique<QBackingStore>(this);
        m_store->resize(size());
        m_iconSent = false;
        if (screen) {
            setScreen(screen);
        }
        return shown;
    }
    if (screen) {
        setScreen(screen);
    }
    if (!isVisible() || (windowStates() & Qt::WindowMinimized)) {
        return false;
    }
    if (full) {
        showFullScreen();
    } else {
        showNormal();
        if (m_frame.isValid()) {
            resize(logicalSize(m_frame.size()));
        }
    }
    return false;
}

void RailWindow::setFrame(const QRect &frame)
{
    const bool resized = frame.size() != m_frame.size();
    m_frame = frame;
    if ((m_minTrack.isValid() || m_maxTrack.isValid())
        && (std::abs(scale() - m_trackScale) > 0.001 || monitors::at(m_rail->layout(), m_frame) != m_trackMonitor)) {
        applyMinMax();
    }
    if (resized) {
        m_frameSettle.start();
    }
    if (followFrame()) {
        // On its way to another monitor: the size here holds until the app
        // has rescaled for it.
        return;
    }
    if (m_moveSize || m_sizeSettle.isActive()) {
        // An answer to a size already left behind; sizeSettled() catches up.
        return;
    }
    if (resized && !m_loading && !m_fullScreen && tiledHere()) {
        m_frameSettle.start();
    } else if (resized && !m_loading && !m_fullScreen && !(maximisedHere() || (windowStates() & Qt::WindowFullScreen))) {
        resize(logicalSize(frame.size()));
    }
}

void RailWindow::setShowState(quint32 state)
{
    if (state != m_showState && m_id) {
        qInfo("windoesnot-rdp: window %08x: Windows shows it %s", m_id,
              state == stateMaximized ? "maximised" : state == 0x05 ? "normally" : qPrintable(QString::number(state)));
    }
    m_showState = state;
}

void RailWindow::setRemoteTitle(const QString &title)
{
    if (!m_loading) {
        setTitle(title);
    } else {
        // Kept for when the app takes over.
        setProperty("remoteTitle", title);
    }
}

void RailWindow::setIcon(const QImage &image, bool big)
{
    if (image.isNull()) {
        return;
    }
    if (!big && !m_remoteIcon.isNull()) {
        return;
    }
    m_remoteIcon = image;
    QWindow::setIcon(QIcon(QPixmap::fromImage(image)));
    if (isVisible()) {
        sendIcon();
    }
}

void RailWindow::sendIcon()
{
    // Qt 6.8 does not pass a window's icon on to the compositor; the icon
    // Windows sent (or the app's, while loading) goes over the protocol
    // for it, so the taskbar shows it even for an app with no entry.
    if (m_popup) {
        return;
    }
    QImage image = m_remoteIcon;
    if (image.isNull()) {
        // Windows sent none (a WPF window often has none of its own): the
        // app's Start entry icon, before this program's own, which is all
        // QWindow::icon() falls back to.
        const QIcon entry = QIcon::fromTheme(m_appId);
        const QIcon fallback = entry.isNull() ? icon() : entry;
        if (!fallback.isNull()) {
            image = fallback.pixmap(QSize(64, 64)).toImage();
        }
    }
    if (!image.isNull()) {
        m_iconSent = WaylandExtras::instance().setIcon(this, image);
    }
}

void RailWindow::setAppId(const QString &appId)
{
    if (appId == m_appId) {
        return;
    }
    m_appId = appId;
    if (!isVisible() || m_popup) {
        return;
    }
    if (WaylandExtras::instance().setAppId(this, appId)) {
        // The icon may have been the stand-in for an app with no entry.
        if (m_remoteIcon.isNull()) {
            sendIcon();
        }
        return;
    }
    // Without the window's own protocol object the app id is only read
    // when the window is shown, so it is shown again to carry the new one.
    {
        const QString saved = QGuiApplication::desktopFileName();
        QGuiApplication::setDesktopFileName(appId);
        hide();
        show();
        QGuiApplication::setDesktopFileName(saved);
    }
}

void RailWindow::setMinMax(const QSize &minTrack, const QSize &maxTrack)
{
    if (minTrack.isValid() && minTrack.width() > 0) {
        m_minTrack = minTrack;
    }
    if (maxTrack.isValid() && maxTrack.width() > 0 && maxTrack.width() < 30000) {
        m_maxTrack = maxTrack;
    }
    applyMinMax();
}

void RailWindow::applyMinMax()
{
    m_trackScale = scale();
    m_trackMonitor = m_frame.isValid() ? monitors::at(m_rail->layout(), m_frame) : -1;
    if (m_minTrack.isValid()) {
        setMinimumSize(logicalSize(m_minTrack));
    }
    if (!m_maxTrack.isValid()) {
        return;
    }
    // Windows' own largest size for a window that has none of its own is
    // its monitor and the borders round it. That is no limit here: the
    // window may be on a screen at another scale by now, where the same
    // pixels are a smaller part of it, and maximising would stop short
    // (#188).
    const QList<Monitor> &layout = m_rail->layout();
    const int monitor = m_trackMonitor;
    if (monitor >= 0 && m_maxTrack.width() >= layout[monitor].rect.width() && m_maxTrack.height() >= layout[monitor].rect.height()) {
        setMaximumSize(QSize(sizeLimit, sizeLimit));
        return;
    }
    setMaximumSize(logicalSize(m_maxTrack));
}

void RailWindow::surfaceDamaged(quint16 surfaceId, const QRegion &damage, const QSize &size)
{
    if (!m_hasSurface || surfaceId != m_surfaceId || size != m_surfaceSize) {
        m_surfaceId = surfaceId;
        m_surfaceSize = size;
        m_hasSurface = true;
        m_primary = false;
        m_damage = QRect(QPoint(0, 0), size);
    } else {
        m_damage += damage;
    }
    handoffContent(size);
    scheduleRender();
}

void RailWindow::primaryDamaged(const QRegion &desktopDamage)
{
    if (m_hasSurface) {
        return;
    }
    const QRect frame = m_frame.translated(-m_client->desktopOrigin());
    const QRegion mine = desktopDamage.intersected(frame).translated(-frame.topLeft());
    if (mine.isEmpty()) {
        return;
    }
    m_primary = true;
    m_damage += mine;
    handoffContent(m_frame.size());
    scheduleRender();
}

void RailWindow::scheduleRender()
{
    // A window Windows drew before showing it gets its picture here before
    // it is shown, when it has no platform window yet: Qt drops the update
    // request then, and a flag left set would stop every later one, so the
    // window would only redraw when the compositor exposed it again (on a
    // focus change). The damage waits in m_damage for the first expose.
    if (m_updateQueued || !handle()) {
        return;
    }
    m_updateQueued = true;
    requestUpdate();
}

bool RailWindow::event(QEvent *event)
{
    switch (event->type()) {
    case QEvent::NativeGesture:
        if (m_id && !m_loading) {
            const auto gesture = static_cast<QNativeGestureEvent *>(event);
            rdpinput::pinch(m_client, gesture->gestureType(), gesture->value(), toRemote(gesture->position()), m_pinch);
        }
        return true;
    case QEvent::Hide:
        // A window shown again is a new toplevel to the compositor.
        m_iconSent = false;
        break;
    case QEvent::UpdateRequest:
        m_updateQueued = false;
        render();
        return true;
    case QEvent::Close:
        event->ignore();
        if (m_id) {
            // The app's window, or the loading window that has taken it and
            // is handing over: either way the app is what is being closed.
            if (!m_loading && (m_keysDown.contains(0x38) || m_keysDown.contains(0x38 | 0x100))) {
                // Alt+F4 is the compositor's: Windows saw Alt go down and will
                // see it come up with nothing between, which opens the app's
                // menu or its key tips. A Ctrl tap in between stops that.
                m_client->sendKey(true, false, 0x1D);
                m_client->sendKey(false, false, 0x1D);
            }
            m_rail->closeRequested(this);
        } else if (m_loading) {
            m_rail->cancel(property("token").toUInt(), QStringLiteral("cancelled"));
        }
        return true;
    case QEvent::Enter:
        if (m_id && !m_loading) {
            m_rail->pointerOver(scale());
        }
        if (m_moveSize) {
            finishMoveSize();
        }
        break;
    case QEvent::WindowStateChange:
        if (m_id && !m_loading && !m_popup) {
            const bool maximized = maximisedHere();
            qInfo("windoesnot-rdp: window %08x: the compositor shows it %s%s", m_id, (windowStates() & Qt::WindowMaximized) ? "maximised" : "not maximised",
                  tiledHere() ? " (tiled)" : "");
            if (maximized && m_showState != stateMaximized) {
                if (m_moveSize) {
                    // Dragged to the top of the screen from the app's own
                    // title bar: Windows is still in its move loop, waiting
                    // for the button, and a maximise sent into the loop can
                    // be lost or undone as it ends, which leaves the app at
                    // its old size in a maximised window here (issue 92).
                    // The loop is ended first; Windows says when it is over.
                    finishMoveSize();
                    m_maximiseAfterMove = true;
                    m_maximiseTimer.start(1000);
                } else if (!m_maximiseAfterMove) {
                    sendMaximise();
                }
            } else if (!maximized) {
                m_maximiseAfterMove = false;
                m_maximiseSent = false;
                m_maximiseTimer.stop();
            }
            if (!maximized && m_showState == stateMaximized) {
                m_client->sysCommand(m_id, SC_RESTORE);
            }
        }
        break;
    default:
        break;
    }
    return QWindow::event(event);
}

void RailWindow::exposeEvent(QExposeEvent *)
{
    if (!isExposed()) {
        return;
    }
    m_loadingPainted = false;
    if (!m_iconSent) {
        sendIcon();
    }
    if (!m_popup) {
        WaylandExtras::instance().setTag(this, tag());
    }
    if (m_loading) {
        m_rail->loadingShown(property("token").toUInt());
    }
    m_damage = QRect(QPoint(0, 0), m_hasSurface ? m_surfaceSize : m_frame.size());
    render();
    // Shown: now it is on a screen, and Windows may have it on another
    // monitor (an app that opens where it was last time).
    m_screenSettle.start();
}

void RailWindow::resizeEvent(QResizeEvent *event)
{
    m_store->resize(event->size());
    if (qEnvironmentVariableIsSet("WINDOESNOT_RDP_DEBUG")) {
        qInfo("window %08x resized here to %dx%d (min %dx%d max %dx%d, states %d)", m_id, event->size().width(), event->size().height(),
              minimumWidth(), minimumHeight(), maximumWidth(), maximumHeight(), int(windowStates()));
    }
    m_loadingPainted = false;
    if (event->size() == m_targetSize) {
        m_targetSize = QSize();
    }
    if (m_loading) {
        KWindowEffects::enableBlurBehind(this, true, QRegion(roundedPath(event->size()).toFillPolygon().toPolygon()));
    }
    if (m_hasSurface) {
        m_damage = QRect(QPoint(0, 0), m_surfaceSize);
    }
    if (m_moveSize && m_moveSizeType != RAIL_WMSZ_MOVE) {
        m_sizeSettle.start();
    }
    m_rail->pokePlaces();
    if (!m_loading && m_id && !m_popup && !m_moveSize && !m_fullScreen && !remoteMinimized()) {
        // The compositor sized the window itself (snapped to half the
        // screen, maximised): Windows follows, unless the window is on its
        // way to another monitor, which sets its size there.
        const QSize remote(int(std::lround(event->size().width() * scale())), int(std::lround(event->size().height() * scale())));
        const bool maximized = maximisedHere();
        if (maximized) {
            sendWorkArea(event->size());
        } else if (logicalSize(m_frame.size()) != event->size() && m_frame.isValid() && m_follow.monitor < 0) {
            ++m_sizesSent;
            m_relayout.stop();
            m_sizeSettle.start();
            m_client->moveWindow(m_id, QRect(placeThere(), remote));
        }
    }
}

void RailWindow::render()
{
    if (!isExposed()) {
        return;
    }
    if (m_loading) {
        if (m_view.done()) {
            stopLoading();
        } else {
            renderLoading();
            return;
        }
    }
    renderRemote();
}

void RailWindow::renderLoading()
{
    const QRect all(QPoint(0, 0), size());
    // While the light runs its laps only the mark and the line under it
    // change; everything else is painted when it does.
    const bool slow = m_view.slow();
    QRegion region = all;
    bool steady = false;
    if (!m_fullRepaint && slow == m_wasSlow && !m_view.finishing() && m_loadingPainted && m_view.settled()) {
        region = m_view.steadyArea(QSizeF(size())).toAlignedRect();
        steady = true;
    }
    m_fullRepaint = false;
    m_wasSlow = slow;
    m_store->beginPaint(region);
    {
        QPainter p(m_store->paintDevice());
        p.setClipRegion(region);
        const qreal dpr = devicePixelRatio();
        if (steady && m_loadingBackground.size() == (QSizeF(size()) * dpr).toSize()) {
            // The frame and title bar do not change between frames: kept from
            // the last full paint, only the W and its words are drawn.
            p.setCompositionMode(QPainter::CompositionMode_Source);
            p.drawImage(QPointF(0, 0), m_loadingBackground);
            p.setCompositionMode(QPainter::CompositionMode_SourceOver);
            m_view.paint(p, QSizeF(size()), false, true);
        } else {
            paintLoading(p);
            if (!m_view.finishing() && m_view.settled()) {
                m_loadingBackground = QImage((QSizeF(size()) * dpr).toSize(), QImage::Format_ARGB32_Premultiplied);
                m_loadingBackground.setDevicePixelRatio(dpr);
                m_loadingBackground.fill(Qt::transparent);
                QPainter bg(&m_loadingBackground);
                m_view.paint(bg, QSizeF(size()), true, false);
            }
        }
        if (m_view.finishing() && (m_hasSurface || m_primary)) {
            // wlapp: the app fades in where it will stay.
            const QImage app = snapshot();
            p.setOpacity(m_view.appOpacity());
            p.drawImage(QRectF(QPointF(0, 0), QSizeF(app.size()) / scale()), app);
        }
    }
    m_store->endPaint();
    m_store->flush(region);
    m_loadingPainted = true;
    if (m_view.animating()) {
        // Paced by the compositor's frames, and stopped while hidden.
        requestUpdate();
    }
}

void RailWindow::renderRemote()
{
    if (m_damage.isEmpty()) {
        return;
    }
    const qreal dpr = devicePixelRatio();
    const QSize logical = size();
    QRegion logicalDamage;
    // Windows' damage is in its pixels, at the session's scale. On a screen
    // at another scale (a second monitor at 1.0 next to 1.25) that is not
    // this window's device pixel ratio: converted with the screen's, the
    // wrong parts were redrawn and the picture stayed old in places.
    for (const QRect &r : m_damage) {
        logicalDamage += logicalRect(r, scale()).intersected(QRect(QPoint(0, 0), logical));
    }
    m_damage = QRegion();
    if (logicalDamage.isEmpty()) {
        return;
    }
    m_store->beginPaint(logicalDamage);
    auto *image = dynamic_cast<QImage *>(m_store->paintDevice());
    const bool exact = image && std::abs(dpr - scale()) < 0.01;
    bool opaque = !m_layered && !m_alpha;
    QSize drawn;
    auto copy = [&](const uchar *data, int stride, QSize size) {
        drawn = size;
        if (exact) {
            const QSize bounds = image->size().boundedTo(size);
            for (const QRect &l : logicalDamage) {
                const QRect d = deviceRect(l, dpr, bounds);
                for (int y = d.top(); y <= d.bottom(); ++y) {
                    auto *dst = reinterpret_cast<quint32 *>(image->scanLine(y)) + d.left();
                    const auto *src = reinterpret_cast<const quint32 *>(data + qsizetype(y) * stride) + d.left();
                    if (opaque) {
                        for (int x = 0; x < d.width(); ++x) {
                            dst[x] = src[x] | 0xff000000u;
                        }
                    } else {
                        std::memcpy(dst, src, size_t(d.width()) * 4);
                    }
                }
            }
        } else {
            // This screen's scale is not the one Windows draws at (the window
            // is on another screen): scaled, which costs some sharpness.
            const QImage source(data, size.width(), size.height(), stride, opaque ? QImage::Format_RGB32 : QImage::Format_ARGB32_Premultiplied);
            QPainter p(m_store->paintDevice());
            p.setRenderHint(QPainter::SmoothPixmapTransform);
            p.setClipRegion(logicalDamage);
            p.setCompositionMode(QPainter::CompositionMode_Source);
            p.drawImage(QRectF(0, 0, size.width() / scale(), size.height() / scale()), source);
        }
    };
    bool ok = false;
    if (m_hasSurface && m_popup && !m_alphaChecked) {
        // A popup Windows draws with real transparency (rounded menus, key
        // tips) is drawn with it here; one drawn by GDI leaves the alpha
        // byte empty everywhere and is opaque.
        m_client->withSurface(m_surfaceId, [this](const uchar *data, int stride, QSize size) {
            bool full = false;
            bool partial = false;
            bool drawn = false;
            for (int y = 0; y < size.height() && !(full && partial); ++y) {
                const auto *row = reinterpret_cast<const quint32 *>(data + qsizetype(y) * stride);
                for (int x = 0; x < size.width(); ++x) {
                    const quint32 a = row[x] >> 24;
                    full |= a == 0xff;
                    partial |= a != 0xff;
                    drawn |= row[x] != 0;
                }
            }
            // Nothing drawn yet (every pixel zero) is see-through, not black.
            m_alpha = (full && partial) || !drawn;
            // WinDoesNot: a Windows 11 menu (Notepad's, a PopupHost) comes
            // first as a picture with nothing drawn yet, all see-through;
            // decided on that, it was opaque and its see-through shadow
            // and corners black. Decided once something is drawn (a GDI
            // popup with an empty alpha byte stays opaque after a few).
            m_alphaChecked = full || ++m_alphaLooks >= 8;
            if (qEnvironmentVariableIsSet("WINDOESNOT_RDP_DEBUG")) {
                const auto *first = reinterpret_cast<const quint32 *>(data);
                qInfo("window %08x popup alpha: full %d partial %d, corner pixel %08x, surface %dx%d", m_id, full, partial,
                      size.isEmpty() ? 0u : first[0], size.width(), size.height());
            }
        });
        opaque = !m_layered && !m_alpha;
    }
    if (m_hasSurface) {
        ok = m_client->withSurface(m_surfaceId, [&](const uchar *data, int stride, QSize size) { copy(data, stride, size); });
    } else if (m_primary) {
        ok = m_client->withPrimary([&](const uchar *data, int stride, QSize desktop) {
            const QRect area = m_frame.translated(-m_client->desktopOrigin()).intersected(QRect(QPoint(0, 0), desktop));
            if (area.isEmpty()) {
                return;
            }
            const uchar *origin = data + qsizetype(area.top()) * stride + qsizetype(area.left()) * 4;
            copy(origin, stride, area.size());
        });
    }
    if (ok && drawn.isValid()) {
        // The window is larger than Windows' picture (a tile bigger than an
        // app with a fixed size): the rest is filled, not left with old pixels.
        const QRect picture(0, 0, int(std::ceil(drawn.width() / scale())), int(std::ceil(drawn.height() / scale())));
        const QRegion rest = logicalDamage.subtracted(picture);
        if (!rest.isEmpty()) {
            QPainter p(m_store->paintDevice());
            p.setCompositionMode(QPainter::CompositionMode_Source);
            for (const QRect &r : rest) {
                p.fillRect(r, QColor(32, 32, 32));
            }
        }
    }
    m_store->endPaint();
    if (ok) {
        m_store->flush(logicalDamage);
        if (!m_hasContent) {
            m_hasContent = true;
            m_rail->windowDrawn(this);
        }
    }
}

QPoint RailWindow::toRemote(const QPointF &local) const
{
    return QPoint(m_frame.x() + int(std::lround(local.x() * scale())), m_frame.y() + int(std::lround(local.y() * scale())));
}

void RailWindow::mousePressEvent(QMouseEvent *event)
{
    if (m_loading) {
        loadingPress(event);
        return;
    }
    if (!m_id) {
        return;
    }
    bool holdPress = false;
    if (!m_popup) {
        if (underHyprland()) {
            m_rail->windowPressed(this);
            // Even when this was already the last RAIL-active window, a
            // fresh click can follow a workspace or taskbar focus change.
            // Windows activation and input use different channels.
            holdPress = true;
        } else {
            m_rail->windowActivated(this, true);
        }
    }
    if (event->button() == Qt::LeftButton) {
        m_pressRemote = toRemote(event->position());
    }
    if (holdPress) {
        // WinDoesNot: Windows hands the click to the window it has in front
        // at that place, and the window brought to the front goes another
        // way (the RAIL channel) than the click (input): a window Windows
        // keeps bigger than its tile here (an app's smallest size) took the
        // click meant for its neighbour. The click waits until Windows has
        // brought this one to the front; what follows it waits with it.
        holdForActivation();
    }
    holdOr([this, button = event->button(), at = toRemote(event->position())] { rdpinput::button(m_client, button, true, at); });
}

void RailWindow::holdForActivation()
{
    m_holding = true;
    const quint64 generation = ++m_holdGeneration;
    QTimer::singleShot(60, this, [this, generation] {
        if (generation == m_holdGeneration) {
            releaseHeldInput();
        }
    });
}

void RailWindow::holdOr(std::function<void()> send)
{
    if (m_holding) {
        m_held.append(std::move(send));
    } else {
        send();
    }
}

void RailWindow::releaseHeldInput()
{
    m_holding = false;
    const QList<std::function<void()>> held = std::exchange(m_held, {});
    for (const auto &send : held) {
        send();
    }
}

void RailWindow::mouseReleaseEvent(QMouseEvent *event)
{
    if (!m_id || m_loading) {
        return;
    }
    holdOr([this, button = event->button(), at = toRemote(event->position())] { rdpinput::button(m_client, button, false, at); });
}

void RailWindow::mouseMoveEvent(QMouseEvent *event)
{
    if (m_loading) {
        const LoadingView::Hit hit = m_view.hitTest(event->position(), QSizeF(size()));
        const LoadingView::Hit hover = hit == LoadingView::Hit::Drag ? LoadingView::Hit::None : hit;
        if (hover != m_view.hover()) {
            m_view.setHover(hover);
            m_fullRepaint = true;
            requestUpdate();
        }
        return;
    }
    if (!m_id) {
        return;
    }
    if (m_moveSize) {
        if (event->buttons() != Qt::NoButton) {
            return;
        }
        finishMoveSize();
    }
    m_rail->pointerOver(scale());
    holdOr([this, at = toRemote(event->position())] { rdpinput::move(m_client, at); });
}

void RailWindow::mouseDoubleClickEvent(QMouseEvent *event)
{
    if (m_loading) {
        if (m_view.hitTest(event->position(), QSizeF(size())) == LoadingView::Hit::Drag) {
            windowStates() & Qt::WindowMaximized ? showNormal() : showMaximized();
        }
        return;
    }
    // Qt sends the second press of a double click as well; Windows works out
    // double clicks from those itself.
}

void RailWindow::loadingPress(QMouseEvent *event)
{
    if (event->button() != Qt::LeftButton) {
        return;
    }
    const quint32 token = property("token").toUInt();
    switch (m_view.hitTest(event->position(), QSizeF(size()))) {
    case LoadingView::Hit::Drag: startSystemMove(); break;
    case LoadingView::Hit::Minimise: showMinimized(); break;
    case LoadingView::Hit::Maximise: windowStates() & Qt::WindowMaximized ? showNormal() : showMaximized(); break;
    case LoadingView::Hit::Close:
    case LoadingView::Hit::Cancel: m_rail->cancel(token, QStringLiteral("cancelled")); break;
    case LoadingView::Hit::Details: m_rail->detailsRequested(token); break;
    case LoadingView::Hit::Retry: m_rail->retryRequested(token); break;
    case LoadingView::Hit::None: break;
    }
}

void RailWindow::wheelEvent(QWheelEvent *event)
{
    if (!m_id || m_loading) {
        return;
    }
    holdOr([this, delta = event->angleDelta(), at = toRemote(event->position())] {
        rdpinput::wheel(m_client, delta, at, m_wheelX, m_wheelY);
    });
}

void RailWindow::keyPressEvent(QKeyEvent *event)
{
    if (!m_id || m_loading) {
        return;
    }
    holdOr([this, type = event->type(), code = event->key(), modifiers = event->modifiers(),
            scan = event->nativeScanCode(), virtualKey = event->nativeVirtualKey(), nativeModifiers = event->nativeModifiers(),
            characters = event->text(), repeat = event->isAutoRepeat(), count = event->count()] {
        const QKeyEvent key(type, code, modifiers, scan, virtualKey, nativeModifiers, characters, repeat, count);
        rdpinput::key(m_client, &key, true, m_keysDown);
    });
}

void RailWindow::keyReleaseEvent(QKeyEvent *event)
{
    if (!m_id || m_loading) {
        return;
    }
    holdOr([this, type = event->type(), code = event->key(), modifiers = event->modifiers(),
            scan = event->nativeScanCode(), virtualKey = event->nativeVirtualKey(), nativeModifiers = event->nativeModifiers(),
            characters = event->text(), repeat = event->isAutoRepeat(), count = event->count()] {
        const QKeyEvent key(type, code, modifiers, scan, virtualKey, nativeModifiers, characters, repeat, count);
        rdpinput::key(m_client, &key, false, m_keysDown);
    });
}

void RailWindow::releaseKeys()
{
    // Keys held when the window lost the keyboard would otherwise stay down
    // in Windows: Alt from Alt+Tab is the usual one.
    rdpinput::releaseAll(m_client, m_keysDown);
}

void RailWindow::focusInEvent(QFocusEvent *)
{
    if (m_id && !m_loading && !m_popup) {
        if (underHyprland()) {
            // focusIn normally precedes mousePress; m_active is already set
            // by the time windowPressed runs. Hold this first input too.
            holdForActivation();
        }
        m_rail->windowActivated(this, true);
        m_rail->pokePlaces();
    }
}

void RailWindow::focusOutEvent(QFocusEvent *)
{
    // Held input goes out now, while Windows still has this window in
    // front: a button release dropped here would stay down in Windows.
    ++m_holdGeneration;
    releaseHeldInput();
    releaseKeys();
    if (m_id && !m_loading && !m_popup) {
        m_rail->windowActivated(this, false);
    }
}

void RailWindow::beginLocalMoveSize(quint16 type)
{
    bool started = false;
    if (type == RAIL_WMSZ_MOVE) {
        started = startSystemMove();
    } else if (const Qt::Edges edges = edgesFor(type)) {
        started = startSystemResize(edges);
    }
    qInfo("windoesnot-rdp: window %08x: Windows starts a %s, the compositor %s it", m_id,
          type == RAIL_WMSZ_MOVE ? "move" : "resize", started ? "takes" : "refuses");
    if (started) {
        m_moveSize = true;
        m_moveSizeType = type;
        m_moveSizeStart = m_frame;
    }
}

void RailWindow::endLocalMoveSize()
{
    qInfo("windoesnot-rdp: window %08x: Windows ended its move loop", m_id);
    // Windows ended its loop before the drag here was seen to end: it still
    // needs the size the window was given.
    finishMoveSize(false);
    if (m_maximiseAfterMove) {
        m_maximiseAfterMove = false;
        m_maximiseTimer.stop();
        if (maximisedHere() && m_showState != stateMaximized) {
            sendMaximise();
        }
    }
}

void RailWindow::sendMaximise()
{
    // Maximised to the monitor it is on in Windows, which has to be this
    // screen's, and to the space this window has: the size event that
    // sends it may have come while the move was still under way.
    followScreen();
    sendWorkArea(size());
    m_client->sysCommand(m_id, SC_MAXIMIZE);
    m_maximiseSent = true;
    m_maximiseTimer.start(2000);
}

void RailWindow::maximiseTimeout()
{
    if (m_maximiseAfterMove) {
        // Windows never said its move loop was over.
        m_maximiseAfterMove = false;
        if (maximisedHere() && m_showState != stateMaximized) {
            sendMaximise();
        }
        return;
    }
    if (!m_maximiseSent) {
        return;
    }
    m_maximiseSent = false;
    if (maximisedHere() && m_showState != stateMaximized && m_frame.isValid()) {
        // Windows would not maximise the app (one with no maximise, or a
        // largest size of its own): this window goes back to the app's
        // size rather than show it in a corner of a bigger one.
        qInfo("windoesnot-rdp: window %08x was not maximised by Windows; shown at its own size", m_id);
        showNormal();
        resize(logicalSize(m_frame.size()));
    }
}

void RailWindow::sendWorkArea(const QSize &logical)
{
    const int monitor = m_rail->monitorFor(screen());
    // KWin's own work area for the screen, the same one every monitor is
    // given from the start; it also knows a taskbar at the top or left.
    if (const QRect known = m_rail->workAreaFor(monitor); known.isValid()) {
        m_client->setWorkArea(known);
        return;
    }
    const double s = m_rail->scaleForScreen(screen());
    const QPoint corner = monitor >= 0 ? m_rail->layout()[monitor].rect.topLeft() : QPoint(0, 0);
    m_client->setWorkArea(QRect(corner, QSize(int(std::lround(logical.width() * s)), int(std::lround(logical.height() * s)))));
}

void RailWindow::finishMoveSize(bool release)
{
    if (!m_moveSize) {
        return;
    }
    m_moveSize = false;
    // The compositor kept the button's release, so Windows is still in its
    // move loop: it gets the release where the press was, which leaves its
    // window where it is, and then the size the window was given here.
    // WinDoesNot: as FreeRDP's own clients end a local move: the window's
    // place first (where Windows had it when the move began; the place
    // here follows from the compositor), then the release. Without the
    // place, also when Windows ended its loop by itself, Windows sent no
    // more sizes for the window (Notepad): resized afterwards, it was
    // drawn larger but never said so, and the client kept the old size.
    if (m_moveSizeType == RAIL_WMSZ_MOVE && m_moveSizeStart.isValid()) {
        QSize size = m_moveSizeStart.size();
        if (tiledHere()) {
            size = QSize(int(std::lround(width() * scale())), int(std::lround(height() * scale())));
        }
        m_client->moveWindow(m_id, QRect(m_moveSizeStart.topLeft(), size));
    }
    // The release goes to Windows also when Windows ended its loop by
    // itself: the app that started the move from its own title bar
    // (Notepad) waits for it, and until it has it lays itself out for no
    // size it is given.
    (void)release;
    m_client->sendMouse(PTR_FLAGS_BUTTON1, m_pressRemote.x(), m_pressRemote.y());
    m_rail->pokePlaces();
    if (m_moveSizeType == RAIL_WMSZ_MOVE) {
        return;
    }
    // Windows' answers to the size below wait for the window to settle.
    m_sizeSettle.start();
    const QSize remote(int(std::lround(width() * scale())), int(std::lround(height() * scale())));
    const Qt::Edges edges = edgesFor(m_moveSizeType);
    QRect next(m_moveSizeStart.topLeft(), remote);
    if (edges & Qt::LeftEdge) {
        next.moveLeft(m_moveSizeStart.left() + m_moveSizeStart.width() - remote.width());
    }
    if (edges & Qt::TopEdge) {
        next.moveTop(m_moveSizeStart.top() + m_moveSizeStart.height() - remote.height());
    }
    if (next != m_frame) {
        m_client->moveWindow(m_id, next);
    }
}

void RailWindow::sizeSettled()
{
    if (m_moveSize) {
        // The drag may still be going on: the next size the compositor
        // gives is sent to Windows as it comes, as for a snap.
        finishMoveSize();
        return;
    }
    // WinDoesNot: an app moved from its own title bar before (Notepad,
    // with its tabs there) was drawn at the last size of a run of sizes
    // (a tile dragged larger) with its content still laid out for the
    // first. A second later one more size, a pixel less and back, and it
    // lays itself out; sooner, and it does not.
    // The same after a single size (a window put back into a tile larger
    // than it was before the client reconnected).
    const int sizesSent = m_sizesSent;
    m_sizesSent = 0;
    if (sizesSent > 0 && tiledHere() && !m_loading && m_id) {
        m_relayout.start();
    }
    // Windows' last frame came while the window was still being sized:
    // if Windows kept the app at another size (one it has a limit for),
    // the window takes that size.
    if (!m_loading && m_id && !m_popup && !m_fullScreen && m_frame.isValid() && m_follow.monitor < 0
        && !(maximisedHere() || (windowStates() & (Qt::WindowFullScreen | Qt::WindowMinimized)))
        && logicalSize(m_frame.size()) != size()) {
        if (tiledHere()) {
            followCompositor();
            return;
        }
        const QSize wanted = logicalSize(m_frame.size());
        resize(wanted);
        QTimer::singleShot(400, this, [this, wanted] {
            if (size() != wanted) {
                followCompositor();
            }
        });
    }
}

void RailWindow::frameSettled()
{
    if (!m_id || m_popup || m_fullScreen || !m_frame.isValid() || m_follow.monitor >= 0 || remoteMinimized()
        || (maximisedHere() || (windowStates() & (Qt::WindowFullScreen | Qt::WindowMinimized)))) {
        return;
    }
    if (m_loading || m_moveSize || m_sizeSettle.isActive()) {
        // Still being handed over or sized here: looked at again after.
        m_frameSettle.start();
        return;
    }
    if (m_hasSurface && m_surfaceSize != m_frame.size()) {
        // The last picture is from another size: Windows draws it again.
        m_client->refresh(m_frame);
    }
    const QSize wanted = logicalSize(m_frame.size());
    if (wanted == size()) {
        return;
    }
    if (tiledHere()) {
        followCompositor();
        return;
    }
    m_rail->log(m_id, QStringLiteral("size here %1x%2 caught up with Windows' %3x%4").arg(size().width()).arg(size().height())
        .arg(m_frame.width()).arg(m_frame.height()));
    if (wanted == intendedSize()) {
        resize(wanted);
    } else {
        resizeAroundCentre(wanted);
    }
    m_damage = QRect(QPoint(0, 0), m_hasSurface ? m_surfaceSize : m_frame.size());
    m_fullRepaint = true;
    requestUpdate();
    // A tiling compositor (Hyprland) keeps a tiled window at its tile and
    // ignores the size asked here: then Windows takes the tile's size.
    QTimer::singleShot(400, this, [this, wanted] {
        if (size() != wanted) {
            followCompositor();
        }
    });
}

QString RailWindow::tag() const
{
    // WinDoesNot: unique for the client's life, so Hyprland's window list
    // tells apart two windows of one app with the same title and size.
    static quint64 next = 0;
    if (m_tag.isEmpty()) {
        m_tag = QStringLiteral("windoesnot-rdp-%1-%2").arg(QCoreApplication::applicationPid()).arg(++next);
    }
    return m_tag;
}

bool RailWindow::tiledHere() const
{
    // WinDoesNot: a window Hyprland tiles (or maximises) has the size the
    // compositor gives it: Windows takes that size, and the window never
    // takes Windows' (Hyprland would not send the tile's size again, and
    // the app would sit small in a corner of its tile).
    if (!underHyprland()) {
        return false;
    }
    if (windowStates() & (Qt::WindowMaximized | Qt::WindowFullScreen)) {
        return true;
    }
    const auto *wayland = dynamic_cast<QtWaylandClient::QWaylandWindow *>(handle());
    return wayland && wayland->toplevelWindowTilingStates() != QtWaylandClient::QWaylandWindow::WindowNoState;
}

bool RailWindow::maximisedHere() const
{
    // WinDoesNot: Hyprland tells every tiled window it is maximised (so
    // apps draw no shadows), and Qt reports it so. Sent on to Windows, each
    // tile became a maximised app there, which Windows restored to its old
    // size when it was dragged and maximised again at the end. Under
    // Hyprland an app is never maximised in Windows: it has the size of
    // its window here, whatever the desktop makes that (maximiseOnDesktop).
    return (windowStates() & Qt::WindowMaximized) && !underHyprland();
}

bool RailWindow::maximiseOnDesktop(quint32 before)
{
    // WinDoesNot: the app's own maximise button (or a double click on its
    // title bar) maximises it the way the desktop maximises any window:
    // in a tile it fills the screen, floating it fills the work area, and
    // the same button puts it back. Windows itself keeps it restored, at
    // the size of the window here.
    if (!underHyprland() || !m_id || m_loading || m_popup || m_fullScreen || !isVisible()
        || before == stateMaximized || m_maximiseAfterMove || m_maximiseSent) {
        return false;
    }
    m_client->sysCommand(m_id, SC_RESTORE);
    if (m_desktopMaximise.isValid() && m_desktopMaximise.elapsed() < 700) {
        return true;
    }
    m_desktopMaximise.start();
    m_rail->log(m_id, QStringLiteral("maximised in Windows: the desktop maximises it instead"));
    requestActivate();
    // The desktop's own maximise works on the focused window: this one is
    // focused first, by its address when Hyprland has named it.
    const QString script = QDir::home().filePath(QStringLiteral(".config/hypr/toggle-maximize.sh"));
    QString command;
    if (!m_hyprAddress.isEmpty()) {
        command = QStringLiteral("windoesnot-hyprctl dispatch focuswindow 'address:%1' >/dev/null 2>&1; ").arg(m_hyprAddress);
    }
    command += QFileInfo(script).isExecutable() ? QStringLiteral("exec '%1'").arg(script)
                                                : QStringLiteral("exec windoesnot-hyprctl dispatch fullscreen 1");
    QProcess::startDetached(QStringLiteral("/bin/sh"), {QStringLiteral("-c"), command});
    return true;
}

bool RailWindow::minimiseOnDesktop()
{
    // WinDoesNot: the app's own minimise button minimises it the way the
    // desktop does (the taskbar brings it back). Windows keeps it
    // minimised until it is back on screen here (setHyprland).
    if (!underHyprland() || !m_id || m_loading || m_popup || !isVisible()) {
        return false;
    }
    if (m_hyprWorkspace.startsWith(QStringLiteral("special:"))) {
        return true;
    }
    m_rail->log(m_id, QStringLiteral("minimised in Windows: the desktop minimises it"));
    QString target = QStringLiteral("special:minimized");
    if (!m_hyprAddress.isEmpty()) {
        target += QStringLiteral(",address:") + m_hyprAddress;
    } else {
        requestActivate();
    }
    QProcess::startDetached(QStringLiteral("windoesnot-hyprctl"), {QStringLiteral("dispatch"), QStringLiteral("movetoworkspacesilent"), target});
    m_rail->pokePlaces();
    return true;
}

void RailWindow::setHyprland(const QString &address, const QString &workspace)
{
    m_hyprAddress = address;
    if (workspace == m_hyprWorkspace) {
        return;
    }
    const bool wasHidden = m_hyprWorkspace.startsWith(QStringLiteral("special:"));
    const bool hidden = workspace.startsWith(QStringLiteral("special:"));
    const bool known = !m_hyprWorkspace.isEmpty();
    m_hyprWorkspace = workspace;
    if (!m_id || m_loading || m_popup) {
        return;
    }
    if (hidden && !remoteMinimized()) {
        // Minimised on the desktop (taskbar, show desktop): minimised in
        // Windows too, so it lies in front of nothing there.
        m_rail->log(m_id, QStringLiteral("minimised on the desktop: Windows minimises it"));
        m_client->sysCommand(m_id, SC_MINIMIZE);
    } else if (!hidden && (wasHidden || !known) && remoteMinimized()) {
        m_rail->log(m_id, QStringLiteral("back on the desktop: Windows restores it"));
        m_client->sysCommand(m_id, SC_RESTORE);
    }
}

bool RailWindow::restoreUnlessMaximisedHere()
{
    // WinDoesNot: an app Windows opens maximised (it was last time) whose
    // window here is not: the loading window took it over at the tile's
    // size and nothing here changed state, so Windows kept it maximised.
    // Dragging it then made Windows restore it to its old size at the
    // start and maximise it again at the end (the title bar of a tiled
    // window is at the top of the screen). Windows restores it now.
    if (!m_id || m_loading || m_popup || m_showState != stateMaximized
        || (maximisedHere() || (windowStates() & (Qt::WindowFullScreen | Qt::WindowMinimized)))
        || m_maximiseAfterMove || m_maximiseSent) {
        return false;
    }
    m_rail->log(m_id, QStringLiteral("maximised in Windows only: restored there"));
    m_client->sysCommand(m_id, SC_RESTORE);
    return true;
}

void RailWindow::followCompositor()
{
    if (m_loading || !m_id || m_popup || m_fullScreen || !m_frame.isValid() || m_follow.monitor >= 0 || m_moveSize || remoteMinimized()
        || (maximisedHere() || (windowStates() & (Qt::WindowFullScreen | Qt::WindowMinimized)))) {
        return;
    }
    const QSize here = size();
    if (logicalSize(m_frame.size()) == here) {
        return;
    }
    // Asked for this size before and Windows answered with the same other
    // size again: the app has a limit there. It keeps its size, drawn in
    // the window as it is.
    if (here == m_followedSize && m_frame.size() == m_followedFrame) {
        return;
    }
    m_followedSize = here;
    m_followedFrame = m_frame.size();
    m_targetSize = QSize();
    restoreUnlessMaximisedHere();
    const QSize remote(int(std::lround(here.width() * scale())), int(std::lround(here.height() * scale())));
    m_rail->log(m_id, QStringLiteral("the compositor keeps it at %1x%2: Windows follows (%3x%4)")
        .arg(here.width()).arg(here.height()).arg(remote.width()).arg(remote.height()));
    m_sizeSettle.start();
    // The nudge's own sizes (m_relayout) do not count, or it would nudge
    // again every second.
    if (!m_nudged.isValid() || m_nudged.elapsed() > 2000) {
        ++m_sizesSent;
        m_relayout.stop();
    }
    m_client->moveWindow(m_id, QRect(placeThere(), remote));
}

QPoint RailWindow::placeThere() const
{
    // WinDoesNot: a tile's place in Windows is the compositor's (Rail::
    // compositorPlaces). A size sent with Windows' own place for it, a
    // moment before it has taken the new one, put it back where it was:
    // over another window, which then lost its clicks to it.
    if (tiledHere() && hasLocalPosition()) {
        bool ok = false;
        const QPoint at = m_rail->toRemote(localPosition(), screen(), &ok);
        if (ok) {
            return at;
        }
    }
    return m_frame.topLeft();
}

QImage RailWindow::snapshot() const
{
    QImage out;
    auto copy = [&out](const uchar *data, int stride, QSize size) {
        out = QImage(data, size.width(), size.height(), stride, QImage::Format_RGB32).copy();
    };
    if (m_hasSurface) {
        m_client->withSurface(m_surfaceId, copy);
    } else if (m_primary) {
        m_client->withPrimary([&](const uchar *data, int stride, QSize desktop) {
            const QRect area = m_frame.translated(-m_client->desktopOrigin()).intersected(QRect(QPoint(0, 0), desktop));
            if (!area.isEmpty()) {
                copy(data + qsizetype(area.top()) * stride + qsizetype(area.left()) * 4, stride, area.size());
            }
        });
    }
    return out;
}

void RailWindow::paintLoading(QPainter &p) const
{
    p.setCompositionMode(QPainter::CompositionMode_Source);
    p.fillRect(QRect(QPoint(0, 0), size()), Qt::transparent);
    p.setCompositionMode(QPainter::CompositionMode_SourceOver);
    m_view.paint(p, QSizeF(size()));
}

QImage RailWindow::loadingSnapshot(qreal dpr) const
{
    QImage image((QSizeF(size()) * dpr).toSize(), QImage::Format_ARGB32_Premultiplied);
    image.setDevicePixelRatio(dpr);
    image.fill(Qt::transparent);
    QPainter p(&image);
    paintLoading(p);
    return image;
}
