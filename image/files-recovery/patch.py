#!/usr/bin/python3
"""Add read-only, bounded Files metadata; never alter Dolphin's normal session files."""
from pathlib import Path
from textwrap import indent
import sys

root=Path(sys.argv[1])
here=Path(__file__).resolve().parent

def patch(name, before, after):
    path=root/name
    text=path.read_text()
    if text.count(before) != 1:
        raise SystemExit('Dolphin source changed: '+name)
    path.write_text(text.replace(before,after))

patch('src/dolphinmainwindow.h','    bool isUrlOpen(const QString &url);',
      '    bool isUrlOpen(const QString &url);\n    QString monetFilesState() const;\n    QString monetFilesWindows() const;\n    void setupMonetFiles();\n    void setupMonetParents();\n    void setupMonetNavigation(QToolBar *bar);')
patch('src/dolphinmainwindow.cpp', '    setupActions();', '    setupActions();\n    setupMonetFiles();')
patch('src/dolphinmainwindow.h', '    void setupMonetFiles();',
      '    void setupMonetFiles();\n    void setupMonetLayout();')
patch('src/dolphinmainwindow.cpp', '    menu->addAction(ac->action(QStringLiteral("panels")));',
      '    menu->addAction(ac->action(QStringLiteral("monet_layout")));\n'
      '    menu->addAction(ac->action(QStringLiteral("panels")));')
patch('src/dolphinui.rc', '            <Action name="view_mode" />',
      '            <Action name="view_mode" />\n            <Action name="monet_layout" />')
patch('src/dolphinmainwindow.cpp', '    m_tabWidget->setTabBarAutoHide(!GeneralSettings::alwaysShowTabBar());',
      '    m_tabWidget->setTabBarAutoHide(!MonetComputer::explorerLayout() && !GeneralSettings::alwaysShowTabBar());')
# Qt dispatches this window shortcut before the focused view receives
# KeyPress. Leave Selection Mode in the menu and let Monet's existing
# view-only Space handler distinguish previews from inline editing.
patch('src/dolphinmainwindow.cpp',
      '    actionCollection()->setDefaultShortcut(toggleSelectionModeAction, Qt::Key_Space);\n', '')
# Keep the native panel, its shortcut editor and F11. Alt+P opens the same
# selection-following preview from the keyboard, even in a narrow window.
info_panel = '    createPanelAction(QIcon::fromTheme(QStringLiteral("documentinfo")), Qt::Key_F11, infoDock, QStringLiteral("show_information_panel"));'
patch('src/dolphinmainwindow.cpp', info_panel, info_panel + '''
    actionCollection()->setDefaultShortcuts(actionCollection()->action(QStringLiteral("show_information_panel")),
                                            {Qt::Key_F11, Qt::ALT | Qt::Key_P});''')
patch('src/dolphinmainwindow.cpp', 'actionCollection()->setDefaultShortcut(m_splitViewMenuAction, Qt::Key_F3);',
      'actionCollection()->setDefaultShortcuts(m_splitViewMenuAction, {Qt::Key_F3, Qt::CTRL | Qt::SHIFT | Qt::Key_D});')
patch('src/dolphinui.rc', '<Action name="manage_disk_space" />',
      '<Action name="monet_preview" />\n            <Action name="monet_transfers" />\n            <Action name="manage_disk_space" />')
# Keep the native path and search on the navigation row. File actions have
# their own hideable, customizable toolbar and native overflow menu.
patch('src/dolphinui.rc', '''        <Action name="view_settings" />
        <Action name="url_navigators" />
        <Action name="split_view" />
        <Action name="split_stash" />
        <Action name="toggle_search" />
        <Action name="hamburger_menu" />''', '''        <Action name="go_up" />
        <Action name="go_home" />
        <Action name="url_navigators" />
        <Action name="toggle_search" />
        <Action name="hamburger_menu" />
    </ToolBar>
    <ToolBar noMerge="1" name="monetFileActions">
        <text>Files</text>
        <Action name="monet_jump" />
        <Separator/>
        <Action name="show_folders_panel" />
        <Action name="toggle_filter" />
        <Action name="monet_pin_folder" />
        <Separator/>
        <Action name="create_dir" />
        <Action name="monet_space" />
        <Separator/>
        <Action name="view_settings" />
        <Action name="split_view" />
        <Action name="monet_layout" />''')
patch('src/dolphinui.rc', '<Action priority="0" name="go_home"/>',
      '<Action priority="128" name="go_home"/>\n        <Action priority="128" name="create_dir"/>\n'
      '        <Action priority="128" name="show_folders_panel"/>\n        <Action priority="0" name="show_information_panel"/>\n'
      '        <Action priority="0" name="renamefile"/>\n        <Action priority="0" name="split_view"/>')
for action in ('toggle_search', 'toggle_filter'):
    patch('src/dolphinui.rc', f'<Action priority="0" name="{action}"/>', f'<Action priority="128" name="{action}"/>')
patch('src/dolphinmainwindow.cpp', '    hamburgerMenu->setMenuBar(menuBar());', '''    if (auto *files = findChild<KToolBar *>(QStringLiteral("monetFileActions"))) {
        files->setWindowTitle(i18nd("monet", "Files"));
        setupMonetNavigation(files);
        if (toolBarArea(files) == Qt::TopToolBarArea && !toolBarBreak(files)) {
            insertToolBarBreak(files);
        }
    }
    setupMonetParents();
    if (!usePhoneUi) setupMonetLayout();
    hamburgerMenu->setMenuBar(menuBar());''')
# This PC is a navigation root. Its physical parent contains private app
# data and is never the destination of Up, including keyboard requests.
patch('src/dolphinmainwindow.cpp', '#include "dolphinmainwindow.h"',
      '#include "dolphinmainwindow.h"\n#include "this-pc.h"\n#include <QLineEdit>')
# Ctrl+F focuses the folder field. Keep the magnifier's separate toggle
# action wired to the full Dolphin search controls.
patch('src/dolphinmainwindow.cpp',
      'KStandardAction::find(this, &DolphinMainWindow::find, actionCollection());',
      '''KStandardAction::find(this, [this] {
        auto *field = findChild<QLineEdit *>(QStringLiteral("monetExplorerSearch"));
        if (field && field->isVisible()) {
            field->setFocus(Qt::ShortcutFocusReason);
            field->selectAll();
        } else {
            find();
        }
    }, actionCollection());''')
patch('src/dolphinmainwindow.cpp', "    // setup 'Tools' menu", '''    if (MonetComputer::isLanding(Dolphin::homeUrl())) {
        const auto label = i18nd("monet", "This PC");
        homeAction->setText(label);
        homeAction->setIconText(label);
        homeAction->setToolTip(label);
        homeAction->setWhatsThis(label);
        homeAction->setIcon(QIcon::fromTheme(QStringLiteral("computer")));
    }

    // setup 'Tools' menu''')
