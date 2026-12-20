// SPDX-License-Identifier: GPL-3.0-or-later
#include "experience.h"
#include <QProcess>
#include <QStandardPaths>

void DolphinMainWindow::setupMonetParents()
{
    auto *up = actionCollection()->action(KStandardAction::name(KStandardAction::Up));
    auto *button = qobject_cast<QToolButton *>(toolBar()->widgetForAction(up));
    if (!button) return; // A custom toolbar can omit Up.
    auto *menu = new QMenu(button);
    auto update = [this, button, menu] {
        const auto url = m_activeViewContainer ? m_activeViewContainer->url() : QUrl();
        // Keep the address bar in place when Up becomes disabled at This PC.
        const bool local = MonetComputer::plainFolder(url);
        if (local == (button->menu() == menu)) return;
        button->setMenu(local ? menu : nullptr);
        button->setPopupMode(local ? QToolButton::MenuButtonPopup : QToolButton::DelayedPopup);
    };
    connect(this, &DolphinMainWindow::urlChanged, button, update);
    update();
    connect(menu, &QMenu::aboutToShow, this, [this, menu] {
        menu->clear();
        if (!m_activeViewContainer) return;
        const auto current = m_activeViewContainer->url();
        const auto start = Dolphin::homeUrl();
        const auto drives = MonetComputer::driveLabels(current, start);
        const auto urls = MonetComputer::parents(current, start, drives);
        for (const auto &url : urls) {
            QString label = url.fileName();
            QString icon = QStringLiteral("folder");
            if (MonetComputer::isLanding(url)) {
                label = i18nd("monet", "This PC");
                icon = QStringLiteral("computer");
            } else if (url.toLocalFile() == QDir::homePath()) {
                label = i18nd("monet", "Home");
                icon = QStringLiteral("user-home");
            } else if (drives.contains(url.toLocalFile()) || url.path() == QStringLiteral("/")) {
                label = drives.value(url.toLocalFile(), i18nd("monet", "System drive"));
                icon = QStringLiteral("drive-harddisk");
            }
            auto *action = menu->addAction(QIcon::fromTheme(icon), label.replace('&', QStringLiteral("&&")));
            connect(action, &QAction::triggered, this, [this, url] { changeUrl(url); });
        }
    });
}

void DolphinMainWindow::setupMonetFiles()
{
    // The toolbar pins the open folder even when files are selected. Use
    // Dolphin's live Places model, including its hidden and renamed entries.
    auto *places = DolphinPlacesModelSingleton::instance().placesModel();
    auto *pin = actionCollection()->addAction(QStringLiteral("monet_pin_folder"));
    pin->setText(i18nc("@action:inmenu Add current folder to places", "Add to Places"));
    pin->setIcon(QIcon::fromTheme(QStringLiteral("bookmark-new")));
    pin->setEnabled(false);
    auto existing = [places](const QUrl &url) {
        const auto index = places->closestItem(url);
        return index.isValid() && places->url(index).matches(url, QUrl::StripTrailingSlash) ? index : QModelIndex();
    };
    auto refreshPin = [this, pin, places, existing] {
        const QUrl url = m_activeViewContainer ? m_activeViewContainer->url() : QUrl();
        const auto index = existing(url);
        const bool pinned = index.isValid() && !places->isHidden(index);
        pin->setEnabled(!pinned && url.isLocalFile() && url.authority().isEmpty()
                        && !MonetComputer::isLanding(url) && !url.adjusted(QUrl::StripTrailingSlash).fileName().isEmpty());
    };
    connect(this, &DolphinMainWindow::urlChanged, pin, refreshPin);
    connect(places, &QAbstractItemModel::rowsInserted, pin, refreshPin);
    connect(places, &QAbstractItemModel::rowsRemoved, pin, refreshPin);
    connect(places, &QAbstractItemModel::modelReset, pin, refreshPin);
    connect(places, &QAbstractItemModel::dataChanged, pin, refreshPin);
    connect(pin, &QAction::triggered, this, [this, pin, places, existing, refreshPin] {
        refreshPin();
        if (!pin->isEnabled()) return;
        const auto url = m_activeViewContainer->url();
        const auto index = existing(url);
        if (index.isValid()) {
            places->setPlaceHidden(index, false);
        } else {
            places->addPlace(url.adjusted(QUrl::StripTrailingSlash).fileName(), url, QStringLiteral("folder"));
        }
    });

    auto preview = [this] {
        if (!m_activeViewContainer) return;
        const auto state = m_activeViewContainer->view()->monetViewState();
        const auto selected = state.value(QStringLiteral("selected")).toArray();
        const auto path = selected.isEmpty() ? state.value(QStringLiteral("current")).toString() : selected.first().toString();
        const auto helper = QStandardPaths::findExecutable(QStringLiteral("monet-files"));
        if (!path.isEmpty() && !helper.isEmpty()) {
            // KIO carries the user's Wayland activation token to the preview.
            auto job = new KIO::CommandLauncherJob(helper, {QStringLiteral("preview"), path}, this);
            KJobWidgets::setWindow(job, this);
            job->start();
        }
    };
    // One filter suffices when several main windows share a process. Use the
    // active main window rather than a captured first window that may close.
    static bool installed = false;
    if (!installed) {
        installed = true;
        new MonetFilesExperience(qApp, [] {
            if (auto window = qobject_cast<DolphinMainWindow *>(QApplication::activeWindow())) {
                if (auto action = window->actionCollection()->action(QStringLiteral("monet_preview"))) action->trigger();
            }
        });
    }
    auto action = actionCollection()->addAction(QStringLiteral("monet_preview"));
    action->setText(i18nd("monet", "Quick preview"));
    action->setIcon(QIcon::fromTheme(QStringLiteral("document-preview")));
    connect(action, &QAction::triggered, this, preview);
    auto transfers = actionCollection()->addAction(QStringLiteral("monet_transfers"));
    transfers->setText(i18nd("monet", "Transfers"));
    transfers->setIcon(QIcon::fromTheme(QStringLiteral("folder-download")));
    connect(transfers, &QAction::triggered, this, [] {
        const auto helper = QStandardPaths::findExecutable(QStringLiteral("monet-files"));
        if (!helper.isEmpty()) QProcess::startDetached(helper, {QStringLiteral("transfers")});
    });
}
