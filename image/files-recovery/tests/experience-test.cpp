// SPDX-License-Identifier: GPL-3.0-or-later
#include "../experience.h"
#include "../explorer-metrics.h"
#include "../explorer-tabs.h"
#include <QFile>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTest>
#include <QSignalSpy>
#include <QScreen>

class DolphinView : public QWidget { Q_OBJECT public: using QWidget::QWidget; };

class ExperienceTest : public QObject {
    Q_OBJECT
private Q_SLOTS:
    void initTestCase() { QStandardPaths::setTestModeEnabled(true); }
    void explorerCloseButtonsStayInsideTheirOwnTab()
    {
        using MonetExplorer::TabStyle;
        MonetFilesExperience filter(this, [] {});
        for (auto direction : {Qt::LeftToRight, Qt::RightToLeft}) {
            QTabBar bar;
            bar.setProperty("monetExplorerTabs", true);
            bar.setLayoutDirection(direction);
            bar.setTabsClosable(true);
            bar.setExpanding(false);
            bar.setUsesScrollButtons(true);
            bar.addTab(QStringLiteral("Desktop"));
            bar.setTabData(0, QStringLiteral("/home/Desktop"));
            bar.setStyle(new TabStyle(&bar));
            bar.setStyleSheet(TabStyle::buttonSheet(false));
            bar.addTab(QString(120, QLatin1Char('x')));
            bar.setTabData(1, QStringLiteral("/home/Travel photographs and documents from past summers"));
            bar.addTab(QStringLiteral("Desktop"));
            bar.setTabData(2, QStringLiteral("/home/Archive/Desktop"));
            bar.resize(800, TabStyle::tabHeight(bar.fontMetrics()));
            bar.show();
            QSignalSpy closed(&bar, &QTabBar::tabCloseRequested);
            const auto side = static_cast<QTabBar::ButtonPosition>(bar.style()->styleHint(QStyle::SH_TabBar_CloseButtonPosition, nullptr, &bar));
            for (int current : {1, 0, 2}) {
                bar.resize(current == 1 ? 800 : 450, bar.height());
                bar.setCurrentIndex(current);
                QCoreApplication::processEvents();
                for (int i = 0; i < bar.count(); ++i) {
                    auto *button = bar.tabButton(i, side);
                    QVERIFY(button);
                    const auto tab = bar.tabRect(i);
                    const auto hit = button->geometry();
                    QVERIFY(hit.width() >= 24 && hit.height() >= 24);
                    QVERIFY(tab.adjusted(6, 3, -6, -3).contains(hit));
                    QVERIFY(qAbs(hit.center().y() - tab.center().y()) <= 1);
                    QCOMPARE(bar.tabAt(hit.center()), i);
                    QPoint beside = hit.center();
                    beside.setX(hit.center().x() > tab.center().x() ? hit.left() - 3 : hit.right() + 3);
                    QTest::mouseClick(&bar, Qt::LeftButton, {}, beside);
                    QCOMPARE(bar.currentIndex(), i);
                    QVERIFY(closed.isEmpty());
                    QTest::mouseClick(button, Qt::LeftButton);
                    QCOMPARE(closed.size(), 1);
                    QCOMPARE(closed.takeFirst().first().toInt(), i);
                }
            }
            bar.resize(554, bar.height());
            while (bar.count() < 8) bar.addTab(QStringLiteral("Downloads"));
            bar.setCurrentIndex(bar.count() - 1);
            QCoreApplication::processEvents();
            for (int i = bar.count() - 3; i < bar.count(); ++i) {
                const auto tab = bar.tabRect(i);
                QVERIFY(bar.rect().contains(tab));
                QVERIFY(tab.adjusted(6, 3, -6, -3).contains(bar.tabButton(i, side)->geometry()));
            }
            const auto first = QStyle::visualRect(direction, bar.rect(), bar.tabRect(bar.count() - 3));
            QVERIFY(first.left() >= 0 && first.left() < 6);
            while (bar.count() > 3) bar.removeTab(bar.count() - 1);
            bar.addTab(QStringLiteral("USB #1"));
            bar.setTabData(3, QStringLiteral("/media/USB #1"));
            QPixmap folder(18, 18);
            folder.fill(Qt::yellow);
            for (int i = 0; i < bar.count(); ++i) bar.setTabIcon(i, QIcon(folder));
            for (const int width : {1440, 960, 720, 604, 720}) {
                bar.resize(width - 56, bar.height());
                QCoreApplication::processEvents();
                for (int i = 0; i < bar.count(); ++i) {
                    auto *button = bar.tabButton(i, side);
                    QVERIFY(button && button->isVisible());
                    const auto tab = bar.tabRect(i);
                    QVERIFY(bar.rect().contains(tab));
                    QVERIFY(tab.adjusted(6, 3, -6, -3).contains(button->geometry()));
                    QCOMPARE(bar.childAt(button->geometry().center()), button);
                }
            }
            connect(&bar, &QTabBar::tabCloseRequested, &bar, &QTabBar::removeTab);
            for (int index : {2, 0, 1, 0}) {
                QStringList expected;
                for (int i = 0; i < bar.count(); ++i) {
                    if (i != index) expected << bar.tabData(i).toString();
                }
                QTest::mouseClick(bar.tabButton(index, side), Qt::LeftButton);
                QCoreApplication::processEvents();
                QCOMPARE(closed.size(), 1);
                QCOMPARE(closed.takeFirst().first().toInt(), index);
                QCOMPARE(bar.count(), expected.size());
                for (int i = 0; i < bar.count(); ++i) QCOMPARE(bar.tabData(i).toString(), expected[i]);
            }
        }
    }
    void explorerCommandsUseMeasuredWidths()
    {
        const auto narrow = MonetExplorer::commands(520, 36, 55, 100, 54);
        QVERIFY(narrow.overflow > 0 && !narrow.showNew);
        const auto wide = MonetExplorer::commands(960, 36, 55, 100, 54);
        QVERIFY(wide.showLayout && wide.showView && wide.showNew && !wide.overflow);
        const auto translated = MonetExplorer::commands(760, 36, 90, 180, 90);
        QVERIFY(translated.showNew && !translated.showView && !translated.showLayout);
    }
    void explorerSizesFollowTheAvailablePane()
    {
        for (const int line : {14, 18, 24, 32}) {
            for (int window = 480; window <= 2500; window += 7) {
                const int sidebar = MonetExplorer::sidebarWidth(window, line);
                QVERIFY(sidebar <= window / 4);
                const int room = window - sidebar - 32;
                const auto c = MonetExplorer::columns(room, line, 10 * line, 5 * line);
                QCOMPARE(c.name + c.modified + c.type + c.size, room);
                QVERIFY(c.name >= 9 * line);
                if (c.type) QVERIFY(c.modified > 0);
                if (c.modified) QVERIFY(c.size > 0);
            }
        }
        const auto narrow = MonetExplorer::columns(320, 20, 200, 100);
        QCOMPARE(narrow.type, 0);
        QCOMPARE(narrow.modified, 0);
        QCOMPARE(narrow.size, 100);
        const auto wide = MonetExplorer::columns(960, 20, 200, 100);
        QVERIFY(wide.type > 0);
        QCOMPARE(wide.modified, 200);
        QCOMPARE(wide.size, 100);
    }
    void addressBarDecodesOnlyExplicitLocalLinksOnce()
    {
        QCOMPARE(MonetLocalAddress::localPath("file:///media/USB%20%231/H%C3%A4mtningar"),
                 QStringLiteral("/media/USB #1/Hämtningar"));
        QCOMPARE(MonetLocalAddress::localPath("file:///home/100%2520"),
                 QStringLiteral("/home/100%20"));
        for (const auto input : {"/home/100%20", "file:///tmp/normal", "file:///tmp/100%",
                                 "file://host/share/a%20b", "sftp://host/share/a%20b", "file:////server/a%20b",
                                 "file:///tmp/a%20b#test", "file:///tmp/a%20b?x", "file:///tmp/a%00b",
                                 "file:///tmp/%2Fchild", "file:///tmp/a%0Ab", "file:///tmp/%ff"}) {
            QVERIFY2(MonetLocalAddress::localPath(input).isEmpty(), input);
        }
    }