patch('src/dolphinmainwindow.cpp', 'goUpAction->setEnabled(KIO::upUrl(currentUrl) != currentUrl);',
      'goUpAction->setEnabled(!MonetComputer::isLanding(currentUrl)\n'
      '                           && (KIO::upUrl(currentUrl) != currentUrl || MonetComputer::systemRoot(currentUrl, Dolphin::homeUrl())));')
patch('src/dolphinmainwindow.cpp', '    m_activeViewContainer->urlNavigatorInternalWithHistory()->goUp();',
      '    if (MonetComputer::isLanding(m_activeViewContainer->url())) return;\n'
      '    if (MonetComputer::upToLanding(m_activeViewContainer->url(), Dolphin::homeUrl())) {\n'
      '        goHome();\n'
      '        return;\n'
      '    }\n'
      '    m_activeViewContainer->urlNavigatorInternalWithHistory()->goUp();')
patch('src/dolphinmainwindow.cpp', '    openNewTab(KIO::upUrl(currentUrl));',
      '    if (MonetComputer::isLanding(currentUrl)) return;\n'
      '    const auto home = Dolphin::homeUrl();\n'
      '    openNewTab(MonetComputer::upToLanding(currentUrl, home) ? home : KIO::upUrl(currentUrl));')
patch('src/CMakeLists.txt', 'add_library(dolphinstatic STATIC)',
      'add_library(dolphinstatic STATIC)\nfind_package(Qt6 REQUIRED COMPONENTS GuiPrivate)\n'
      'find_package(PkgConfig REQUIRED)\npkg_check_modules(MonetWayland REQUIRED IMPORTED_TARGET wayland-client)\n'
      'target_link_libraries(dolphinstatic Qt6::GuiPrivate PkgConfig::MonetWayland)')
patch('src/views/dolphinview.h','#include <QWidget>', '#include <QWidget>\n#include <QJsonObject>')
patch('src/views/dolphinview.h','    int selectedItemsCount() const;',
      '    int selectedItemsCount() const;\n    QJsonObject monetViewState() const;')
# Give This PC its own native icon view. Like Downloads, it remembers changes
# independently of the global Details preset and does not write into the folder.
(root/'src/this-pc.h').write_bytes((here/'this-pc.h').read_bytes())
# Dolphin's full-width mode divides the strip down to 25px per tab and
# disables scrolling on startup. Let Explorer's style provide both widths.
for signature, body in [
    ('QSize DolphinTabBar::tabSizeHint(int index) const', 'return QTabBar::tabSizeHint(index);'),
    ('void DolphinTabBar::slotTabBarChanged()', 'setExpanding(false);\n        setUsesScrollButtons(true);\n        updateGeometry();\n        return;'),
]:
    start = signature + '\n{\n'
    patch('src/dolphintabbar.cpp', start, start + '    if (window()->property("monetExplorerLayout").toBool()) {\n        ' + body + '\n    }\n')
patch('src/dolphintabwidget.cpp', '        if (tabBar()->isVisible()) {', '''        if (url.isLocalFile() && window()->property("monetExplorerLayout").toBool()) {
            tabBar()->setTabIcon(index, QIcon(QStringLiteral(":/monet/explorer-folder.svg")));
        } else if (tabBar()->isVisible()) {''')
# Startup creates the first tab before the window becomes visible.
patch('src/dolphintabwidget.cpp', '    if (tabBar()->isVisible()) {\n        // Resolve all pending tab icons',
      '    if (tabBar()->isVisible() || window()->property("monetExplorerLayout").toBool()) {\n        // Resolve all pending tab icons')
patch('src/dolphintabwidget.cpp', '            if (tabBar()->tabIcon(i).isNull()) {', '''            if (url.isLocalFile() && window()->property("monetExplorerLayout").toBool()) {
                tabBar()->setTabIcon(i, QIcon(QStringLiteral(":/monet/explorer-folder.svg")));
            } else if (tabBar()->tabIcon(i).isNull()) {''')
# Keep the layout local to Dolphin's main file list. Places, the folder
# tree, search results with custom roles and manual columns stay independent.
for header in ('explorer.h', 'explorer-metrics.h', 'explorer-tabs.h'):
    (root/'src'/header).write_bytes((here/header).read_bytes())
items = 'src/views/dolphinitemlistview.cpp'
patch(items, '#include "dolphinitemlistview.h"', '#include "dolphinitemlistview.h"\n#include "../this-pc.h"')
patch(items, 'return layout == DetailsLayout && DetailsModeSettings::expandableFolders();',
      'return layout == DetailsLayout && !MonetComputer::explorerLayout() && DetailsModeSettings::expandableFolders();')
patch(items, 'return layout == DetailsLayout && DetailsModeSettings::highlightEntireRow();',
      'return layout == DetailsLayout && (MonetComputer::explorerLayout() || DetailsModeSettings::highlightEntireRow());')
patch(items, '    const int padding = 2;', '''    const bool explorer = itemLayout() == DetailsLayout && MonetComputer::explorerLayout();
    setProperty("monetExplorerDetails", explorer);
    setAlternateBackgrounds(!explorer);
    const int padding = explorer ? 4 : 2;''')
patch('src/views/dolphinview.cpp', 'if (viewMode() == Mode::DetailsView && DetailsModeSettings::expandableFolders()) {',
      'if (viewMode() == Mode::DetailsView && m_view->supportsItemExpanding()) {')
folders = 'src/panels/folders/folderspanel.cpp'
# The container re-applies its scroll policy on every layout pass. Set it
# there as well as on the view, including when a previously hidden tree returns.
patch(folders, '    loadTree(url());\n    Panel::showEvent(event);',
      '''    const bool explorer = window()->property("monetExplorerLayout").toBool();
    auto *container = findChild<KItemListContainer *>();
    container->setHorizontalScrollBarPolicy(explorer ? Qt::ScrollBarAlwaysOff : Qt::ScrollBarAsNeeded);
    m_controller->view()->setHorizontalScrollingEnabled(!explorer);
    m_controller->view()->setAlternateBackgrounds(!explorer);
    loadTree(url());
    Panel::showEvent(event);''')
patch('src/panels/folders/foldersitemlistwidget.cpp', '    : KFileItemListWidget(informant, parent)\n{',
      '    : KFileItemListWidget(informant, parent)\n{\n    setProperty("monetFolderTree", true);')
header = 'src/kitemviews/private/kitemlistheaderwidget.cpp'
patch(header, '    if (width < minWidth) {', '''    if (width < minWidth && !(width == 0 && property("monetFitColumns").toBool())) {''')
patch(header, '        paintRole(painter, role, rect, orderIndex, widget);',
      '        if (roleWidth > 0) paintRole(painter, role, rect, orderIndex, widget);')
