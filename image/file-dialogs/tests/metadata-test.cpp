// SPDX-License-Identifier: GPL-3.0-or-later
#include <KFileWidget>
#include <KDirOperator>
#include <QApplication>
#include <QAbstractItemDelegate>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QHeaderView>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPaintEngine>
#include <QPainter>
#include <QTemporaryDir>
#include <QTest>
#include <QTreeView>

// Capture the text actually submitted by KFileItemDelegate's QTextLayout,
// including any ellipsis; comparing sizeHint to itself would miss this bug.
class TextEngine : public QPaintEngine {
public:
    TextEngine() : QPaintEngine(AllFeatures) {}
    bool begin(QPaintDevice *) override { return true; }
    bool end() override { return true; }
    void updateState(const QPaintEngineState &) override {}
    void drawPixmap(const QRectF &,const QPixmap &,const QRectF &) override {}
    void drawTextItem(const QPointF &,const QTextItem &item) override { text+=item.text(); }
    Type type() const override { return User; }
    QString text;
};
class TextSurface : public QPaintDevice {
public:
    mutable TextEngine engine;
    QPaintEngine *paintEngine() const override { return &engine; }
    int metric(PaintDeviceMetric m) const override {
        switch(m) {
        case PdmWidth:return 1600;
        case PdmHeight:return 1000;
        case PdmDpiX:case PdmDpiY:case PdmPhysicalDpiX:case PdmPhysicalDpiY:return 96;
        case PdmDepth:return 32;
        case PdmDevicePixelRatio:return 1;
        case PdmDevicePixelRatioScaled:return devicePixelRatioFScale();
        default:return 0;
        }
    }
};
class DialogTest : public QObject {
    Q_OBJECT
private Q_SLOTS:
    void metadataAndPreviews() {
        if(const auto size=qEnvironmentVariableIntValue("MONET_TEST_FONT_SIZE");size>0)
            QApplication::setFont(QFont("Inter",size));
        QTemporaryDir tmp;QVERIFY(tmp.isValid());
        QDir dir(tmp.path());QVERIFY(dir.mkdir("A folder"));
        for(const auto &name: {"A folder/one.txt","A folder/two.txt","installer.zip"}) {
            QFile file(dir.filePath(name));QVERIFY(file.open(QIODevice::WriteOnly));
            file.write(QByteArray(123456,'x'));
            file.setFileTime(QDateTime::fromSecsSinceEpoch(1765100000),QFileDevice::FileModificationTime);
        }
        QImage picture(128,96,QImage::Format_RGB32);picture.fill(QColor("#08b8ad"));
        {QPainter p(&picture);p.fillRect(QRect(64,0,64,96),QColor("#fa684a"));}
        QVERIFY(picture.save(dir.filePath("Picture.png")));
        KFileWidget picker(QUrl::fromLocalFile(tmp.path()));
        picker.resize(1200,650);picker.show();
        auto op=picker.dirOperator();op->setViewMode(KFile::DetailTree);op->setInlinePreviewShown(true);op->setIconSize(48);
        auto view=qobject_cast<QTreeView *>(op->view());QVERIFY(view);
        QTRY_COMPARE_WITH_TIMEOUT(view->model()->rowCount(),3,10000);
        QTest::qWait(300);
        QJsonArray rows;
        for(int r=0;r<3;r++) {
            QJsonArray cells;
            for(int c=1;c<3;c++) {
                const auto index=view->model()->index(r,c);
                QStyleOptionViewItem option;option.initFrom(view);option.widget=view;
                option.font=view->font();option.fontMetrics=QFontMetrics(view->font());
                option.rect=view->visualRect(index);option.decorationPosition=QStyleOptionViewItem::Left;
                option.decorationSize=QSize(-1,-1);option.textElideMode=Qt::ElideMiddle;
                TextSurface surface;QPainter painter(&surface);view->itemDelegate()->paint(&painter,option,index);painter.end();
                const auto text=surface.engine.text;
                cells.append(QJsonObject{{"painted",text},{"columnWidth",view->columnWidth(c)}});
                QVERIFY2(!text.isEmpty(),"No text reached the painter");
                QVERIFY2(!text.contains(QChar(0x2026)) && !text.contains("..."),qPrintable("Clipped metadata: "+text));
            }
            rows.append(cells);
        }
        auto hasPreview=[&] {
            for(int r=0;r<view->model()->rowCount();r++) {
                const auto index=view->model()->index(r,0);
                if(index.data().toString()!="Picture.png")continue;
                const auto image=qvariant_cast<QIcon>(index.data(Qt::DecorationRole)).pixmap(48,48).toImage();
                int teal=0,coral=0;
                for(int y=0;y<image.height();y++)for(int x=0;x<image.width();x++) {
                    const auto pixel=image.pixelColor(x,y);
                    if(pixel.name()=="#08b8ad")teal++;
                    if(pixel.name()=="#fa684a")coral++;
                }
                return teal>100 && coral>100;
            }
            return false;
        };
        QTRY_VERIFY_WITH_TIMEOUT(hasPreview(),10000);
        const auto evidence=qEnvironmentVariable("MONET_DIALOG_EVIDENCE");
        if(!evidence.isEmpty()) {
            QVERIFY(QDir().mkpath(evidence));picker.grab().save(evidence+"/picker.png");
            QFile report(evidence+"/result.json");QVERIFY(report.open(QIODevice::WriteOnly));
            report.write(QJsonDocument(QJsonObject{{"ok",true},{"rows",rows},{"imageThumbnail",true}}).toJson());
        }
    }
};
QTEST_MAIN(DialogTest)
#include "metadata-test.moc"
