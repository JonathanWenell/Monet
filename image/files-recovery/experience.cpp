// SPDX-License-Identifier: GPL-3.0-or-later
#include "experience.h"
#include <QProcess>
#include <QStandardPaths>

#include <QDialog>
#include <QLineEdit>
#include <QListWidget>
#include <QShortcut>
#include <QVBoxLayout>

void DolphinMainWindow::setupMonetNavigation(QToolBar *bar)
{
    // KXMLGUI can save the previous default verbatim. Migrate only that
    // exact sequence, leaving personalized toolbars (even reordered ones) alone.
    QStringList names;
    for (auto *action : bar->actions()) {
        if (!action->isSeparator()) names.append(action->objectName());
    }
    if (names.join(' ') == QStringLiteral("create_dir monet_pin_folder show_folders_panel toggle_filter edit_cut edit_copy edit_paste renamefile view_settings show_information_panel split_view split_stash")) {
        bar->clear();
        for (const auto &name : QStringLiteral("monet_jump | show_folders_panel toggle_filter monet_pin_folder | create_dir monet_space | view_settings split_view").split(' ')) {
            if (name == QStringLiteral("|")) bar->addSeparator();
            else if (auto *action = actionCollection()->action(name)) bar->addAction(action);
        }
    }
    bar->setStyleSheet(QStringLiteral(
        "QToolBar#monetFileActions { spacing: 3px; padding: 3px 6px; border: 0; }"
        "QToolBar#monetFileActions QToolButton { color: palette(window-text); border: 0; border-radius: 6px; padding: 5px 7px; }"
        "QToolBar#monetFileActions QToolButton:hover { background: palette(midlight); }"
        "QToolBar#monetFileActions QToolButton:checked, QToolBar#monetFileActions QToolButton:focus { background: palette(highlight); color: palette(highlighted-text); }"));
}