listing = 'src/kitemviews/kitemlistview.cpp'
patch(listing, '#include "kitemlistview.h"', '#include "kitemlistview.h"\n#include "../explorer-metrics.h"')
patch(listing, '    // Calculate the maximum size of an item by considering the', '''    const bool fit = property("monetExplorerDetails").toBool()
        && m_visibleRoles == QList<QByteArray>{"text", "modificationtime", "type", "size"};
    m_headerWidget->setProperty("monetFitColumns", fit);
    if (fit) {
        const auto &metrics = m_styleOption.fontMetrics;
        const int room = qFloor(size().width() - m_headerWidget->leftPadding() - m_headerWidget->rightPadding());
        const int line = qMax(int(metrics.height()), qCeil(m_headerWidget->minimumColumnWidth() / 4));
        const auto widths = MonetExplorer::columns(room, line,
            metrics.horizontalAdvance(QStringLiteral("2000-09-28 at 23:59")) + 2 * line,
            metrics.horizontalAdvance(QStringLiteral("999.9 MB")) + line);
        m_headerWidget->setColumnWidth("text", widths.name);
        m_headerWidget->setColumnWidth("modificationtime", widths.modified);
        m_headerWidget->setColumnWidth("type", widths.type);
        m_headerWidget->setColumnWidth("size", widths.size);
        applyColumnWidthsFromHeader();
        return;
    }

    // Calculate the maximum size of an item by considering the''')
patch('src/views/viewproperties.cpp', '#include "viewproperties.h"',
      '#include "viewproperties.h"\n#include "../this-pc.h"')
computer_style = '''setViewMode(DolphinView::IconsView);
setPreviewsShown(false);
setVisibleRoles({"text"});
setSortRole(QByteArrayLiteral("text"));
setSortOrder(Qt::AscendingOrder);
setGroupRole(QByteArrayLiteral("text"));
setGroupedSorting(true);
'''
# Dolphin 26.12 uses the same style switch on first open and on Reset.
# Keep the existing private preference paths when upgrading from 26.08.
if 'enum class OwnDefaultStyle {' in (root/'src/views/viewproperties.h').read_text():
    patch('src/views/viewproperties.h', '        Downloads,', '        Downloads,\n        ThisPC,\n        Explorer,')
    props = 'src/views/viewproperties.cpp'
    patch(props, '    case OwnDefaultStyle::Trash:',
          '    case OwnDefaultStyle::ThisPC:\n' + indent(computer_style, ' ' * 8) + '''        break;
    case OwnDefaultStyle::Explorer:
        setViewMode(DolphinView::DetailsView);
        setVisibleRoles({"text", "modificationtime", "type", "size"});
        setSortRole(QByteArrayLiteral("text"));
        setSortOrder(Qt::AscendingOrder);
        setSortFoldersFirst(true);
        setGroupedSorting(false);
        setPreviewsShown(true);
        break;
    case OwnDefaultStyle::Trash:''')
    downloads_style = '''    case OwnDefaultStyle::Downloads:
        setSortOrder(Qt::DescendingOrder);
        setSortFoldersFirst(false);
        setGroupedSorting(true);'''
    patch(props, downloads_style, downloads_style.replace('setGroupedSorting(true)', 'setGroupedSorting(false)'))
    patch(props, 'url.toLocalFile() == QStandardPaths::writableLocation(QStandardPaths::DownloadLocation)',
          'QDir::cleanPath(url.toLocalFile()) == QDir::cleanPath(QStandardPaths::writableLocation(QStandardPaths::DownloadLocation))')
    global_view = '    } else if (useGlobalViewProps && m_ownDefaultStyle == OwnDefaultStyle::None) {'
    patch(props, global_view, '''    } else if (MonetComputer::isLanding(url)) {
        m_filePath = destinationDir(QStringLiteral("monet-this-pc"));
        m_ownDefaultStyle = OwnDefaultStyle::ThisPC;
    } else if (useGlobalViewProps && MonetComputer::plainFolder(url) && MonetComputer::explorerLayout()) {
        // Keep Explorer's columns and any subsequent View choices separate from Monet.
        m_filePath = destinationDir(QStringLiteral("monet-explorer"));
        m_ownDefaultStyle = OwnDefaultStyle::Explorer;
    } else if (useGlobalViewProps && m_ownDefaultStyle == OwnDefaultStyle::Downloads) {
        m_filePath = destinationDir(QStringLiteral("downloads"));
''' + global_view)
else:
    patch('src/views/viewproperties.cpp', '    bool useDownloadsView = false;',
          '    bool useDownloadsView = false;\n    const bool computer = MonetComputer::isLanding(url);')
    patch('src/views/viewproperties.cpp', 'm_hasOwnDefaultStyle = useSearchView ||',
          'm_hasOwnDefaultStyle = computer || useSearchView ||')
    # Downloads starts with a plain newest-first list, Recents keeps date groups.
    patch('src/views/viewproperties.cpp', '            setGroupedSorting(true);',
          '            setGroupedSorting(useRecentDocumentsView);')
    patch('src/views/viewproperties.cpp', '        } else if (useTrashView) {', '''
        } else if (computer) {
''' + indent(computer_style, ' ' * 12) + '''        } else if (useTrashView) {''')
    # Downloads is a special view even when other folders share one global view.
    # Keep its preferences in Dolphin's private data, not in the person's files.
    patch('src/views/viewproperties.cpp',
          '    } else if (useGlobalViewProps) {\n        m_filePath = destinationDir(QStringLiteral("global"));',
          '    } else if (computer) {\n        m_filePath = destinationDir(QStringLiteral("monet-this-pc"));\n'
          '    } else if (useGlobalViewProps && url.isLocalFile()\n'
          '               && QDir::cleanPath(url.toLocalFile()) == QDir::cleanPath(QStandardPaths::writableLocation(QStandardPaths::DownloadLocation))) {\n'
          '        m_filePath = destinationDir(QStringLiteral("downloads"));\n'
          '        useDownloadsView = true;\n'
          '    } else if (useGlobalViewProps) {\n        m_filePath = destinationDir(QStringLiteral("global"));')
# Cache the group at listing time. Sorting can run in parallel, so its
# comparator must never read a link, consult a mount or translate a label.
model = 'src/kitemviews/kfileitemmodel.cpp'
patch('src/kitemviews/kfileitemmodel.h', '    struct ItemData {',
      '    struct ItemData {\n        int monetGroup = -1;\n        QUrl monetDrive;\n        QString monetFree;\n        quint64 monetTotal = 0;\n        QPair<quint64, quint64> monetMountId{};\n        quint64 monetRequest = 0;\n        double monetUsed = -1;')