    void returnSubmitsTheDecodedLocationThroughTheNativeEditor()
    {
        QTemporaryDir root;
        QVERIFY(root.isValid());
        const auto path = root.filePath(QStringLiteral("USB #1/Hämtningar"));
        QVERIFY(QDir().mkpath(path));
        KUrlNavigator bar(nullptr, QUrl::fromLocalFile(root.path()), nullptr);
        MonetLocalAddress filter(&bar);
        bar.setUrlEditable(true);
        bar.show();
        const auto link = QUrl::fromLocalFile(path).toString(QUrl::FullyEncoded);
        bar.editor()->lineEdit()->setText(link);
        QTest::keyClick(bar.editor(), Qt::Key_Return);
        QTRY_COMPARE(bar.locationUrl().adjusted(QUrl::StripTrailingSlash).toLocalFile(), path);
    }

    void keepBothUsesNativeNamingAndPreservesFiles()
    {
        QTemporaryDir folder;
        QVERIFY(folder.isValid());
        const auto source = folder.filePath(QStringLiteral("source.txt"));
        const auto destination = folder.filePath(QStringLiteral("report.txt"));
        for (const auto &path : {source, destination}) {
            QFile file(path); QVERIFY(file.open(QIODevice::WriteOnly)); file.write("original");
        }
        KIO::RenameDialog dialog(nullptr, QStringLiteral("Conflict"), QUrl::fromLocalFile(source),
            QUrl::fromLocalFile(destination), KIO::RenameDialog_Overwrite, 8, 8);
        MonetFilesExperience::improveConflict(&dialog);
        MonetFilesExperience::improveConflict(&dialog);
        const auto buttons = dialog.findChildren<QPushButton *>(QStringLiteral("monetKeepBoth"));
        QCOMPARE(buttons.size(), 1);
        if (!qEnvironmentVariable("MONET_FILES_NATIVE_CAPTURE").isEmpty()) {
            dialog.show(); QTest::qWait(100);
            QVERIFY(dialog.grab().save(qEnvironmentVariable("MONET_FILES_NATIVE_CAPTURE")));
        }
        buttons[0]->click();
        QCOMPARE(dialog.result(), int(KIO::Result_Rename));
        QVERIFY(dialog.newDestUrl().toLocalFile() != destination);
        QVERIFY(!QFile::exists(dialog.newDestUrl().toLocalFile()));
        QFile file(destination); QVERIFY(file.open(QIODevice::ReadOnly)); QCOMPARE(file.readAll(), QByteArray("original"));
    }
    void spacePreviewsViewButDoesNotTakeTextInput()
    {
        int previews = 0;
        MonetFilesExperience filter(this, [&] { ++previews; });
        DolphinView view;
        QVBoxLayout layout(&view);
        QWidget viewport; viewport.setFocusPolicy(Qt::StrongFocus); layout.addWidget(&viewport);
        QLineEdit rename; layout.addWidget(&rename);
        view.show(); view.activateWindow(); viewport.setFocus(); QTest::qWait(50);
        QTest::keyClick(&viewport, Qt::Key_Space);
        QCOMPARE(previews, 1);
        QTest::keyClick(&viewport, Qt::Key_Space, Qt::ControlModifier);
        QCOMPARE(previews, 1);
        rename.setFocus(); QTest::qWait(10); QTest::keyClick(&rename, Qt::Key_Space);
        QCOMPARE(previews, 1); QCOMPARE(rename.text(), QStringLiteral(" "));
    }

