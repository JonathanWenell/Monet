// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "explorer-metrics.h"
#include "explorer-tabs.h"
#include "dolphintabbar.h"
#include "this-pc.h"
#include <QDockWidget>
#include <QLineEdit>
#include <KUrlNavigator>
#include <QMainWindow>
#include <QPointer>
#include <QProxyStyle>
#include <QTabBar>
#include <QTabWidget>
#include <QToolBar>
#include <QToolButton>

#include <KFilePlacesModel>
#include <QListView>
#include <QPainter>
#include <QStyledItemDelegate>
#include <QStyleOption>
#include <functional>

namespace MonetExplorer
{
// A style can give the navigator a different height from its size hint.
// Follow the laid-out field, including changes to fonts and edit mode.
class SearchField final : public QLineEdit
{
public:
    using QLineEdit::QLineEdit;

    void follow(KUrlNavigator *address)
    {
        if (!address || address == m_address) return;
        if (m_address) m_address->removeEventFilter(this);
        m_address = address;
        address->installEventFilter(this);
        setFixedHeight(address->isVisible() ? address->height() : address->sizeHint().height());
    }

    bool eventFilter(QObject *watched, QEvent *event) override
    {
        if (watched == m_address && (event->type() == QEvent::Resize || event->type() == QEvent::Show))
            setFixedHeight(m_address->height());
        return QLineEdit::eventFilter(watched, event);
    }
private:
    QPointer<KUrlNavigator> m_address;
};

// Original line icons on a 24 px grid. Render once per palette for crisp
// small buttons and high-DPI displays without changing the desktop theme.
inline QIcon symbol(const QString &name, const QPalette &palette)
{
    static const QHash<QString, QByteArray> paths{
        {"go_back", "M20 12H4m7-7-7 7 7 7"},
        {"go_forward", "M4 12h16m-7-7 7 7-7 7"},
        {"go_up", "M12 20V4m-7 7 7-7 7 7"},
        {"refresh", "M20 10a8 8 0 1 0-1 6M20 4v6h-6"},
        {"new", "M12 7v10M7 12h10M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0"},
        {"new_tab", "M12 4v16M4 12h16"},
        {"edit_cut", "M9 15 18 3M6 3l12 12M9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M21 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0"},
        {"edit_copy", "M10 3h8a2 2 0 0 1 2 2v10H10a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M4 8v10a3 3 0 0 0 3 3h9"},
        {"edit_paste", "M9 4H6a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-3M9 2h6v5H9z"},
        {"renamefile", "M9 3h6m-3 0v18m-3 0h6M8 7H3v10h5m8-10h5v10h-5"},
        {"movetotrash", "M3 6h18M9 3h6M6 6l1 15h10l1-15M10 10v7m4-7v7"},
        {"sort", "M7 20V4L3 8m4-4 4 4M17 4v16l4-4m-4 4-4-4"},
        {"view", "M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12"},
        {"show_folders_panel", "M3 5h18v14H3zM10 5v14M6 9h1m-1 3h1m-1 3h1"},
        {"show_information_panel", "M3 5h18v14H3zM14 5v14"},
        {"monet_layout", "M3 4h18v16H3zM3 9h18M9 9v11"},
        {"more", "M4 12h.2M12 12h.2M20 12h.2"},
        {"home", "M2 11 12 3l10 8M5 10v11h5v-6h4v6h5V10"},
        {"pc", "M2 4h20v13H2zM12 17v4m-5 0h10"},
        {"documents", "M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 4h6"},
        {"downloads", "M12 2v14l-6-6m6 6 6-6M4 18v3h16v-3"},
        {"pictures", "M3 4h18v16H3zM3 17l6-6 4 4 3-3 5 5M17 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0"},
        {"music", "M9 17V6l11-3v12M9 17a3 3 0 1 1-6 0 3 3 0 0 1 6 0M20 15a3 3 0 1 1-6 0 3 3 0 0 1 6 0"},
        {"videos", "M3 4h18v16H3zM10 9l5 3-5 3z"},
        {"recent", "M12 6v6l4 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0"},
    };
    if (!paths.contains(name)) return {};
    const bool dark = palette.color(QPalette::Base).lightness() < 128;
    using Accent = std::pair<QString, QString>;
    static const Accent blue{"#70c5ff", "#0067c0"};
    static const QHash<QString, Accent> accents{
        {"pc", blue}, {"home", {"#ff947a", "#c6442a"}}, {"documents", blue},
        {"downloads", {"#51d5b6", "#087e60"}}, {"pictures", blue},
        {"music", {"#ff89b7", "#bc2660"}}, {"videos", {"#c6a5ff", "#823cc4"}},
        {"new", blue}, {"edit_copy", blue}, {"sort", blue}, {"show_information_panel", blue},
    };
    const auto accent = accents.constFind(name);
    const QString color = accent == accents.cend() ? palette.color(QPalette::WindowText).name()
                                                   : (dark ? accent->first : accent->second);
    static QHash<QString, QIcon> cache;
    const auto key = name + color;
    if (cache.contains(key)) return cache.value(key);
    const auto svg = QStringLiteral(
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='72' height='72'>"
        "<path fill='none' stroke='%1' stroke-width='%2' stroke-linecap='round' stroke-linejoin='round' d='%3'/></svg>")
        .arg(color).arg(name == QStringLiteral("more") ? 3.2 : 1.8).arg(QString::fromLatin1(paths.value(name)));
    QPixmap pixmap;
    if (!pixmap.loadFromData(svg.toUtf8(), "SVG")) return {};
    const QIcon icon(pixmap);
    cache.insert(key, icon);
    return icon;
}

class Shortcuts final : public QStyledItemDelegate
{
public:
    explicit Shortcuts(QListView *places)
        : QStyledItemDelegate(places), m_places(places), m_original(places->itemDelegate()),
          m_previousColumnDelegate(places->itemDelegateForColumn(places->modelColumn()))
    {
    }

