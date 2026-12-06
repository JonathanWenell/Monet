// SPDX-License-Identifier: GPL-3.0-or-later
#include "notch.h"
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPlatformSurfaceEvent>
#include <QStandardPaths>
#include <qpa/qplatformnativeinterface.h>
#include <wayland-client-core.h>
#include <cmath>

NotchAccess::NotchAccess(QObject *parent) : QObject(parent)
{
    m_retry.setSingleShot(true);
    m_retry.setInterval(1000);
    connect(&m_retry, &QTimer::timeout, this, &NotchAccess::connectSurface);
    connect(&m_socket, &QLocalSocket::connected, this, [this] {
        m_socket.write(QJsonDocument(QJsonObject{{"version", 1}, {"surface", qint64(m_id)}}).toJson(QJsonDocument::Compact) + '\n');
    });
    connect(&m_socket, &QLocalSocket::readyRead, this, &NotchAccess::receive);
    auto retry = [this] {
        clear();
        if (m_surface && m_surface->isVisible()) {
            m_retry.start(m_retryDelay);
            m_retryDelay = qMin(30000, m_retryDelay * 2);
        }
    };
    connect(&m_socket, &QLocalSocket::disconnected, this, retry);
    connect(&m_socket, &QLocalSocket::errorOccurred, this, retry);
}

void NotchAccess::clear()
{
    m_buffer.clear();
    if (!m_obstruction.isEmpty()) { m_obstruction = {}; Q_EMIT obstructionChanged(); }
}

void NotchAccess::setSurface(QWindow *window)
{
    if (m_surface == window) return;
    if (m_surface) m_surface->removeEventFilter(this);
    m_surface = window;
    m_socket.abort(); m_retry.stop(); clear(); m_retryDelay = 1000;
    if (window) { window->installEventFilter(this); m_retry.start(0); }
    Q_EMIT surfaceChanged();
}

bool NotchAccess::eventFilter(QObject *object, QEvent *event)
{
    if (object == m_surface) {
        if (event->type() == QEvent::PlatformSurface &&
            static_cast<QPlatformSurfaceEvent *>(event)->surfaceEventType() == QPlatformSurfaceEvent::SurfaceAboutToBeDestroyed) {
            m_socket.abort(); m_retry.stop(); clear();
        } else if (event->type() == QEvent::Show || event->type() == QEvent::Expose) {
            if (m_socket.state() == QLocalSocket::UnconnectedState) m_retry.start(0);
        } else if (event->type() == QEvent::Hide) {
            m_socket.abort(); m_retry.stop(); clear();
        }
    }
    return QObject::eventFilter(object, event);
}

void NotchAccess::connectSurface()
{
    if (!m_surface || !m_surface->isVisible() || !QGuiApplication::platformName().startsWith("wayland")
        || m_socket.state() != QLocalSocket::UnconnectedState) return;
    auto native = QGuiApplication::platformNativeInterface();
    auto surface = static_cast<wl_proxy *>(native->nativeResourceForWindow("surface", m_surface));
    if (!surface) { m_retry.start(1000); return; }
    m_id = wl_proxy_get_id(surface);
    auto start = QDBusMessage::createMethodCall("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                               "org.freedesktop.DBus", "StartServiceByName");
    start << QStringLiteral("org.monet.NotchAccess") << uint(0);
    QDBusConnection::sessionBus().asyncCall(start);
    m_socket.connectToServer(QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation) + "/monet-notch/geometry.sock", QIODevice::ReadWrite);
}

void NotchAccess::receive()
{
    m_buffer += m_socket.readAll();
    if (m_buffer.size() > 8192) { m_socket.abort(); return; }
    while (m_buffer.contains('\n')) {
        const auto end = m_buffer.indexOf('\n');
        const auto packet = QJsonDocument::fromJson(m_buffer.first(end)).object();
        m_buffer.remove(0, end + 1);
        if (packet.value("version").toInt() != 1) { m_socket.abort(); return; }
        m_retryDelay = 1000;
        auto rect = [](const QJsonValue &value) {
            const auto o = value.toObject();
            const auto x=o.value("x").toDouble(), y=o.value("y").toDouble();
            const auto w=o.value("width").toDouble(), h=o.value("height").toDouble();
            return std::isfinite(x) && std::isfinite(y) && std::isfinite(w) && std::isfinite(h) && w>0 && h>0
                ? QRectF(x,y,w,h) : QRectF();
        };
        const auto window = rect(packet.value("rect"));
        const auto notch = rect(packet.value("notch"));
        const auto next = window.isEmpty() || notch.isEmpty() ? QRectF() : notch.translated(-window.topLeft());
        if (next != m_obstruction) { m_obstruction = next; Q_EMIT obstructionChanged(); }
    }
}