patch(model, '#include "kfileitemmodel.h"', '#include "kfileitemmodel.h"\n#include "../this-pc.h"')
patch(model, '    itemDataList.reserve(items.count());',
      '    itemDataList.reserve(items.count());\n    const bool computer = !parentItem && MonetComputer::isLanding(parentUrl);')
patch(model, '        itemData->item = item;',
      '        itemData->item = item;\n        if (computer) itemData->monetGroup = MonetComputer::group(item.localPath(), &itemData->monetDrive, &itemData->monetMountId);')
patch(model, '            m_itemData[indexForItem]->item = newItem;', '''            auto *updated = m_itemData[indexForItem];
            updated->item = newItem;
            if (updated->monetGroup != MonetComputer::Ordinary) {
                const int next = MonetComputer::group(newItem.localPath(), &updated->monetDrive, &updated->monetMountId);
                if (updated->monetGroup != next) {
                    updated->monetGroup = next;
                    changedRoles.insert("text");
                }
                updateDriveSpace(updated);
                changedRoles.insert("monetUsed");
                changedRoles.insert("monetFree");
                changedRoles.insert("monetPath");
                changedRoles.insert("monetSpace");
            }''')
patch(model, '                itemData->item = newItem;',
      '                itemData->item = newItem;\n'
      '                if (itemData->monetGroup != MonetComputer::Ordinary) { itemData->monetGroup = MonetComputer::group(newItem.localPath(), &itemData->monetDrive, &itemData->monetMountId); updateDriveSpace(itemData); }')
patch(model, '    // Show hidden files and folders last', '''
    if (a->monetGroup != b->monetGroup && groupedSorting() && groupRole() == QByteArrayLiteral("text")) {
        return a->monetGroup < b->monetGroup;
    }

    // Show hidden files and folders last''')
patch(model, '            m_groups = nameRoleGroups();', '''            if (m_itemData.first()->monetGroup == MonetComputer::Ordinary) {
                m_groups = nameRoleGroups();
            } else {
                int previous = MonetComputer::Ordinary;
                for (int i = 0; i < count(); ++i) {
                    const auto *item = m_itemData.at(i);
                    if (item->parent || item->monetGroup == previous) continue;
                    previous = item->monetGroup;
                    m_groups.append({i, MonetComputer::title(previous)});
                }
            }''')
for target, source in [('src/dolphinmainwindow.cpp','window-state.cpp'), ('src/views/dolphinview.cpp','view-state.cpp')]:
    path=root/target
    text=path.read_text()
    if 'monetfiles.h' in text:
        raise SystemExit('Dolphin source already patched: '+target)
    path.write_text(text+'\n'+(here/source).read_text())
for folder in ('src','src/views'):
    (root/folder/'monetfiles.h').write_bytes((here/'monetfiles.h').read_bytes())
(root/'src/experience.h').write_bytes((here/'experience.h').read_bytes())
patch('src/dolphinurlnavigator.cpp', '#include "dolphinurlnavigator.h"',
      '#include "dolphinurlnavigator.h"\n#include "experience.h"')
patch('src/dolphinurlnavigator.cpp', '    setUrlEditable(settings->editableUrl());',
      '    setUrlEditable(settings->editableUrl());\n    new MonetLocalAddress(this);')
with (root/'src/dolphinmainwindow.cpp').open('a') as stream:
    stream.write('\n' + (here/'experience.cpp').read_text())

# Limit metadata lookahead. thumbnail-jobs.py separately bounds preview work.
patch('src/kitemviews/kfileitemmodelrolesupdater.cpp', 'const int ReadAheadPages = 5;', 'const int ReadAheadPages = 2;')
patch('src/kitemviews/kfileitemmodelrolesupdater.cpp', 'const int MaxBlockTimeout = 200;', 'const int MaxBlockTimeout = 32;')

# Determining a filesystem root with Solid/QStorageInfo can block on a sleeping
# or disconnected mounted drive. Pool exact URLs and let the existing native
# KIO job resolve the real filesystem in its worker, including Atomic /var/home.
cache = 'src/statusbar/mountpointobservercache.cpp'
if 'KMountPoint::currentMountPointForPath(' in (root/cache).read_text():
    lookup = '''#if KIO_VERSION >= QT_VERSION_CHECK(6, 30, 0)
        const KMountPoint::Ptr mountPoint = KMountPoint::currentMountPointForPath(url.toLocalFile());
#else
        const KMountPoint::Ptr mountPoint = KMountPoint::currentMountPoints().findByPath(url.toLocalFile());
#endif
        if (mountPoint) {
            cachedObserverUrl = QUrl::fromLocalFile(mountPoint->mountPoint());
'''
else:
    lookup = '''        // Use Solid (rather than KMountPoint) which will likely already have the info from KFilePlacesModel.
        const auto device = Solid::Device::storageAccessFromPath(url.toLocalFile());
        const auto *deviceAccess = device.as<Solid::StorageAccess>();
        if (deviceAccess) {
            cachedObserverUrl = QUrl::fromLocalFile(deviceAccess->filePath());
'''
patch(cache, """    QUrl cachedObserverUrl;
    // If the url is a local path we can extract the root dir by checking the mount points.
    if (url.isLocalFile()) {
        // Try to share the observer with other paths that have the same mount point.
""" + lookup + """        } else {
            // Even if determining the mount point failed, the observer might still
            // be able to retrieve information about the url.
            cachedObserverUrl = url;
        }
    } else {
        cachedObserverUrl = url;
    }""", """    // Never stat a mount or resolve symlinks on the GUI thread. KIO performs
    // that work asynchronously; identical URLs still share an observer.
    const QUrl cachedObserverUrl = url;""")
patch('src/statusbar/mountpointobserver.cpp', 'void MountPointObserver::freeSpaceResult(KJob *job)\n{',
      'void MountPointObserver::freeSpaceResult(KJob *job)\n{\n'
      '    if (job != m_pendingJob.data()) return;\n    m_pendingJob.clear();')
patch('src/statusbar/spaceinfoobserver.cpp', '    if (newObserver != m_mountPointObserver) {',
      '    if (newObserver != m_mountPointObserver) {\n'
      '        m_hasData = false;\n        m_dataSize = 0;\n        m_dataAvailable = 0;')
patch('src/statusbar/spaceinfoobserver.cpp', '        // so update the observer now.\n        m_mountPointObserver->update();',
      '        // so update the observer now.\n        m_mountPointObserver->update();\n        Q_EMIT valuesChanged();')
patch('src/statusbar/spaceinfoobserver.cpp', 'void SpaceInfoObserver::spaceInfoChanged(quint64 size, quint64 available)\n{',
      'void SpaceInfoObserver::spaceInfoChanged(quint64 size, quint64 available)\n{\n'
      '    if (sender() != m_mountPointObserver) return;')

