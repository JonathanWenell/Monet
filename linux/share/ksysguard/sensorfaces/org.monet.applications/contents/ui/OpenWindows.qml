import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.ksysguard.process as Process
import "../../../org.monet.performance/contents/ui" as Performance
import "../../../org.monet.performance/contents/ui/appnames.js" as Names

// Native Applications stays responsible for process metrics and accounting.
// Supplement it with actual open windows when their app has no native row.
ColumnLayout {
    id: open
    objectName: "monetOpenWindows"
    property Item table
    property QtObject names
    property bool active: false
    property var rows: []
    readonly property var windows: Names.missingWindows(Performance.MonitorWindows.windows, rows,
        table && table.filterString !== undefined ? table.filterString : "")
    readonly property QtObject source: table ? table.sourceModel : null
    visible: windows.length > 0
    Layout.fillWidth: true
    spacing: Kirigami.Units.smallSpacing

    // Keep a button alive while window state changes between press and release.
    // Replacing an array model destroys its delegates, silently cancelling clicks.
    ListModel { id: openRows; dynamicRoles: true }
    function syncWindows() {
        if (!openRows) return
        for (let row = 0; row < windows.length; ++row) {
            const window = windows[row]
            const key = window.key || JSON.stringify([window.appId, window.pid, window.title])
            let found = row
            while (found < openRows.count && openRows.get(found).windowKey !== key) ++found
            if (found === openRows.count) openRows.insert(row, {windowKey: key, windowData: window})
            else {
                if (found !== row) openRows.move(found, row, 1)
                openRows.setProperty(row, "windowData", window)
            }
        }
        if (openRows.count > windows.length) openRows.remove(windows.length, openRows.count - windows.length)
    }
    onWindowsChanged: syncWindows()

    function refresh() {
        if (!active || !source) return
        const attributes = source.enabledAttributes || []
        const nameColumn = attributes.indexOf("appName"), menuColumn = attributes.indexOf("menuId")
        const snapshot = []
        if (nameColumn >= 0) {
            for (let row = 0; row < source.rowCount(); ++row) {
                const index = source.index(row, nameColumn)
                const name = String(source.data(index, Qt.UserRole) || "")
                const menu = menuColumn >= 0 ? source.data(source.index(row, menuColumn), Qt.UserRole) : ""
                snapshot.push({name: name, key: names ? names.key(name, menu) : menu || name,
                    pids: source.data(index, Process.ProcessDataModel.PIDs) || []})
            }
        }
        rows = snapshot
    }
    Component.onCompleted: { refresh(); syncWindows() }
    onActiveChanged: if (active) refresh()
    onSourceChanged: Qt.callLater(refresh)
    Connections {
        target: open.source
        ignoreUnknownSignals: true
        function onDataChanged() { later.restart() }
        function onRowsInserted() { later.restart() }
        function onRowsRemoved() { later.restart() }
        function onModelReset() { later.restart() }
        function onLayoutChanged() { later.restart() }
        function onEnabledAttributesChanged() { later.restart() }
    }
    Timer { id: later; interval: 50; onTriggered: open.refresh() }
    Kirigami.Separator { Layout.fillWidth: true }
    Label {
        Layout.fillWidth: true
        text: i18nd("monet", "Other open apps")
        font.bold: true
        wrapMode: Text.Wrap
    }
    ScrollView {
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(list.contentHeight, 180)
        clip: true
        ListView {
            id: list; objectName: "openApplicationsList"
            model: openRows
            spacing: Kirigami.Units.smallSpacing
            boundsBehavior: Flickable.StopAtBounds
            function focusAction(index, closing) {
                if (index < 0 || index >= count) return false
                currentIndex = index
                positionViewAtIndex(index, ListView.Contain)
                forceLayout()
                const row = itemAtIndex(index)
                if (!row) return false
                row.focusAction(closing)
                return true
            }
            delegate: RowLayout {
                id: row
                required property int index
                required property var windowData
                width: list.width
                spacing: Kirigami.Units.smallSpacing
                function focusAction(closing) { (closing ? closeButton : switchButton).forceActiveFocus(Qt.TabFocusReason) }
                Kirigami.Icon {
                    source: row.windowData.icon || "application-x-executable"
                    Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                    Layout.preferredHeight: Layout.preferredWidth
                    animated: false
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Label {
                        objectName: "openApplicationName"
                        Layout.fillWidth: true
                        text: row.windowData.appName || row.windowData.appId || row.windowData.title || i18nd("monet", "Application")
                        textFormat: Text.PlainText; elide: Text.ElideRight
                    }
                    Label {
                        Layout.fillWidth: true
                        text: row.windowData.title + (row.windowData.minimized ? " · " + i18nd("monet", "Minimized") : "")
                        textFormat: Text.PlainText; elide: Text.ElideRight
                        font: Kirigami.Theme.smallFont
                    }
                }
                Button {
                    id: switchButton
                    objectName: "switchOpenApplication"
                    text: i18nd("monet", "Switch to")
                    enabled: !!row.windowData.key
                    Accessible.name: text + " · " + (row.windowData.title || row.windowData.appName)
                    Accessible.description: row.windowData.minimized ? i18nd("monet", "Restores this minimized window.") : ""
                    onActiveFocusChanged: if (activeFocus) list.positionViewAtIndex(row.index, ListView.Contain)
                    Keys.onBacktabPressed: event => { event.accepted = list.focusAction(row.index - 1, true) }
                    Keys.onUpPressed: event => { event.accepted = list.focusAction(row.index - 1, false) }
                    Keys.onDownPressed: event => { event.accepted = list.focusAction(row.index + 1, false) }
                    onClicked: Performance.MonitorWindows.act(row.windowData.key, false)
                }
                ToolButton {
                    id: closeButton
                    objectName: "closeOpenApplication"
                    icon.name: "window-close"
                    text: i18nd("monet", "Close window")
                    display: AbstractButton.IconOnly
                    enabled: !!row.windowData.key
                    Accessible.name: text + " · " + (row.windowData.title || row.windowData.appName)
                    onActiveFocusChanged: if (activeFocus) list.positionViewAtIndex(row.index, ListView.Contain)
                    Keys.onTabPressed: event => { event.accepted = list.focusAction(row.index + 1, false) }
                    Keys.onUpPressed: event => { event.accepted = list.focusAction(row.index - 1, true) }
                    Keys.onDownPressed: event => { event.accepted = list.focusAction(row.index + 1, true) }
                    ToolTip.visible: hovered || activeFocus
                    ToolTip.text: text
                    onClicked: Performance.MonitorWindows.act(row.windowData.key, true)
                }
            }
        }
    }
}
