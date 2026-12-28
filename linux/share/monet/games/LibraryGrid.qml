/* Keep the same titles in view when changing the number of columns. */
import QtQuick

GridView {
    required property int tileWidth
    required property int minimumColumns
    readonly property int columns: Math.max(minimumColumns, Math.round(width / tileWidth))
    anchors.left: parent.left
    anchors.leftMargin: 24
    anchors.rightMargin: 16
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    cacheBuffer: cellHeight * 2
    reuseItems: true
    currentIndex: -1
    activeFocusOnTab: true
    keyNavigationEnabled: true

    // A held tile can move or get reused without losing the mouse grab.
    property string pressedId: ""
    property var resizePlace: null
    onContentYChanged: {
        if (pressedId) pressedId = ""
        if (resizePlace) resizePlace = null
    }
    onModelChanged: {
        pressedId = ""
        resizePlace = null
    }
    onCurrentIndexChanged: resizePlace = null

    // Snapshot the old geometry before GridView rearranges its delegates.
    // Keep the original index across a whole resize drag. Using the first
    // tile in each intermediate row would walk backwards through the list.
    readonly property size viewport: Qt.size(Math.max(0, parent.width - anchors.leftMargin - anchors.rightMargin),
                                             Math.max(0, parent.height - y))
    function place() {
        if (!count || !width || !height) return null
        // A wheel scroll can leave the keyboard selection far off screen.
        // Only follow it if it was in view before the resize.
        const follow = activeFocus && currentItem && currentItem.y >= contentY
                       && currentItem.y + currentItem.height <= contentY + height
        if (atYBeginning && !follow) return null
        const offset = contentY - originY - (headerItem ? headerItem.height : 0)
        const row = Math.floor(offset / cellHeight)
        return { first: atYBeginning, end: atYEnd, follow: follow,
                 index: row * columns, fraction: offset / cellHeight - row, offset: offset }
    }

    onViewportChanged: {
        pressedId = ""
        const saved = resizePlace || place()
        width = viewport.width
        height = viewport.height
        cellWidth = Math.max(1, Math.floor(width / columns))
        if (!saved) return
        forceLayout()
        const end = originY + contentHeight - height
        const offset = saved.offset < 0 ? saved.offset
            : Math.round((Math.floor(saved.index / columns) + saved.fraction) * cellHeight)
        let position = saved.first ? originY : saved.end ? end
            : originY + (headerItem ? headerItem.height : 0) + offset
        if (saved.follow && activeFocus && currentItem)
            position = Math.max(currentItem.y - Math.max(0, height - currentItem.height),
                                Math.min(position, currentItem.y))
        contentY = Math.max(originY, Math.min(position, end))
        resizePlace = saved
    }
}