# Composefs reports the read-only image, even though the writable system
# data lives on /var. Use the same volume and decimal units in both meters.
patch(cache, '#include "mountpointobserver.h"', '#include "mountpointobserver.h"\n#include "../this-pc.h"')
patch(cache, '    const QUrl cachedObserverUrl = url;', '    const QUrl cachedObserverUrl = MonetComputer::capacityUrl(url);')
# The status bar already fixes this row's height. Inheriting the style's outer
# layout margins leaves too little room for the free-space button's text.
space_info = 'src/statusbar/statusbarspaceinfo.cpp'
margins = '''    const auto spacing = style()->pixelMetric(QStyle::PM_DefaultFrameWidth);
    layout->setContentsMargins(2, spacing, 0, spacing);'''
if margins not in (root/space_info).read_text():
    margins = '    layout->setContentsMargins(2, -1, 0, -1); // "-1" makes it so the fixed height won\'t be ignored.'
patch(space_info, margins,
      '    layout->setContentsMargins(2, 0, 0, 0); // Keep the fixed-height row available for the button text.')

# Stop should cease to offer cancellation once the native load was cancelled,
# just as it already does on successful completion.
patch('src/dolphinmainwindow.cpp',
      '    connect(view, &DolphinView::directoryLoadingCompleted, this, &DolphinMainWindow::disableStopAction);',
      '    connect(view, &DolphinView::directoryLoadingCompleted, this, &DolphinMainWindow::disableStopAction);\n'
      '    connect(view, &DolphinView::directoryLoadingCanceled, this, &DolphinMainWindow::disableStopAction);')

import runpy
runpy.run_path(str(here / 'thumbnail-jobs.py'))['apply'](root)

# The only paths touched synchronously are the small local This PC links.
# Ask KIO for capacity outside sorting/painting. A reply is valid only for
# the same visible shortcut and target, even after a drive swap or resort.
patch(model, '#include "../this-pc.h"', '#include "../this-pc.h"\n#include <KIO/FileSystemFreeSpaceJob>\n#include <KFormat>')
patch('src/kitemviews/kfileitemmodel.h', '    QList<ItemData *> createItemDataList(',
      '    void updateDriveSpace(ItemData *entry);\n    QList<ItemData *> createItemDataList(')
patch(model, '    Q_EMIT itemsInserted(itemRanges);', '''    for (auto *entry : std::as_const(newItems)) {
        if (entry->monetGroup == MonetComputer::Drives) updateDriveSpace(entry);
    }
    Q_EMIT itemsInserted(itemRanges);''')
patch(model, 'void KFileItemModel::insertItems(QList<ItemData *> &newItems)', '''void KFileItemModel::updateDriveSpace(ItemData *entry)
{
    // A link may be removed and re-created at the same path while a
    // previous job is in flight. Per-entry counters would restart at 1.
    static quint64 sequence = 0;
    entry->monetUsed = -1;
    entry->monetFree.clear();
    entry->monetTotal = 0;
    entry->monetRequest = 0;
    if (entry->monetGroup != MonetComputer::Drives) return;
    const QUrl target = entry->monetDrive;
    const auto link = entry->item.url();
    const auto mount = entry->monetMountId;
    if (MonetComputer::mounted(target, mount)) {
        const auto request = entry->monetRequest = ++sequence;
        auto *job = KIO::fileSystemFreeSpace(MonetComputer::capacityUrl(target));
        connect(job, &KJob::result, this, [this, job, target, request, link, mount] {
            const int row = index(link);
            if (row < 0) return;
            auto *current = m_itemData.at(row);
            if (current->monetGroup != MonetComputer::Drives || current->monetDrive != target
                || current->monetRequest != request || current->monetMountId != mount) return;
            current->monetRequest = 0;
            if (!job->error() && job->size() && job->availableSize() <= job->size() && MonetComputer::mounted(target, mount)) {
                current->monetUsed = 1.0 - double(job->availableSize()) / double(job->size());
                current->monetFree = MonetComputer::capacity(job->availableSize());
                current->monetTotal = job->size();
            }
            Q_EMIT itemsChanged(KItemRangeList() << KItemRange(row, 1), {"monetFree", "monetUsed", "monetSpace"});
        });
    }
}

void KFileItemModel::insertItems(QList<ItemData *> &newItems)''')
# Refresh a visible This PC after returning from cleanup, without a timer
# or touching drives in ordinary listings.
patch(model, '    m_dirLister = new KDirLister(this);', """    m_dirLister = new KDirLister(this);
    connect(qApp, &QGuiApplication::applicationStateChanged, this, [this](Qt::ApplicationState state) {
        if (state != Qt::ApplicationActive || !MonetComputer::isLanding(directory())) return;
        KItemRangeList changed;
        for (int i = 0; i < count(); ++i) {
            auto *entry = m_itemData.at(i);
            if (entry->monetGroup != MonetComputer::Drives) continue;
            updateDriveSpace(entry);
            changed << KItemRange(i, 1);
        }
        if (!changed.isEmpty()) Q_EMIT itemsChanged(changed, {"monetFree", "monetUsed", "monetSpace"});
    });""")
# 26.12 returns a SmallHash with the URL injected at read time. Add the
# drive fields to that result so ordinary items retain their URL too.
url_role = '        result.insert(sharedValue("url"), data->item.url());'
drive_roles = '''if (data->monetGroup != MonetComputer::Ordinary) {
    result.insert("monetGroup", data->monetGroup);
    if (data->monetGroup == MonetComputer::Drives) {
        result.insert("monetFree", data->monetFree);
        result.insert("monetUsed", data->monetUsed);
        result.insert("monetPath", data->monetDrive.toLocalFile());
        const auto summary = data->monetTotal
            ? i18nd("monet", "%1 free of %2", data->monetFree, MonetComputer::capacity(data->monetTotal))
            : (data->monetRequest ? i18nd("monet", "Checking…") : i18nd("monet", "Unavailable"));
        result.insert("monetSpace", summary);
    }
}'''
if url_role in (root/model).read_text():
    patch(model, url_role, url_role + '\n' + indent(drive_roles, ' ' * 8))
else:
    patch(model, '        return data->values;', '        auto result = data->values;\n'
          + indent(drive_roles, ' ' * 8) + '\n        return result;')
widget = 'src/kitemviews/kstandarditemlistwidget.cpp'
# Keep the expansion target and label reachable even deep in the tree.
patch(widget, '            const qreal x = expandedParentsCount * widgetHeight + inc;', '''            const bool tree = property("monetFolderTree").toBool()
                && scene()->views().first()->window()->property("monetExplorerLayout").toBool();
            const qreal x = tree ? qMin(expandedParentsCount * widgetHeight * 0.6, size().width() / 3) + inc
                                 : expandedParentsCount * widgetHeight + inc;''')