    void tabCloseAcceptsPaddingAndRetainsNativeButton()
    {
        MonetFilesExperience filter(this, [] {});
        QTabBar bar; bar.setTabsClosable(true);
        bar.resize(qMin(600, QGuiApplication::primaryScreen()->availableGeometry().width() - 40), 64);
        bar.addTab(QStringLiteral("Downloads")); bar.addTab(QStringLiteral("Monet"));
        bar.show(); QTest::qWait(40);
        QSignalSpy closed(&bar, &QTabBar::tabCloseRequested);
        for (auto direction : {Qt::LeftToRight, Qt::RightToLeft}) {
            bar.setLayoutDirection(direction); bar.moveTab(0, 1); QTest::qWait(20);
            for (int index = 0; index < bar.count(); ++index) {
                auto button = qobject_cast<QAbstractButton *>(bar.tabButton(index, QTabBar::RightSide));
                if (!button) button = qobject_cast<QAbstractButton *>(bar.tabButton(index, QTabBar::LeftSide));
                QVERIFY(button); const auto geometry = button->geometry();
                const QPoint point(geometry.left() - 5, geometry.center().y());
                QVERIFY(bar.tabRect(index).contains(point)); QVERIFY(!geometry.contains(point));
                QTest::mouseMove(&bar, point); QTest::qWait(20);
                QVERIFY(button->underMouse());
                QTest::mousePress(&bar, Qt::LeftButton, {}, point); QVERIFY(button->isDown());
                QTest::mouseRelease(&bar, Qt::LeftButton, {}, point);
                QCOMPARE(closed.takeFirst().at(0).toInt(), index);
                QCOMPARE(button->geometry(), geometry); // icon and painted target did not grow
            }
        }
    }

    void tabCloseDragAwayCancelsAndTabBodyStillSelects()
    {
        MonetFilesExperience filter(this, [] {});
        QTabBar bar; bar.setTabsClosable(true);
        bar.resize(qMin(600, QGuiApplication::primaryScreen()->availableGeometry().width() - 40), 64);
        bar.addTab(QStringLiteral("Downloads")); bar.addTab(QStringLiteral("Monet"));
        bar.show(); QTest::qWait(40);
        auto button = qobject_cast<QAbstractButton *>(bar.tabButton(1, QTabBar::RightSide));
        QVERIFY(button); QSignalSpy closed(&bar, &QTabBar::tabCloseRequested);
        const QPoint point(button->x() - 5, button->geometry().center().y());
        QTest::mousePress(&bar, Qt::LeftButton, {}, point); QVERIFY(button->isDown());
        QTest::mouseMove(&bar, bar.tabRect(0).center());
        QTest::mouseRelease(&bar, Qt::LeftButton, {}, bar.tabRect(0).center());
        QVERIFY(!button->isDown()); QCOMPARE(closed.count(), 0);
        QTest::mouseClick(&bar, Qt::LeftButton, {}, bar.tabRect(1).center());
        QCOMPARE(bar.currentIndex(), 1); QCOMPARE(closed.count(), 0);
    }
};
QTEST_MAIN(ExperienceTest)
#include "experience-test.moc"