    void setExplorer(bool enabled)
    {
        // KFilePlacesEventWatcher casts itemDelegate() to its private
        // KFilePlacesViewDelegate on mouse press. Keep that default intact
        // and customize only the displayed column's painting and sizing.
        m_places->setItemDelegateForColumn(m_places->modelColumn(), enabled ? this : m_previousColumnDelegate.data());
        m_places->doItemsLayout();
    }

    QSize sizeHint(const QStyleOptionViewItem &opt, const QModelIndex &index) const override
    {
        if (nativeRow(index)) return m_original->sizeHint(opt, index);
        return QSize(opt.rect.width(), header(index) + qMax(32, opt.fontMetrics.height() + 14));
    }

    void paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &index) const override
    {
        if (nativeRow(index)) {
            m_original->paint(p, opt, index);
            return;
        }
        p->save();
        p->setRenderHint(QPainter::Antialiasing);
        const int heading = header(index);
        const auto textColor = opt.palette.color(QPalette::Text);
        if (heading) {
            auto font = opt.font;
            font.setWeight(QFont::DemiBold);
            font.setPointSizeF(qMax(8., font.pointSizeF() - 1));
            p->setFont(font);
            auto ink = textColor;
            ink.setAlpha(185);
            p->setPen(ink);
            const auto group = index.data(KFilePlacesModel::GroupRole).toString();
            const auto *model = static_cast<const KFilePlacesModel *>(index.model());
            const auto title = model->groupType(index) == KFilePlacesModel::PlacesType ? i18nd("monet", "Quick access") : group;
            auto box = opt.rect.adjusted(15, 0, -8, 0);
            box.setHeight(heading);
            p->drawText(box, Qt::AlignVCenter | Qt::AlignLeading, p->fontMetrics().elidedText(title, Qt::ElideRight, box.width()));
        }
        const QRect row = opt.rect.adjusted(6, heading + 1, -6, -1);
        const bool active = opt.state.testFlag(QStyle::State_Selected);
        if (active || opt.state.testFlag(QStyle::State_MouseOver)) {
            QColor shade = textColor;
            shade.setAlpha(active ? 26 : 15);
            p->setPen(Qt::NoPen);
            p->setBrush(shade);
            p->drawRoundedRect(row, 5, 5);
            if (active) {
                p->setBrush(opt.palette.color(QPalette::Base).lightness() < 128 ? QColor("#67c4ff") : QColor("#0067c0"));
                p->drawRoundedRect(QStyle::visualRect(opt.direction, row, QRect(row.left(), row.center().y() - 8, 3, 17)), 1.5, 1.5);
            }
        }
        const auto url = index.data(KFilePlacesModel::UrlRole).toUrl();
        const auto iconName = index.data(KFilePlacesModel::IconNameRole).toString();
        static const QHash<QString, QString> standard{
            {"user-home","home"}, {"computer","pc"}, {"user-desktop","pc"}, {"folder-desktop","pc"},
            {"folder-documents","documents"}, {"folder-download","downloads"}, {"folder-downloads","downloads"},
            {"folder-pictures","pictures"}, {"folder-music","music"}, {"folder-videos","videos"},
            {"user-trash","movetotrash"}, {"user-trash-full","movetotrash"}, {"document-open-recent","recent"}
        };
        auto icon = symbol(MonetComputer::isLanding(url) ? QStringLiteral("pc") : standard.value(iconName), opt.palette);
        if (icon.isNull()) icon = qvariant_cast<QIcon>(index.data(Qt::DecorationRole));
        icon.paint(p, QStyle::visualRect(opt.direction, row, QRect(row.left() + 10, row.center().y() - 9, 19, 19)));
        const auto box = QStyle::visualRect(opt.direction, row, row.adjusted(39, 0, -6, 0));
        p->setFont(opt.font);
        p->setPen(textColor);
        p->drawText(box, Qt::AlignVCenter | Qt::AlignLeading, opt.fontMetrics.elidedText(index.data().toString(), Qt::ElideRight, box.width()));
        p->restore();
    }

