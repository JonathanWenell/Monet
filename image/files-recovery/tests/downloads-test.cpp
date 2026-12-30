// SPDX-License-Identifier: GPL-3.0-or-later
#include "views/viewproperties.h"
#include "kitemviews/kfileitemmodel.h"
#include "dolphin_generalsettings.h"
#include "this-pc.h"
#include "print-previews.h"
#include "monetfolderactions.h"
#include <QApplication>
#include <QDir>
#include <QDateTime>
#include <QFile>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTest>

class DownloadsTest : public QObject {
    Q_OBJECT
private Q_SLOTS:
    void printThumbnailerLeavesOfficeDocumentsAndPreferencesAlone() {
        const KFileItem print(QUrl::fromLocalFile("/tmp/part.3MF"));
        const KFileItem doc(QUrl::fromLocalFile("/tmp/notes.odt"));
        const KFileItem remote(QUrl(QStringLiteral("sftp://example.invalid/part.3mf")));
        const QStringList defaults{"opendocumentthumbnail", "monet-print", "imagethumbnail"};
        auto enabled = defaults;
        KFileItemList pending{print, doc, remote};
        const auto batch = MonetPrint::takeBatch(pending, enabled);
        QCOMPARE(batch.size(), 1);
        QCOMPARE(batch.constFirst().url(), print.url());
        QCOMPARE(enabled, QStringList({"monet-print", "imagethumbnail"}));
        enabled = defaults;
        QCOMPARE(MonetPrint::takeBatch(pending, enabled).size(), 2);
        QCOMPARE(enabled, defaults);
        QVERIFY(pending.isEmpty());
        enabled.removeAll("monet-print");
        pending = KFileItemList{doc, print};
        QCOMPARE(MonetPrint::takeBatch(pending, enabled).size(), 2);
        QVERIFY(enabled.contains("opendocumentthumbnail"));
    }

    void folderMenuIdentifiesTheCurrentDestination() {
        QTemporaryDir tools;
        QVERIFY(tools.isValid());
        QVERIFY(QFile::link(QStringLiteral("/bin/true"), tools.filePath(QStringLiteral("monet-files"))));
        const auto previous = qgetenv("PATH");
        qputenv("PATH", tools.path().toUtf8() + ':' + previous);
        const auto downloads = QStandardPaths::writableLocation(QStandardPaths::DownloadLocation);
        QMenu current, other, remote, home;
        monetFolderActions(&current, QUrl::fromLocalFile(downloads + "/"));
        monetFolderActions(&other, QUrl::fromLocalFile(QDir::homePath() + "/Another folder"));
        monetFolderActions(&remote, QUrl(QStringLiteral("sftp://host/incoming")));
        monetFolderActions(&home, QUrl::fromLocalFile(QDir::homePath() + "/"));
        qputenv("PATH", previous);
        QVERIFY(!current.actions().isEmpty() && !other.actions().isEmpty());
        QVERIFY(current.actions().first()->isChecked());
        QVERIFY(!current.actions().first()->isEnabled());
        QVERIFY(other.actions().first()->isEnabled());
        QVERIFY(other.actions().first()->statusTip().contains(downloads));
        QCOMPARE(other.actions().first()->text(), QStringLiteral("Set as download path"));
        QVERIFY(remote.actions().isEmpty());
        QCOMPARE(home.actions().first()->text(), QStringLiteral("Scan this folder"));
    }

    void upFromPersonalHomeOnlyUsesTheDefaultLandingPage() {
        const auto start = QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/monet/This PC");
        const auto home = QUrl::fromLocalFile(QDir::homePath() + "/");
        QVERIFY(MonetComputer::upToLanding(home, start));
        QVERIFY(!MonetComputer::upToLanding(home, home));
        QVERIFY(!MonetComputer::upToLanding(start, start));
        QVERIFY(!MonetComputer::upToLanding(QUrl::fromLocalFile(QDir::homePath() + "/Documents"), start));
        QVERIFY(!MonetComputer::upToLanding(QUrl("sftp://example.org" + QDir::homePath()), start));
    }

