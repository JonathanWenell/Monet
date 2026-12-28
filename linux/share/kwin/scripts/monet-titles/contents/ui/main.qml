/*
 * Monet Titles: title bars that appear when you point at the top, as Zen's compact mode has its
 * toolbar.
 *
 * While it's on, the windows KWin frames get Monet's bare frame (monet-light picks MonetBare,
 * tools/make-decoration.py): its shadow alone, no title bar, so the app has the whole window.
 * Bring the pointer to the top of a window, or to the top of the screen over one that fills it,
 * and after a moment a title bar of Monet's glass appears over the window's top: the app's
 * icon and title, minimize, maximize and close. Drag it to move the window, double-click it to
 * fill the screen, right-click it for the window's menu. It fades away a moment after
 * the pointer leaves it. Only Fusion reserves a row above its design tools.
 *
 * Apps drawing their own controls only get compact fallback actions when the notch covers a
 * title-button corner. Zen and Monet's adapted frames keep their original controls. Never for
 * full screen, Plasma's own surfaces, or under a menu or panel. Pointing at an
 * exposed top edge reveals its controls even when another ordinary app overlaps their position.
 * KWin's Alt+F3 shortcut still opens the window's menu.
 * Settings → Light & Wallpaper turns it off (monet-quick pref titles: kwinrc [Script-monet-titles]
 * Hover, and monet-light gives the windows their glass title bars back).
 */
import QtQuick
import QtQml.Models
import org.kde.kwin
import org.kde.kirigami as Kirigami
import "hover.js" as Hover