    bool helpEvent(QHelpEvent *event, QAbstractItemView *view, const QStyleOptionViewItem &option, const QModelIndex &index) override
    {
        return m_original->helpEvent(event, view, option, index);
    }

private:
    bool nativeRow(const QModelIndex &index) const
    {
        // Leave mount, eject, busy states and storage bars to KIO.
        return static_cast<const KFilePlacesModel *>(index.model())->isDevice(index)
            || index.data(KFilePlacesModel::CapacityBarRecommendedRole).toBool()
            || index.data(KFilePlacesModel::HiddenRole).toBool();
    }

    int header(const QModelIndex &index) const
    {
        int previous = index.row() - 1;
        while (previous >= 0 && m_places->isRowHidden(previous)) --previous;
        if (previous >= 0 && index.siblingAtRow(previous).data(KFilePlacesModel::GroupRole) == index.data(KFilePlacesModel::GroupRole)) return 0;
        // Match KFilePlacesView's header hit area for clicks, drops and the
        // section context menu, even when the desktop font is enlarged.
        return m_places->fontMetrics().height() + 3 * (4 + m_places->spacing());
    }
    QListView *m_places;
    QAbstractItemDelegate *m_original;
    QPointer<QAbstractItemDelegate> m_previousColumnDelegate;
};

// Keep the single native tab bar, including its close, pin, drag and new-tab
// actions. Its coordinates are relative to the full-width strip in Explorer.
class TabPlacement final : public QProxyStyle
{
public:
    explicit TabPlacement(QWidget *strip) : QProxyStyle(QStringLiteral("Fusion")), m_strip(strip) {}
    QRect subElementRect(SubElement element, const QStyleOption *option, const QWidget *widget) const override
    {
        if (widget && m_strip && qobject_cast<const QTabWidget *>(widget)) {
            if (element == SE_TabWidgetTabBar) return m_strip->rect();
            if (element == SE_TabWidgetTabContents || element == SE_TabWidgetTabPane) return widget->rect();
        }
        return QProxyStyle::subElementRect(element, option, widget);
    }
private:
    QPointer<QWidget> m_strip;
};