    void parentMenuFollowsUpEvenPastBookmarks() {
        const auto start = QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/monet/This PC");
        const auto home = QUrl::fromLocalFile(QDir::homePath());
        const auto folder = QUrl::fromLocalFile(QDir::homePath() + "/A & B/#1/");
        const auto parent = QUrl::fromLocalFile(QDir::homePath() + "/A & B");
        QCOMPARE(MonetComputer::parents(folder, start), QList<QUrl>({parent, home, start}));
        QVERIFY(MonetComputer::parents(start, start).isEmpty());
        QVERIFY(MonetComputer::parents(QUrl("sftp://host/folder"), start).isEmpty());
        QVERIFY(MonetComputer::parents(QUrl("file://host/folder"), start).isEmpty());
        QCOMPARE(MonetComputer::parents(folder, home).last(), QUrl::fromLocalFile("/"));
        const auto root = QUrl::fromLocalFile("/");
        QCOMPARE(MonetComputer::parents(QUrl::fromLocalFile("/opt"), start), QList<QUrl>({root, start}));
        QVERIFY(MonetComputer::systemRoot(root, start));
        QVERIFY(MonetComputer::upToLanding(root, start));
        QVERIFY(!MonetComputer::systemRoot(root, home));
        QVERIFY(!MonetComputer::upToLanding(root, home));
    }

    void upStopsAtNearestDisplayedDrive() {
        const auto start = QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/monet/This PC");
        const auto home = QUrl::fromLocalFile(QDir::homePath());
        const auto drive = QUrl::fromLocalFile("/run/media/player/Disk #1");
        const auto nested = QUrl::fromLocalFile(drive.toLocalFile() + "/USB");
        const auto child = QUrl::fromLocalFile(nested.toLocalFile() + "/A & B");
        const auto folder = QUrl::fromLocalFile(child.toLocalFile() + "/2026");
        const auto runtime = qEnvironmentVariable("XDG_RUNTIME_DIR") + "/monet";
        QVERIFY(QDir().mkpath(runtime));
        QFile index(runtime + "/this-pc-drives.json");
        const QJsonObject drives{{drive.toLocalFile(), "Foton & språk (2)"}, {nested.toLocalFile(), "Backup"},
                                 {"/tmp/../opt", "Invalid"}, {"/usr", ""}};
        const QJsonObject snapshot{{"page", start.toLocalFile()}, {"drives", drives}};
        QVERIFY(index.open(QIODevice::WriteOnly));
        index.write(QJsonDocument(snapshot).toJson());
        index.close();
        const auto labels = MonetComputer::driveLabels(folder, start);
        QCOMPARE(labels.size(), 2);
        QCOMPARE(labels.value(drive.toLocalFile()), QStringLiteral("Foton & språk (2)"));
        QCOMPARE(MonetComputer::parents(folder, start, labels), QList<QUrl>({child, nested, start}));
        QVERIFY(MonetComputer::upToLanding(drive, start));
        QVERIFY(MonetComputer::upToLanding(QUrl::fromLocalFile(nested.toLocalFile() + "/"), start));
        QVERIFY(!MonetComputer::upToLanding(QUrl::fromLocalFile(drive.toLocalFile() + "-copy"), start));
        QVERIFY(!MonetComputer::upToLanding(drive, home));
        QVERIFY(!MonetComputer::upToLanding(QUrl("file://host/run/media/player/Disk%20%231"), start));
        QCOMPARE(MonetComputer::parents(folder, home).last(), QUrl::fromLocalFile("/"));
        QVERIFY(index.open(QIODevice::WriteOnly | QIODevice::Truncate));
        index.write("{");
        index.close();
        QVERIFY(!MonetComputer::upToLanding(drive, start));
        QVERIFY(index.remove());
        QVERIFY(!MonetComputer::upToLanding(nested, start));
        QCOMPARE(MonetComputer::parents(child, start).at(1), drive);
    }