patch(widget, '    QRect siblingRect(x, 0, siblingSize, siblingSize);', '''    QRect siblingRect(x, 0, siblingSize, siblingSize);
    if (property("monetFolderTree").toBool() && scene()->views().first()->window()->property("monetExplorerLayout").toBool()) {
        if (m_isExpandable) {
            painter->save();
            painter->setRenderHint(QPainter::Antialiasing);
            painter->translate(m_expansionArea.center());
            if (data().value("isExpanded").toBool()) painter->rotate(90);
            else if (layoutDirection() == Qt::RightToLeft) painter->rotate(180);
            painter->setPen(QPen(palette().color(QPalette::WindowText), 1.5, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
            painter->drawPolyline(QPolygonF{QPointF(-2, -4), QPointF(2, 0), QPointF(-2, 4)});
            painter->restore();
        }
        return;
    }''')
patch(widget, '        if (requiredWidth > availableTextWidth) {', '''        if (isTextRole && property("monetFolderTree").toBool()) {
            const bool elided = requiredWidth > availableTextWidth && scene()->views().first()->window()->property("monetExplorerLayout").toBool();
            setToolTip(elided ? QStringLiteral("<qt>%1</qt>").arg(values.value("text").toString().toHtmlEscaped()) : QString());
        }
        if (requiredWidth > availableTextWidth) {''')
# Count labels do not belong in Explorer's Size column. Keep actual
# directory sizes for users who enabled measuring them in Dolphin.
patch(widget, '#include "kstandarditemlistwidget.h"', '#include "kstandarditemlistwidget.h"\n#include "dolphin_contentdisplaysettings.h"')
patch(widget, '''        QString text = roleText(role, values);

        // Elide the text in case it does not fit into the available column-width''',
      '''        const bool folderCount = role == "size" && values.value("isDir").toBool()
            && (ContentDisplaySettings::directorySizeMode() == ContentDisplaySettings::EnumDirectorySizeMode::ContentCount
                || values.value("size") == -2)
            && scene()->views().first()->window()->property("monetExplorerLayout").toBool();
        QString text = folderCount ? QString() : roleText(role, values);

        // Elide the text in case it does not fit into the available column-width''')
# Only replace the generic folder icon. Keep thumbnails, custom icons and
# overlays intact. The resource name has its own existing Dolphin cache key.
resources = ['explorer-folder.svg', 'close-dark.svg', 'close-light.svg']
for name in resources:
    (root/'src'/name).write_bytes((here/name).read_bytes())
patch('src/dolphin.qrc', '</RCC>', '<qresource prefix="/monet">' + ''.join(f'<file>{name}</file>' for name in resources) + '</qresource>\n</RCC>')
patch(widget, '            QString iconName = values["iconName"].toString();', '''            QString iconName = values["iconName"].toString();
            if ((iconName == QStringLiteral("folder") || iconName == QStringLiteral("inode-directory"))
                && scene()->views().first()->window()->property("monetExplorerLayout").toBool()) {
                iconName = QStringLiteral(":/monet/explorer-folder.svg");
            }''')
# Keep the landing page's grid local to this view, even when navigating
# between two icon-mode folders without changing the saved zoom level.
patch('src/views/dolphinitemlistview.h', '    void readSettings();', '''    void readSettings();
    void setMonetLanding(bool landing)
    {
        if (property("monetLanding").toBool() == landing) return;
        setProperty("monetLanding", landing);
        updateGridSize();
    }''')
patch('src/views/dolphinview.cpp', 'void DolphinView::applyViewProperties(const ViewProperties &props)\n{',
      '''void DolphinView::applyViewProperties(const ViewProperties &props)
{
    m_view->setMonetLanding(MonetComputer::isLanding(url()));''')
patch(items, '        maxTextLines = IconsModeSettings::maximumTextLines();',
      '''        maxTextLines = IconsModeSettings::maximumTextLines();
        if (property("monetLanding").toBool()) {
            const auto sample = QStringLiteral("888.8 GB");
            const int label = option.fontMetrics.horizontalAdvance(i18nd("monet", "%1 free of %2", sample, sample));
            itemWidth = qMax(itemWidth, qBound(202, label + 32, 320));
        }''')
patch(widget, '        textHeight += additionalRolesSpacing;', '''        textHeight += additionalRolesSpacing;
        if (view->model()->data(index).contains("monetUsed")) textHeight += 2 * option.fontMetrics.height() + 22;''')
patch(widget, '    painter->drawStaticText(textInfo->pos, textInfo->staticText);\n\n    bool clipAdditionalInfoBounds = false;', '''    painter->drawStaticText(textInfo->pos, textInfo->staticText);

    if (m_layout == IconsLayout && data().contains("monetUsed")) {
        const double used = data().value("monetUsed").toDouble();
        const int line = styleOption().fontMetrics.height();
        const qreal width = size().width() - 24;
        if (width > 0) {
            painter->save();
            painter->setRenderHint(QPainter::Antialiasing);
            const QRectF track(12, size().height() - line - 14, width, 6);
            auto ink = textColor(*widget);
            auto base = ink;
            base.setAlpha(38);
            if (used >= 0) {
                painter->setPen(Qt::NoPen);
                painter->setBrush(base);
                painter->drawRoundedRect(track, 3, 3);
                painter->setBrush(used >= 0.9 ? QColor(207, 97, 63) : widget->palette().color(QPalette::Link));
                QRectF fill = track;
                fill.setWidth(track.width() * used);
                if (widget->layoutDirection() == Qt::RightToLeft) fill.moveRight(track.right());
                painter->drawRoundedRect(fill, 3, 3);
            }
            const auto label = data().value("monetSpace").toString();
            const auto path = data().value("monetPath").toString();
            const QFontMetrics fm(painter->font());
            auto secondary = ink;
            secondary.setAlpha(190);
            painter->setPen(secondary);
            painter->drawText(QRectF(4, track.top() - line - 4, size().width() - 8, line), Qt::AlignCenter,
                              fm.elidedText(path, Qt::ElideMiddle, size().width() - 8));
            painter->setPen(ink);
            painter->drawText(QRectF(2, size().height() - line - 3, size().width() - 4, line), Qt::AlignCenter,
                              fm.elidedText(label, Qt::ElideMiddle, size().width() - 4));
            painter->restore();
        }
    }

    bool clipAdditionalInfoBounds = false;''')
