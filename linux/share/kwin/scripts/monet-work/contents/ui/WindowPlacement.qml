import QtQuick
import QtCore
import org.kde.kwin

Item {
    id: placement

    // This is separate from the restart checkpoint. Keep the last window's
    // mode and floating geometry even when there's no menu entry to relaunch.
    Settings {
        id: history
        location: StandardPaths.writableLocation(StandardPaths.ConfigLocation) + "/monet/window-placements.conf"
    }
    property var entries: Object.create(null)
    // Display changes can produce several intermediate window geometries. Keep
    // the user's preference until KWin has finished configuring the outputs.
    Connections {
        target: Workspace
        function onScreensChanged() { placement.layoutChanged() }
        function onVirtualScreenGeometryChanged() { placement.layoutChanged() }
    }
    Timer {
        id: layoutLater
        interval: 240
        onTriggered: {
            for (const id of Object.keys(placement.entries)) {
                const entry = placement.entries[id]
                if (!entry.reflowPending) continue
                entry.fitted = false
                placement.restore(entry)
                entry.reflowPending = false
                entry.geometryChanged()
            }
        }
    }
    function layoutChanged() {
        for (const id of Object.keys(entries)) entries[id].layoutChanged()
        layoutLater.restart()
    }
    function savedMode(record) {
        const mode = record.maximizeMode
        return Number.isInteger(mode) && mode >= 0 && mode <= 3 ? mode : (record.maximized === true ? 3 : 0)
    }

    function key(w) {
        if (!w || !w.normalWindow || w.skipTaskbar || w.transient || w.dialog || !w.managed)
            return ""
        let id = String(w.desktopFileName || "").split("/").pop().replace(/\.desktop$/, "")
        if (id === "org.monet.SpotifyPreview") id = "com.spotify.Client"
        // Fusion and unrelated games can both report steam_proton. Never
        // transfer fullscreen or bounds between them via the runner name.
        if (/^[\w.+-]{1,255}$/.test(id) && id.toLowerCase() !== "steam_proton") return "apps/" + id
        const cls = String(w.resourceClass || "").toLowerCase()
        return /^[\w.+-]{1,255}$/.test(cls) && cls !== "wine" && cls !== "steam_proton" ? "classes/" + cls : ""
    }

    function saved(app) {
        try {
            const previous = app === "apps/com.spotify.Client"
                ? history.value("apps/org.monet.SpotifyPreview", "null") : "null"
            const record = JSON.parse(history.value(app, previous))
            // A late resize can leave the old origin paired with the new
            // height. Only repair positions invalid on the *original* screen.
            // A temporarily smaller display must not erase a valid placement.
            if (isPanelKey(app) && record && hasBounds(record)
                    && record.areaWidth >= record.width && record.areaHeight >= record.height
                    && (record.x < -1 || record.y < -1 || record.x + record.width > record.areaWidth + 1
                        || record.y + record.height > record.areaHeight + 1)) {
                record.x = Math.floor((record.areaWidth - record.width) / 2)
                record.y = Math.floor((record.areaHeight - record.height) / 2)
            }
            if (record && record.screen && (hasBounds(record) || record.fullscreen === true || savedMode(record)))
                return record
        } catch (error) {
            // A damaged preference is treated as a first launch.
        }
        return null
    }

    function hasBounds(record) {
        return record && [record.x, record.y, record.width, record.height].every(Number.isFinite)
            && record.width > 0 && record.height > 0
    }

    function screenOf(output) {
        return {name: String(output.name || ""), maker: String(output.manufacturer || ""),
                model: String(output.model || ""), serial: String(output.serialNumber || "")}
    }

    function matchingScreen(screen) {
        const sameModel = Workspace.screens.filter(o => screen.model
            && o.manufacturer === screen.maker && o.model === screen.model)
        const exact = screen.serial
            ? sameModel.filter(o => o.serialNumber === screen.serial) : []
        if (exact.length === 1) return exact[0]
        if (sameModel.length === 1 && !screen.serial) return sameModel[0]
        return Workspace.screens.find(o => o.name === screen.name && (!screen.model || !o.model
            || (o.model === screen.model && (!screen.serial || !o.serialNumber || o.serialNumber === screen.serial))))
    }

    function snapshot(w) {
        if (w.fullScreen || w.tile || Number(w.maximizeMode) !== 0 || !w.output || !w.moveable)
            return null
        const g = w.frameGeometry
        const area = Workspace.clientArea(KWin.MaximizeArea, w)
        if (area.width <= 0 || area.height <= 0 || g.width <= 0 || g.height <= 0) return null
        return {x: g.x - area.x, y: g.y - area.y, width: g.width, height: g.height,
                areaWidth: area.width, areaHeight: area.height, screen: screenOf(w.output), maximized: false}
    }

    // Panel reservation changed on this screen. Follow the edge only when
    // the saved window actually touched it. Preserve deliberate margins.
    function bottomAligned(bounds, area) {
        return Math.abs(bounds.areaWidth - area.width) <= 1
            && Math.abs(bounds.areaHeight - area.height) <= 128
            && Math.abs(bounds.y + bounds.height - bounds.areaHeight) <= 1
    }

    // A client may send its old configure after mapping, or Plasma can
    // release a temporary panel reservation without a screensChanged signal.
    function settleBottom(entry) {
        const w = entry.window
        if (!w || w.deleted || !w.output || w.move || w.resize || w.tile || w.fullScreen
            || w.minimized || entry.reflowPending || entry.fitted || !key(w)) return
        const vertical = Number(w.maximizeMode) & 1
        const b = entry.edgeFrame
        if (!vertical && (!b || !w.resizeable || Number(w.maximizeMode) !== 0)) return
        const area = Workspace.clientArea(KWin.MaximizeArea, w)
        const g = w.frameGeometry
        const gap = area.y + area.height - g.y - g.height
        if (gap <= 0.01 || gap > 128) return
        if (!vertical && (!bottomAligned(b, area) || b.screen.name !== w.output.name
                || Math.abs(g.x - area.x - b.x) > 1 || Math.abs(g.width - b.width) > 1
                || Math.abs(g.y - area.y - b.y) > 1)) return
        const height = (vertical || Math.abs(b.y) <= 1) ? area.height : Math.min(b.height, area.height)
        const y = area.y + area.height - height
        if (Math.abs(g.y - y) > 128 || Math.abs(g.height - height) > 128) return
        w.frameGeometry = Qt.rect(g.x, y, g.width, height)
        // Never repeatedly resize a client with fixed size increments.
        entry.stopSettling()
    }

    function hasSibling(w, app) {
        return Workspace.stackingOrder.some(other => other !== w && !other.deleted && key(other) === app)
    }

    function isFitted(w, record) {
        if (!hasBounds(record) || w.fullScreen || Number(w.maximizeMode) !== 0) return false
        const area = Workspace.clientArea(KWin.MaximizeArea, w)
        const width = Math.min(record.width, area.width)
        const height = Math.min(record.height, area.height)
        const expected = {x: area.x + Math.max(0, Math.min(record.x, area.width - width)),
                          y: area.y + Math.max(0, Math.min(record.y, area.height - height)), width, height}
        const fitted = width < record.width - 1 || height < record.height - 1
            || Math.abs(expected.x - area.x - record.x) > 1 || Math.abs(expected.y - area.y - record.y) > 1
        return fitted && ["x", "y", "width", "height"].every(k => Math.abs(w.frameGeometry[k] - expected[k]) <= 1)
    }

    function restore(entry, restoreMode = true) {
        const w = entry.window
        const app = key(w)
        if (!app || w.deleted || w.move || w.resize || w.fullScreen || w.tile || !w.output || hasSibling(w, app))
            return
        const record = saved(app)
        if (!record) return
        if (Number(w.maximizeMode) !== 0) {
            if (restoreMode && record.fullscreen && w.fullScreenable) w.fullScreen = true
            return
        }
        if (!w.moveable) return
        // A window first seen fullscreen may only have a saved mode. In
        // that case keep the starting rectangle as its floating bounds.
        let bounds = hasBounds(record) ? record : snapshot(w)
        if (!bounds) return
        const matched = matchingScreen(record.screen)
        const output = matched || w.output
        const area = Workspace.clientArea(KWin.MaximizeArea, output, Workspace.currentDesktop)
        if (area.width <= 0 || area.height <= 0) return
        if (matched && bottomAligned(bounds, area)) {
            const height = Math.abs(bounds.y) <= 1 ? area.height : Math.min(bounds.height, area.height)
            bounds = Object.assign({}, bounds, {height, y: area.height - height, areaHeight: area.height})
        }
        const g = w.frameGeometry
        const border = Qt.size(g.width - w.clientGeometry.width, g.height - w.clientGeometry.height)
        const width = w.resizeable
            ? Math.max(w.minSize.width + border.width, Math.min(bounds.width, area.width, w.maxSize.width + border.width))
            : g.width
        const height = w.resizeable
            ? Math.max(w.minSize.height + border.height, Math.min(bounds.height, area.height, w.maxSize.height + border.height))
            : g.height
        const x = area.x + Math.max(0, Math.min(bounds.x, area.width - width))
        const y = area.y + Math.max(0, Math.min(bounds.y, area.height - height))
        const target = Qt.rect(x, y, width, height)
        entry.fitted = Math.abs(width - bounds.width) > 1 || Math.abs(height - bounds.height) > 1
            || Math.abs(x - area.x - bounds.x) > 1 || Math.abs(y - area.y - bounds.y) > 1
            || !matched
        entry.normal = entry.fitted ? bounds
            : {x: x - area.x, y: y - area.y, width: width, height: height, screen: screenOf(output),
               areaWidth: area.width, areaHeight: area.height}
        entry.edgeFrame = !entry.fitted && bottomAligned(entry.normal, area) ? entry.normal : null
        entry.applying = true
        try {
            w.frameGeometry = target
            const mode = restoreMode ? savedMode(record) : 0
            if (mode && w.maximizable) w.setMaximize(!!(mode & 1), !!(mode & 2), target)
            if (restoreMode && record.fullscreen && w.fullScreenable) w.fullScreen = true
        } finally {
            entry.applying = false
        }
    }

    function add(w, newlyOpened) {
        if (!w || !w.normalWindow || w.popupWindow || w.deleted || !w.managed) return
        const id = String(w.internalId)
        if (!entries[id]) entries[id] = watcher.createObject(placement, {window: w, pending: newlyOpened})
    }

    // Both apps supply their identity and initial size at map time. A
    // minimized Wayland window can come back with its old position but
    // a taller client area, leaving the bottom of the page inaccessible.
    function isPanelKey(app) {
        return app === "apps/monet-settings" || app === "apps/monet-store"
    }

    function keepOnScreen(entry) {
        const w = entry.window
        if (!w || w.deleted || w.minimized || !w.active || entry.pending || entry.applying
                || entry.reflowPending || w.move || w.resize || w.tile || !w.moveable
                || !w.output || w.fullScreen || Number(w.maximizeMode) !== 0 || !isPanelKey(key(w))) return
        const area = Workspace.clientArea(KWin.MaximizeArea, w)
        const g = w.frameGeometry
        if (area.width <= 0 || area.height <= 0) return
        const x = Math.max(area.x, Math.min(g.x, area.x + area.width - g.width))
        const y = Math.max(area.y, Math.min(g.y, area.y + area.height - g.height))
        if (Math.abs(g.x - x) > 1 || Math.abs(g.y - y) > 1)
            w.frameGeometry = Qt.rect(x, y, g.width, g.height)
    }

    function save(entry) {
        const w = entry.window
        const app = key(w)
        if (!app || entry.pending || entry.reflowPending || w.move || w.resize || !w.output || hasSibling(w, app)) return
        const previous = saved(app)
        const full = w.fullScreen
        const mode = Number(w.maximizeMode)
        // Fitting a window to a smaller work area is not a new user preference.
        // Preserve its normal bounds and monitor, but still remember deliberate
        // maximize/fullscreen changes while it is temporarily constrained.
        const preserve = previous && !entry.moved
            && (entry.fitted || !matchingScreen(previous.screen) || isFitted(w, previous))
        const floating = preserve ? null : snapshot(w)
        if (floating) entry.normal = floating
        if (!floating && !full && !mode && !preserve) return
        const normal = preserve ? previous : floating || entry.normal || previous
        const record = Object.assign({}, normal, {screen: preserve ? previous.screen : screenOf(w.output), maximizeMode: mode,
                                                  maximized: mode === 3, fullscreen: full})
        // A restart checkpoint can retain the original bounds only when this
        // exact window still has the fitted geometry. No app-wide guesses when
        // there are multiple windows or the user has since changed its size.
        delete record.fitted
        if (preserve && !full && !mode) {
            const g = w.frameGeometry
            record.fitted = {id: String(w.internalId), screen: String(w.output.name),
                             rect: {x: g.x, y: g.y, width: g.width, height: g.height}}
        }
        if (!preserve && !full && (mode === 1 || mode === 2)) {
            // A vertically maximized window can still move or resize horizontally, and vice versa.
            const g = w.frameGeometry
            const area = Workspace.clientArea(KWin.MaximizeArea, w)
            if (mode === 1 || !hasBounds(normal)) {
                record.x = g.x - area.x
                record.width = g.width
            }
            if (mode === 2 || !hasBounds(normal)) {
                record.y = g.y - area.y
                record.height = g.height
            }
        }
        const value = JSON.stringify(record)
        if (value !== history.value(app, "")) {
            history.setValue(app, value)
            history.sync()
        }
        entry.moved = false
    }

    function remove(w) {
        const id = String(w.internalId)
        const entry = entries[id]
        if (!entry) return
        save(entry)
        delete entries[id]
        entry.destroy()
    }

    Component {
        id: watcher
        Item {
            id: entry
            required property var window
            property bool pending: false
            property bool moved: false
            property bool applying: false
            property bool fitted: false
            property bool reflowPending: false
            property bool recoverNormal: false
            property var normal: null
            property var resizeStart: null
            property var edgeFrame: null

            function stopSettling() {
                bottomLater.stop()
                edgeFrame = null
            }

            Timer {
                id: bottomLater
                property int remaining: 10
                interval: 450
                repeat: true
                onTriggered: {
                    if (!entry.pending) placement.settleBottom(entry)
                    if (--remaining <= 0) entry.stopSettling()
                }
            }

            function finishResize() {
                if (!window || !window.resize) resizeStart = null
            }

            function applyOnce(deadline = false) {
                if (!pending || (!deadline && !placement.key(window))) return
                pending = false
                placement.restore(entry)
                writeLater.restart()
            }
            // A Wayland client can acknowledge an older configure just
            // after activation. Check once more before saving geometry.
            Timer {
                id: recheck
                interval: 180
                onTriggered: placement.keepOnScreen(entry)
            }

            function geometryChanged() {
                if (bottomLater.running && window && !applying && !reflowPending && !fitted && !edgeFrame) {
                    const frame = placement.snapshot(window)
                    if (frame && Math.abs(frame.y + frame.height - frame.areaHeight) <= 1) edgeFrame = frame
                }
                if (recoverNormal && !reflowPending && !window.fullScreen && Number(window.maximizeMode) === 0)
                    normalLater.restart()
                if (pending) {
                    settle.restart()
                } else {
                    writeLater.restart()
                }
            }
            function layoutChanged() {
                if (pending || !window || window.move || window.resize) return
                moved = false
                reflowPending = true
                if (window.fullScreen || Number(window.maximizeMode) !== 0) recoverNormal = true
                writeLater.stop()
            }
            Timer {
                id: normalLater
                interval: 0
                onTriggered: {
                    if (!entry.recoverNormal || entry.reflowPending || entry.window.fullScreen
                        || Number(entry.window.maximizeMode) !== 0) return
                    entry.recoverNormal = false
                    placement.restore(entry, false)
                }
            }

            // Apps can update their size/identity just after mapping. Give the
            // initial configure a moment, with a deadline for animated starts.
            Timer {
                id: settle
                interval: entry.pending && placement.isPanelKey(placement.key(entry.window)) ? 0 : 220
                onTriggered: entry.applyOnce()
            }
            Timer { interval: 1100; running: entry.pending; onTriggered: entry.applyOnce(true) }
            // Keep geometry before logout begins. Compositor teardown can
            // destroy the script before it reports individual window closes.
            Timer { id: writeLater; interval: 350; onTriggered: placement.save(entry) }
            Connections {
                target: entry.window
                function onActiveChanged() {
                    if (entry.window && entry.window.active && placement.isPanelKey(placement.key(entry.window))) {
                        placement.keepOnScreen(entry)
                        recheck.restart()
                    }
                }
                function onFrameGeometryChanged() { entry.geometryChanged() }
                function onDesktopFileNameChanged() { entry.geometryChanged() }
                function onFullScreenChanged() {
                    if (entry.fitted && entry.window.fullScreen) entry.recoverNormal = true
                    entry.geometryChanged()
                }
                function onMaximizedChanged() { entry.geometryChanged() }
                function onInteractiveMoveResizeFinished() {
                    // Snap may maximize from another listener on this same signal.
                    Qt.callLater(entry.finishResize)
                    entry.geometryChanged()
                }
                function onInteractiveMoveResizeStarted() {
                    recheck.stop()
                    entry.stopSettling()
                    entry.pending = false
                    entry.moved = true
                    entry.fitted = false
                    entry.reflowPending = false
                    entry.recoverNormal = false
                    entry.resizeStart = entry.window.resize ? placement.snapshot(entry.window) : null
                }
                function onMaximizedAboutToChange() {
                    entry.pending = false
                    if (entry.fitted && !entry.applying) entry.recoverNormal = true
                    if (entry.applying || entry.reflowPending || entry.fitted) return
                    const frame = entry.resizeStart || placement.snapshot(entry.window)
                    if (frame) entry.normal = frame
                }
            }
            Component.onCompleted: {
                if (pending) bottomLater.start()
                geometryChanged()
            }
        }
    }
}
