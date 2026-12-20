pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.ScrollView {
    id: page
    objectName: "notchQuickSettings"
    required property QtObject configuration
    signal moreRequested()
    implicitWidth: 288
    implicitHeight: 240
    clip: true
    contentWidth: availableWidth
    contentHeight: rows.implicitHeight
    C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff

    component Preference: C.Switch {
        id: option
        required property string symbol
        required property string key
        objectName: "notchOption-" + key
        Layout.fillWidth: true
        implicitHeight: Math.max(46, label.implicitHeight + 14)
        hoverEnabled: true
        checked: page.configuration[key]
        onToggled: page.configuration[key] = checked
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        Accessible.name: text
        background: Rectangle {
            radius: 12
            color: option.down ? "#38383e" : option.hovered ? "#303035" : "#202024"
            border.width: option.visualFocus ? 1 : 0
            border.color: "#a3ccff"
        }
        indicator: Rectangle {
            width: 34; height: 20; radius: 10
            x: option.mirrored ? 12 : option.width - width - 12
            y: (option.height - height) / 2
            color: option.checked ? "#80d9bf" : "#535359"
            Rectangle {
                width: 14; height: 14; radius: 7; y: 3
                x: 3 + 14 * option.visualPosition
                color: option.checked ? "#102820" : "#fafafd"
            }
        }
        contentItem: RowLayout {
            spacing: 10
            IslandGlyph {
                Layout.preferredWidth: 18; Layout.preferredHeight: 18
                source: option.symbol
                color: option.checked ? "#80d9bf" : "#c5c5ce"
            }
            Text {
                id: label
                Layout.fillWidth: true
                text: option.text; textFormat: Text.PlainText
                font.pixelSize: 13; font.weight: Font.Medium; color: "#f5f5f7"
                wrapMode: Text.Wrap
            }
        }
        leftPadding: mirrored ? 56 : 13
        rightPadding: mirrored ? 13 : 56
    }

    ColumnLayout {
        id: rows
        width: page.availableWidth
        spacing: 7
        Preference { key: "hoverControls"; symbol: "view-preview"; text: i18n("Preview on hover") }
        Preference { key: "autoHide"; symbol: "view-hidden"; text: i18n("Auto-hide") }
        Preference { key: "closedClock"; symbol: "clock"; text: i18n("Clock on the notch") }
        Preference { key: "compactControls"; symbol: "media-playback-start"; text: i18n("Playback buttons") }
        IslandButton {
            objectName: "notchMoreSettings"
            Layout.fillWidth: true
            Layout.topMargin: 3
            implicitHeight: 36
            caption: true
            text: i18n("More settings")
            onClicked: page.moreRequested()
        }
    }
}
