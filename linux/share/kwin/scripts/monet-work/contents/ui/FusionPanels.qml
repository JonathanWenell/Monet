// Wine's floating editor tools bypass normal stacking. Only send the area
// obscured by windows above the design, in logical client coordinates.
import QtQuick
import org.kde.kwin

Item {
    id: panels
    required property QtObject work
    property var watched: []
    property string sent: ""
    property string toolIds: ""
    property int revision: 0

    function palette(w) {
        return w && !w.deleted && !w.managed && w.dialog && !w.modal && w.pid > 0
            && /^(steam_proton|fusion360\.exe)$/i.test(String(w.resourceClass))
    }

    function rescan() {
        Qt.callLater(collect)
    }

    function collect() {
        const stack = Workspace.stackingOrder
        const designs = stack.filter(work.isFusion)
        const tools = stack.some(w => palette(w) && designs.some(d => d.pid === w.pid))
        // With no editor tools, even a long drag costs no layout calls.
        watched = tools ? stack.filter(w => w && !w.deleted &&
            (palette(w) || (w.managed && (w.normalWindow || w.dialog || w.utility)))) : []
        update()
    }

    function here(w) {
        return !w.hidden && !w.minimized && (w.onAllDesktops || w.desktops.includes(Workspace.currentDesktop))
            && (!w.activities?.length || w.activities.includes(Workspace.currentActivity))
    }

    function overlaps(a, b) {
        return a.x < b.x + b.width && b.x < a.x + a.width
            && a.y < b.y + b.height && b.y < a.y + a.height
    }

    function schedule() {
        if (watched.length) Qt.callLater(update)
    }

    function designLayout(stack, design, tools) {
        const g = design.clientGeometry
        if (!here(design)) return [g.width, g.height, null]
        const cuts = []
        for (let i = stack.indexOf(design) + 1; i < stack.length && cuts.length < 128; ++i) {
            const w = stack[i]
            if (!w || w.deleted || !w.managed || !(w.normalWindow || w.dialog || w.utility)
                    || w.opacity === 0 || !here(w)) continue
            const r = w.frameGeometry
            if (tools.some(t => overlaps(t.frameGeometry, r)))
                cuts.push([r.x - g.x, r.y - g.y, r.width, r.height])
        }
        return [g.width, g.height, cuts]
    }

    function update() {
        const stack = watched.length ? Workspace.stackingOrder : []
        const designs = stack.filter(work.isFusion)
        const tools = stack.filter(w => palette(w) && w.frameGeometry.width > 2 && w.frameGeometry.height > 2)
        // Only a change of membership needs another X11 tree scan. The
        // worker watches stack order separately, including identical frames.
        const ids = designs.concat(tools).map(w => String(w.internalId)).sort().join(",")
        if (ids !== toolIds) {
            toolIds = ids
            ++revision
        }
        const requests = []
        const owners = new Set(designs.map(w => w.pid))
        for (const pid of owners) {
            const group = designs.filter(w => w.pid === pid)
            const floating = tools.filter(w => w.pid === pid)
            if (!floating.length || group.some(w => !w.clientGeometry.width || !w.clientGeometry.height)) continue
            const layouts = group.map(w => designLayout(stack, w, floating))
            requests.push(pid + " " + JSON.stringify([revision, layouts]))
        }
        send(requests.join("\n"))
    }

    function send(request) {
        if (sent === request) return
        sent = request
        clip.arguments = [request]
        clip.call()
    }

    DBusCall {
        id: clip
        service: "org.monet.Work"
        path: "/org/monet/Work"
        dbusInterface: "org.monet.Work"
        method: "FusionPanels"
        onFinished: retry.attempts = 0
        onFailed: {
            panels.sent = ""
            if (panels.watched.length && retry.attempts < 2) retry.restart()
        }
    }
    Timer {
        id: retry
        property int attempts: 0
        interval: attempts === 0 ? 500 : 1600
        onTriggered: { ++attempts; panels.schedule() }
    }
    Instantiator {
        model: panels.watched
        delegate: Connections {
            required property var modelData
            target: modelData
            ignoreUnknownSignals: true
            function onStackingOrderChanged() { panels.schedule() }
            function onFrameGeometryChanged() { panels.schedule() }
            function onHiddenChanged() { panels.schedule() }
            function onMinimizedChanged() { panels.schedule() }
            function onDesktopsChanged() { panels.schedule() }
            function onActivitiesChanged() { panels.schedule() }
        }
    }
    Connections {
        target: Workspace
        ignoreUnknownSignals: true
        function onWindowAdded(w) {
            if (panels.palette(w) || (panels.watched.length && w.managed)) panels.rescan()
        }
        function onWindowRemoved(w) { if (panels.watched.includes(w)) panels.rescan() }
        function onWindowActivated() { panels.schedule() }
        function onCurrentDesktopChanged() { panels.schedule() }
        function onCurrentActivityChanged() { panels.schedule() }
    }
    Component.onDestruction: send("")
}
