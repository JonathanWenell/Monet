// SPDX-License-Identifier: LGPL-2.0-or-later
#pragma once

#include <processcore/process_attribute.h>
#include <processcore/process_data_provider.h>

#include <QHash>
#include <QTimer>
#include <functional>
#include <utility>

// Each process or application table owns its subscriptions. KDE starts
// external helpers on the first listener and stops them on the last one.
// Keep the column definitions and ordinary process signals intact while
// hidden so persistent indices, sorting and selection survive a pause.
class MonetSubscriptions
{
    QHash<KSysGuard::ProcessAttribute *, std::function<void(bool)>> providers;
    QTimer delay;
    bool paused = false;

public:
    MonetSubscriptions()
    {
        // Give the next page time to subscribe before dropping the old one.
        delay.setSingleShot(true);
        QObject::connect(&delay, &QTimer::timeout, &delay, [this] {
            paused = true;
            for (const auto &subscribe : std::as_const(providers))
                subscribe(false);
        });
    }

    void setActive(bool active)
    {
        if (!active) {
            if (!paused && !delay.isActive())
                delay.start(750);
            return;
        }
        delay.stop();
        if (paused) {
            paused = false;
            for (const auto &subscribe : std::as_const(providers))
                subscribe(true);
        }
    }

    // The model disconnects removed and reordered columns itself.
    void reset() { providers.clear(); }

    template<typename Slot>
    void watch(KSysGuard::ProcessAttribute *attribute, QObject *model, Slot slot)
    {
        if (qobject_cast<KSysGuard::ProcessDataProvider *>(attribute->parent())) {
            providers[attribute] = [=](bool enabled) {
                if (enabled)
                    QObject::connect(attribute, &KSysGuard::ProcessAttribute::dataChanged, model, slot);
                else
                    // Use the same typed disconnect as the model's column removal.
                    // Disconnecting a connection handle holds Qt's sender lock
                    // while ProcessAttribute emits enabledChanged from disconnectNotify.
                    QObject::disconnect(attribute, &KSysGuard::ProcessAttribute::dataChanged, model, nullptr);
            };
            if (paused)
                return;
        }
        QObject::connect(attribute, &KSysGuard::ProcessAttribute::dataChanged, model, slot);
    }
};
