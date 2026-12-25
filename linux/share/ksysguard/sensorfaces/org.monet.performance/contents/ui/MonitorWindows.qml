pragma Singleton
import QtQuick
import org.kde.taskmanager as TaskManager

// One event-driven window model for the monitor's QML engine. Wayland does not
// reliably reflect compositor-initiated minimization in QWindow.visibility.
// The windows themselves (their process, title, app and place in front) say what each app
// in the Applications page shows; only their titles, never what's inside them.
QtObject {
    id: state
    property bool hidden: false
    property var windows: []
    function identity(index) {
        // X11 IDs and Wayland UUIDs both survive row insertion/reordering.
        const ids = tasks.data(index, TaskManager.AbstractTasksModel.WinIdList)
        return ids && ids.length ? JSON.stringify(Array.from(ids, id => String(id)).sort()) : ""
    }
    function act(key, close) {
        if (!key) return false
        for (let row = 0; row < tasks.rowCount(); ++row) {
            const index = tasks.index(row, 0)
            if (tasks.data(index, TaskManager.AbstractTasksModel.IsWindow) !== true || identity(index) !== key) continue
            if (close) tasks.requestClose(index)
            else tasks.requestActivate(index)
            return true
        }
        return false // The window closed while its button was being pressed.
    }
    function isMonitor(appId) {
        return ["org.kde.plasma-systemmonitor", "plasma-systemmonitor"].includes(String(appId).replace(/\.desktop$/, ""))
    }
    function contains(outer, inner) {
        return !!outer && !!inner && inner.width > 0 && inner.height > 0
            && outer.x <= inner.x && outer.y <= inner.y
            && outer.x + outer.width >= inner.x + inner.width
            && outer.y + outer.height >= inner.y + inner.height
    }
    function allHidden(windows, cover) {
        // A window can be unfocused but still in view beside a game. Only
        // pause if every monitor window is accounted for, including on a
        // second output. Missing desktop or frame data keeps sampling on.
        const matches = windows.filter(window => window.isWindow && isMonitor(window.appId))
        return matches.length > 0 && matches.every(window => {
            if (window.minimized === true) return true
            if (window.active !== false) return false
            if (window.pinned === false && window.desktop && window.memberships?.length
                && !window.memberships.includes(window.desktop)) return true
            return !!cover && window.above === false && cover.order > window.order
                && contains(cover.frame, window.frame)
        })
    }
    function scan() {
        const all = [], shown = []
        let cover = null
        let key = ""
        for (let row = 0; row < tasks.rowCount(); ++row) {
            const index = tasks.index(row, 0)
            const window = {appId: tasks.data(index, TaskManager.AbstractTasksModel.AppId),
                isWindow: tasks.data(index, TaskManager.AbstractTasksModel.IsWindow),
                minimized: tasks.data(index, TaskManager.AbstractTasksModel.IsMinimized)}
            all.push(window)
            // Skip panels, popups and helper windows the compositor excludes
            // from the taskbar. Minimized windows remain normal applications.
            if (window.isWindow !== true || tasks.data(index, TaskManager.AbstractTasksModel.SkipTaskbar) === true) continue
            const active = tasks.data(index, TaskManager.AbstractTasksModel.IsActive)
            const order = tasks.data(index, TaskManager.AbstractTasksModel.StackingOrder)
            if (isMonitor(window.appId)) {
                window.active = active
                window.order = order
                window.above = tasks.data(index, TaskManager.AbstractTasksModel.IsKeepAbove)
                window.frame = tasks.data(index, TaskManager.AbstractTasksModel.Geometry)
                window.pinned = tasks.data(index, TaskManager.AbstractTasksModel.IsOnAllVirtualDesktops)
                const ids = tasks.data(index, TaskManager.AbstractTasksModel.VirtualDesktops)
                window.memberships = ids ? Array.from(ids) : []
                const output = tasks.data(index, TaskManager.AbstractTasksModel.ScreenGeometry)
                if (contains(output, window.frame)) {
                    window.desktop = typeof desktops.currentDesktopByScreenGeometry === "function"
                        ? desktops.currentDesktopByScreenGeometry(output) : desktops.currentDesktop
                }
            } else if (active === true && tasks.data(index, TaskManager.AbstractTasksModel.IsFullScreen) === true) {
                cover = {order, frame: tasks.data(index, TaskManager.AbstractTasksModel.Geometry)}
            }
            const seen = {key: identity(index), pid: Number(tasks.data(index, TaskManager.AbstractTasksModel.AppPid)) || 0,
                title: String(tasks.data(index, Qt.DisplayRole) || ""),
                appId: String(window.appId || ""),
                appName: String(tasks.data(index, TaskManager.AbstractTasksModel.AppName) || ""),
                active: active === true,
                minimized: window.minimized === true,
                order: Number(order) || 0}
            key += JSON.stringify(seen)
            seen.icon = tasks.data(index, Qt.DecorationRole)
            shown.push(seen)
        }
        hidden = allHidden(all, cover)
        // Unchanged windows keep the tables from looking at them again.
        if (key !== shownKey) {
            shownKey = key
            windows = shown
        }
    }
    property string shownKey: ""
    property QtObject desktops: TaskManager.VirtualDesktopInfo {}
    property QtObject desktopUpdates: Connections {
        target: state.desktops
        ignoreUnknownSignals: true
        function onCurrentDesktopChanged() { scanLater.restart() }
        function onCurrentDesktopForScreenChanged() { scanLater.restart() }
    }
    property QtObject tasks: TaskManager.TasksModel {
        groupMode: TaskManager.TasksModel.GroupDisabled
        filterByVirtualDesktop: false
        filterByCurrentVirtualDesktop: false
        filterByScreen: false
        filterByActivity: false
        filterMinimized: false
        filterHidden: false
    }
    property QtObject updates: Connections {
        target: state.tasks
        function onDataChanged(topLeft, bottomRight, roles) { scanLater.restart() }
        function onRowsInserted() { scanLater.restart() }
        function onRowsRemoved() { scanLater.restart() }
        function onModelReset() { scanLater.restart() }
        function onLayoutChanged() { scanLater.restart() }
    }
    property Timer scanLater: Timer { interval: 25; onTriggered: state.scan() }
    Component.onCompleted: scanLater.start()
}
