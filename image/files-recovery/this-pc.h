// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <KLocalizedString>
#include <QDir>
#include <QFile>
#include <QStandardPaths>
#include <QUrl>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace MonetComputer
{
enum Group { Ordinary = -1, Folders, Drives, Other };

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
    if (header.startsWith(QByteArray(prefix + "folders\n"))) return Folders;
    if (header.startsWith(QByteArray(prefix + "drives\n"))) {
        if (drive) {
            for (const auto &line : header.split('\n')) {
                if (line.startsWith("URL=file:///")) *drive = QUrl::fromEncoded(line.mid(4), QUrl::StrictMode);
            }
        }
        return Drives;
    }
    return Other;
}

inline QString title(int group)
{
    if (group == Folders) return i18nd("monet", "Folders");
    if (group == Drives) return i18nd("monet", "Devices and drives");
    return i18nd("monet", "Other");
}
}
