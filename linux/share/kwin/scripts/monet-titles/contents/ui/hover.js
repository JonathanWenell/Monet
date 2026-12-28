.pragma library
// Monet Titles' arithmetic: which windows get a title bar that appears when you point at the top,
// where the pointer brings one, and where it goes. Plain functions of what KWin says about a
// window (rectangles in logical pixels), so the tests run them as they are.

// The same at every scale: KWin draws the bar at its screen's.
var BAR = 40     // the bar's height, as on Monet's own apps' title bars
var BUTTON_WIDTH = 44
var MIN_BUTTON = 24
var EDGE_DEPTH = 6   // the pointer stops at the screen edge
var FLOATING_DEPTH = 18  // an easier target when the pointer can pass the top in either direction
var ABOVE = 7   // let the pointer just overshoot a floating window's top
var BARE = 4     // a frame whose top is no taller than this has no title bar of its own
var SLACK = 4    // how far off the bar the pointer may stray before it goes

function rect(x, y, width, height) {
    return { x: x, y: y, width: width, height: height }
}

function overlaps(a, b) {
    return Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x) > 0
        && Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y) > 0
}

// Overlapping, or meeting along an edge.
function touches(a, b) {
    return Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x) > 0
        && Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y) >= 0
}

// Where a window's top can be seen: its own top, or its screen's when it reaches above it.
function visibleTop(client, screen) {
    return Math.max(client.y, screen.y)
}

// The bar: across the window's top, as wide as the window and never taller than it.
function barRect(client, screen) {
    var top = visibleTop(client, screen)
    var x = Math.round(client.x)
    var y = Math.round(top)
    var width = Math.max(1, Math.round(client.x + client.width) - x)
    var height = Math.max(1, Math.min(BAR, Math.round(client.y + client.height) - y))
    return rect(x, y, width, height)
}

function topNotch(dock, screen) {
    if (!dock || !dock.dock || dock.deleted || dock.hidden || dock.minimized) return false
    const d = dock.frameGeometry
    return Math.abs(d.y - screen.y) <= 1 && d.width < screen.width / 2
        && Math.abs(d.x + d.width / 2 - screen.x - screen.width / 2) <= 2
}

// Keep the native title and the panel independently clickable. Round the gap
// outwards so neither surface takes a pixel of the notch on fractional scales.
function barLayout(client, screen, stack) {
    var bar = barRect(client, screen)
    for (var i = 0; i < stack.length; ++i) {
        var dock = stack[i]
        if (!topNotch(dock, screen)) continue
        var d = dock.frameGeometry
        if (!overlaps(d, bar)) continue
        var leftWidth = Math.max(0, Math.min(bar.width, Math.floor(d.x) - bar.x))
        var right = Math.max(bar.x, Math.ceil(d.x + d.width))
        var rightWidth = Math.max(0, bar.x + bar.width - right)
        var leftPart = leftWidth > 0 ? rect(bar.x, bar.y, leftWidth, bar.height) : null
        var rightPart = rightWidth > 0 ? rect(right, bar.y, rightWidth, bar.height) : null
        if (rightWidth >= 3 * BUTTON_WIDTH + BAR) {
            return {main: rightPart, side: leftPart}
        }
        if (leftWidth >= 3 * BUTTON_WIDTH + BAR) {
            return {main: leftPart, side: rightPart}
        }
        // Keep three usable targets and a grip, even when only a short piece
        // of the title is visible. Prefer the larger side for compact controls.
        if (Math.max(leftWidth, rightWidth) >= 4 * MIN_BUTTON)
            return leftWidth > rightWidth ? {main: leftPart, side: rightPart}
                                         : {main: rightPart, side: leftPart}
        // Two short pieces can share the buttons. Their global order stays
        // minimize, maximize, close, and at least one piece retains a grip.
        var split = null
        for (const count of [2, 1]) {
            for (const gripLeft of [false, true]) {
                const width = Math.min(BUTTON_WIDTH,
                    (leftWidth - (gripLeft ? MIN_BUTTON : 0)) / count,
                    (rightWidth - (gripLeft ? 0 : MIN_BUTTON)) / (3 - count))
                if (width >= MIN_BUTTON && (!split || width > split.buttonWidth))
                    split = {main: rightPart, side: leftPart, sideButtons: count, buttonWidth: width}
            }
        }
        if (split) return split
        // Too little room for all three: expose the native window menu on the
        // visible piece instead of drawing another row beneath the notch.
        if (Math.max(leftWidth, rightWidth) >= MIN_BUTTON)
            return {main: leftWidth > rightWidth ? leftPart : rightPart, side: null, menu: true}
        // The entire top can be covered on a tiny dialog. Put a menu button
        // immediately beside the notch, with a pointer route below the panel.
        const leftRoom = Math.floor(d.x) - screen.x
        const rightRoom = screen.x + screen.width - Math.ceil(d.x + d.width)
        const useLeft = leftRoom >= BAR && (rightRoom < BAR || client.x + client.width / 2 <= d.x + d.width / 2)
        const width = Math.min(BAR, useLeft ? leftRoom : rightRoom)
        return {main: rect(useLeft ? Math.floor(d.x) - width : Math.ceil(d.x + d.width), bar.y, width, bar.height),
                side: null, menu: true, detached: true, bridgeY: Math.ceil(d.y + d.height)}
    }
    return {main: bar, side: null}
}

