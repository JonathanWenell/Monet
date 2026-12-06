#!/usr/bin/python3
"""Keep KIO metadata size hints consistent with its actual paint rectangle."""
from pathlib import Path
import sys

def apply(root):
    path=Path(root)/'src/widgets/kfileitemdelegate.cpp'
    text=path.read_text()
    before='    size = style->sizeFromContents(QStyle::CT_ItemViewItem, &opt, size, opt.widget);'
    after=before+'''

    // Styles can recompute CT_ItemViewItem from the text, losing this
    // delegate's own focus/text margins. The painter subtracts those margins
    // again, so auto-sized Size/Date columns elide even with room to spare.
    // Measure the same text rectangle used by paint, retaining style padding.
    // Icon views and filename wrapping keep their existing size policy.
    if (!d->verticalLayout(opt) && index.column() > 0) {
        QStyleOptionViewItem measured(opt);
        measured.rect = QRect(QPoint(), size);
        const QRect label = d->labelRectangle(measured, index);
        size.rwidth() += qMax(0, displaySize.width() - label.width());
    }
'''
    if text.count(before)!=1:raise ValueError('KIO metadata sizing source changed')
    path.write_text(text.replace(before,after))

if __name__=='__main__':apply(sys.argv[1])
