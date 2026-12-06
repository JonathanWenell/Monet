// Unmap the panel as well as its pixels, so the app underneath receives input.
import QtQuick

QtObject {
    id: temporary
    property var panel: null
    property bool allowed: false
    property int duration: 15000
    property bool hidden: false
    function hide() {
        if (!allowed || !panel) return
        hidden = true
        restoreTimer.restart()
    }
    function restore() { restoreTimer.stop(); hidden = false }
    onAllowedChanged: if (!allowed) restore()
    onPanelChanged: restore()
    property Binding visibility: Binding {
        target: temporary.panel
        property: "visible"
        value: false
        when: temporary.hidden && temporary.allowed && !!temporary.panel
        restoreMode: Binding.RestoreBindingOrValue
    }
    property Timer restoreTimer: Timer {
        interval: temporary.duration
        onTriggered: temporary.restore()
    }
    Component.onDestruction: restore()
}