patch('src/views/dolphinview.cpp', '#include "dolphinview.h"', '#include "dolphinview.h"\n#include "../this-pc.h"')
patch('src/views/dolphinview.cpp', '        int folderCount = 0;\n        int fileCount = 0;\n        KIO::filesize_t totalFileSize = 0;\n\n        // Give a summary', '''        if (MonetComputer::isLanding(url())) {
            const auto selection = selectedItems();
            if (selection.size() == 1) {
                const auto item = selection.first();
                const auto roles = m_model->data(m_model->index(item));
                const auto space = roles.value("monetSpace").toString();
                Q_EMIT statusBarTextChanged(space.isEmpty() ? item.text()
                    : item.text() + QStringLiteral(" · ") + roles.value("monetPath").toString() + QStringLiteral(" · ") + space);
            } else {
                Q_EMIT statusBarTextChanged(i18ncp("@info:status", "1 item selected", "%1 items selected", selection.size()));
            }
            return;
        }
        int folderCount = 0;
        int fileCount = 0;
        KIO::filesize_t totalFileSize = 0;

        // Give a summary''')
patch('src/views/dolphinview.cpp', '        m_statJobForStatusBarText = KIO::stat(', '''        if (MonetComputer::isLanding(url())) {
            int counts[MonetComputer::Other + 1] = {};
            for (int i = 0; i < m_model->count(); ++i) {
                const int group = m_model->data(i).value("monetGroup", MonetComputer::Other).toInt();
                ++counts[qBound(0, group, int(MonetComputer::Other))];
            }
            QStringList parts;
            for (int group = 0; group <= MonetComputer::Other; ++group) {
                if (counts[group]) parts << MonetComputer::title(group) + QStringLiteral("  ") + QString::number(counts[group]);
            }
            Q_EMIT statusBarTextChanged(parts.join(QStringLiteral("   ·   ")));
            return;
        }
        m_statJobForStatusBarText = KIO::stat(''')
# Keep primary operations and file-specific actions such as Extract in
# place. Folders can have a large set of service and version-control actions.
patch('src/dolphincontextmenu.cpp', '    m_fileItemActions->addActionsTo(this, KFileItemActions::MenuActionSource::All, additionalActions);',
      '''    QMenu *tools = this;
    if (props.isDirectory()) {
        tools = new QMenu(i18nd("monet", "Advanced"), this);
        tools->setIcon(QIcon::fromTheme(QStringLiteral("configure")));
    }
    m_fileItemActions->addActionsTo(tools, KFileItemActions::MenuActionSource::All, additionalActions);''')
patch('src/dolphincontextmenu.cpp', '''    if (!versionControlActions.isEmpty()) {
        addSeparator();
        addActions(versionControlActions);
        addSeparator();
    }''', '''    if (!versionControlActions.isEmpty()) {
        tools->addSeparator();
        tools->addActions(versionControlActions);
    }
    if (tools != this && !tools->isEmpty()) addMenu(tools);''')

# This PC contains shortcuts, not directories. The tree should start from
# the user's home even if This PC was set as the main window's start page.
folders = 'src/panels/folders/folderspanel.cpp'
patch(folders, '#include "folderspanel.h"', '#include "folderspanel.h"\n#include "../../this-pc.h"')
patch(folders, '''    QUrl baseUrl;
    if (!url.isLocalFile()) {''', '''    QUrl baseUrl;
    const auto home = MonetComputer::isLanding(Dolphin::homeUrl()) ? QUrl::fromLocalFile(QDir::homePath()) : Dolphin::homeUrl();
    if (MonetComputer::isLanding(url)) {
        if (m_model->directory() != home) m_model->refreshDirectory(home);
        updateCurrentItem(-1);
        return;
    }
    if (!url.isLocalFile()) {''')
patch(folders, 'Dolphin::homeUrl().isParentOf(url) || (Dolphin::homeUrl() == url)', 'home.isParentOf(url) || home == url')
patch(folders, '            baseUrl = Dolphin::homeUrl();', '            baseUrl = home;')
patch(folders, '        baseUrl = Dolphin::homeUrl();', '        baseUrl = home;')
patch('src/dolphinmainwindow.cpp', 'createPanelAction(QIcon::fromTheme(QStringLiteral("folder")), Qt::Key_F7',
      'createPanelAction(QIcon::fromTheme(QStringLiteral("view-sidetree")), Qt::Key_F7')
patch('src/dolphinviewcontainer.cpp', '#include "dolphinviewcontainer.h"', '#include "dolphinviewcontainer.h"\n#include "this-pc.h"')
patch('src/dolphinviewcontainer.cpp', '        m_statusBar->setHoveredItemText(item.getStatusBarInfo());',
      '        m_statusBar->setHoveredItemText(MonetComputer::isLanding(url()) ? QString() : item.getStatusBarInfo());')

# Use the same drive labels and scan targets as the location switcher.
patch(space_info, '#include "statusbarspaceinfo.h"', '#include "statusbarspaceinfo.h"\n#include "../this-pc.h"')
for value in ('available', 'size'):
    source = (root / space_info).read_text()
    old = f'KIO::convertSize({value})'
    if old not in source:
        raise SystemExit('Missing capacity label in ' + space_info)
    (root / space_info).write_text(source.replace(old, f'MonetComputer::capacity({value})'))
patch(space_info, '        m_hasSpaceInfo = false;\n        if (m_observer)', '        m_hasSpaceInfo = false;\n        hide(); // Never show the previous drive during a read.\n        if (m_observer)')
menu = 'src/statusbar/diskspaceusagemenu.cpp'
patch(menu, '#include "diskspaceusagemenu.h"', '#include "diskspaceusagemenu.h"\n#include "../this-pc.h"')
source = (root/menu).read_text()
start = source.index('    if (filelight) {')
end = source.index('    if (kdiskfree) {', start)
patch(menu, source[start:end], '''    if (filelight) {
        auto offer = [this, filelight](const QString &label, QUrl url) {
            auto *action = addAction(QIcon::fromTheme(QStringLiteral("filelight")), label);
            connect(action, &QAction::triggered, this, [filelight, url] {
                auto *job = new KIO::ApplicationLauncherJob(filelight);
                job->setUrls({url});
                job->start();
            });
        };
        if (MonetComputer::plainFolder(m_url) && !MonetComputer::isLanding(m_url)) {
            offer(i18nd("monet", "Scan this folder"), m_url);
            addSeparator();
        }
        auto drives = MonetComputer::drives();
        for (auto it = drives.cbegin(); it != drives.cend(); ++it) {
            const auto url = MonetComputer::capacityUrl(QUrl::fromLocalFile(it.key()));
            offer(i18nd("monet", "Scan %1", QString(it.value()).replace('&', QStringLiteral("&&")))
                  + QStringLiteral("  ·  ") + url.toLocalFile().replace('&', QStringLiteral("&&")), url);
        }
    }

''')

