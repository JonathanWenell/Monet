// Only Storage and Backups need the full dialog and its button styles.
import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

QQC2.Dialog {
    id: modal
    required property QtObject tone
    parent: QQC2.Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    padding: 18
    spacing: 12
    background: Rectangle {
        radius: 14
        color: modal.tone.dark ? "#2D2C29" : "#FFFFFF"
        border.color: modal.tone.dark ? Qt.rgba(1,1,1,.1) : Qt.rgba(0,0,0,.08)
    }
    header: QQC2.Label {
        text: modal.title
        visible: text.length > 0
        font.pixelSize: 18
        font.weight: Font.DemiBold
        topPadding: 18
        leftPadding: 18
        rightPadding: 18
        wrapMode: Text.Wrap
    }
    footer: QQC2.DialogButtonBox {
        padding: 14
        spacing: 8
        background: Item {}
        delegate: QQC2.Button {
            implicitHeight: Math.max(36, implicitContentHeight + 16)
            horizontalPadding: 16
            background: Rectangle {
                radius: 12
                color: parent.down ? Qt.rgba(.44,.62,.56,.36)
                    : parent.hovered ? Qt.rgba(.44,.62,.56,.24) : Qt.rgba(.44,.62,.56,.14)
                border.width: parent.activeFocus ? 2 : 0
                border.color: Kirigami.Theme.highlightColor
                Behavior on color { ColorAnimation { duration: Math.round(120 * modal.tone.speed) } }
            }
        }
    }
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Math.round(120 * modal.tone.speed) }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Math.round(160 * modal.tone.speed); easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; to: 0; duration: Math.round(90 * modal.tone.speed) }
    }
}
