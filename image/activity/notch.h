// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QLocalSocket>
#include <QPointer>
#include <QRectF>
#include <QTimer>
#include <QWindow>

// KWin supplies the geometry for this exact Wayland surface. QWindow::x/y
// are not global coordinates on Wayland, particularly after snapping.
class NotchAccess : public QObject {
    Q_OBJECT
    Q_PROPERTY(QWindow *surface READ surface WRITE setSurface NOTIFY surfaceChanged)
    Q_PROPERTY(QRectF obstruction READ obstruction NOTIFY obstructionChanged)
public:
    explicit NotchAccess(QObject *parent = nullptr);
    QWindow *surface() const { return m_surface; }
    void setSurface(QWindow *window);
    QRectF obstruction() const { return m_obstruction; }
Q_SIGNALS:
    void surfaceChanged();
    void obstructionChanged();
protected:
    bool eventFilter(QObject *object, QEvent *event) override;
private:
    void connectSurface();
    void clear();
    void receive();
    QPointer<QWindow> m_surface;
    QLocalSocket m_socket;
    QTimer m_retry;
    QByteArray m_buffer;
    QRectF m_obstruction;
    quint32 m_id = 0;
    int m_retryDelay = 1000;
};
