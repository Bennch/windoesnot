// WinDoesNot: where Hyprland has put each window, for Windows.
#include "hyprland.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

namespace
{
// Events after which a window of this client may be somewhere else: a
// window opened, closed, moved, (un)floated, maximised, or its workspace
// or monitor changed (which moves every tile on it).
bool movesWindows(const QByteArray &event)
{
    static const QList<QByteArray> names = {
        "openwindow", "closewindow", "movewindow", "movewindowv2", "changefloatingmode", "fullscreen",
        "workspace", "workspacev2", "focusedmon", "focusedmonv2", "monitoradded", "monitorremoved",
        "activewindowv2", "moveworkspace", "moveworkspacev2", "activespecial", "minimized", "pin",
    };
    return names.contains(event);
}
}

HyprlandPlaces::HyprlandPlaces(QObject *parent)
    : QObject(parent)
{
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    const QString signature = qEnvironmentVariable("HYPRLAND_INSTANCE_SIGNATURE");
    if (!runtime.isEmpty() && !signature.isEmpty()) {
        m_dir = runtime + QStringLiteral("/hypr/") + signature;
    }
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(120);
    connect(&m_debounce, &QTimer::timeout, this, &HyprlandPlaces::ask);
    m_reconnect.setSingleShot(true);
    m_reconnect.setInterval(2000);
    connect(&m_reconnect, &QTimer::timeout, this, &HyprlandPlaces::connectEvents);
    // A tile dragged onto another of the same size, or resized with the
    // keyboard, sends no event: looked at now and then as well.
    m_poll.setInterval(3000);
    connect(&m_poll, &QTimer::timeout, this, &HyprlandPlaces::poke);
    connect(&m_events, &QLocalSocket::readyRead, this, &HyprlandPlaces::eventsArrived);
    connect(&m_events, &QLocalSocket::disconnected, &m_reconnect, qOverload<>(&QTimer::start));
    connect(&m_events, &QLocalSocket::errorOccurred, &m_reconnect, [this] { m_reconnect.start(); });
}

bool HyprlandPlaces::available()
{
    return !qEnvironmentVariableIsEmpty("HYPRLAND_INSTANCE_SIGNATURE");
}

void HyprlandPlaces::start()
{
    if (m_dir.isEmpty()) {
        return;
    }
    connectEvents();
    m_poll.start();
}

void HyprlandPlaces::connectEvents()
{
    if (m_events.state() != QLocalSocket::UnconnectedState) {
        m_events.abort();
    }
    m_eventBuffer.clear();
    m_events.connectToServer(m_dir + QStringLiteral("/.socket2.sock"));
}

void HyprlandPlaces::poke()
{
    if (!m_dir.isEmpty()) {
        m_debounce.start();
    }
}

void HyprlandPlaces::eventsArrived()
{
    m_eventBuffer += m_events.readAll();
    bool wanted = false;
    qsizetype end;
    while ((end = m_eventBuffer.indexOf('\n')) >= 0) {
        const QByteArray line = m_eventBuffer.left(end);
        m_eventBuffer.remove(0, end + 1);
        const qsizetype arrows = line.indexOf(">>");
        if (arrows > 0 && movesWindows(line.left(arrows))) {
            wanted = true;
        }
    }
    if (wanted) {
        m_debounce.start();
    }
}

void HyprlandPlaces::ask()
{
    if (m_asking) {
        m_askAgain = true;
        return;
    }
    m_asking = true;
    auto *socket = new QLocalSocket(this);
    auto *reply = new QByteArray;
    auto finish = [this, socket, reply] {
        if (!socket->property("done").toBool()) {
            socket->setProperty("done", true);
            *reply += socket->readAll();
            const QJsonArray clients = QJsonDocument::fromJson(*reply).array();
            const qint64 pid = QCoreApplication::applicationPid();
            QList<Place> places;
            for (const QJsonValue &v : clients) {
                const QJsonObject c = v.toObject();
                if (c.value(QStringLiteral("pid")).toInteger() != pid || !c.value(QStringLiteral("mapped")).toBool(true)) {
                    continue;
                }
                const QJsonArray at = c.value(QStringLiteral("at")).toArray();
                const QJsonArray size = c.value(QStringLiteral("size")).toArray();
                Place p;
                p.appId = c.value(QStringLiteral("class")).toString();
                p.title = c.value(QStringLiteral("title")).toString();
                p.tag = c.value(QStringLiteral("xdgTag")).toString();
                p.address = c.value(QStringLiteral("address")).toString();
                p.workspace = c.value(QStringLiteral("workspace")).toObject().value(QStringLiteral("name")).toString();
                p.at = QPoint(at.at(0).toInt(), at.at(1).toInt());
                p.size = QSize(size.at(0).toInt(), size.at(1).toInt());
                p.visible = !c.value(QStringLiteral("hidden")).toBool() && c.value(QStringLiteral("visible")).toBool(true);
                p.fullscreen = c.value(QStringLiteral("fullscreen")).toInt();
                places.append(p);
            }
            delete reply;
            socket->deleteLater();
            m_asking = false;
            Q_EMIT placesChanged(places);
            if (m_askAgain) {
                m_askAgain = false;
                m_debounce.start();
            }
        }
    };
    connect(socket, &QLocalSocket::readyRead, socket, [socket, reply] { *reply += socket->readAll(); });
    connect(socket, &QLocalSocket::disconnected, this, finish);
    connect(socket, &QLocalSocket::errorOccurred, this, [finish](QLocalSocket::LocalSocketError e) {
        if (e != QLocalSocket::PeerClosedError) {
            qInfo("windoesnot-rdp: Hyprland did not say where the windows are (%d)", int(e));
        }
        finish();
    });
    connect(socket, &QLocalSocket::connected, socket, [socket] { socket->write("j/clients"); });
    socket->connectToServer(m_dir + QStringLiteral("/.socket.sock"));
}
