// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QtGlobal>

namespace MonetExplorer
{
// All dimensions are logical pixels. Keep the two panes proportional even
// with larger interface fonts, without depending on the longest filename.
inline int sidebarWidth(int window, int line)
{
    const int preferred = qBound(184, line * 11, 268);
    return qMin(preferred, qBound(120, window / 4, 288));
}

// Budget each group before showing it. The final spacer leaves the pane
// controls distinct from the edit actions even with long translations.
struct Commands {
    int overflow;
    bool showNew, showView, showLayout;
};

inline Commands commands(int width, int icon, int newText, int viewText, int layoutText)
{
    constexpr int spacing = 4;
    const int slot = icon + spacing;
    // Twelve actions, two separators, outer padding and room for the
    // stretch widget and the style's toolbar extension.
    int spare = width - 2 * (13 + spacing) - 18 - 15 * slot;
    const int overflow = qBound(0, (-spare + slot - 1) / slot, 3);
    spare += overflow * slot;
    const bool showNew = spare >= newText;
    const bool showView = showNew && spare >= newText + viewText;
    return {overflow, showNew, showView, showView && spare >= newText + viewText + layoutText};
}

struct Columns {
    int name, modified, type, size;
};

inline Columns columns(int available, int line, int dateWidth, int sizeWidth)
{
    const int width = qMax(0, available);
    const int name = qMax(140, line * 9);
    const int size = qBound(4 * line, sizeWidth, 7 * line);
    const int date = qBound(7 * line, dateWidth, 13 * line);
    const int type = qBound(6 * line, width / 5, 13 * line);
    // Drop secondary fields, then restore them as the pane grows. These
    // are display widths only. Never write temporary widths into a folder.
    if (width < name + size) return {width, 0, 0, 0};
    if (width < name + size + date) return {width - size, 0, 0, size};
    if (width < name + size + date + type) return {width - size - date, date, 0, size};
    return {width - size - date - type, date, type, size};
}
}