Item {
    id: root

    property bool hovering: KWin.readConfig("Hover", true)
    Connections {
        target: Options
        function onConfigChanged() {
            root.hovering = KWin.readConfig("Hover", true)
            root.designsChanged()
            fusion.schedule()
            if (!root.hovering) {
                root.pending = null
                root.newWindow = null
                introduce.stop()
                reveal.stop()
                away.stop()
                bar.close(true)
            } else {
                root.queueEvaluation()
            }
        }
    }
    // Monet's motion (DESIGN.md); none, with animations turned off.
    readonly property real speed: Kirigami.Units.longDuration / 200
    // Mist or smoke, the way monet-light set the colors (Kirigami has no colors in KWin).
    readonly property bool smoke: palette.window.hslLightness < 0.5
    SystemPalette {
        id: palette
    }

    // The window the pointer waits at the top of, before its bar comes.
    property var pending: null
    property var newWindow: null
    property var preview: null
    property var lastClient: null
    property QtObject mouseMove: null
    property QtObject windowPalette: null
    Component.onCompleted: {
        bar.updatePanels(Workspace.stackingOrder)
        root.designsChanged()
        // The image supplies a bridge built against its exact KWin runtime.
        // Generic tarballs can still use KWin's scripting-only move action.
        try {
            mouseMove = Qt.createQmlObject('import org.monet.windowcontrols 1.0; WindowControls {}', root, "MonetTitleMove")
        } catch (error) { mouseMove = null }
        try {
            windowPalette = Qt.createQmlObject('import org.monet.windowpalette 1.0; WindowPalette {}', root, "MonetTitlePalette")
        } catch (error) { windowPalette = null }
    }

    function startMove(control = bar) {
        if (!control.window || !control.dragHeld) return
        // Restoring can remove the half of the title that received the
        // press. Retain the global origin for KWin's grab across the resize.
        const w = control.window, origin = control.dragOrigin, surface = control.dragSurface
        if (control.attached && control.filling) control.designFrame.toggle(w, origin)
        if (mouseMove) {
            if (mouseMove.beginMove(w, origin, surface.visible ? surface : control)) control.letGo()
        } else {
            whenActive(w, "move", control)
        }
    }

    // The bar's own window, which KWin lists with the rest.
    function ours(o) {
        return o.popupWindow && (o.caption === bar.title || o.caption === "Monet title glass")
    }

    // KWin's full-screen views (the overview, the windows side by side, the tile editor) take
    // the pointer and the screen while they're up.
    function busy() {
        return Workspace.isEffectActive("overview") || Workspace.isEffectActive("windowview")
            || Workspace.isEffectActive("tileseditor")
    }

    function coveredNow(w, layout = null, persistent = false) {
        const stack = Workspace.stackingOrder
        if (!layout) layout = Hover.windowLayout(w, stack)
        return Hover.covered(w, layout.main, stack, Workspace.currentDesktop, ours, persistent)
            || (layout.side !== null && Hover.covered(w, layout.side, stack, Workspace.currentDesktop, ours, persistent))
            || (!!layout.glass && Hover.covered(w, layout.glass, stack, Workspace.currentDesktop,
                o => o === layout.panel || ours(o), persistent))
    }

    function aroundBar(p) {
        if (Hover.onBar(bar.area, p) || (bar.layout.side && Hover.onBar(bar.layout.side, p))) return true
        // A completely covered title exposes a small menu beside the notch.
        // Keep it reachable along the panel's lower edge without treating the
        // notch itself as part of this window's controls.
        const w = bar.window
        return w && bar.layout.detached && p.y >= bar.layout.bridgeY
            && p.y < bar.layout.bridgeY + Hover.EDGE_DEPTH + Hover.SLACK
            && p.x >= Math.min(bar.area.x, w.clientGeometry.x)
            && p.x < Math.max(bar.area.x + bar.area.width, w.clientGeometry.x + w.clientGeometry.width)
    }

    function canShow(w) {
        // A background design must not drop controls over its tools while
        // the user is reaching for the first click that activates it.
        if (w === fusion.client || extraFrames.get(w)?.client || (Hover.fusionDesign(w) && w !== Workspace.activeWindow)) return false
        return (Hover.titleless(w) || Hover.notchControls(w, bar.panels)) && w.output
            && (w.onAllDesktops || w.desktops.indexOf(Workspace.currentDesktop) >= 0) && !busy() && !coveredNow(w)
    }

    function topWindow(p) {
        return Workspace.windowAt(Qt.point(p.x, p.y), 2).find(w => !ours(w)) || null
    }

    // The window whose top the pointer is at, if its bar may come there now.
    function aimedAt(p, hit) {
        return Hover.aimedAt(p, root.topWindow, root.canShow, bar.panels, hit)
    }

    function atClientEdge(w, p) {
        return w && !w.deleted && w.managed && (w.normalWindow || w.dialog || w.utility)
            && w.output && Hover.atWindowTop(w, p, bar.panels)
    }

    function nearEdge(p, hit) {
        // A snap outline or closing menu can be the top hit until KWin removes it.
        const active = Workspace.activeWindow
        if (atClientEdge(active, p)) return true
        if (hit === undefined) hit = root.topWindow(p)
        return hit !== active && atClientEdge(hit, p)
    }

    function edgeChanged() {
        if (fusion.client) fusion.schedule()
        for (const frame of extraFrames.values()) frame.schedule()
        if (root.hovering && !bar.held && nearEdge(Workspace.cursorPos)) root.queueEvaluation()
    }

    Instantiator {
        model: bar.panels
        delegate: Connections {
            required property var modelData
            target: modelData
            ignoreUnknownSignals: true
            function onFrameGeometryChanged() { root.edgeChanged() }
            function onHiddenChanged() { root.edgeChanged() }
            function onMinimizedChanged() { root.edgeChanged() }
        }
    }

    // As the pointer moves (once a frame at most): the bar stays while the pointer's on it or
    // holds it, comes a moment after the pointer reaches a window's top (passing by isn't enough),
    // and goes a moment after the pointer leaves it.
    function evaluate(retry = true) {
        if (!hovering) {
            return
        }
        const p = Workspace.cursorPos
        const w = bar.window
        if (bar.attached && (bar.held || aroundBar(p) || w.move || w.resize)) {
            pending = null
            reveal.stop()
            return
        }
        // A popup or another window can cover the old controls without moving the pointer.
        if (!bar.attached && bar.visible && w && !bar.held && !w.move && !w.resize) {
            if (!root.canShow(w)) {
                pending = null
                reveal.stop()
                away.stop()
                bar.close(true)
            } else if (!bar.open && aroundBar(p)) {
                bar.keepOpen()
            }
        }
        if (bar.open && w && (bar.held || w.move || w.resize || aroundBar(p))) {
            pending = null
            reveal.stop()
            away.stop()
            return
        }
        // Scope the hit to this frame. Geometry, effects and stacking can
        // all change between hovering here and the delayed reveal.
        const hit = topWindow(p)
        const aimed = aimedAt(p, hit)
        if (!aimed && retry && !bar.held && nearEdge(p, hit) && !root.busy()) settleEdge.restart()
        if (bar.open && aimed === w) {
            away.stop()
            return
        }
        if (aimed !== pending) {
            pending = aimed
            if (aimed) {
                reveal.restart()
            } else {
                reveal.stop()
            }
        }
        if (!bar.attached && bar.open && preview !== w && !away.running) {
            // Release the toolbar's input area as soon as the pointer leaves.
            if (Hover.fusionDesign(w)) bar.close(true)
            else away.start()
        }
    }

    Timer {
        id: look
        interval: 16
        onTriggered: root.evaluate()
    }
    Timer {
        id: settleEdge
        interval: Math.max(200, Math.round(300 * root.speed))
        onTriggered: root.evaluate(false)
    }
    function queueEvaluation() {
        if (root.hovering && !look.running) look.start()
    }
    Connections {
        target: Workspace
        function onCursorPosChanged() {
            settleEdge.stop()
            root.queueEvaluation()
        }
        // KWin exposes stackingOrder without a change signal. Its actual
        // window lifecycle/activation signals below cover those transitions.
        function onCurrentDesktopChanged() { root.queueEvaluation() }
        function onWindowAdded(w) {
            if (Hover.fusionDesign(w) || root.waitingForIdentity(w)) root.designsChanged()
            root.queueEvaluation()
            if (w && w.dock) bar.updatePanels(Workspace.stackingOrder)
            if (root.hovering && w && w.normalWindow && w.managed && !w.popupWindow && !w.transient) {
                root.newWindow = w
                introduce.restart()
            }
        }
        function onWindowRemoved(w) {
            if (w === fusion.owner || root.extraFrames.has(w) || root.unnamed.includes(w)) root.designsChanged()
            if (w === root.pending) { root.pending = null; reveal.stop() }
            if (w === root.newWindow) { root.newWindow = null; introduce.stop() }
            if (root.asked && root.asked.window === w) { root.asked = null; soon.stop() }
            if (w === bar.window) bar.close(true)
            if (w && w.dock) bar.updatePanels(Workspace.stackingOrder)
            if (w && !root.ours(w)) root.edgeChanged()
        }
        function onWindowActivated(w) {
            if (Hover.fusionDesign(w)) root.designsChanged()
            if (root.asked && root.asked.window === w) root.act()
            // KWin may announce the same client again as an internal popup maps.
            // A deliberate hover on an inactive window must survive that announcement.
            if (!w || !(w.normalWindow || w.dialog || w.utility) || w.popupWindow || w === root.lastClient) return
            const previous = root.lastClient
            root.lastClient = w
            if (!bar.attached && bar.visible && bar.window && bar.window !== w && !bar.held
                    && (bar.window === previous || root.preview === bar.window || root.coveredNow(bar.window))) {
                root.pending = null
                reveal.stop()
                bar.close(true)
            }
            root.queueEvaluation()
        }
    }

    Connections {
        target: Workspace.activeWindow
        ignoreUnknownSignals: true
        function onClientGeometryChanged() {
            if (target && !target.move && !target.resize && root.atClientEdge(target, Workspace.cursorPos))
                root.queueEvaluation()
        }
        function onInteractiveMoveResizeFinished() { root.edgeChanged() }
    }

    // Give a new foreground window a brief introduction after its first map.
    // Keep it open if the pointer is already on the controls when time is up.
    Timer {
        id: introduce
        interval: 220
        onTriggered: {
            const w = root.newWindow
            root.newWindow = null
            if (!w || w !== Workspace.activeWindow || !root.hovering || bar.held
                    || w.move || w.resize || Hover.fusionDesign(w) || !root.canShow(w)) return
            root.pending = null
            reveal.stop()
            away.stop()
            bar.openFor(w, Workspace.stackingOrder)
            root.preview = w
            previewTime.restart()
        }
    }
    Timer {
        id: previewTime
        interval: 2200
        onTriggered: {
            const w = root.preview
            root.preview = null
            if (bar.open && w && bar.window === w && !bar.held && !w.move && !w.resize
                    && !root.aroundBar(Workspace.cursorPos)) bar.close()
        }
    }
    Timer {
        id: reveal
        interval: Hover.fusionDesign(root.pending) ? 300 : 125
        onTriggered: {
            const w = root.aimedAt(Workspace.cursorPos)
            if (w && w === root.pending && !bar.held) {
                bar.openFor(w, Workspace.stackingOrder)
            } else if (root.pending && !bar.held && root.nearEdge(Workspace.cursorPos)) {
                // The outline may appear during the hover delay itself.
                settleEdge.restart()
            }
            root.pending = null
        }
    }
    Timer {
        id: away
        interval: 320
        onTriggered: {
            const w = bar.window
            const p = Workspace.cursorPos
            if (!w || bar.attached || bar.held || w.move || w.resize || aroundBar(p) || root.aimedAt(p) === w) {
                return
            }
            bar.close()
        }
    }
    // Gone, minimized, full screen, on another desktop or covered meanwhile (its menu opened over
    // it, another window raised): the bar goes too. Never while it's held or its window moves.
    Timer {
        interval: 150
        repeat: true
        running: bar.open && !bar.attached
        onTriggered: {
            const w = bar.window
            if (w && (bar.held || w.move || w.resize)) {
                return
            }
            if (!root.hovering || !root.canShow(w)) {
                bar.close(true)
            } else {
                // Older clients may change their allowed actions silently.
                bar.refreshActions()
            }
        }
    }
    Connections {
        target: bar.window
        ignoreUnknownSignals: true
        function onClosed() {
            bar.close(true)
        }
        // Monet Work can identify the Wine window after its first map.
        function onDesktopFileNameChanged() {
            if (bar.attached || !Hover.fusionDesign(target) || bar.held || target.move || target.resize) return
            if (root.preview === target) {
                root.preview = null
                previewTime.stop()
            }
            bar.close(true)
            root.queueEvaluation()
        }
        // Let go where the bar is, it stays until the pointer leaves it, as after any press.
        function onInteractiveMoveResizeFinished() {
            look.restart()
        }
    }

    // KWin moves, and shows the menu of, only the active window; an X11 app's turns active a
    // moment after it's asked to. Asked: {window, control, what: "move" or "menu", tries}.
    property var asked: null
    function whenActive(w, what, control = bar) {
        if (!w) {
            return
        }
        asked = { window: w, control: control, what: what, tries: 0 }
        if (Workspace.activeWindow !== w) {
            Workspace.activeWindow = w
        }
        act()
    }
    function act() {
        const a = asked
        if (!a) {
            return
        }
        // Let go already: a move now would stick to the pointer until the next click.
        if (!a.control || a.window.deleted || a.control.window !== a.window || !a.control.open || (a.what === "move" && !a.control.dragHeld)) {
            asked = null
            return
        }
        if (Workspace.activeWindow !== a.window) {
            a.tries += 1
            if (a.tries < 10) {
                soon.restart()
            } else {
                asked = null
            }
            return
        }
        asked = null
        soon.stop()
        if (a.what === "move") {
            Workspace.slotWindowMove()
            a.control.letGo()
        } else {
            a.control.close(true)
            Workspace.slotWindowOperations()
        }
    }
    Timer {
        id: soon
        interval: 20
        onTriggered: root.act()
    }

    // Keep an exposed row attached to each editor. Reusing the same bar
    // across focus changes would move a held title grip to another window.
    readonly property var extraFrames: new Map()
    // Wine can map two editors together and identify the inactive one last.
    // Listen only until Work supplies a desktop ID, without polling.
    property var unnamed: []
    function waitingForIdentity(w) {
        return w && !w.deleted && w.normalWindow && !w.transient && !w.skipTaskbar && !w.desktopFileName
            && String(w.resourceClass || "").toLowerCase() === "steam_proton"
    }
    Instantiator {
        model: root.unnamed
        delegate: Connections {
            required property var modelData
            target: modelData
            function onDesktopFileNameChanged() { root.designsChanged() }
        }
    }
    function designsChanged() {
        Qt.callLater(updateDesigns)
    }
    function updateDesigns() {
        const stack = hovering ? Workspace.stackingOrder : []
        unnamed = stack.filter(waitingForIdentity)
        const designs = stack.filter(w => w && !w.deleted && Hover.fusionDesign(w))
        const primary = designs.includes(fusion.owner) ? fusion.owner
            : designs.includes(Workspace.activeWindow) ? Workspace.activeWindow : designs[0] || null
        for (const [w, frame] of extraFrames) {
            if (w === primary || !designs.includes(w)) {
                if (w === primary) {
                    fusion.request = frame.request
                    frame.request = null
                }
                frame.release()
                frame.destroy()
                extraFrames.delete(w)
            }
        }
        fusion.owner = primary
        fusion.schedule()
        for (const w of designs) {
            if (w === primary || extraFrames.has(w)) continue
            const frame = additionalFrame.createObject(root, {owner: w})
            if (frame) extraFrames.set(w, frame)
        }
    }

    Component {
        id: additionalFrame
        FusionFrame {
            id: extra
            titles: root
            floating: fusion.floating
            bar: TitleBar {
                id: controls
                designFrame: extra
                speed: root.speed
                smoke: root.smoke
                paletteProvider: root.windowPalette
                onHeldChanged: if (!held) extra.schedule()
                onActivateAsked: if (window && Workspace.activeWindow !== window) Workspace.activeWindow = window
                onMoveAsked: root.startMove(controls)
                onMenuAsked: root.whenActive(window, "menu", controls)
                Component.onCompleted: updatePanels(Workspace.stackingOrder)
            }
        }
    }

    FusionFrame {
        id: fusion
        titles: root
        bar: bar
    }
    TitleBar {
        id: bar
        designFrame: fusion
        speed: root.speed
        smoke: root.smoke
        paletteProvider: root.windowPalette
        onOpenChanged: {
            if (!bar.open) {
                previewTime.stop()
                root.preview = null
                if (fusion.client && !bar.attached) fusion.schedule()
            }
        }
        onWindowChanged: {
            if (root.preview && root.preview !== bar.window) {
                previewTime.stop()
                root.preview = null
            }
        }
        onAreaChanged: if (bar.open) root.queueEvaluation()
        onHeldChanged: {
            if (bar.attached && !bar.held) fusion.schedule()
            if (bar.held && root.preview) {
                previewTime.stop()
                root.preview = null
            }
            if (bar.open) root.queueEvaluation()
        }
        onActivateAsked: {
            if (bar.window && Workspace.activeWindow !== bar.window) {
                Workspace.activeWindow = bar.window
            }
        }
        onMoveAsked: root.startMove()
        onMenuAsked: root.whenActive(bar.window, "menu")
    }
}
