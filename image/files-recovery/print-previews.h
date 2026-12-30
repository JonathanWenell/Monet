// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <KFileItem>
#include <QStringList>

namespace MonetPrint {

// KDE's office previewer also claims model/3mf and takes precedence over
// standard thumbnailers. Limit the exception to the affected local files.
inline bool project(const KFileItem &item)
{
    return item.isLocalFile() && item.name().endsWith(QLatin1String(".3mf"), Qt::CaseInsensitive);
}

inline QStringList plugins(const KFileItem &item, QStringList enabled)
{
    if (enabled.contains(QStringLiteral("monet-print")) && project(item)) {
        enabled.removeAll(QStringLiteral("opendocumentthumbnail"));
    }
    return enabled;
}

// KIO chooses plugins per job. Let the existing completion handler start
// the second batch, so Stop, cancellation and tab changes cover both.
inline KFileItemList takeBatch(KFileItemList &pending, QStringList &enabled)
{
    KFileItemList items;
    items.swap(pending);
    if (items.isEmpty() || !enabled.contains(QStringLiteral("monet-print"))
        || !enabled.contains(QStringLiteral("opendocumentthumbnail"))) {
        return items;
    }
    // Keep an ordinary folder in its original list without copying it.
    const bool prints = project(items.constFirst());
    enabled = plugins(items.constFirst(), enabled);
    for (qsizetype i = 1; i < items.size(); ++i) {
        if (project(items.at(i)) != prints) {
            KFileItemList batch;
            batch.reserve(items.size());
            for (qsizetype j = 0; j < items.size(); ++j) {
                const auto &item = items.at(j);
                (j < i || project(item) == prints ? batch : pending).append(item);
            }
            return batch;
        }
    }
    return items;
}
}