class TabStrip final : public QWidget
{
public:
    TabStrip(QMainWindow *window, QTabWidget *tabs, QToolBar *navigation)
        : QWidget(), m_tabs(tabs), m_navigation(navigation), m_row(new QToolBar(window)),
          m_placement(new TabPlacement(this)), m_tabStyle(new TabStyle(tabs->tabBar())), m_add(new QToolButton(this))
    {
        m_placement->setParent(tabs);
        m_row->setObjectName(QStringLiteral("monetExplorerTabs"));
        m_row->setMovable(false);
        m_row->setFloatable(false);
        m_row->setWindowTitle(i18nd("monet", "Tabs"));
        m_row->addWidget(this);
        m_row->hide();
        m_add->setIconSize(QSize(18, 18));
        m_add->setToolTip(i18nd("monet", "Open a new tab"));
        m_add->setAccessibleName(m_add->toolTip());
        m_add->setAutoRaise(true);
        m_add->setStyleSheet(QStringLiteral("QToolButton { border: none; border-radius: 6px; background:transparent; }"
                                           "QToolButton:hover { background: palette(base); }"));
        connect(m_add, &QToolButton::clicked, static_cast<DolphinTabBar *>(tabs->tabBar()), &DolphinTabBar::newTabRequested);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
    }

    void setExplorer(bool enabled)
    {
        auto *bar = static_cast<DolphinTabBar *>(m_tabs->tabBar());
        auto *window = qobject_cast<QMainWindow *>(m_tabs->window());
        if (!window) return;
        // Keep the new-tab target outside the scrolling region so that
        // it cannot cover the last tab's close button.
        bar->setProperty("monetExplorerTabs", enabled);
        bar->setNewTabButtonVisible(!enabled);
        if (enabled) {
            m_oldBase = bar->drawBase();
            m_oldWidth = bar->maximumWidth();
            m_oldExpanding = bar->expanding();
            m_oldScroll = bar->usesScrollButtons();
            m_newBreak = !window->toolBarBreak(m_navigation);
            window->insertToolBar(m_navigation, m_row);
            window->insertToolBarBreak(m_navigation);
            bar->setParent(this);
            bar->setDrawBase(false);
            bar->setExpanding(false);
            bar->setUsesScrollButtons(true);
            const int height = TabStyle::tabHeight(bar->fontMetrics());
            setFixedHeight(height);
            m_row->setFixedHeight(height + 7);
            const auto base = palette().color(QPalette::Base);
            const bool dark = base.lightness() < 128;
            const auto strip = dark ? base.lighter(145) : base.darker(107);
            m_row->setStyleSheet(QStringLiteral("QToolBar#monetExplorerTabs { background: %1; border:none; padding:7px 8px 0; spacing:0; margin:0; }")
                                    .arg(strip.name()));
            m_add->setIcon(symbol(QStringLiteral("new_tab"), palette()));
            m_oldStyle = bar->styleSheet();
            bar->setStyle(m_tabStyle);
            bar->setStyleSheet(TabStyle::buttonSheet(dark));
            m_tabs->setStyle(m_placement);
            m_row->show();
            bar->show();
            fitTabs();
        } else {
            bar->setMaximumWidth(m_oldWidth);
            bar->setParent(m_tabs);
            bar->setStyleSheet(m_oldStyle);
            bar->setStyle(nullptr);
            bar->setDrawBase(m_oldBase);
            bar->setExpanding(m_oldExpanding);
            bar->setUsesScrollButtons(m_oldScroll);
            m_tabs->setStyle(nullptr);
            if (m_newBreak) window->removeToolBarBreak(m_navigation);
            window->removeToolBar(m_row);
            bar->setVisible(!m_tabs->tabBarAutoHide() || m_tabs->count() > 1);
        }
    }

protected:
    void resizeEvent(QResizeEvent *event) override
    {
        QWidget::resizeEvent(event);
        fitTabs();
    }

