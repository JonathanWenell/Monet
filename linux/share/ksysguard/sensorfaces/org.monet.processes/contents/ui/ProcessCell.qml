import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.ksysguard.process as Process
import org.kde.ksysguard.table as Table
import "../../../org.monet.performance/contents/ui" as Performance
import "../../../org.monet.performance/contents/ui/appnames.js" as Names

// A process in KDE's Processes table, and under its own name the app it belongs to, by the
// name the Applications page gives it (R.E.P.O. under REPO.exe, Chromium under chrome): in the
// list for each process of an app, in the tree where the app's group begins. KDE's cell otherwise.
Table.FirstCellDelegate {
    id: cell
    // KDE's ProcessTableView, and {pid: {id, name}} of the apps (Processes.qml).
    property Item table
    property var apps: ({})

    readonly property string name: String(model.display || "")
    readonly property bool flat: table ? table.flatList : true
    // The process and the one that started it, as the tree shows them.
    readonly property var place: {
        // A reused row can acquire a different PID with exactly the same name.
        // Observe the delegate role itself, before the string binding drops equal values.
        model.display
        const processes = table ? table.processModel : null
        const empty = {pid: 0, parent: 0}
        if (!processes || processes.pidColumn < 0 || !treeView || !treeView.model || model.row < 0 || model.row >= treeView.rows) return empty
        let index = treeView.index(model.row, 0)
        // Follow the index's own proxies, including mirrored columns. The view and
        // table can detach in either order when closing or rebuilding the page.
        for (let step = 0; index.valid && index.model !== processes && step < 6; ++step) {
            const proxy = index.model
            if (!proxy || typeof proxy.mapToSource !== "function") return empty
            index = proxy.mapToSource(index)
        }
        if (!index.valid || index.model !== processes) return empty
        const pid = processes.data(processes.index(index.row, processes.pidColumn, index.parent), Process.ProcessDataModel.Value)
        const parent = index.parent.valid
            ? processes.data(processes.index(index.parent.row, processes.pidColumn, index.parent.parent), Process.ProcessDataModel.Value) : 0
        return {pid: Number(pid) || 0, parent: Number(parent) || 0}
    }
    readonly property string detail: Names.processApp(name, apps[place.pid], apps[place.parent], flat)
    readonly property string shownName: Performance.ProcessNames.label(name)
    readonly property string secondary: Performance.ProcessNames.subtitle(name, shownName, detail)

    treeDecorationVisible: !flat
    iconName: name.split(" ")[0].toLowerCase()
    Accessible.name: secondary ? shownName + ", " + secondary : shownName

    contentItem: RowLayout {
        // The style shows the whole name as a tooltip when it doesn't fit.
        readonly property bool truncated: title.truncated || subtitle.truncated
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Icon {
            Layout.preferredWidth: cell.iconSize
            Layout.preferredHeight: Layout.preferredWidth
            Layout.alignment: Qt.AlignVCenter
            source: cell.iconName
            fallback: ""
            animated: false
            visible: status == Kirigami.Icon.Ready || !cell.isTreeNode
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: 0
            Label {
                id: title
                Layout.fillWidth: true
                text: cell.shownName
                textFormat: Text.PlainText
                elide: Text.ElideRight
                maximumLineCount: 1
            }
            Label {
                id: subtitle
                Layout.fillWidth: true
                visible: text !== ""
                text: cell.secondary
                textFormat: Text.PlainText
                elide: Text.ElideRight
                maximumLineCount: 1
                font: Kirigami.Theme.smallFont
                color: cell.selected ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.disabledTextColor
            }
        }
    }
}
