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
#include <linux/mount.h>
#include <sys/syscall.h>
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
using MountId = QPair<quint64, quint64>; // mountinfo ID and optional unique kernel ID
inline Group group(const QString &path, QUrl *drive = nullptr, MountId *mountId = nullptr)
{
    if (drive) drive->clear();
    if (mountId) *mountId = {};
    const int fd = ::open(QFile::encodeName(path).constData(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return Other;
    struct stat status;
    char data[4096];
    const auto length = ::fstat(fd, &status) == 0 && S_ISREG(status.st_mode) ? ::read(fd, data, sizeof(data)) : -1;
    ::close(fd);
    if (length <= 0) return Other;
    const QByteArray header(data, length);
    const auto prefix = QByteArrayLiteral("[Desktop Entry]\nType=Link\nX-Monet-ThisPC=1\nX-Monet-Group=");
    if ((drive || mountId) && header.startsWith(prefix)) {
        for (const auto &line : header.split('\n')) {
            if (drive && line.startsWith("URL=file:///")) *drive = QUrl::fromEncoded(line.mid(4), QUrl::StrictMode);
            if (mountId && line.startsWith("X-Monet-MountId=")) mountId->first = line.mid(line.indexOf('=') + 1).toULongLong();
            if (mountId && line.startsWith("X-Monet-UniqueId=")) mountId->second = line.mid(line.indexOf('=') + 1).toULongLong();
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

// Never stat the target. An unmounted directory can still exist and report
// the capacity of its parent filesystem. Check the kernel's mount table
// before and after the asynchronous job, including overmounts at the same path.
inline bool mounted(const QUrl &url, MountId expected)
{
    if (!plainFolder(url)) return false;
    if (url.path() == QLatin1String("/")) return true;
    if (!expected.first) return false;
    // The kernel can recycle /proc/self/mountinfo IDs immediately after
    // unmount. Query only the mount record, never the underlying device.
    if (expected.second) {
        struct mnt_id_req request{};
        request.size = MNT_ID_REQ_SIZE_VER0;
        request.mnt_id = expected.second;
        request.param = STATMOUNT_MNT_BASIC;
        struct statmount info{};
        if (::syscall(SYS_statmount, &request, &info, sizeof(info), 0) != 0
            || !(info.mask & STATMOUNT_MNT_BASIC) || info.mnt_id_old != expected.first) return false;
    }
    QFile table(QStringLiteral("/proc/self/mountinfo"));
    if (!table.open(QIODevice::ReadOnly)) return false;
    auto path = QFile::encodeName(url.toLocalFile());
    path.replace("\\", "\\134").replace(" ", "\\040").replace("\t", "\\011").replace("\n", "\\012");
    quint64 found = 0;
    constexpr int limit = 4 * 1024 * 1024;
    const auto data = table.read(limit);
    if (data.size() >= limit) return false;
    for (const auto &line : data.split('\n')) {
        const auto parts = line.split(' ');
        if (parts.size() > 5 && parts.at(4) == path) found = parts.first().toULongLong();
    }
    return found == expected.first;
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
