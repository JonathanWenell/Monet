// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <KConfigGroup>
#include <KSharedConfig>
#include <KLocalizedString>
#include <KFormat>
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMap>
#include <QStandardPaths>
#include <QUrl>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace MonetComputer
{
inline bool explorerLayout()
{
    return KSharedConfig::openConfig()->group(QStringLiteral("Monet")).readEntry("ExplorerLayout", false);
}

enum Group { Ordinary = -1, Folders, Pinned, Drives, Other };

inline bool isLanding(const QUrl &url)
{
    static const QString path = QDir::cleanPath(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation)
                                                 + QStringLiteral("/monet/This PC"));
    return url.isLocalFile() && url.authority().isEmpty() && QDir::cleanPath(url.toLocalFile()) == path;
}

// Only the generated local links have this prefix. Never stat their targets,
// which may be on removable media. Extra files stay accessible under Other.
inline Group group(const QString &path, QUrl *drive = nullptr)
{
    if (drive) drive->clear();
    const int fd = ::open(QFile::encodeName(path).constData(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return Other;
    struct stat status;
    char data[4096];
    const auto length = ::fstat(fd, &status) == 0 && S_ISREG(status.st_mode) ? ::read(fd, data, sizeof(data)) : -1;
    ::close(fd);
    if (length <= 0) return Other;
    const QByteArray header(data, length);
    const auto prefix = QByteArrayLiteral("[Desktop Entry]\nType=Link\nX-Monet-ThisPC=1\nX-Monet-Group=");
    if (drive && header.startsWith(prefix)) {
        for (const auto &line : header.split('\n')) {
            if (line.startsWith("URL=file:///")) *drive = QUrl::fromEncoded(line.mid(4), QUrl::StrictMode);
        }
    }
    if (header.startsWith(QByteArray(prefix + "folders\n"))) return Folders;
    if (header.startsWith(QByteArray(prefix + "pinned\n"))) return Pinned;
    if (header.startsWith(QByteArray(prefix + "drives\n"))) return Drives;
    return Other;
}

using DriveLabels = QMap<QString, QString>;

inline bool plainFolder(const QUrl &url)
{
    return url.isLocalFile() && url.authority().isEmpty() && !url.hasQuery() && !url.hasFragment();
}

// The This PC watcher publishes only the displayed drives. Read its snapshot
// on an explicit Up or menu request without touching any mount or bookmark.
inline DriveLabels driveLabels(const QUrl &url, const QUrl &start)
{
    DriveLabels drives;
    if (!isLanding(start) || !plainFolder(url) || isLanding(url)) return drives;
    const auto runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    if (!QDir::isAbsolutePath(runtime)) return drives;
    const auto index = QFile::encodeName(runtime + QStringLiteral("/monet/this-pc-drives.json"));
    const int fd = ::open(index.constData(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return drives;
    struct stat status;
    QByteArray data;
    if (::fstat(fd, &status) == 0 && S_ISREG(status.st_mode) && status.st_uid == ::getuid()
        && status.st_size > 0 && status.st_size <= 256 * 1024) {
        data.resize(status.st_size);
        if (::read(fd, data.data(), data.size()) != data.size()) data.clear();
    }
    ::close(fd);
    const auto snapshot = QJsonDocument::fromJson(data).object();
    if (snapshot.value("page").toString() != QDir::cleanPath(start.toLocalFile())) return drives;
    const auto entries = snapshot.value("drives").toObject();
    for (auto it = entries.constBegin(); it != entries.constEnd(); ++it) {
        const auto path = it.key();
        const auto label = it.value().toString();
        if (path.startsWith('/') && !path.contains(QChar::Null) && QDir::cleanPath(path) == path
            && !label.isEmpty() && !label.contains('/')) {
            drives.insert(path, label);
        }
    }
    return drives;
}

inline DriveLabels drives()
{
    const auto landing = QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation)
                                             + QStringLiteral("/monet/This PC"));
    auto result = driveLabels(QUrl::fromLocalFile(QDir::homePath()), landing);
    if (!result.contains(QStringLiteral("/"))) result.insert(QStringLiteral("/"), i18nd("monet", "System drive"));
    return result;
}

inline QUrl capacityUrl(const QUrl &url)
{
    if (plainFolder(url) && (url.path() == QStringLiteral("/") || url.path() == QStringLiteral("/usr")
        || url.path().startsWith(QStringLiteral("/usr/"))) && QFile::exists(QStringLiteral("/run/ostree-booted")))
        return QUrl::fromLocalFile(QStringLiteral("/var"));
    return url;
}

inline QString capacity(quint64 bytes)
{
    const int precision = bytes >= 1000000000ULL ? 1 : 0;
    return KFormat().formatByteSize(bytes, precision, KFormat::MetricBinaryDialect);
}

inline bool systemRoot(const QUrl &url, const QUrl &start)
{
    return isLanding(start) && plainFolder(url) && url.toLocalFile() == QStringLiteral("/");
}

inline bool upToLanding(const QUrl &url, const QUrl &start)
{
    if (!isLanding(start) || !plainFolder(url) || isLanding(url)) return false;
    const auto path = QDir::cleanPath(url.toLocalFile());
    return path == QDir::homePath() || path == QStringLiteral("/") || driveLabels(url, start).contains(path);
}

// A Place can shorten the breadcrumb to just its own label. Keep real
// parents until the nearest drive or Home, then go straight to This PC.
inline QList<QUrl> parents(const QUrl &url, const QUrl &start, const DriveLabels &drives)
{
    QList<QUrl> result;
    if (!plainFolder(url) || isLanding(url)) return result;
    auto path = QDir::cleanPath(url.toLocalFile());
    while (path.startsWith('/')) {
        if (isLanding(start) && (path == QDir::homePath() || path == QStringLiteral("/") || drives.contains(path))) {
            result.append(start);
            break;
        }
        if (path == QStringLiteral("/")) break;
        path.truncate(qMax<qsizetype>(1, path.lastIndexOf('/')));
        result.append(QUrl::fromLocalFile(path));
        if (isLanding(result.last())) break;
    }
    return result;
}

inline QList<QUrl> parents(const QUrl &url, const QUrl &start)
{
    return parents(url, start, driveLabels(url, start));
}

inline QString title(int group)
{
    if (group == Folders) return i18nd("monet", "Folders");
    if (group == Pinned) return i18nd("monet", "Pinned");
    if (group == Drives) return i18nd("monet", "Devices and drives");
    return i18nd("monet", "Other");
}
}
