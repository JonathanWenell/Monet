/* Keep the original Open action available. A lost reply can still mean
 * the app is starting, so never retry a launch on the user's behalf. */
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: notice
    objectName: "launchNotice"
    required property var tone
    property string target: ""
    property string message: ""
    function report(id, name, code) {
        if (code === 0) {
            if (target === id) message = ""
            return
        }
        target = id
        message = code === 2 ? i18n("Opening %1 wasn't confirmed", name)
                             : i18n("%1 didn't open. Try again, or open it from the menu.", name)
        if (typeof label.Accessible.announce === "function")
            label.Accessible.announce(message, Accessible.Assertive)
    }

    anchors.left: parent.left
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    anchors.margins: 8
    visible: message !== ""
    height: visible ? row.implicitHeight + 20 : 0
    radius: 14
    color: tone.paper
    border.color: tone.line
    LayoutMirroring.enabled: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.childrenInherit: true

    RowLayout {
        id: row
        anchors.centerIn: parent
        width: parent.width - 32
        spacing: 16
        Text {
            id: label
            Layout.fillWidth: true
            text: notice.message
            textFormat: Text.PlainText
            color: notice.tone.ink
            font.pixelSize: 14
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            Accessible.role: Accessible.AlertMessage
        }
        Pill {
            objectName: "dismissLaunchNotice"
            tone: notice.tone
            text: i18n("Dismiss")
            onClicked: notice.message = ""
        }
    }
}