# Put the destination and size actions next to Open. This PC entries are
# generated links, so resolve the target from our own bounded header only.
context = 'src/dolphincontextmenu.cpp'
patch(context, '#include "dolphincontextmenu.h"', '#include "dolphincontextmenu.h"\n#include "monetfolderactions.h"')
(root/'src/monetfolderactions.h').write_text('''// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "this-pc.h"
#include <KIO/CommandLauncherJob>
#include <KJobWidgets>
#include <QMenu>

static void monetFolderActions(QMenu *menu, const QUrl &url, bool drive = false)
{
    if (!MonetComputer::plainFolder(url) || MonetComputer::isLanding(url)) return;
    const auto helper = QStandardPaths::findExecutable(QStringLiteral("monet-files"));
    if (helper.isEmpty()) return;
    auto offer = [menu, helper](const QString &name, const QString &icon, const QString &verb, const QUrl &target) {
        auto *action = menu->addAction(QIcon::fromTheme(icon), name);
        QObject::connect(action, &QAction::triggered, menu, [menu, helper, verb, target] {
            auto *job = new KIO::CommandLauncherJob(helper, {verb, target.toLocalFile()}, menu->window()->parentWidget());
            KJobWidgets::setWindow(job, menu->parentWidget());
            job->start();
        });
        return action;
    };
    drive = drive || url.path() == QStringLiteral("/");
    if (!drive && QDir::cleanPath(url.toLocalFile()) != QDir::homePath()) {
        // Read the live XDG setting each time the menu opens. Avoid probing
        // or resolving a destination that might be on a disconnected drive.
        const auto downloads = QStandardPaths::writableLocation(QStandardPaths::DownloadLocation);
        const bool current = !downloads.isEmpty() && QDir::cleanPath(url.toLocalFile()) == QDir::cleanPath(downloads);
        auto *action = offer(current ? i18nd("monet", "Download folder") : i18nd("monet", "Set as download path"),
                             QStringLiteral("folder-download"), QStringLiteral("downloads"), url);
        const auto tip = i18nd("monet", "Downloads") + QStringLiteral("  ·  ") + downloads;
        action->setToolTip(tip);
        action->setStatusTip(tip);
        if (current) {
            action->setCheckable(true);
            action->setChecked(true);
            action->setEnabled(false);
        }
    }
    offer(drive ? i18nd("monet", "Scan drive") : i18nd("monet", "Scan this folder"),
          QStringLiteral("filelight"), QStringLiteral("usage"), drive ? MonetComputer::capacityUrl(url) : url);
    menu->addSeparator();
}
''')
places = 'src/panels/places/placespanel.cpp'
patch(places, '#include "placespanel.h"', '#include "placespanel.h"\n#include "../../monetfolderactions.h"')
patch(places, '    m_configureTrashAction->setVisible(url.scheme() == QLatin1String("trash"));',
      '''    if (index.isValid() && !placesModel->setupNeeded(index)) monetFolderActions(menu, url, device.isValid());
    m_configureTrashAction->setVisible(url.scheme() == QLatin1String("trash"));''')
tree = 'src/panels/folders/treeviewcontextmenu.cpp'
patch(tree, '#include "treeviewcontextmenu.h"', '#include "treeviewcontextmenu.h"\n#include "../../monetfolderactions.h"')
patch(tree, '        KFileItemListProperties capabilities(KFileItemList() << m_fileItem);',
      '''        monetFolderActions(popup, m_fileItem.url());
        KFileItemListProperties capabilities(KFileItemList() << m_fileItem);''')
patch(context, '    // set up \'Create New\' menu', '''    monetFolderActions(this, m_fileInfo.url());
    // set up 'Create New' menu''')
patch(context, '    addMenu(newFileMenu->menu());', '''    addMenu(newFileMenu->menu());
    monetFolderActions(this, m_baseUrl);''')
patch(context, '        // single files', '''        if (MonetComputer::isLanding(m_baseUrl) && m_fileInfo.url().isLocalFile()) {
            QUrl target;
            MonetComputer::MountId mount{};
            const auto group = MonetComputer::group(m_fileInfo.url().toLocalFile(), &target, &mount);
            if (group != MonetComputer::Other && (group != MonetComputer::Drives || MonetComputer::mounted(target, mount)))
                monetFolderActions(this, target, group == MonetComputer::Drives);
        }
        // single files''')

# Wait for any confirmed app shutdown before submitting the original KIO
# operation. Preserve undo, confirmations, protocol handling and selection.
view = 'src/views/dolphinview.cpp'
patch(view, '#include "../this-pc.h"', '#include "../this-pc.h"\n#include <QProcess>\n#include <QJsonArray>')
patch(view, 'void DolphinView::trashSelectedItems()', '''static void monetPrepareRemoval(DolphinView *view, const QList<QUrl> &urls, std::function<void()> resume)
{
    QJsonArray targets;
    for (const auto &url : urls)
        if (MonetComputer::plainFolder(url)) targets.append(url.toLocalFile());
    const auto helper = QStandardPaths::findExecutable(QStringLiteral("monet-files"));
    if (targets.isEmpty()) {
        resume();
        return;
    }
    if (helper.isEmpty()) {
        Q_EMIT view->errorMessage(i18nd("monet", "Could not check running apps. Try again."), 0);
        return;
    }
    if (view->property("monetRemoving").toBool()) return;
    view->setProperty("monetRemoving", true);
    auto *check = new QProcess(view);
    auto finish = [view, check, resume](bool proceed, bool failed) {
        check->deleteLater();
        view->setProperty("monetRemoving", false);
        if (proceed) resume();
        else if (failed) Q_EMIT view->errorMessage(i18nd("monet", "Could not check running apps. Try again."), 0);
    };
    QObject::connect(check, &QProcess::errorOccurred, view, [finish](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart) finish(false, true);
    });
    QObject::connect(check, &QProcess::finished, view, [finish](int code, QProcess::ExitStatus status) {
        finish(status == QProcess::NormalExit && code == 0, status != QProcess::NormalExit || (code != 0 && code != 3));
    });
    check->start(helper, {QStringLiteral("prepare-remove")});
    check->write(QJsonDocument(targets).toJson(QJsonDocument::Compact));
    check->closeWriteChannel();
}

void DolphinView::trashSelectedItems()''')
for command in ('Trash', 'Delete'):
    source = (root/view).read_text()
    start = source.index('    using Iface = KIO::AskUserActionInterface;', source.index('void DolphinView::' + command.lower() + 'SelectedItems()'))
    end = source.index('    trashJob->start();', start) + len('    trashJob->start();')
    patch(view, source[start:end], '    monetPrepareRemoval(this, list, [this, list] {\n' + indent(source[start:end], '    ') + '\n    });')
