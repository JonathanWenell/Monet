import QtQuick
import QtQuick.Window

// KDE moves face content into its page. Observe the displayed item, not the
// detached face object, whose Window.window remains null.
QtObject {
    required property Item item
    property bool compositorHidden: Qt.application.name === "plasma-systemmonitor" && MonitorWindows.hidden
    readonly property bool windowVisible: !compositorHidden && !!item && (!item.Window.window
        || (item.Window.window.visible && item.Window.window.visibility !== Window.Minimized))
    readonly property bool active: !!item && item.visible && windowVisible
}
