// SPDX-License-Identifier: GPL-3.0-or-later
#include "views/viewproperties.h"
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
