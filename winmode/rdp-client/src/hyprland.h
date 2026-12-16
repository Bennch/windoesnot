// WinDoesNot: where Hyprland has put each window, for Windows.
#pragma once

#include <QList>
#include <QLocalSocket>
#include <QObject>
#include <QPoint>
#include <QSize>
#include <QString>
#include <QTimer>

// Under KWin a script reports where every window is (kwin.cpp). Hyprland
// tells a Wayland client nothing about its place, so its IPC is asked: its
// event socket says when something may have moved, and the window list
// then says where this client's windows are. Windows puts its windows in
// the same places, so a click lands in the window it was meant for, never
// in another one Windows has lying on top of it in the same spot.
class HyprlandPlaces : public QObject
{
    Q_OBJECT
public:
    struct Place {
        QString appId;
        QString title;
        QString tag;
        QString address;
        QString workspace;
        QPoint at;
        QSize size;
        bool visible = true;
        int fullscreen = 0;
    };

    explicit HyprlandPlaces(QObject *parent = nullptr);
    static bool available();
    void start();
    // Something here changed (a window shown, sized, focused).
    void poke();

Q_SIGNALS:
    void placesChanged(const QList<HyprlandPlaces::Place> &places);

private:
    void connectEvents();
    void eventsArrived();
    void ask();

    QString m_dir;
    QLocalSocket m_events;
    QByteArray m_eventBuffer;
    QTimer m_debounce;
    QTimer m_reconnect;
    QTimer m_poll;
    bool m_asking = false;
    bool m_askAgain = false;
};
