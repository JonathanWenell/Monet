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
      '    bool isUrlOpen(const QString &url);\n    QString monetFilesState() const;\n    QString monetFilesWindows() const;\n    void setupMonetFiles();\n    void setupMonetParents();')
patch('src/dolphinmainwindow.cpp', '    setupActions();', '    setupActions();\n    setupMonetFiles();')
# Qt dispatches this window shortcut before the focused view receives
# KeyPress. Leave Selection Mode in the menu and let Monet's existing
# view-only Space handler distinguish previews from inline editing.
patch('src/dolphinmainwindow.cpp',
      '    actionCollection()->setDefaultShortcut(toggleSelectionModeAction, Qt::Key_Space);\n', '')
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
        <Action name="create_dir" />
        <Action name="monet_pin_folder" />
        <Separator/>
        <Action name="show_folders_panel" />
        <Action name="toggle_filter" />
        <Separator/>
        <Action name="edit_cut" />
        <Action name="edit_copy" />
        <Action name="edit_paste" />
        <Action name="renamefile" />
        <Separator/>
        <Action name="view_settings" />
        <Action name="show_information_panel" />
        <Action name="split_view" />
        <Action name="split_stash" />''')
patch('src/dolphinui.rc', '<Action priority="0" name="go_home"/>',
      '<Action priority="128" name="go_home"/>\n        <Action priority="128" name="create_dir"/>\n'
      '        <Action priority="128" name="show_folders_panel"/>\n        <Action priority="0" name="show_information_panel"/>\n'
      '        <Action priority="0" name="renamefile"/>\n        <Action priority="0" name="split_view"/>')
for action in ('toggle_search', 'toggle_filter'):
    patch('src/dolphinui.rc', f'<Action priority="0" name="{action}"/>', f'<Action priority="128" name="{action}"/>')
patch('src/dolphinmainwindow.cpp', '    hamburgerMenu->setMenuBar(menuBar());', '''    if (auto *files = findChild<KToolBar *>(QStringLiteral("monetFileActions"))) {
        files->setWindowTitle(i18nd("monet", "Files"));
        if (toolBarArea(files) == Qt::TopToolBarArea && !toolBarBreak(files)) {
            insertToolBarBreak(files);
        }
    }
    setupMonetParents();
    hamburgerMenu->setMenuBar(menuBar());''')
# This PC is a navigation root. Its physical parent contains private app
# data and is never the destination of Up, including keyboard requests.
patch('src/dolphinmainwindow.cpp', '#include "dolphinmainwindow.h"',
      '#include "dolphinmainwindow.h"\n#include "this-pc.h"')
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
    patch('src/views/viewproperties.h', '        Downloads,', '        Downloads,\n        ThisPC,')
    props = 'src/views/viewproperties.cpp'
    patch(props, '    case OwnDefaultStyle::Trash:',
          '    case OwnDefaultStyle::ThisPC:\n' + indent(computer_style, ' ' * 8) + '        break;\n    case OwnDefaultStyle::Trash:')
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
      '    struct ItemData {\n        int monetGroup = -1;\n        QUrl monetDrive;\n        QString monetFree;\n        double monetUsed = -1;')
patch(model, '#include "kfileitemmodel.h"', '#include "kfileitemmodel.h"\n#include "../this-pc.h"')
patch(model, '    itemDataList.reserve(items.count());',
      '    itemDataList.reserve(items.count());\n    const bool computer = !parentItem && MonetComputer::isLanding(parentUrl);')
patch(model, '        itemData->item = item;',
      '        itemData->item = item;\n        if (computer) itemData->monetGroup = MonetComputer::group(item.localPath(), &itemData->monetDrive);')
patch(model, '            m_itemData[indexForItem]->item = newItem;', '''            auto *updated = m_itemData[indexForItem];
            updated->item = newItem;
            if (updated->monetGroup != MonetComputer::Ordinary) {
                const int next = MonetComputer::group(newItem.localPath(), &updated->monetDrive);
                if (updated->monetGroup != next) {
                    updated->monetGroup = next;
                    changedRoles.insert("text");
                }
                updateDriveSpace(updated);
            }''')
patch(model, '                itemData->item = newItem;',
      '                itemData->item = newItem;\n'
      '                if (itemData->monetGroup != MonetComputer::Ordinary) { itemData->monetGroup = MonetComputer::group(newItem.localPath(), &itemData->monetDrive); updateDriveSpace(itemData); }')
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

# Keep two pages warm on either side, rather than decoding five pages each
# way. Visible items retain priority; large photo folders do less speculative
# thumbnail and metadata work while the user is navigating.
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
    entry->monetUsed = -1;
    entry->monetFree.clear();
    const QUrl target = entry->monetDrive;
    if (entry->monetGroup != MonetComputer::Drives || !target.isLocalFile() || !target.authority().isEmpty()) return;
    // The OSTree root is a read-only composefs snapshot (always 0 B
    // available). Query the writable system volume, keeping the link at /.
    const bool system = target.path() == QLatin1String("/") && QFile::exists(QStringLiteral("/run/ostree-booted"));
    auto *job = KIO::fileSystemFreeSpace(system ? QUrl::fromLocalFile(QStringLiteral("/var")) : target);
    connect(job, &KJob::result, this, [this, job, target, link = entry->item.url()] {
        if (job->error() || !job->size() || job->availableSize() > job->size()) return;
        const int row = index(link);
        if (row < 0) return;
        auto *current = m_itemData.at(row);
        if (current->monetGroup != MonetComputer::Drives || current->monetDrive != target) return;
        current->monetUsed = 1.0 - double(job->availableSize()) / double(job->size());
        current->monetFree = KFormat().formatByteSize(job->availableSize(), 1);
        Q_EMIT itemsChanged(KItemRangeList() << KItemRange(row, 1), {"monetFree", "monetUsed"});
    });
}

void KFileItemModel::insertItems(QList<ItemData *> &newItems)''')
# 26.12 returns a SmallHash with the URL injected at read time. Add the
# drive fields to that result so ordinary items retain their URL too.
url_role = '        result.insert(sharedValue("url"), data->item.url());'
if url_role in (root/model).read_text():
    patch(model, url_role, url_role + '''
        if (data->monetGroup != MonetComputer::Ordinary) {
            result.insert("monetGroup", data->monetGroup);
            if (data->monetGroup == MonetComputer::Drives) {
                result.insert("monetFree", data->monetFree);
                result.insert("monetUsed", data->monetUsed);
            }
        }''')