    void thisPcGroupsFoldersAndDrivesWithoutChangingDocuments() {
        GeneralSettings::setGlobalViewProps(true);
        const auto location = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/monet/This PC";
        QVERIFY(QDir().mkpath(location));
        auto link = [&](const QString &name, const QByteArray &group) {
            QFile file(location + "/" + name);
            QVERIFY(file.open(QIODevice::WriteOnly));
            file.write("[Desktop Entry]\nType=Link\nX-Monet-ThisPC=1\nX-Monet-Group=" + group
                       + "\nName=" + name.toUtf8() + "\nURL=file:///\n");
        };
        link("Archive disk", "drives");
        link("Pictures", "folders");
        link("Downloads", "folders");
        link("Art", "pinned");
        QFile note(location + "/Keep.txt");
        QVERIFY(note.open(QIODevice::WriteOnly));
        note.write("Personal file");
        note.close();
        const auto url = QUrl::fromLocalFile(location + "/");
        {
            ViewProperties computer(url);
            QCOMPARE(computer.viewMode(), DolphinView::IconsView);
            QVERIFY(computer.groupedSorting());
            QVERIFY(!computer.previewsShown());
            KFileItemModel listing;
            listing.setSortRole("text");
            listing.setGroupedSorting(true);
            listing.loadDirectory(url);
            QTRY_COMPARE_WITH_TIMEOUT(listing.count(), 5, 10000);
            QCOMPARE(listing.fileItem(0).name(), QString("Downloads"));
            QCOMPARE(listing.fileItem(1).name(), QString("Pictures"));
            QCOMPARE(listing.fileItem(2).name(), QString("Art"));
            QCOMPARE(listing.fileItem(3).name(), QString("Archive disk"));
            QCOMPARE(listing.fileItem(4).name(), QString("Keep.txt"));
            // Dolphin 26.12 builds the URL role on demand, alongside our drive roles.
            for (int row = 0; row < listing.count(); ++row) {
                QCOMPARE(listing.data(row).value("url").toUrl(), listing.fileItem(row).url());
            }
            QVERIFY(!listing.data(0).contains("monetUsed"));
            QVERIFY(!listing.data(2).contains("monetUsed"));
            QVERIFY(!listing.data(4).contains("monetUsed"));
            QTRY_VERIFY_WITH_TIMEOUT(!listing.data(3).value("monetFree").toString().isEmpty(), 5000);
            QCOMPARE(listing.data(3).value("monetPath").toString(), QStringLiteral("/"));
            const auto summary = listing.data(3).value("monetSpace").toString();
            QVERIFY(summary.contains(listing.data(3).value("monetFree").toString()));
            QVERIFY(summary.contains(QStringLiteral("free of")));
            QVERIFY(listing.data(3).value("monetUsed").toDouble() >= 0);
            QVERIFY(listing.data(3).value("monetUsed").toDouble() <= 1);
            const auto groups = listing.groups();
            QCOMPARE(groups.size(), 4);
            QCOMPARE(groups.at(0).first, 0);
            QCOMPARE(groups.at(1).first, 2);
            QCOMPARE(groups.at(2).first, 3);
            QCOMPARE(groups.at(3).first, 4);
            computer.setGroupedSorting(false);
            computer.save();
        }
        ViewProperties reopened(url);
        QVERIFY(!reopened.groupedSorting());
        QVERIFY(!QFile::exists(location + "/.directory"));
        ViewProperties global(QUrl{});
        QVERIFY(!global.groupedSorting());
    }