// The pointer at a window's top: within its reveal band. For a window
// that fills the screen, that's the screen's top edge, where the pointer stops by itself.
function atTop(client, screen, p, panels) {
    var top = visibleTop(client, screen)
    var depth = top === screen.y ? EDGE_DEPTH : FLOATING_DEPTH
    var start = Math.max(screen.y, top - ABOVE)
    if (p.x < client.x || p.x >= client.x + client.width || p.y < start) return false
    if (p.y < top + Math.min(depth, (client.y + client.height - top) / 3)) return true
    // When the whole top is covered, reveal the adjacent menu from the first
    // reachable part of the client. Never render a second title row there.
    for (const dock of panels || []) {
        if (!dock || dock.deleted || dock.hidden || dock.minimized) continue
        const d = dock.frameGeometry
        const edge = Math.ceil(d.y + d.height)
        if (Math.abs(d.y - screen.y) > 1 || top >= edge || p.x < d.x || p.x >= d.x + d.width
                || p.y < edge || p.y >= edge + EDGE_DEPTH || p.y >= client.y + client.height) continue
        return barLayout(client, screen, [dock]).detached === true
    }
    return false
}

// The top row of Fusion designs is a toolbar. Wine shares its steam_proton
// class with other apps, so use Monet Work's desktop ID, never a document title.
function fusionDesign(w) {
    if (!w || !w.normalWindow || w.dialog || w.utility || w.modal || w.transient || w.skipTaskbar) return false
    const id = String(w.desktopFileName || "")
    return id ? /^monet-autodesk-fusion(\.desktop)?$/.test(id)
              : String(w.resourceClass || "").toLowerCase() === "fusion360.exe"
}

function atWindowTop(w, p, panels) {
    const client = w.clientGeometry, screen = w.output.geometry
    if (!atTop(client, screen, p, panels)) return false
    if (!fusionDesign(w)) return true
    const layout = windowLayout(w, panels || [])
    // Keep the existing paths around the notch on very small windows.
    if (layout.sideButtons || layout.menu) return true
    const top = visibleTop(client, screen)
    return p.y < top + (top === screen.y ? 2 : 5)
        && p.x >= layout.main.x && p.x < layout.main.x + layout.main.width
}

// Most pointer movement is inside app content. Reject that cheap geometry case
// before eligibility walks KWin's window stack to check occlusion.
function aimedAt(p, pick, eligible, panels, w = pick(p)) {
    if (!w || w.desktopWindow) w = pick({ x: p.x, y: p.y + ABOVE })
    if (!w || w.move || w.resize || !w.output
            || !atWindowTop(w, p, panels)) return null
    return eligible(w) ? w : null
}

// Still on the bar, or only just off it: the bar stays until the pointer is away.
function onBar(bar, p) {
    return p.x >= bar.x - SLACK && p.x < bar.x + bar.width + SLACK
        && p.y >= bar.y - SLACK && p.y < bar.y + bar.height + SLACK
}

// Which windows get a bar: those KWin frames itself with no title bar in the frame. Monet's
// frames are never opaque (Aurorae's never are), so KWin's frame shows as decorationHasAlpha; an
// app that draws its own title bar (GTK, Chromium, Zen, Monet's own apps) has none. Never a window
// that's full screen (a game), minimized or hidden, nor Plasma's and KWin's own (panels, the
// desktop, notifications, popups, the screen-edge outline).
function ownControls(w) {
    // CSD and explicitly undecorated windows own their top edge. Alpha alone
    // does not distinguish them from Monet's transparent server-side frame.
    if (w.noBorder === true || w.clientSideDecorated === true) return true
    // Bambu's wxWidgets mainframe supplies BBLTopbar even when XWayland gives
    // it a server-side frame. Its settings and other dialogs still need ours.
    const ids = [w.resourceClass, w.desktopFileName].map(id => String(id || "").toLowerCase().replace(/\.desktop$/, ""))
    const bambu = ids.some(id => ["bambustudio", "bambu-studio", "com.bambulab.bambustudio"].includes(id))
    return bambu && w.normalWindow && !w.dialog && !w.transient && !w.modal
        && (!w.windowRole || w.windowRole === "mainframe")
}