static void monetJump(DolphinMainWindow *window, const QUrl &current, KFilePlacesModel *places)
{
    auto *popup = new QDialog(window, Qt::Popup);
    popup->setAttribute(Qt::WA_DeleteOnClose);
    popup->setWindowTitle(i18nd("monet", "Go to"));
    auto *layout = new QVBoxLayout(popup);
    layout->setContentsMargins(12, 12, 12, 12);
    auto *filter = new QLineEdit(popup);
    filter->setClearButtonEnabled(true);
    filter->setPlaceholderText(i18nd("monet", "Find a folder, place or drive"));
    filter->setAccessibleName(filter->placeholderText());
    layout->addWidget(filter);
    auto *list = new QListWidget(popup);
    list->setFrameShape(QFrame::NoFrame);
    list->setIconSize(QSize(24, 24));
    list->setTextElideMode(Qt::ElideMiddle);
    list->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    list->setStyleSheet(QStringLiteral("QListWidget::item { padding: 9px; border-radius: 6px; }"
                                       "QListWidget::item:selected { background: palette(highlight); color: palette(highlighted-text); }"
                                       "QListWidget::item:hover:!selected { background: palette(midlight); }"));
    layout->addWidget(list);
    QSet<QUrl> seen;
    auto add = [list, &seen](QString title, QIcon icon, QUrl url) {
        url = url.adjusted(QUrl::StripTrailingSlash);
        if (!url.isValid() || url.isEmpty() || seen.contains(url)) return;
        seen.insert(url);
        const auto path = url.toDisplayString(QUrl::PreferLocalFile);
        auto *row = new QListWidgetItem(icon, MonetComputer::isLanding(url) ? title : title + QStringLiteral("     ·     ") + path, list);
        row->setData(Qt::UserRole, url);
        row->setToolTip(path.toHtmlEscaped());
    };
    add(i18nd("monet", "Home"), QIcon::fromTheme(QStringLiteral("user-home")), QUrl::fromLocalFile(QDir::homePath()));
    add(i18nd("monet", "Downloads"), QIcon::fromTheme(QStringLiteral("folder-download")),
        QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::DownloadLocation)));
    const auto drives = MonetComputer::drives();
    for (auto it = drives.cbegin(); it != drives.cend(); ++it)
        add(it.value(), QIcon::fromTheme(QStringLiteral("drive-harddisk")), QUrl::fromLocalFile(it.key()));
    for (int i = 0; i < places->rowCount(); ++i) {
        const auto index = places->index(i, 0);
        if (!places->isHidden(index) && !places->setupNeeded(index))
            add(places->text(index), places->icon(index), places->url(index));
    }
    for (const auto &url : MonetComputer::parents(current, Dolphin::homeUrl(), drives))
        add(url.fileName(), QIcon::fromTheme(QStringLiteral("folder")), url);
    auto choose = [popup, window](QListWidgetItem *row) {
        if (!popup->isVisible() || !row || row->isHidden()) return;
        const auto url = row->data(Qt::UserRole).toUrl();
        popup->close();
        window->changeUrl(url);
    };
    QObject::connect(list, &QListWidget::itemClicked, popup, choose);
    QObject::connect(list, &QListWidget::itemActivated, popup, choose);
    QObject::connect(filter, &QLineEdit::returnPressed, popup, [list, choose] { choose(list->currentItem()); });
    QObject::connect(filter, &QLineEdit::textChanged, list, [list](const QString &text) {
        int first = -1;
        for (int i = 0; i < list->count(); ++i) {
            auto *row = list->item(i);
            row->setHidden(!row->text().contains(text.trimmed(), Qt::CaseInsensitive));
            if (first < 0 && !row->isHidden()) first = i;
        }
        list->setCurrentRow(first);
    });
    list->setCurrentRow(0);
    for (auto key : {Qt::Key_Up, Qt::Key_Down}) {
        auto *shortcut = new QShortcut(QKeySequence(key), filter);
        shortcut->setContext(Qt::WidgetShortcut);
        QObject::connect(shortcut, &QShortcut::activated, list, [list, key] {
            const int step = key == Qt::Key_Up ? -1 : 1;
            for (int i = list->currentRow() + step; i >= 0 && i < list->count(); i += step) {
                if (!list->item(i)->isHidden()) { list->setCurrentRow(i); break; }
            }
        });
    }
    popup->resize(qMin(window->width() - 24, 560), qMin(window->height() - 72, 460));
    popup->move(window->mapToGlobal(QPoint((window->width() - popup->width()) / 2, 48)));
    popup->show();
    filter->setFocus();
}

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
    auto *jump = actionCollection()->addAction(QStringLiteral("monet_jump"));
    jump->setText(i18nd("monet", "Go to…"));
    jump->setIcon(QIcon::fromTheme(QStringLiteral("go-jump")));
    actionCollection()->setDefaultShortcut(jump, QKeySequence(Qt::CTRL | Qt::Key_J));
    connect(jump, &QAction::triggered, this, [this, places] {
        if (m_activeViewContainer) monetJump(this, m_activeViewContainer->url(), places);
    });
    auto *space = actionCollection()->addAction(QStringLiteral("monet_space"));
    space->setText(i18nd("monet", "Disk Usage"));
    space->setIcon(QIcon::fromTheme(QStringLiteral("filelight")));
    connect(space, &QAction::triggered, this, [this] {
        const auto helper = QStandardPaths::findExecutable(QStringLiteral("monet-files"));
        if (!m_activeViewContainer || helper.isEmpty()) return;
        const auto url = m_activeViewContainer->url();
        QStringList args{QStringLiteral("usage")};
        if (MonetComputer::plainFolder(url) && !MonetComputer::isLanding(url)) args << url.toLocalFile();
        auto *job = new KIO::CommandLauncherJob(helper, args, this);
        KJobWidgets::setWindow(job, this);
        job->start();
    });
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
