#include "clipboard.h"

#include <QClipboard>
#include <QGuiApplication>
#include <QTest>
#include <QWindow>

namespace
{
struct Peer {
    CliprdrClientContext context = {};
    int announcements = 0;
    int requests = 0;
    UINT32 lastFormatCount = 0;
    UINT32 lastFormat = 0;
    UINT16 lastResponseFlags = 0;
    QByteArray answer;

    Peer()
    {
        context.handle = this;
        context.ClientCapabilities = [](CliprdrClientContext *, const CLIPRDR_CAPABILITIES *) {
            return UINT(CHANNEL_RC_OK);
        };
        context.ClientFormatList = [](CliprdrClientContext *ctx, const CLIPRDR_FORMAT_LIST *list) {
            auto *self = static_cast<Peer *>(ctx->handle);
            ++self->announcements;
            self->lastFormatCount = list->numFormats;
            self->lastFormat = list->numFormats ? list->formats[0].formatId : 0;
            return UINT(CHANNEL_RC_OK);
        };
        context.ClientFormatListResponse = [](CliprdrClientContext *, const CLIPRDR_FORMAT_LIST_RESPONSE *) {
            return UINT(CHANNEL_RC_OK);
        };
        context.ClientFormatDataRequest = [](CliprdrClientContext *ctx, const CLIPRDR_FORMAT_DATA_REQUEST *request) {
            auto *self = static_cast<Peer *>(ctx->handle);
            ++self->requests;
            self->lastFormat = request->requestedFormatId;
            return UINT(CHANNEL_RC_OK);
        };
        context.ClientFormatDataResponse = [](CliprdrClientContext *ctx, const CLIPRDR_FORMAT_DATA_RESPONSE *response) {
            auto *self = static_cast<Peer *>(ctx->handle);
            self->lastResponseFlags = response->common.msgFlags;
            self->answer = QByteArray(reinterpret_cast<const char *>(response->requestedFormatData),
                                      qsizetype(response->common.dataLen));
            return UINT(CHANNEL_RC_OK);
        };
    }
};
}

class ClipboardTest : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void roundTrip()
    {
        QWindow window;
        window.show();
        window.requestActivate();
        QTRY_COMPARE(QGuiApplication::focusWindow(), &window);

        QGuiApplication::clipboard()->setText("Linux copy");
        Clipboard bridge;
        Peer peer;
        bridge.attach(&peer.context);
        QVERIFY(peer.context.MonitorReady);
        QCOMPARE(peer.context.MonitorReady(&peer.context, nullptr), UINT(CHANNEL_RC_OK));
        QTRY_COMPARE(peer.announcements, 1);
        QCOMPARE(peer.lastFormatCount, UINT32(1));
        QCOMPARE(peer.lastFormat, UINT32(13));

        CLIPRDR_FORMAT_DATA_REQUEST request = {};
        request.requestedFormatId = 13;
        QCOMPARE(peer.context.ServerFormatDataRequest(&peer.context, &request), UINT(CHANNEL_RC_OK));
        QTRY_VERIFY(!peer.answer.isEmpty());
        QCOMPARE(peer.lastResponseFlags, UINT16(CB_RESPONSE_OK));
        QCOMPARE(QString::fromUtf16(reinterpret_cast<const char16_t *>(peer.answer.constData())),
                 QStringLiteral("Linux copy"));

        QGuiApplication::clipboard()->setText("Another Linux copy");
        QTRY_COMPARE(peer.announcements, 2);

        CLIPRDR_FORMAT format = {13, nullptr};
        CLIPRDR_FORMAT_LIST list = {};
        list.numFormats = 1;
        list.formats = &format;
        QCOMPARE(peer.context.ServerFormatList(&peer.context, &list), UINT(CHANNEL_RC_OK));
        QTRY_COMPARE(peer.requests, 1);
        QCOMPARE(peer.lastFormat, UINT32(13));

        const QString windowsText = QStringLiteral("Windows copy");
        QByteArray data(reinterpret_cast<const char *>(windowsText.utf16()), windowsText.size() * 2);
        data.append(2, '\0');
        CLIPRDR_FORMAT_DATA_RESPONSE response = {};
        response.common.msgFlags = CB_RESPONSE_OK;
        response.common.dataLen = UINT32(data.size());
        response.requestedFormatData = reinterpret_cast<const BYTE *>(data.constData());
        QCOMPARE(peer.context.ServerFormatDataResponse(&peer.context, &response), UINT(CHANNEL_RC_OK));
        QTRY_COMPARE(QGuiApplication::clipboard()->text(), windowsText);
        QCOMPARE(peer.announcements, 2);

        // A later focus event must not advertise Windows' own copy back.
        QWindow other;
        other.show();
        other.requestActivate();
        QTRY_COMPARE(QGuiApplication::focusWindow(), &other);
        window.requestActivate();
        QTRY_COMPARE(QGuiApplication::focusWindow(), &window);
        QCoreApplication::processEvents();
        QCOMPARE(peer.announcements, 2);
        bridge.detach(&peer.context);
    }
};

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    ClipboardTest test;
    return QTest::qExec(&test, argc, argv);
}

#include "clipboard-test.moc"
