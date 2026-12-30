// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QPainter>
#include <QPainterPath>
#include <QProxyStyle>
#include <QStyleOptionTab>
#include <QTabBar>

namespace MonetExplorer
{
// The tab body, text and native close/pin widgets share one inset. Qt
// positions these widgets separately from the label, including during drag.
class TabStyle final : public QProxyStyle
{
public:
    explicit TabStyle(QTabBar *bar)
        : QProxyStyle(QStringLiteral("Fusion"))
        , m_buttonSide(bar->style()->styleHint(SH_TabBar_CloseButtonPosition, nullptr, bar))
    {
        setParent(bar);
    }

    static int tabHeight(const QFontMetrics &font)
    {
        return qMax(36, font.height() + 16);
    }

    static QString buttonSheet(bool dark)
    {
        return QStringLiteral(
            "QTabBar { background: transparent; border: none; }"
            "QTabBar > QAbstractButton { min-width:24px; min-height:24px; }"
            "QTabBar::scroller { width:%4px; }"
            "QTabBar > QToolButton { border:none; border-radius:5px; background:transparent; }"
            "QTabBar > QToolButton:hover { background: %2; }"
            "QTabBar::close-button { image:url(:/monet/close-%1.svg); border-radius:5px; }"
            "QTabBar::close-button:hover { background: %2; }"
            "QTabBar::close-button:pressed { background: %3; }")
            .arg(dark ? "dark" : "light", dark ? "#25ffffff" : "#1c000000", dark ? "#38ffffff" : "#30000000")
            .arg(scrollerWidth);
    }

    int styleHint(StyleHint hint, const QStyleOption *option, const QWidget *widget,
                  QStyleHintReturn *data) const override
    {
        if (hint == SH_TabBar_CloseButtonPosition) return m_buttonSide;
        if (hint == SH_TabBar_Alignment) return Qt::AlignLeft;
        return QProxyStyle::styleHint(hint, option, widget, data);
    }

    QSize sizeFromContents(ContentsType type, const QStyleOption *option, const QSize &contents,
                           const QWidget *widget) const override
    {
        const auto *tab = qstyleoption_cast<const QStyleOptionTab *>(option);
        if (type == CT_TabBarTab && tab) {
            // Shrink evenly before scrolling. The title can elide, the controls cannot.
            const int preferred = qBound(200, tab->fontMetrics.height() * 12, 248);
            int width = preferred;
            const auto *bar = qobject_cast<const QTabBar *>(widget);
            if (bar && tab->features.testFlag(QStyleOptionTab::MinimumSizeHint)) {
                // Reserve the icon, close button and padding, then give
                // the title at least a short word before switching to scroll.
                const int minimum = qBound(132, 80 + 7 * tab->fontMetrics.averageCharWidth(), preferred);
                width = minimum;
                if (bar->width() < bar->count() * minimum) {
                    // Divide the visible strip into whole tabs so a scroll
                    // step doesn't leave half a close button at either edge.
                    const int room = bar->width() - scrollerWidth;
                    const int visible = qMax(1, room / minimum);
                    width = qBound(minimum, room / visible, preferred);
                }
            }
            return QSize(width, tabHeight(tab->fontMetrics));
        }
        return QProxyStyle::sizeFromContents(type, option, contents, widget);
    }

    QRect subElementRect(SubElement element, const QStyleOption *option, const QWidget *widget) const override
    {
        if (element == SE_TabBarTearIndicatorLeft || element == SE_TabBarTearIndicatorRight) return {};
        const auto *tab = qstyleoption_cast<const QStyleOptionTab *>(option);
        if (tab && (element == SE_TabBarTabLeftButton || element == SE_TabBarTabRightButton || element == SE_TabBarTabText)) {
            const auto part = layout(*tab);
            if (element == SE_TabBarTabLeftButton) return part.left;
            if (element == SE_TabBarTabRightButton) return part.right;
            return part.text;
        }
        return QProxyStyle::subElementRect(element, option, widget);
    }

    void drawControl(ControlElement element, const QStyleOption *option, QPainter *p,
                     const QWidget *widget) const override
    {
        const auto *tab = qstyleoption_cast<const QStyleOptionTab *>(option);
        if (!tab || element != CE_TabBarTab) {
            QProxyStyle::drawControl(element, option, p, widget);
            return;
        }
        const auto part = layout(*tab);
        const bool current = tab->state.testFlag(State_Selected);
        const bool hovered = tab->state.testFlag(State_MouseOver);
        auto ink = tab->palette.color(QPalette::Text);
        p->save();
        p->setRenderHint(QPainter::Antialiasing);
        p->setClipRect(tab->rect, Qt::IntersectClip);
        if (current || hovered) {
            // The transparent bar's own Base brush can also be transparent.
            const auto &palette = widget ? widget->window()->palette() : tab->palette;
            QColor fill = current ? palette.color(QPalette::Base) : ink;
            if (!current) fill.setAlpha(21);
            QPainterPath shape;
            shape.addRoundedRect(QRectF(part.body.adjusted(0, 0, 0, 9)), 9, 9);
            p->fillPath(shape, fill);
            if (current && tab->state.testFlag(State_HasFocus) && tab->state.testFlag(State_KeyboardFocusChange))
                p->fillRect(part.body.adjusted(10, 0, -10, 2 - part.body.height()), palette.highlight());
        } else if (tab->position != QStyleOptionTab::End && tab->position != QStyleOptionTab::OnlyOneTab
                   && tab->selectedPosition != QStyleOptionTab::NextIsSelected) {
            QColor rule = ink;
            rule.setAlpha(42);
            const int x = tab->direction == Qt::LeftToRight ? tab->rect.right() - 1 : tab->rect.left() + 1;
            p->fillRect(QRect(x, tab->rect.top() + 9, 1, tab->rect.height() - 18), rule);
        }
        if (!tab->icon.isNull()) tab->icon.paint(p, part.icon);
        if (!current && !hovered) ink.setAlpha(203);
        p->setPen(ink);
        p->drawText(part.text, Qt::AlignVCenter | Qt::AlignLeading | Qt::TextSingleLine | Qt::TextHideMnemonic,
                    tab->fontMetrics.elidedText(tab->text, Qt::ElideRight, part.text.width(), Qt::TextShowMnemonic));
        p->restore();
    }

private:
    static constexpr int scrollerWidth = 52;

    struct Parts {
        QRect body, left, right, icon, text;
    };

    static Parts layout(const QStyleOptionTab &tab)
    {
        const QRect body = tab.rect.adjusted(0, 0, -3, 0);
        const auto place = [&](const QRect &rect) { return visualRect(tab.direction, tab.rect, rect); };
        const auto centered = [&](int x, QSize size) {
            return place(QRect(x, body.y() + (body.height() - size.height()) / 2, size.width(), size.height()));
        };
        const int left = qMax(0, tab.leftButtonSize.width());
        const int right = qMax(0, tab.rightButtonSize.width());
        const int icon = tab.icon.isNull() ? 0 : 18;
        const int iconX = body.left() + 12 + left;
        const int textX = iconX + (icon ? icon + 9 : 0);
        const int end = body.right() + 1 - 7 - right;
        return {place(body), centered(body.x() + 7, tab.leftButtonSize), centered(end, tab.rightButtonSize),
                centered(iconX, QSize(icon, icon)), place(QRect(textX, body.top(), qMax(0, end - 7 - textX), body.height()))};
    }

    const int m_buttonSide;
};
}