    void disconnectedDriveNeverReportsTheParentVolume() {
        const auto location = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/monet/This PC";
        QVERIFY(QDir().mkpath(location));
        QFile link(location + "/Camera");
        QVERIFY(link.open(QIODevice::WriteOnly));
        link.write("[Desktop Entry]\nType=Link\nX-Monet-ThisPC=1\nX-Monet-Group=drives\n"
                   "Name=Camera\nURL=file:///tmp/Camera%20disk\nX-Monet-MountId=12345678\n");
        link.close();
        const QUrl target = QUrl::fromLocalFile("/tmp/Camera disk");
        QUrl drive;
        MonetComputer::MountId mount{};
        QCOMPARE(MonetComputer::group(link.fileName(), &drive, &mount), MonetComputer::Drives);
        QCOMPARE(drive, target);
        QCOMPARE(mount.first, 12345678ULL);
        QVERIFY(!MonetComputer::mounted(drive, mount));
        QVERIFY(!MonetComputer::mounted(drive, {}));
        KFileItemModel listing;
        listing.loadDirectory(QUrl::fromLocalFile(location));
        const auto file = QUrl::fromLocalFile(link.fileName());
        QTRY_VERIFY_WITH_TIMEOUT(listing.index(file) >= 0, 5000);
        const auto values = listing.data(listing.index(file));
        QCOMPARE(values.value("monetPath").toString(), target.toLocalFile());
        QCOMPARE(values.value("monetSpace").toString(), QStringLiteral("Unavailable"));
        QVERIFY(values.value("monetFree").toString().isEmpty());
        QCOMPARE(values.value("monetUsed").toDouble(), -1.);
        QVERIFY(link.remove());
    }

    void explorerChoicesAreSeparateFromMonetAndThisPC() {
        GeneralSettings::setGlobalViewProps(true);
        auto config = KSharedConfig::openConfig()->group(QStringLiteral("Monet"));
        QVERIFY(!MonetComputer::explorerLayout());
        const auto folder = QUrl::fromLocalFile(QDir::homePath() + "/Documents");
        const auto start = QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/monet/This PC");
        const auto previous = ViewProperties(folder).visibleRoles();
        const bool previousPreviews = ViewProperties(folder).previewsShown();
        const auto landingMode = ViewProperties(start).viewMode();
        config.writeEntry("ExplorerLayout", true);
        {
            ViewProperties explorer(folder);
            QCOMPARE(explorer.viewMode(), DolphinView::DetailsView);
            QCOMPARE(explorer.visibleRoles(), QList<QByteArray>({"text", "modificationtime", "type", "size"}));
            QVERIFY(explorer.sortFoldersFirst());
            QVERIFY(!explorer.groupedSorting());
            QVERIFY(explorer.previewsShown());
            explorer.setPreviewsShown(false);
            const QList<int> manual{311, 171, 139, 102};
            explorer.setHeaderColumnWidths(manual);
            explorer.save();
            QCOMPARE(ViewProperties(folder).headerColumnWidths(), manual);
            explorer.setViewMode(DolphinView::CompactView);
            explorer.save();
        }
        QCOMPARE(ViewProperties(start).viewMode(), landingMode);
        QCOMPARE(ViewProperties(folder).viewMode(), DolphinView::CompactView);
        QVERIFY(!ViewProperties(folder).previewsShown());
        config.writeEntry("ExplorerLayout", false);
        QCOMPARE(ViewProperties(folder).visibleRoles(), previous);
        QCOMPARE(ViewProperties(folder).previewsShown(), previousPreviews);
        QVERIFY(!QFile::exists(folder.toLocalFile() + "/.directory"));
    }