function titleless(w) {
    if (!available(w) || !w.decorationHasAlpha || ownControls(w)) return false
    return w.clientGeometry.y - w.frameGeometry.y <= BARE
}

function available(w) {
    if (!w || w.deleted || !w.managed || w.minimized || w.hidden || w.fullScreen)
        return false
    if (!(w.normalWindow || w.dialog || w.utility) || w.specialWindow || w.popupWindow || w.outline)
        return false
    return w.clientGeometry.width > 0 && w.clientGeometry.height > 0
}

function notchControls(w, stack) {
    if (!available(w) || !customHeader(w) || !w.output) return false
    // These shipped integrations move their original buttons. Other apps get
    // compositor actions only while a title-button corner is obstructed; their
    // UI is neither inspected nor modified. Never identify an app by its title.
    const adapted = ["app.zen_browser.zen", "zen", "zen-bin", "monet-settings",
        "monet-store", "monet-games", "monet-apps", "monet-notch-settings", "plasmashell"]
    if ([w.resourceClass, w.desktopFileName].some(id => adapted.includes(String(id || "").toLowerCase().replace(/\.desktop$/, ""))))
        return false
    const client = w.clientGeometry, screen = w.output.geometry
    // Include left-side layouts too. A central notch over a maximized app's
    // content does not justify duplicating its unobstructed corner controls.
    const width = Math.min(3 * BUTTON_WIDTH, client.width)
    const height = Math.min(BAR, client.height)
    const left = rect(client.x, client.y, width, height)
    const right = rect(client.x + client.width - width, client.y, width, height)
    return stack.some(dock => topNotch(dock, screen)
        && (overlaps(dock.frameGeometry, left) || overlaps(dock.frameGeometry, right)))
}

function customHeader(w) {
    // Wayland CSD windows in KWin need not set noBorder, and older scripting
    // APIs do not expose clientSideDecorated. Use the same absent-frame evidence
    // that excludes them from titleless(), without including a normal frame.
    return ownControls(w) || (!w.decorationHasAlpha && w.clientGeometry.y - w.frameGeometry.y <= BARE)
}

// Fusion's first row contains design tools. Keep the whole title outside
// the client, rounding toward the screen edge at fractional scales.
function designLayout(w, panels) {
    const c = w.clientGeometry, screen = w.output.geometry
    const x = Math.max(c.x, screen.x)
    const right = Math.min(c.x + c.width, screen.x + screen.width)
    // At fractional scale a requested 40 can come back as 39.47. Fit
    // the row in the available whole pixels instead of hiding both halves.
    const bottom = Math.floor(c.y)
    const top = Math.max(screen.y, bottom - BAR)
    const client = rect(x, top, right - x, bottom - top)
    const layout = barLayout(client, screen, panels)
    // Keep the clickable pieces clear of the panel. Paint through the
    // space between them, clipped to Fusion even if only one side fits.
    if (!layout.detached) {
        const row = barRect(client, screen)
        const panel = panels.find(p => topNotch(p, screen) && overlaps(p.frameGeometry, row))
        if (panel) {
            const d = panel.frameGeometry
            const start = Math.max(row.x, Math.floor(d.x))
            const end = Math.min(row.x + row.width, Math.ceil(d.x + d.width))
            layout.panel = panel
            layout.glass = rect(start, row.y, end - start, row.height)
        }
    }
    return layout
}

// Always work from the output's usable area. A second configure, including
// the one KWin sends for our own request, must never take another row.
function designFrame(g, area, maximized, tiled) {
    const top = area.y + BAR
    // A Wine window can lose horizontal maximization while remaining
    // screen-sized. Don't leave its rightmost buttons beyond the output.
    if (!tiled && Math.abs(g.width - area.width) <= 1
            && Math.abs(g.height + BAR - area.height) <= 1)
        return rect(area.x, top, g.width, g.height)
    if (maximized)
        return rect(g.x, top, g.width, area.height - BAR)
    if (g.y >= top - 1) return g
    const height = tiled ? Math.max(1, g.y + g.height - top) : g.height
    return rect(g.x, top, g.width, Math.min(height, area.height - BAR))
}

