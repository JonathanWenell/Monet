// SPDX-License-Identifier: GPL-3.0-or-later
#include "experience.h"
#include "explorer.h"
#include <QProcess>
#include <QStandardPaths>

#include <QDialog>
#include <QActionGroup>
#include <QDockWidget>
#include <QLineEdit>
#include <QListWidget>
#include <QPointer>
#include <QShortcut>
#include <QVBoxLayout>
#include <QWidgetAction>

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
        for (const auto &name : QStringLiteral("monet_jump | show_folders_panel toggle_filter monet_pin_folder | create_dir monet_space | view_settings split_view monet_layout").split(' ')) {
            if (name == QStringLiteral("|")) bar->addSeparator();
            else if (auto *action = actionCollection()->action(name)) bar->addAction(action);
        }
    }
    if (names.join(' ') == QStringLiteral("monet_jump show_folders_panel toggle_filter monet_pin_folder create_dir monet_space view_settings split_view"))
        bar->addAction(actionCollection()->action(QStringLiteral("monet_layout")));
    bar->setStyleSheet(QStringLiteral(
        "QToolBar#monetFileActions { spacing: 3px; padding: 3px 6px; border: 0; }"
        "QToolBar#monetFileActions QToolButton { color: palette(window-text); border: 0; border-radius: 6px; padding: 5px 7px; }"
        "QToolBar#monetFileActions QToolButton:hover { background: palette(midlight); }"
        "QToolBar#monetFileActions QToolButton:checked, QToolBar#monetFileActions QToolButton:focus { background: palette(highlight); color: palette(highlighted-text); }"));
}

