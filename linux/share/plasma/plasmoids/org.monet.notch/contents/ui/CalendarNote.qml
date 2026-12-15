import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property string dayLabel
    required property string note
    required property bool offerAgenda
    signal editRequested()
    signal agendaRequested()
    spacing: 6

    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: pane.dayLabel
            color: "#ff808a"
            font.pixelSize: 14
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
        IslandButton {
            plain: true
            visible: pane.note.length > 0
            icon.name: "document-edit"
            text: i18n("Edit")
            onClicked: pane.editRequested()
        }
    }
    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        TimeScrollView {
            id: reader
            objectName: "calendarNoteReader"
            anchors.fill: parent
            visible: pane.note.length > 0
            Text {
                objectName: "calendarNoteText"
                width: reader.availableWidth
                rightPadding: 8
                text: pane.note
                textFormat: Text.PlainText
                color: "#f5f5f7"
                wrapMode: Text.Wrap
                font.pixelSize: 13
                lineHeight: 1.15
            }
        }
        IslandButton {
            anchors.centerIn: parent
            visible: !pane.note.length
            caption: true
            width: Math.min(implicitWidth, parent.width)
            text: i18n("Add a day note")
            onClicked: pane.editRequested()
        }
    }
    IslandButton {
        visible: pane.offerAgenda
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        caption: true
        text: i18n("Upcoming events")
        onClicked: pane.agendaRequested()
    }
    onDayLabelChanged: if (reader.contentItem) reader.contentItem.contentY = 0
}