else:
    patch(model, '        return data->values;', '''        if (data->monetGroup != MonetComputer::Ordinary) {
            auto values = data->values;
            values.insert("monetGroup", data->monetGroup);
            if (data->monetGroup == MonetComputer::Drives) {
                values.insert("monetFree", data->monetFree);
                values.insert("monetUsed", data->monetUsed);
            }
            return values;
        }
        return data->values;''')
widget = 'src/kitemviews/kstandarditemlistwidget.cpp'
patch(widget, '        textHeight += additionalRolesSpacing;', '''        textHeight += additionalRolesSpacing;
        if (view->model()->data(index).contains("monetUsed")) textHeight += option.fontMetrics.height() + 14;''')
patch(widget, '    painter->drawStaticText(textInfo->pos, textInfo->staticText);\n\n    bool clipAdditionalInfoBounds = false;', '''    painter->drawStaticText(textInfo->pos, textInfo->staticText);

    if (m_layout == IconsLayout && data().contains("monetUsed")) {
        const double used = data().value("monetUsed").toDouble();
        const int line = styleOption().fontMetrics.height();
        const qreal width = qMin(160.0, size().width() - 12);
        if (width > 0 && used >= 0) {
            painter->save();
            painter->setRenderHint(QPainter::Antialiasing);
            const QRectF track((size().width() - width) / 2, size().height() - line - 10, width, 5);
            auto ink = textColor(*widget);
            auto base = ink;
            base.setAlpha(38);
            painter->setPen(Qt::NoPen);
            painter->setBrush(base);
            painter->drawRoundedRect(track, 2.5, 2.5);
            painter->setBrush(used >= 0.9 ? QColor(207, 97, 63) : widget->palette().color(QPalette::Link));
            QRectF fill = track;
            fill.setWidth(track.width() * used);
            if (widget->layoutDirection() == Qt::RightToLeft) fill.moveRight(track.right());
            painter->drawRoundedRect(fill, 2.5, 2.5);
            const QString free = data().value("monetFree").toString();
            const auto label = i18nd("monet", "%1 free", free);
            painter->setPen(ink);
            const QFontMetrics fm(painter->font());
            painter->drawText(QRectF(2, size().height() - line - 2, size().width() - 4, line), Qt::AlignCenter,
                              fm.horizontalAdvance(label) <= size().width() - 4 ? label : fm.elidedText(free, Qt::ElideRight, size().width() - 4));
            painter->restore();
        }
    }

    bool clipAdditionalInfoBounds = false;''')
patch('src/views/dolphinview.cpp', '#include "dolphinview.h"', '#include "dolphinview.h"\n#include "../this-pc.h"')
patch('src/views/dolphinview.cpp', '        int folderCount = 0;\n        int fileCount = 0;\n        KIO::filesize_t totalFileSize = 0;\n\n        // Give a summary', '''        if (MonetComputer::isLanding(url())) {
            const auto selection = selectedItems();
            if (selection.size() == 1) {
                const auto item = selection.first();
                const QString free = m_model->data(m_model->index(item)).value("monetFree").toString();
                Q_EMIT statusBarTextChanged(free.isEmpty() ? item.text() : item.text() + QStringLiteral(" · ") + i18nd("monet", "%1 free", free));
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
