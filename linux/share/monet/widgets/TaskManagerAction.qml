import QtQuick
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.taskmanager as TaskManager

PlasmaCore.Action {
    id: action
    objectName: "monet-task-manager"
    text: i18nd("monet", "Task Manager")
    icon.name: "utilities-system-monitor"
    property var menuApplet: null
    property bool showInAppletMenu: true
    // Not "menu": that is Plasma's own submenu property on an Action.
    property Connections menuWatch: Connections {
        target: action.menuApplet
        function onContextualActionsAboutToShow() {
            action.showInAppletMenu = !action.menuApplet.containment?.internalAction("monet-task-manager")
        }
    }
    // Creating the window model only on demand avoids a resident model in every
    // panel action. Activating a task also restores a minimized Wayland window.
    onTriggered: {
        if (activateLater.running || runner) return
        cleanup.stop()
        if (!tasks) tasks = taskFactory.createObject(action)
        activateLater.start()
        Qt.callLater(action.tryExisting)
    }
    function isTaskManager(appId) {
        return ["org.kde.plasma-systemmonitor", "plasma-systemmonitor"].includes(String(appId).replace(/\.desktop$/, ""))
    }
    property QtObject tasks: null
    // AppId and IsWindow can arrive separately. Coalesce each burst, and
    // let the existing grace period expire only if no window has appeared.
    property Component taskFactory: Component {
        TaskManager.TasksModel {
            groupMode: TaskManager.TasksModel.GroupDisabled
            onRowsInserted: if (activateLater.running) Qt.callLater(action.tryExisting)
            onDataChanged: if (activateLater.running) Qt.callLater(action.tryExisting)
            onModelReset: if (activateLater.running) Qt.callLater(action.tryExisting)
        }
    }
    function tryExisting() {
        if (activateLater.running) activateExisting()
    }
    function activateExisting() {
        if (!tasks) return false
        for (let row = 0; row < tasks.rowCount(); ++row) {
            const index = tasks.index(row, 0)
            if (isTaskManager(tasks.data(index, TaskManager.AbstractTasksModel.AppId))
                    && tasks.data(index, TaskManager.AbstractTasksModel.IsWindow)) {
                activateLater.stop()
                tasks.requestActivate(index)
                cleanup.restart()
                return true
            }
        }
        return false
    }
    property Timer activateLater: Timer {
        interval: 150
        onTriggered: {
            if (action.activateExisting()) return
            action.runner = runnerFactory.createObject(action)
            if (action.runner) action.runner.connectSource("'@LIBEXECDIR@/monet-quick' search-open system-monitor")
            cleanup.restart()
        }
    }
    property Timer cleanup: Timer {
        // requestActivate obtains a Wayland activation token asynchronously.
        // Keep its model alive until the request has been sent to KWin.
        interval: 1000
        onTriggered: { if (action.tasks) action.tasks.destroy(); action.tasks = null }
    }
    property QtObject runner: null
    property Component runnerFactory: Component {
        P5Support.DataSource {
            engine: "executable"
            connectedSources: []
            onNewData: (source, data) => {
                disconnectSource(source)
                action.runner = null
                destroy()
            }
        }
    }
}