    bool event(QEvent *event) override
    {
        if (event->type() == QEvent::LayoutRequest) fitTabs();
        return QWidget::event(event);
    }

private:
    void fitTabs()
    {
        if (!m_tabs) return;
        auto *bar = m_tabs->tabBar();
        if (bar->parentWidget() != this) return;
        const int room = qMin(qMax(0, width() - height() - 4), bar->sizeHint().width());
        if (bar->maximumWidth() != room) bar->setMaximumWidth(room);
        bar->setGeometry(QStyle::visualRect(layoutDirection(), rect(), QRect(0, 0, room, height())));
        m_add->setGeometry(QStyle::visualRect(layoutDirection(), rect(), QRect(room + 4, (height() - 30) / 2, 30, 30)));
    }

    int m_oldWidth = QWIDGETSIZE_MAX;
    QPointer<QTabWidget> m_tabs;
    QToolBar *m_navigation;
    QToolBar *m_row;
    TabPlacement *m_placement;
    TabStyle *m_tabStyle;
    QToolButton *m_add;
    QString m_oldStyle;
    bool m_oldBase = false, m_oldExpanding = false, m_oldScroll = false, m_newBreak = false;
};

// A single pane is visible at a time. Both are still Dolphin docks with
// their original keyboard shortcuts, context menus and drop targets.
class NavigationPane final : public QObject
{
public:
    NavigationPane(QMainWindow *window, QDockWidget *places, QDockWidget *folders)
        : QObject(window), m_window(window), m_places(places), m_folders(folders)
    {
        window->installEventFilter(this);
        for (auto *dock : {places, folders}) {
            if (!dock) continue;
            connect(dock, &QDockWidget::visibilityChanged, this, [this, dock](bool shown) {
                if (!m_enabled || !shown) return;
                auto other = dock == m_places ? m_folders : m_places;
                if (other) other->hide();
                fit();
            });
        }
        if (folders) connect(folders->toggleViewAction(), &QAction::triggered, this, [this](bool visible) {
            if (m_enabled && !visible && m_places) m_places->show();
        });
    }

    void setExplorer(bool enabled)
    {
        m_enabled = enabled;
        for (auto dock : {m_places, m_folders}) {
            if (!dock) continue;
            if (enabled) {
                dock->setProperty("monetOriginalMinimum", dock->minimumWidth());
                dock->setProperty("monetOriginalMaximum", dock->maximumWidth());
                dock->setProperty("monetOriginalWidth", dock->width());
            } else {
                dock->setMinimumWidth(dock->property("monetOriginalMinimum").toInt());
                dock->setMaximumWidth(dock->property("monetOriginalMaximum").toInt());
            }
        }
        const auto group = KSharedConfig::openConfig()->group(QStringLiteral("Monet"));
        if (m_folders) {
            // Re-enter showEvent to restore the normal tree scroll policy
            // when switching back while F7 is active.
            m_folders->hide();
            if (!enabled && group.readEntry("FoldersVisible", false)) m_folders->show();
        }
        if (m_places) m_places->setVisible(enabled || group.readEntry("PlacesVisible", true));
        if (enabled) fit();
        else if (m_places && !m_places->isHidden())
            m_window->resizeDocks({m_places}, {m_places->property("monetOriginalWidth").toInt()}, Qt::Horizontal);
    }

    std::function<void(int)> onWidthChanged;

protected:
    bool eventFilter(QObject *watched, QEvent *event) override
    {
        if (m_enabled && watched == m_window && (event->type() == QEvent::Resize || event->type() == QEvent::FontChange))
            fit();
        return false;
    }

private:
    void fit()
    {
        const int width = m_window->width();
        const int size = sidebarWidth(width, m_window->fontMetrics().height());
        for (auto dock : {m_places, m_folders}) {
            if (dock && !dock->isFloating() && dock->minimumWidth() != size) dock->setFixedWidth(size);
        }
        if (onWidthChanged) onWidthChanged(width);
    }

    QMainWindow *m_window;
    QPointer<QDockWidget> m_places, m_folders;
    bool m_enabled = false;
};
}
