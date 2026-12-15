// SPDX-License-Identifier: GPL-3.0-or-later
#include "views/viewproperties.h"
#include "kitemviews/kfileitemmodel.h"
#include "dolphin_generalsettings.h"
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
            QTRY_COMPARE_WITH_TIMEOUT(listing.count(), 4, 10000);
            QCOMPARE(listing.fileItem(0).name(), QString("Downloads"));
            QCOMPARE(listing.fileItem(1).name(), QString("Pictures"));
            QCOMPARE(listing.fileItem(2).name(), QString("Archive disk"));
            QCOMPARE(listing.fileItem(3).name(), QString("Keep.txt"));
            QVERIFY(!listing.data(0).contains("monetUsed"));
            QVERIFY(!listing.data(3).contains("monetUsed"));
            QTRY_VERIFY_WITH_TIMEOUT(!listing.data(2).value("monetFree").toString().isEmpty(), 5000);
            QVERIFY(listing.data(2).value("monetUsed").toDouble() >= 0);
            QVERIFY(listing.data(2).value("monetUsed").toDouble() <= 1);
            const auto groups = listing.groups();
            QCOMPARE(groups.size(), 3);
            QCOMPARE(groups.at(0).first, 0);
            QCOMPARE(groups.at(1).first, 2);
            QCOMPARE(groups.at(2).first, 3);
            computer.setGroupedSorting(false);
            computer.save();
        }
        ViewProperties reopened(url);
        QVERIFY(!reopened.groupedSorting());
        QVERIFY(!QFile::exists(location + "/.directory"));
        ViewProperties global(QUrl{});
        QVERIFY(!global.groupedSorting());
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
        ViewProperties reopened(url);QCOMPARE(reopened.sortRole(),QByteArray("size"));
        ViewProperties global(QUrl{});QCOMPARE(global.sortRole(),QByteArray("text"));
        QVERIFY(!QFile::exists(location+"/.directory"));
    }
};
int main(int argc,char **argv) {
    QTemporaryDir tmp;if(!tmp.isValid())return 2;
    for(const auto &pair:{std::pair{"HOME","home"},{"XDG_CONFIG_HOME","config"},{"XDG_DATA_HOME","data"},{"XDG_CACHE_HOME","cache"}}) {
        auto path=tmp.path()+"/"+pair.second;QDir().mkpath(path);qputenv(pair.first,path.toUtf8());
    }
    QFile dirs(qEnvironmentVariable("XDG_CONFIG_HOME")+"/user-dirs.dirs");
    if(!dirs.open(QIODevice::WriteOnly))return 2;
    dirs.write("XDG_DOWNLOAD_DIR=\"$HOME/Incoming photos\"\n");dirs.close();
    QApplication app(argc,argv);DownloadsTest test;return QTest::qExec(&test,argc,argv);
}
#include "downloads-test.moc"
