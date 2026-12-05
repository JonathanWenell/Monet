import QtQuick
import org.kde.kwin
import org.kde.plasma.workspace.dbus as Bus

// App surfaces are rectangles. Only windows intersecting the compact notch
// need a lower top edge; windows beside it retain the full screen height.
// Keep this independent of the expanded popup, which must not move apps each
// time the user opens a page or hovers a music control.
Item {
    id: safe
    property bool positionWindows: true
    property var watches: Object.create(null)
    property var notchIds: []

    // Layer-shell panels have no window title. Ask Plasma which top panels
    // contain only our notch, then match their live compositor rectangles.
    // Refresh on panel/output events, never on a polling loop or app moves.
    Timer { id: lookupLater; interval: 80; onTriggered: lookup.call() }
    DBusCall {
        id: lookup
        service: "org.kde.plasmashell"
        path: "/PlasmaShell"
        dbusInterface: "org.kde.PlasmaShell"
        method: "evaluateScript"
        arguments: [`print(JSON.stringify(panels().filter(p => p.location === "top"
            && p.widgetIds.length === 1 && p.widgets("org.monet.notch").length === 1).map(p => {
                const s = screenGeometry(p.screen), width = p.length;
                let x = (s.width - width) / 2 + p.offset;
                if (p.alignment === "left") x = p.offset;
                else if (p.alignment === "right") x = s.width - width - p.offset;
                return {x:s.x + x, y:s.y, width:width, height:p.height};
            })))`]
        onFinished: values => {
            try {
                const bounds = JSON.parse(String(values[0]))
                safe.notchIds = Workspace.stackingOrder.filter(w => w.dock && !w.deleted
                    && bounds.some(n => safe.same(n, w.frameGeometry))).map(w => String(w.internalId))
            } catch (error) { safe.notchIds = [] }
            safe.schedule()
        }
        onFailed: { safe.notchIds = []; safe.schedule() }
    }
    Bus.DBusServiceWatcher {
        busType: Bus.BusType.Session
        watchedService: "org.kde.plasmashell"
        onRegisteredChanged: {
            safe.notchIds = []
            if (registered) lookupLater.restart()
            safe.schedule()
        }
    }
    function panels() {
        return Workspace.stackingOrder.filter(w => w && !w.deleted && w.dock && !w.hidden && !w.minimized
            && notchIds.includes(String(w.internalId)))
    }
    function same(a, b) {
        return a && b && ["x", "y", "width", "height"].every(k => Math.abs(a[k] - b[k]) < 0.5)
    }
    function copy(g) { return Qt.rect(g.x, g.y, g.width, g.height) }
    function safeTop(original, docks) {
        let top = original.y
        for (const panel of docks) {
            const d = panel.frameGeometry, screen = panel.output.geometry
            if (Math.abs(d.y - screen.y) > 1) continue
            // Include the host's input region: a taller configured panel can
            // still intercept clicks below the painted compact face.
            const bottom = Math.ceil(d.y + d.height)
            if (original.x < d.x + d.width && original.x + original.width > d.x
                && original.y < bottom && original.y + original.height > d.y)
                top = Math.max(top, bottom)
        }
        return top
    }
    // Snap's top-row slots keep their bottom boundary, so they cannot overlap
    // the row below when their top is moved out from under the notch.
    function trim(rect) {
        const top = safeTop(rect, panels())
        return Qt.rect(rect.x, top, rect.width, Math.max(1, rect.y + rect.height - top))
    }
    function fit(w, original, docks) {
        const top = safeTop(original, docks.filter(p => p.output === w.output))
        if (top === original.y) return original
        const area = Workspace.clientArea(KWin.MaximizeArea, w)
        const border = w.frameGeometry.height - w.clientGeometry.height
        const minimum = w.minSize.height + border
        const bottom = (Number(w.maximizeMode) & 1) || w.tile
            ? original.y + original.height : area.y + area.height
        const height = w.resizeable
            ? Math.max(minimum, Math.min(original.height, bottom - top)) : original.height
        return Qt.rect(original.x, top, original.width, height)
    }
    function apply(entry, docks) {
        const w = entry.window
        if (!w || w.deleted || !w.managed || !(w.normalWindow || w.dialog || w.utility)
            || w.specialWindow || w.popupWindow || w.fullScreen || !w.moveable || !w.output
            || w.move || w.resize) {
            entry.original = null
            entry.applied = null
            return
        }
        if (w.minimized || w.hidden) return
        const current = copy(w.frameGeometry)
        const mode = Number(w.maximizeMode)
        // A deliberate move/resize becomes the new starting point. Only undo
        // our own exact adjustment when the notch disappears or changes size.
        if (mode !== entry.mode || !same(current, entry.applied)) entry.original = null
        const original = entry.original || current
        const next = fit(w, original, docks)
        if (same(current, next)) return
        entry.original = copy(original)
        entry.applied = copy(next)
        entry.mode = mode
        w.frameGeometry = next
    }
    function schedule() { if (!later.running) later.start() }
    Timer {
        id: later
        interval: 16
        onTriggered: {
            if (!safe.positionWindows) return
            const docks = safe.panels()
            for (const id of Object.keys(safe.watches)) safe.apply(safe.watches[id], docks)
        }
    }
    function watch(w) {
        if (!w || w.deleted || !(w.dock || w.normalWindow || w.dialog || w.utility)) return
        if (!positionWindows && !w.dock) return
        const id = String(w.internalId)
        if (!watches[id]) watches[id] = watcher.createObject(safe, {window: w})
        if (w.dock) lookupLater.restart()
        schedule()
    }
    function remove(w) {
        const id = String(w.internalId)
        if (watches[id]) watches[id].destroy()
        delete watches[id]
        if (w.dock) lookupLater.restart()
        schedule()
    }
    Component.onCompleted: { Workspace.stackingOrder.forEach(safe.watch); lookupLater.restart() }
    Connections {
        target: Workspace
        function onWindowAdded(window) { safe.watch(window) }
        function onWindowRemoved(window) { safe.remove(window) }
        function onScreensChanged() { lookupLater.restart(); safe.schedule() }
        function onVirtualScreenGeometryChanged() { lookupLater.restart(); safe.schedule() }
        function onCurrentDesktopChanged() { safe.schedule() }
    }
    Component {
        id: watcher
        Connections {
            required property var window
            property var original: null
            property var applied: null
            property int mode: 0
            target: window
            function onFrameGeometryChanged() { if (window.dock) lookupLater.restart(); safe.schedule() }
            function onHiddenChanged() { safe.schedule() }
            function onMinimizedChanged() { safe.schedule() }
            function onMaximizedChanged() { safe.schedule() }
            function onFullScreenChanged() { safe.schedule() }
            function onOutputChanged() { safe.schedule() }
            function onInteractiveMoveResizeFinished() { safe.schedule() }
        }
    }
}