// KWin script windows cannot blur the window below them. Only let the
// desktop show through. Over another app use WindowGlass's paper fallback.
function overDesktop(w, layout, stack, desktop, ignore) {
    for (const o of stack) {
        if (!o || o === w || o.deleted || o.desktopWindow || o.dock || o.minimized
                || o.hidden || o.opacity === 0 || ignore(o)) continue
        if (desktop && !o.onAllDesktops && o.desktops && o.desktops.indexOf(desktop) < 0) continue
        if (overlaps(o.frameGeometry, layout.main) || (layout.side && overlaps(o.frameGeometry, layout.side))
                || (layout.glass && overlaps(o.frameGeometry, layout.glass)))
            return false
    }
    return true
}

function sameFrame(a, b) {
    return Math.abs(a.x - b.x) <= 1 && Math.abs(a.y - b.y) <= 1
        && Math.abs(a.width - b.width) <= 1 && Math.abs(a.height - b.height) <= 1
}

function windowLayout(w, stack, compact) {
    const screen = w.output.geometry
    const layout = barLayout(w.clientGeometry, screen, stack)
    const fusion = fusionDesign(w)
    if ((fusion || (compact === undefined ? customHeader(w) : compact)) && !layout.sideButtons) {
        // A small group of actions, not a second full-width title bar. Preserve
        // the existing split/menu layouts when exposed room is unusually tight.
        const area = layout.main, width = Math.min(area.width, 4 * BUTTON_WIDTH)
        // Keep the grip and buttons together at the visible end of a design,
        // even if its right edge is off-screen or a notch divides the title.
        const right = Math.min(area.x + area.width, Math.round(screen.x + screen.width))
        const x = fusion ? Math.max(area.x, right - width)
                : area.x > Math.round(w.clientGeometry.x) ? area.x : area.x + area.width - width
        layout.main = rect(x, area.y, width, area.height)
        layout.side = null
    }
    return layout
}

// A fading snap surface can cover the screen visually while clicks already reach the app.
function isSnapPreview(w) {
    return w.pid === -1 && !w.resourceClass && w.captionNormal === "Monet snap preview"
}

// Panels, menus, modal dialogs and notifications keep their own input area.
// A normal app may overlap the controls: aimedAt has already picked the window
// at the exposed edge under the pointer. Its title can overlay that other app
// without raising or focusing either window just because the pointer arrived.
// Hidden edge panels still take priority. ignore: the bar's own window.
function covered(w, bar, stacking, desktop, ignore, persistent = false) {
    var at = stacking.indexOf(w)
    for (var i = 0; i < stacking.length; i++) {
        var o = stacking[i]
        if (!o || o === w || o.deleted || isSnapPreview(o) || (ignore && ignore(o)))
            continue
        if (o.dock) {
            if (o.hidden ? touches(o.frameGeometry, bar) : overlaps(o.frameGeometry, bar))
                return true
            continue
        }
        if (i < at || o.minimized || o.hidden)
            continue
        // Wine maps transparent, unmanaged 1x1 helper windows at the
        // screen origin. Even a fraction of a logical pixel would hide
        // both halves of Fusion's title. Keep real menus and panels above it.
        if (o.managed === false && o.opacity === 0 && !o.popupWindow && !o.dialog
                && o.frameGeometry.width <= 1 && o.frameGeometry.height <= 1)
            continue
        if (desktop && !o.onAllDesktops && o.desktops && o.desktops.indexOf(desktop) < 0)
            continue
        // Two maximized Fusion client frames both begin below the
        // controls. Reserve the higher design's title in the stack too.
        if (persistent && fusionDesign(o) && titleless(o)) {
            const g = o.clientGeometry
            if (overlaps(rect(g.x, g.y - BAR, g.width, BAR), bar)) return true
        }
        if (!persistent && o.managed && o.normalWindow && !o.specialWindow && !o.popupWindow
                && !o.transient && !o.modal && !o.fullScreen)
            continue
        if (overlaps(o.frameGeometry, bar))
            return true
    }
    return false
}

// Filling the screen both ways (KWin's MaximizeFull): the middle button restores it.
function filling(mode) {
    return mode === 3
}

// A button's picture: the frames' own (tools/make-decoration.py), in the light and state it's in.
function art(folder, smoke, kind, pressed, hovered, active) {
    var state = pressed ? "pressed" : hovered ? "hover" : active ? "active" : "inactive"
    return folder + (smoke ? "MonetSmoke" : "Monet") + "-" + kind + "-" + state + ".svg"
}