    void dateDefaultDoesNotChangeOtherFolders() {
        GeneralSettings::setGlobalViewProps(true);
        GeneralSettings::self()->save();
        {
            ViewProperties global(QUrl{});
            global.setSortRole("text");global.setSortOrder(Qt::AscendingOrder);
            global.setViewMode(DolphinView::DetailsView);global.setPreviewsShown(true);
            global.save();
        }
        const auto location=QStandardPaths::writableLocation(QStandardPaths::DownloadLocation);
        QVERIFY(location.endsWith("Incoming photos"));
        QVERIFY(QDir().mkpath(location));
        const auto url=QUrl::fromLocalFile(location+"/");
        {
            ViewProperties download(url);
            QCOMPARE(download.sortRole(),QByteArray("modificationtime"));
            QCOMPARE(download.sortOrder(),Qt::DescendingOrder);
            QCOMPARE(download.viewMode(),DolphinView::DetailsView);
            QVERIFY(download.previewsShown());
            QVERIFY(!download.groupedSorting());
            QVERIFY(!download.sortFoldersFirst());
            download.save();
        }
        {
            ViewProperties other(QUrl::fromLocalFile(QDir::homePath()+"/Documents"));
            QCOMPARE(other.sortRole(),QByteArray("text"));
            QCOMPARE(other.sortOrder(),Qt::AscendingOrder);
        }
        // Exercise the real listing/model too: newest first must win over the
        // opposite alphabetical order, including on an initial folder open.
        for(const auto &pair:{std::pair{"aaa-old.txt",1700000000LL},{"zzz-new.txt",1760000000LL}}) {
            QFile file(location+"/"+pair.first);QVERIFY(file.open(QIODevice::WriteOnly));
            file.write("A disposable download\n");
            QVERIFY(file.setFileTime(QDateTime::fromSecsSinceEpoch(pair.second),QFileDevice::FileModificationTime));
        }
        {
            DolphinView view(url,nullptr);view.resize(1000,600);view.show();
            QTRY_COMPARE_WITH_TIMEOUT(view.items().size(),2,10000);
            QTRY_COMPARE_WITH_TIMEOUT(view.items().first().name(),QString("zzz-new.txt"),10000);
            QCOMPARE(view.sortRole(),QByteArray("modificationtime"));
            QCOMPARE(view.sortOrder(),Qt::DescendingOrder);
            if(const auto evidence=qEnvironmentVariable("MONET_FILES_EVIDENCE");!evidence.isEmpty())
                QVERIFY(view.grab().save(evidence));
        }
        // A deliberate later choice is remembered only for Downloads.
        {
            ViewProperties download(url);download.setSortRole("size");download.save();
        }
        // Opening without a trailing slash must use the same private settings.
        ViewProperties reopened(QUrl::fromLocalFile(location));
        QCOMPARE(reopened.sortRole(),QByteArray("size"));
        ViewProperties recent(QUrl(QStringLiteral("recentlyused:/")));
        QVERIFY(recent.groupedSorting());
        ViewProperties global(QUrl{});QCOMPARE(global.sortRole(),QByteArray("text"));
        QVERIFY(!QFile::exists(location+"/.directory"));
    }
};
int main(int argc,char **argv) {
    QTemporaryDir tmp;if(!tmp.isValid())return 2;
    for(const auto &pair:{std::pair{"HOME","home"},{"XDG_CONFIG_HOME","config"},{"XDG_DATA_HOME","data"},{"XDG_CACHE_HOME","cache"},{"XDG_RUNTIME_DIR","runtime"}}) {
        auto path=tmp.path()+"/"+pair.second;QDir().mkpath(path);qputenv(pair.first,path.toUtf8());
    }
    QFile::setPermissions(qEnvironmentVariable("XDG_RUNTIME_DIR"), QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
    QFile dirs(qEnvironmentVariable("XDG_CONFIG_HOME")+"/user-dirs.dirs");
    if(!dirs.open(QIODevice::WriteOnly))return 2;
    dirs.write("XDG_DOWNLOAD_DIR=\"$HOME/Incoming photos\"\n");dirs.close();
    QApplication app(argc,argv);DownloadsTest test;return QTest::qExec(&test,argc,argv);
}
#include "downloads-test.moc"