void DolphinMainWindow::setupMonetLayout()
{
    auto *actions = actionCollection();
    auto *layout = qobject_cast<KActionMenu *>(actions->action(QStringLiteral("monet_layout")));
    auto *navigation = toolBar();
    QToolBar *files = findChild<KToolBar *>(QStringLiteral("monetFileActions"));
    const bool custom = !files;
    if (custom) {
        // Profiles without a Files row get a temporary one in Explorer.
        // Leave the user's KXMLGUI definition untouched.
        files = new QToolBar(i18nd("monet", "Files"), this);
        files->setObjectName(QStringLiteral("monetFileActions"));
        files->setMovable(false);
        files->setToolButtonStyle(Qt::ToolButtonTextBesideIcon);
        setupMonetNavigation(files);
        files->hide();
    }
    const auto normalStyle = files->styleSheet();
    const auto navigationStyle = navigation->styleSheet();
    const auto navigationIconSize = navigation->iconSize();
    const auto normalIconSize = files->iconSize();
    auto *strip = new MonetExplorer::TabStrip(this, m_tabWidget, navigation);
    auto *tree = findChild<QDockWidget *>(QStringLiteral("foldersDock"));
    auto *places = findChild<QDockWidget *>(QStringLiteral("placesDock"));
    auto *pane = new MonetExplorer::NavigationPane(this, places, tree);
    auto *shortcuts = new MonetExplorer::Shortcuts(m_placesPanel);
    const auto placesStyle = m_placesPanel->styleSheet();
    const auto placesScroll = m_placesPanel->horizontalScrollBarPolicy();
    auto *styles = new QActionGroup(layout);
    auto choice = [styles, layout](const QString &name, const QString &icon) {
        auto *action = styles->addAction(QIcon::fromTheme(icon), name);
        action->setCheckable(true);
        layout->addAction(action);
        return action;
    };
    auto *monet = choice(i18nd("monet", "Monet"), QStringLiteral("folder"));
    auto *explorer = choice(QStringLiteral("Windows Explorer"), QStringLiteral("view-list-details"));

    // Keep Dolphin's own actions, shortcuts, selection tracking and KIO confirmation
    // dialogs. Switching layouts must not edit a user's KXMLGUI toolbar definition.
    QList<QPointer<QAction>> original;
    for (auto *action : files->actions()) original.append(action);
    QList<std::pair<QPointer<QToolButton>, Qt::ToolButtonStyle>> navigationStyles;
    for (const auto &name : {QStringLiteral("go_back"), QStringLiteral("go_forward"), QStringLiteral("go_up"), QStringLiteral("go_home"), QStringLiteral("view_settings")}) {
        auto *action = actions->action(name);
        if (!action || !navigation->actions().contains(action)) continue;
        if (auto *button = qobject_cast<QToolButton *>(navigation->widgetForAction(action)))
            navigationStyles.append({button, button->toolButtonStyle()});
    }
    auto *viewMenu = new KActionMenu(QIcon::fromTheme(QStringLiteral("view-list-details")), i18ndc("kxmlgui6", "@title:menu", "&View"), this);
    viewMenu->setPopupMode(QToolButton::InstantPopup);
    for (const auto &name : QStringLiteral("icons details compact | additional_info group_by show_preview show_hidden_files").split(' ')) {
        if (name == QStringLiteral("|")) viewMenu->addSeparator();
        else if (auto *action = actions->action(name)) viewMenu->addAction(action);
    }
    auto *newMenu = m_newFileMenu;
    auto separator = [files] {
        auto *action = new QAction(files);
        action->setSeparator(true);
        return action;
    };
    auto *beforeEdit = separator();
    auto *afterEdit = separator();
    auto *space = new QWidget(files);
    space->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
    auto *spacer = new QWidgetAction(files);
    spacer->setDefaultWidget(space);
    auto *more = new KActionMenu(QIcon::fromTheme(QStringLiteral("view-more-symbolic")), i18nd("monet", "More"), this);
    more->setPriority(QAction::LowPriority);
    more->setPopupMode(QToolButton::InstantPopup);
    auto *overflowEnd = more->menu()->addSeparator();
    const QList<QAction *> secondary{actions->action(QStringLiteral("show_information_panel")),
                                    actions->action(QStringLiteral("renamefile")),
                                    actions->action(QStringLiteral("movetotrash"))};
    for (const auto &name : QStringLiteral("go_home monet_jump monet_pin_folder toggle_filter monet_space monet_transfers monet_preview split_view show_places_panel properties").split(' ')) {
        if (auto *action = actions->action(name)) more->addAction(action);
    }
    auto *reload = actions->action(KStandardAction::name(KStandardAction::Redisplay));
    const bool addReload = reload && !navigation->actions().contains(reload);
    QHash<QAction *, QIcon> previousIcons;
    for (const auto &name : QStringLiteral("go_back go_forward go_up go_home edit_cut edit_copy edit_paste renamefile movetotrash sort show_folders_panel show_information_panel monet_layout").split(' ')) {
        if (auto *action = actions->action(name)) previousIcons.insert(action, action->icon());
    }
    if (reload) previousIcons.insert(reload, reload->icon());
    previousIcons.insert(newMenu, newMenu->icon());
    auto *search = new MonetExplorer::SearchField(navigation);
    search->setObjectName(QStringLiteral("monetExplorerSearch"));
    search->setClearButtonEnabled(true);
    search->setStyleSheet(QStringLiteral(
        "QLineEdit#monetExplorerSearch { background: palette(base); border: 1px solid palette(midlight);"
        "border-radius: 5px; padding: 0 8px; }"
        "QLineEdit#monetExplorerSearch:focus { border-bottom: 2px solid palette(highlight); }"));
    search->setSizePolicy(QSizePolicy::MinimumExpanding, QSizePolicy::Fixed);
    auto *find = actions->action(QStringLiteral("toggle_search"));
    const int position = navigation->actions().indexOf(find);
    const QPointer<QAction> next = navigation->actions().value(position + 1);
    auto *glass = search->addAction(QIcon::fromTheme(QStringLiteral("edit-find")), QLineEdit::LeadingPosition);
    glass->setToolTip(find->toolTip());
    connect(glass, &QAction::triggered, find, &QAction::trigger);
    auto *escape = new QShortcut(QKeySequence(Qt::Key_Escape), search);
    escape->setContext(Qt::WidgetShortcut);
    connect(escape, &QShortcut::activated, search, [this, search] {
        search->clear();
        if (m_activeViewContainer) m_activeViewContainer->view()->setFocus();
    });
    auto *field = navigation->insertWidget(position >= 0 ? find : nullptr, search);
    field->setVisible(false);
    auto *usage = actions->action(QStringLiteral("monet_space"));
    auto updateSearch = [this, field, search, explorer, navigation, position, find, next, files, usage, newMenu, more, pane] {
        const auto url = m_activeViewContainer ? m_activeViewContainer->url() : QUrl();
        if (explorer->isChecked() && files->actions().contains(newMenu)) {
            const bool landing = MonetComputer::isLanding(url);
            if (landing != files->actions().contains(usage)) {
                if (landing) {
                    more->menu()->removeAction(usage);
                    files->insertAction(newMenu, usage);
                } else {
                    files->removeAction(usage);
                    more->addAction(usage);
                }
                pane->onWidthChanged(width());
            }
        }
        const bool available = explorer->isChecked() && MonetComputer::plainFolder(url) && !MonetComputer::isLanding(url);
        if (position >= 0 && available != field->isVisible()) {
            if (available) navigation->removeAction(find);
            else navigation->insertAction(next, find);
        }
        field->setVisible(available);
        search->clear();
        if (!available) return;
        const auto name = url.adjusted(QUrl::StripTrailingSlash).fileName();
        const auto location = url.adjusted(QUrl::StripTrailingSlash).toLocalFile() == QDir::homePath()
            ? i18nd("monet", "Home") : (name.isEmpty() ? url.path() : name);
        const QString label = i18nd("monet", "Search") + QLatin1Char(' ') + location;
        search->setProperty("monetFolderLabel", label);
        search->setPlaceholderText(search->fontMetrics().horizontalAdvance(label) + 56 > search->width() ? i18nd("monet", "Search") : label);
        search->setAccessibleName(label);
    };
    connect(this, &DolphinMainWindow::urlChanged, search, updateSearch);
    connect(search, &QLineEdit::returnPressed, this, [this, search] {
        const auto term = search->text().trimmed();
        if (!m_activeViewContainer || term.isEmpty()) return;
        const auto url = m_activeViewContainer->url();
        if (!MonetComputer::plainFolder(url) || MonetComputer::isLanding(url)) return;
        Search::DolphinQuery query(url, url);
        query.setSearchLocations(Search::SearchLocations::FromHere);
        query.setSearchThrough(Search::SearchThrough::FileNames);
        query.setSearchTerm(term);
        changeUrl(query.toUrl());
    });

    auto *sort = actions->action(QStringLiteral("sort"));
    pane->onWidthChanged = [=](int width) {
        search->follow(navigation->findChild<KUrlNavigator *>());
        search->setFixedWidth(qBound(116, qMin(width / 4, width - 484), 360));
        const auto labelText = search->property("monetFolderLabel").toString();
        search->setPlaceholderText(search->fontMetrics().horizontalAdvance(labelText) + 56 > search->width() ? i18nd("monet", "Search") : labelText);
        const auto textWidth = [files](QAction *action) {
            auto *button = qobject_cast<QToolButton *>(files->widgetForAction(action));
            return button ? button->fontMetrics().horizontalAdvance(button->text()) + 8 : 0;
        };
        auto *copy = files->widgetForAction(actions->action(QStringLiteral("edit_copy")));
        if (auto *scan = qobject_cast<QToolButton *>(files->widgetForAction(usage))) {
            scan->setToolButtonStyle(Qt::ToolButtonTextBesideIcon);
            width -= scan->sizeHint().width() + 4;
        }
        const auto fit = MonetExplorer::commands(width, copy ? copy->sizeHint().width() : 36,
            textWidth(newMenu), textWidth(sort) + textWidth(viewMenu), textWidth(layout));
        // Move the original actions, preserving their shortcuts, enabled state
        // and KIO confirmation. Restore in reverse order to keep insertion anchors.
        for (int i = secondary.size() - 1; i >= 0; --i) {
            auto *action = secondary.at(i);
            if (!action || (i < fit.overflow) == more->menu()->actions().contains(action)) continue;
            if (i < fit.overflow) {
                files->removeAction(action);
                more->menu()->insertAction(overflowEnd, action);
            } else {
                more->menu()->removeAction(action);
                files->insertAction(i == 0 ? layout : (i == 1 ? secondary.last() : afterEdit), action);
            }
        }
        for (auto *action : files->actions()) {
            auto *button = qobject_cast<QToolButton *>(files->widgetForAction(action));
            if (!button) continue;
            const bool label = action == usage || (action == newMenu && fit.showNew) || (action == layout && fit.showLayout)
                || ((action == viewMenu || action == sort) && fit.showView);
            button->setToolButtonStyle(label ? Qt::ToolButtonTextBesideIcon : Qt::ToolButtonIconOnly);
        }
    };
    auto apply = [=, this](bool initial) {
        const bool enabled = MonetComputer::explorerLayout();
        if (!initial && enabled == property("monetExplorerLayout").toBool()) return;
        setProperty("monetExplorerLayout", enabled);
        (enabled ? explorer : monet)->setChecked(true);
        if (initial && !enabled) return;
        m_tabWidget->setTabBarAutoHide(!enabled && !GeneralSettings::alwaysShowTabBar());
        strip->setExplorer(enabled);
        shortcuts->setExplorer(enabled);
        m_placesPanel->setHorizontalScrollBarPolicy(enabled ? Qt::ScrollBarAlwaysOff : placesScroll);
        m_placesPanel->setStyleSheet(enabled ? QStringLiteral(
            "QScrollBar:vertical { width: 7px; background: transparent; margin: 3px 1px; }"
            "QScrollBar::handle:vertical { background: palette(mid); border-radius: 2px; min-height: 28px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }") : placesStyle);
        for (auto it = previousIcons.cbegin(); it != previousIcons.cend(); ++it) {
            auto name = it.key()->objectName();
            if (name == QStringLiteral("go_home")) name = QStringLiteral("pc");
            if (it.key() == reload) name = QStringLiteral("refresh");
            if (it.key() == newMenu) name = QStringLiteral("new");
            auto icon = enabled ? MonetExplorer::symbol(name, palette()) : QIcon();
            it.key()->setIcon(icon.isNull() ? it.value() : icon);
        }
        more->setIcon(MonetExplorer::symbol(QStringLiteral("more"), palette()));
        viewMenu->setIcon(MonetExplorer::symbol(QStringLiteral("view"), palette()));
        for (int i = 0; i < m_tabWidget->count(); ++i) {
            const auto url = m_tabWidget->tabPageAt(i)->activeViewContainer()->url();
            if (url.isLocalFile()) m_tabWidget->setTabIcon(i, enabled ? QIcon(QStringLiteral(":/monet/explorer-folder.svg"))
                                                                     : QIcon::fromTheme(KIO::iconNameForUrl(url)));
        }
        navigation->setIconSize(enabled ? QSize(20, 20) : navigationIconSize);
        navigation->setStyleSheet(enabled ? QStringLiteral(
            "QToolBar { padding: 2px 8px; spacing: 5px; border: 0; background: palette(base); }"
            "QToolBar > QToolButton { padding: 7px 5px; border-radius: 5px; border: 0; }"
            "QToolBar > QToolButton:hover { background: palette(midlight); }"
            "QToolBar > QToolButton::menu-indicator { image:none; width:0px; }"
            "QToolBar > QToolButton::menu-button { width:0px; border:0; }") : navigationStyle);
        for (const auto &[button, style] : navigationStyles) {
            if (!button) continue;
            button->setToolButtonStyle(enabled ? Qt::ToolButtonIconOnly : style);
            if (button->menu() && button->defaultAction() == actions->action(QStringLiteral("go_up")))
                button->setPopupMode(enabled ? QToolButton::DelayedPopup : QToolButton::MenuButtonPopup);
        }
        if (custom && enabled && toolBarArea(files) == Qt::NoToolBarArea) {
            addToolBar(Qt::TopToolBarArea, files);
            insertToolBarBreak(files);
        }
        files->clear();
        files->setIconSize(enabled ? QSize(20, 20) : normalIconSize);
        files->setStyleSheet(enabled ? QStringLiteral(
            "QToolBar#monetFileActions { spacing: 4px; padding: 1px 9px; border: none; background: palette(base);"
            "border-bottom: 1px solid palette(midlight); }"
            "QToolBar#monetFileActions::separator { width: 1px; margin: 8px 6px; background: palette(midlight); }"
            "QToolBar#monetFileActions QToolButton { color: palette(window-text); border: 0; border-radius: 5px; padding: 6px; }"
            "QToolBar#monetFileActions QToolButton::menu-indicator { image:none; width:0px; }"
            "QToolBar#monetFileActions QToolButton:hover { background: palette(midlight); }"
            "QToolBar#monetFileActions QToolButton:checked, QToolBar#monetFileActions QToolButton:focus { background: palette(highlight); color: palette(highlighted-text); }") : normalStyle);
        if (enabled) {
            files->addAction(newMenu);
            files->addAction(beforeEdit);
            for (const auto &name : QStringLiteral("edit_cut edit_copy edit_paste renamefile movetotrash").split(' ')) {
                if (auto *action = actions->action(name)) {
                    files->addAction(action);
                    if (auto *button = qobject_cast<QToolButton *>(files->widgetForAction(action)))
                        button->setToolButtonStyle(Qt::ToolButtonIconOnly);
                }
            }
            files->addAction(afterEdit);
            files->addAction(actions->action(QStringLiteral("sort")));
            files->addAction(viewMenu);
            files->addAction(more);
            files->addAction(spacer);
            files->addAction(actions->action(QStringLiteral("show_folders_panel")));
            files->addAction(actions->action(QStringLiteral("show_information_panel")));
            files->addAction(layout);
            auto caption = [files](QAction *action, const QString &label) {
                if (auto *button = qobject_cast<QToolButton *>(files->widgetForAction(action))) {
                    button->setAccessibleName(label);
                    // Dolphin refreshes action text as the location and
                    // selection change. Keep the compact label local to this bar.
                    const auto refresh = [button, label] {
                        button->setText(QStringLiteral(" %1  ▾").arg(label));
                    };
                    connect(action, &QAction::changed, button, refresh);
                    refresh();
                }
            };
            caption(newMenu, i18nd("monet", "New"));
            caption(actions->action(QStringLiteral("sort")), i18nd("monet", "Sort"));
            caption(viewMenu, i18nd("monet", "View"));
            caption(layout, i18nd("monet", "Layout"));
        } else {
            if (!more->menu()->actions().contains(usage)) more->addAction(usage);
            for (auto *action : secondary) if (action) more->menu()->removeAction(action);
            for (const auto &action : original) if (action) files->addAction(action);
        }
        const auto group = KSharedConfig::openConfig()->group(QStringLiteral("Monet"));
        files->setVisible(enabled || (!custom && group.readEntry("ActionsVisible", true)));
        if (addReload) {
            if (enabled) {
                navigation->insertAction(actions->action(QStringLiteral("url_navigators")), reload);
                if (auto *button = qobject_cast<QToolButton *>(navigation->widgetForAction(reload)))
                    button->setToolButtonStyle(Qt::ToolButtonIconOnly);
            } else navigation->removeAction(reload);
        }
        pane->setExplorer(enabled);
        updateSearch();
        if (!initial) {
            for (auto *view : findChildren<DolphinView *>()) view->readSettings();
        }
    };
    connect(styles, &QActionGroup::triggered, this, [=](QAction *choice) {
        const bool enabled = choice == explorer;
        if (enabled == MonetComputer::explorerLayout()) return;
        auto group = KSharedConfig::openConfig()->group(QStringLiteral("Monet"));
        if (enabled) {
            if (tree) group.writeEntry("FoldersVisible", !tree->isHidden());
            if (places) group.writeEntry("PlacesVisible", !places->isHidden());
            if (!custom) group.writeEntry("ActionsVisible", !files->isHidden());
        }
        group.writeEntry("ExplorerLayout", enabled, KConfig::Notify);
        group.sync();
        apply(false);
    });
    const auto watcher = KConfigWatcher::create(KSharedConfig::openConfig());
    connect(watcher.data(), &KConfigWatcher::configChanged, this, [watcher, apply](const KConfigGroup &group, const QByteArrayList &keys) {
        if (group.name() == QStringLiteral("Monet") && keys.contains("ExplorerLayout")) apply(false);
    });
    apply(true);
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
        button->setPopupMode(local && !property("monetExplorerLayout").toBool()
            ? QToolButton::MenuButtonPopup : QToolButton::DelayedPopup);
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
    auto *layout = actionCollection()->add<KActionMenu>(QStringLiteral("monet_layout"));
    layout->setText(i18nd("monet", "Layout"));
    layout->setIcon(QIcon::fromTheme(QStringLiteral("view-sidetree")));
    layout->setPopupMode(QToolButton::InstantPopup);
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
    auto selectedDrive = [this](QUrl &drive, MonetComputer::MountId &mount) {
        if (!m_activeViewContainer || !MonetComputer::isLanding(m_activeViewContainer->url())) return false;
        const auto selection = m_activeViewContainer->view()->selectedItems();
        return selection.size() == 1
            && MonetComputer::group(selection.first().localPath(), &drive, &mount) == MonetComputer::Drives;
    };
    auto updateUsage = [selectedDrive, space] {
        QUrl drive;
        MonetComputer::MountId mount{};
        const bool selected = selectedDrive(drive, mount);
        space->setText(selected ? i18nd("monet", "Scan drive") : i18nd("monet", "Disk Usage"));
        space->setEnabled(!selected || MonetComputer::mounted(drive, mount));
        space->setToolTip(selected ? drive.toLocalFile() : space->text());
    };
    connect(this, &DolphinMainWindow::selectionChanged, space, updateUsage);
    connect(this, &DolphinMainWindow::urlChanged, space, updateUsage);
    connect(space, &QAction::triggered, this, [this, selectedDrive] {
        const auto helper = QStandardPaths::findExecutable(QStringLiteral("monet-files"));
        if (!m_activeViewContainer || helper.isEmpty()) return;
        const auto url = m_activeViewContainer->url();
        QStringList args{QStringLiteral("usage")};
        QUrl drive;
        MonetComputer::MountId mount{};
        if (selectedDrive(drive, mount)) {
            if (!MonetComputer::mounted(drive, mount)) return;
            args << MonetComputer::capacityUrl(drive).toLocalFile();
        } else if (MonetComputer::plainFolder(url) && !MonetComputer::isLanding(url)) {
            args << url.toLocalFile();
        }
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
