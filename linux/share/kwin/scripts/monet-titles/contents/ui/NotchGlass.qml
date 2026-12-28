import QtQuick
import QtQuick.Window
import QtQuick.Effects
import org.kde.kwin as KWin

// KWin paints script windows above Plasma. Use only the panel's live
// alpha as an inverse mask, so the real clock, controls and animated
// outline stay visible. This surface never receives pointer input.
Item {
    id: root
    property var panel
    property color tint
    property rect span

    Window {
        id: wash
        transientParent: null
        title: "Monet title glass"
        flags: Qt.ToolTip | Qt.FramelessWindowHint | Qt.BypassWindowManagerHint
            | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput
        color: "transparent"
        x: root.span.x
        y: root.span.y
        width: Math.max(1, root.span.width)
        height: Math.max(1, root.span.height)
        readonly property bool ready: !!root.panel && root.span.width > 0 && root.span.height > 0
        onReadyChanged: if (ready) show(); else hide()
        // The panel can be taller than the title. Keep its original
        // scale and origin when clipping the mask to the missing strip.
        Item {
            id: coverage
            visible: false
            anchors.fill: parent
            layer.enabled: true
            KWin.WindowThumbnail {
                x: (root.panel?.frameGeometry.x ?? 0) - wash.x
                y: (root.panel?.frameGeometry.y ?? 0) - wash.y
                width: root.panel?.frameGeometry.width ?? 0
                height: root.panel?.frameGeometry.height ?? 0
                wId: root.panel?.internalId ?? "00000000-0000-0000-0000-000000000000"
            }
        }
        Rectangle {
            anchors.fill: parent
            color: root.tint
            layer.enabled: true
            layer.effect: MultiEffect {
                autoPaddingEnabled: false
                maskEnabled: true
                maskInverted: true
                maskSource: coverage
                maskThresholdMin: 0.5
                maskSpreadAtMin: 1
            }
        }
    }
}
