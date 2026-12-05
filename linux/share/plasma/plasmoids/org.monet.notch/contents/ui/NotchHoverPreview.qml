import QtQuick

// Hover is temporary. Clicking adopts the open surface; dismissing it explicitly
// requires leaving the notch before hover can open it again.
Item {
    id: preview
    property bool allowed: true
    property bool opened: false
    property bool closing: false
    property bool overPill: false
    property bool overPreview: false
    property bool held: false
    property bool previewing: false
    property bool suppressed: false
    readonly property bool underPointer: overPill || overPreview
    signal requested()
    signal dismissed()
    signal adopted()

    function adopt() {
        if (!previewing) return
        previewing = false
        adopted()
    }
    function cancel() {
        previewing = false
        suppressed = suppressed || underPointer
        if (suppressed) surfaceHandoff.restart()
    }
    // Closing transfers the pointer from the popup to the compact panel. The
    // compositor can briefly report neither surface hovered during that handoff.
    onUnderPointerChanged: if (!underPointer && !closing && !surfaceHandoff.running) suppressed = false
    onClosingChanged: if (!closing && suppressed) surfaceHandoff.restart()
    onOpenedChanged: if (!opened) cancel()
    onAllowedChanged: if (!allowed && previewing) { cancel(); dismissed() }
    Timer {
        id: surfaceHandoff
        interval: 120
        onTriggered: if (!preview.closing && !preview.underPointer) preview.suppressed = false
    }
    Timer {
        interval: 320
        running: preview.allowed && !preview.opened && preview.overPill && !preview.suppressed
        onTriggered: { preview.previewing = true; preview.requested() }
    }
    Timer {
        interval: 420
        running: preview.previewing && preview.opened && !preview.underPointer && !preview.held
        onTriggered: { preview.cancel(); preview.dismissed() }
    }
}
