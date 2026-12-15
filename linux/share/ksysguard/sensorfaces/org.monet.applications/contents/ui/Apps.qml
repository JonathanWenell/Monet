import QtQuick
import QtQuick.Controls as Controls
import Qt.labs.qmlmodels
import org.kde.ksysguard.formatter as Formatter
import org.kde.ksysguard.process as Process
import org.kde.ksysguard.table as Table
import "../../../org.monet.performance/contents/ui" as Performance
import "../../../org.monet.performance/contents/ui/appnames.js" as Names

// Monet's part of KDE's Applications table, added to it as it is: each app by its own name
// and icon (AppNames), what its front window shows under its name (AppCell, in place of KDE's
// first cell), and rows that add up to the cards: an app's row with the processes it started
// in units of their own, Other for the rest of this account's, and System (Accounting,
// PinnedRow). Should KDE's table ever look different, it stays KDE's own.
Item {
    id: apps
    visible: false
    // KDE's ApplicationsTableView, found in the face once it's made.
    property Item table: null
    property bool active: false
    property QtObject chooser: null
    property var pinned: []
    readonly property QtObject names: appNames
    readonly property QtObject sums: accounting
    // These are whole-account/system totals, not application search results.
    // Keep accounting intact while hiding unrelated groups during a search.
    readonly property bool filtering: !!(table && table.filterString)
    property QtObject rowFilter: null
    property bool includeBackground: false
    readonly property bool openOnly: !!rowFilter && !includeBackground && Performance.MonitorWindows.windows.length > 0

    // Keep the native model intact, including selection, sorting, accounting
    // and Quit targets. Filter its view only on known KDE table versions.
    function installFilter(found) {
        const proxy = found.model
        if (!proxy || typeof proxy.filterRowCallback !== "function" || typeof proxy.invalidateFilter !== "function"
                || !proxy.sourceModel || !found.sourceModel.enabledAttributes) return
        rowFilter = proxy
        const nativeFilter = proxy.filterRowCallback
        proxy.filterRowCallback = function(row, parent) {
            const model = found.sourceModel
            const columns = model.enabledAttributes
            const nameColumn = columns.indexOf("appName"), menuColumn = columns.indexOf("menuId")
            if (nameColumn < 0 || menuColumn < 0) return nativeFilter.call(proxy, row, parent)
            const value = column => String(model.data(model.index(row, column), Process.ProcessDataModel.Value) || "")
            const name = value(nameColumn)
            return Names.showApplication({name: name, key: appNames.key(name, value(menuColumn)),
                pids: model.data(model.index(row, nameColumn), Process.ProcessDataModel.PIDs) || []},
                Performance.MonitorWindows.windows, found.filterString, apps.includeBackground)
        }
        backgroundSwitch.createObject(found.parent)
    }
    onIncludeBackgroundChanged: if (rowFilter) rowFilter.invalidateFilter()

    // The table in KDE's face: what has its app model, view and selection.
    Component { id: headingDelegate; Performance.TableHeading {} }
    Component { id: tableFocus; Performance.TableFocus {} }

    function find(item, depth) {
        if (!item || depth > 6) return null
        if (item.hasOwnProperty("sourceModel") && item.hasOwnProperty("selectedApplications") && item.hasOwnProperty("view"))
            return item
        for (const child of Array.from(item.children || []).concat(Array.from(item.contentChildren || []))) {
            const found = find(child, depth + 1)
            if (found) return found
        }
        return null
    }
    function attach(content) {
        if (chooser) return true
        const found = find(content, 0)
        if (!found || !found.delegate || !found.sourceModel || !found.parent) return false
        table = found
        // Keep KDE's hit testing, sorting and column resize handles.
        const header = Array.from(found.children).find(child => child instanceof Controls.HorizontalHeaderView)
        if (header) header.delegate = headingDelegate
        chooser = chooserComponent.createObject(apps, {kde: found.delegate})
        found.delegate = chooser
        installFilter(found)
        pinned = [windowsComponent.createObject(found.parent, {table: found}),
            otherComponent.createObject(found.parent, {table: found}), systemComponent.createObject(found.parent, {table: found})]
        tableFocus.createObject(found.view, {view: found.view})
        return true
    }

    Performance.AppNames {
        id: appNames
        model: apps.table ? apps.table.sourceModel : null
        active: apps.active
    }
    Accounting {
        id: accounting
        table: apps.table
        names: appNames
        active: apps.active && apps.table !== null
    }
    // New rows (a game just started) and new windows, a moment after they settle.
    Connections {
        target: apps.table ? apps.table.sourceModel : null
        function onRowsInserted() { lookLater.restart() }
        function onModelReset() { lookLater.restart() }
    }
    Connections {
        target: Performance.MonitorWindows
        function onWindowsChanged() {
            lookLater.restart()
            if (apps.rowFilter && apps.active) apps.rowFilter.invalidateFilter()
        }
    }
    Timer {
        id: lookLater
        interval: 3000
        onTriggered: appNames.look(Performance.MonitorWindows.windows)
    }
    onActiveChanged: if (active) {
        lookLater.restart()
        if (rowFilter) rowFilter.invalidateFilter()
    }

    Component {
        id: backgroundSwitch
        Controls.CheckBox {
            objectName: "monetShowBackground"
            text: i18nd("monet", "Show background processes")
            visible: !apps.filtering && Performance.MonitorWindows.windows.length > 0
            checked: apps.includeBackground
            onToggled: apps.includeBackground = checked
        }
    }

    Component {
        id: chooserComponent
        DelegateChooser {
            role: "displayStyle"
            // KDE's own choice of cell for each column.
            property var kde
            DelegateChoice {
                column: apps.table && apps.table.model && apps.table.LayoutMirroring.enabled ? apps.table.model.columnCount() - 1 : 0
                AppCell {
                    table: apps.table
                    names: appNames
                }
            }
            // A text column's reading from its value: KDE shows Monet's sums as they are.
            DelegateChoice {
                column: apps.table && apps.table.sourceModel && apps.table.model
                    && apps.table.sourceModel.enabledAttributes.includes("command") ? apps.table.model.commandColumn : 9999
                delegate: kde
            }
            DelegateChoice {
                roleValue: "text"
                Table.TextCellDelegate {
                    text: Formatter.Formatter.formatValue(model.Value, model.Unit)
                }
            }
            DelegateChoice { delegate: kde }
        }
    }
    Component {
        id: windowsComponent
        OpenWindows { names: appNames; active: apps.active }
    }
    Component {
        id: otherComponent
        PinnedRow {
            objectName: "monetOtherRow"
            title: accounting.mostly ? i18nd("monet", "%1 (%2)", accounting.mostly.program, accounting.mostly.count)
                : i18nd("monet", "Other processes from you")
            subtitle: i18nd("monet", "Yours, outside your apps")
            icon: "utilities-terminal"
            values: accounting.other
            busiest: accounting.otherBusiest
            cpuMax: accounting.cpuMax
            visible: !apps.openOnly && !apps.filtering && accounting.otherCount > 0
        }
    }
    Component {
        id: systemComponent
        PinnedRow {
            objectName: "monetSystemRow"
            title: i18nd("monet", "System")
            subtitle: i18nd("monet", "Memory and activity outside your apps")
            description: i18nd("monet", "Memory includes system services, other users and memory not assigned to app processes, such as kernel memory and temporary files stored in RAM.")
            icon: "computer"
            values: accounting.system
            busiest: accounting.systemBusiest
            cpuMax: accounting.cpuMax
            visible: !apps.openOnly && !apps.filtering
        }
    }
}
