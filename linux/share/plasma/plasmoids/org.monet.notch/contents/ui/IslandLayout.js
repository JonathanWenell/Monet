// Sizes in logical pixels, shared by the section grid and its native popup.
.pragma library

var tileHeight = 68
var gap = 7

function columns(width) {
    return Math.max(1, Math.min(4, Math.floor((width + gap) / 90)))
}

function gridHeight(count, width) {
    var rows = Math.ceil(count / columns(width))
    return rows * tileHeight + Math.max(0, rows - 1) * gap
}

function slideDuration(desktopDuration) {
    return desktopDuration > 1 ? Math.round(desktopDuration * 1.4) : 0
}

// Use the remaining distance on reversal. A small correction should settle
// before the incoming page finishes sliding across.
function resizeDuration(desktopDuration, delta) {
    if (desktopDuration <= 1 || Math.abs(delta) < 1) return 0
    const fraction = Math.min(1, Math.sqrt(Math.abs(delta) / 196))
    return Math.round(desktopDuration * Math.max(0.35, fraction))
}

// A late first frame after a scale change shouldn't consume most of a resize.
// Follow the refresh rate normally, cap long steps, then catch up after a stall.
function resizeProgress(progress, frameMs, elapsedMs, duration) {
    if (duration <= 0 || elapsedMs >= Math.max(240, duration * 1.6)) return 1
    const next = progress + Math.min(1 / 6, Math.max(0, frameMs) / duration)
    return next >= 0.99999 ? 1 : next
}
