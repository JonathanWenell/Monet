// A permanent title for one Fusion design. Use the existing Monet
// controls and KWin's move grab. Wine can reclaim a native maximized frame.
import QtQuick
import org.kde.kwin
import "hover.js" as Hover

Item {
    id: frame
    required property QtObject titles
    required property QtObject bar
    property var owner: null
    property var client: null
    property var request: null
    property var floating: new Map()

    // Fusion under Wine resizes back over the reserved row after a native
    // maximize and can even recreate its X11 window. Give it the final
    // client rectangle in one configure. Never match other Proton games.
    function wine(w) {
        return Hover.fusionDesign(w) && /^(steam_proton|wine|fusion360\.exe)$/i.test(String(w.resourceClass))
    }

    function bounds(w) {
        if (!wine(w) || !w.output || w.deleted || w.fullScreen || w.tile) return null
        const area = Workspace.clientArea(KWin.MaximizeArea, w)
        if (!area || area.height <= Hover.BAR * 3) return null
        return Qt.rect(area.x, area.y + Hover.BAR, area.width, area.height - Hover.BAR)
    }

    function fills(w) {
        const b = bounds(w)
        return !!b && Hover.sameFrame(w.frameGeometry, b)
    }

    function toggle(w, drag = null) {
        const b = bounds(w)
        if (!b || w.move || w.resize) return false
        const g = w.frameGeometry
        const restore = Hover.sameFrame(g, b)
        if (drag && !restore) return false
        if (w.maximizeMode !== 0) w.setMaximize(false, false)
        if (!restore) {
            floating.set(w, Qt.rect(g.x, g.y, g.width, g.height))
            w.frameGeometry = b
        } else {
            // A session can start filled, with no floating size yet.
            const r = floating.get(w)
            const width = r ? Math.min(r.width, b.width) : Math.round(b.width * 0.75)
            const height = r ? Math.min(r.height, b.height) : Math.round(b.height * 0.75)
            const x = drag ? drag.x - (drag.x - b.x) * width / b.width : r ? r.x : b.x + (b.width - width) / 2
            const y = drag ? b.y : r ? r.y : b.y + (b.height - height) / 2
            w.frameGeometry = Qt.rect(Math.max(b.x, Math.min(x, b.x + b.width - width)),
                                      Math.max(b.y, Math.min(y, b.y + b.height - height)), width, height)
            floating.delete(w)
        }
        return true
    }

    function schedule() {
        Qt.callLater(updateFrame)
    }

    function release() {
        if (bar.attached) bar.close(true)
        const r = request
        request = null
        if (r && r.window && !r.window.deleted && !r.window.fullScreen && !r.window.move && !r.window.resize
                && r.window.maximizeMode === r.mode && Hover.sameFrame(r.window.frameGeometry, r.target))
            r.window.frameGeometry = r.before
    }

    function updateFrame() {
        const active = Workspace.activeWindow
        // A click in another app needn't remove an exposed title. Never
        // configure a background window, or cover another app with its bar.
        const w = owner || (Hover.fusionDesign(active) ? active : client)
        const eligible = titles.hovering && w && !w.deleted && Hover.fusionDesign(w)
            && Hover.titleless(w) && w.output && (w.onAllDesktops || w.desktops.indexOf(Workspace.currentDesktop) >= 0)
        const area = eligible && typeof Workspace.clientArea === "function" && Workspace.clientArea(KWin.MaximizeArea, w)
        // Keep the compact fallback on older hosts and tiny outputs.
        client = area && area.height > Hover.BAR * 3 ? w : null
        if (!titles.hovering || (request && request.window === w && !Hover.fusionDesign(w))) release()
        if (bar.attached && bar.window !== client) bar.close(true)
        if (!client || w.move || w.resize || bar.held) return

        if (request && (request.window !== w || request.mode !== w.maximizeMode)) request = null
        const g = w.frameGeometry
        const target = Hover.designFrame(g, area, Hover.filling(w.maximizeMode), w.tile)
        if (w === active && !Hover.sameFrame(g, target)) {
            // A client may reject a configure or round to size increments.
            // Never chase the same request in a geometry-change loop.
            if (!request || !Hover.sameFrame(request.target, target) || !Hover.sameFrame(request.before, g)) {
                const before = Qt.rect(g.x, g.y, g.width, g.height)
                request = { window: w, mode: w.maximizeMode, before: before, target: target }
                w.frameGeometry = Qt.rect(target.x, target.y, target.width, target.height)
            } else if (Hover.filling(w.maximizeMode) && wine(w) && !request.recovered) {
                // A native shortcut can hit Wine's late full-height resize
                // too. Drop the conflicting state once, outside the grab.
                request.recovered = true
                w.setMaximize(false, false)
                w.frameGeometry = Qt.rect(target.x, target.y, target.width, target.height)
            }
        }

        // Never paint a tooltip over a toolbar, menu or another window.
        const layout = Hover.designLayout(w, bar.panels)
        if (layout.main.height < Hover.MIN_BUTTON || layout.main.y + layout.main.height > w.clientGeometry.y
                || titles.busy() || (active && active !== w && (active.fullScreen || active.modal || active.dock))
                || titles.coveredNow(w, layout, true)) {
            if (bar.attached) bar.close(true)
            return
        }
        const stack = Workspace.stackingOrder
        bar.overDesktop = Hover.overDesktop(w, layout, stack, Workspace.currentDesktop, titles.ours)
        if (!bar.open || (bar.window === w && !bar.attached))
            bar.openFor(w, stack, true)
    }

    Connections {
        target: Workspace
        ignoreUnknownSignals: true
        function onWindowActivated() { frame.schedule() }
        function onActiveWindowChanged() {
            if (Hover.fusionDesign(Workspace.activeWindow)) titles.designsChanged()
            frame.schedule()
        }
        function onCurrentDesktopChanged() { frame.schedule() }
        function onScreensChanged() { frame.schedule() }
        function onVirtualScreenGeometryChanged() { frame.schedule() }
        function onWindowAdded(w) {
            if (w && w.dock) bar.updatePanels(Workspace.stackingOrder)
            if (frame.client && !titles.ours(w)) frame.schedule()
        }
        function onWindowRemoved(w) {
            frame.floating.delete(w)
            if (frame.request && frame.request.window === w) frame.request = null
            if (frame.client === w) frame.client = null
            if (w && w.dock) bar.updatePanels(Workspace.stackingOrder)
            if (frame.client && !titles.ours(w)) frame.schedule()
        }
    }
    // Keep tracking the design when a second, non-overlapping app has
    // focus. Its title must disappear on minimize, close or fullscreen.
    Connections {
        target: frame.owner !== Workspace.activeWindow ? frame.owner : null
        ignoreUnknownSignals: true
        function onDesktopFileNameChanged() { titles.designsChanged(); frame.schedule() }
        function onFrameGeometryChanged() { frame.schedule() }
        function onFullScreenChanged() { frame.schedule() }
        function onMinimizedChanged() { frame.schedule() }
        function onHiddenChanged() { frame.schedule() }
        function onDesktopsChanged() { frame.schedule() }
    }
    Connections {
        target: Workspace.activeWindow
        ignoreUnknownSignals: true
        function onDesktopFileNameChanged() { titles.designsChanged(); frame.schedule() }
        function onFullScreenChanged() { frame.schedule() }
        function onMinimizedChanged() { frame.schedule() }
        function onHiddenChanged() { frame.schedule() }
        function onOutputChanged() { frame.schedule() }
        function onMaximizedChanged() { frame.schedule() }
        function onClientGeometryChanged() {
            if (frame.client && !target.move && !target.resize) frame.schedule()
        }
        function onFrameGeometryChanged() {
            if (target && (frame.client && frame.client !== target
                    || (!target.move && !target.resize && Hover.fusionDesign(target)))) frame.schedule()
        }
        function onInteractiveMoveResizeFinished() {
            if (frame.client === target) {
                frame.request = null
                frame.schedule()
            }
        }
    }
    Component.onCompleted: schedule()
    Component.onDestruction: release()
}
