import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts

ColumnLayout {
    id: view
    objectName: "storageBreakdown"
    required property var info
    required property var host
    required property real used
    required property QtObject tone
    required property var formatSize
    property bool detailsOpen: false
    property bool otherOpen: false
    onVisibleChanged: if (!visible) { detailsOpen = false; otherOpen = false }
    spacing: 10

    // du can count shared extents more than once. Compare to the filesystem
    // total without scaling down any measurements or inventing a backup size.
    readonly property real listed: (info.rows || []).reduce((sum, item) => sum + item.size, 0)
    readonly property real smaller: Math.max(0, (info.referenced || 0) - listed)
    readonly property real measured: listed + smaller + (info.systemFiles || 0)
        + (info.metadata || 0) + (info.savedIndex || 0)
    readonly property real remaining: used - measured
    readonly property bool partial: !!(info.unreadable || info.limited)
    readonly property var categories: {
        const parts = [{name: i18n("Listed items"), size: listed, color: tone.lily}]
        if (smaller > 0) parts.push({name: i18n("Smaller items"), size: smaller, color: "#619FC6"})
        if (info.systemFiles) parts.push({name: i18n("Operating system"), size: info.systemFiles, color: "#AE92D0"})
        if (info.metadata) parts.push({name: i18n("Filesystem metadata"), size: info.metadata, color: "#E5AD6B"})
        if (info.checkIndex) parts.push({name: i18n("Saved search indexes"), size: info.savedIndex, color: "#DA8196", action: "indexes"})
        if (remaining > 0) parts.push({name: info.historyRequest ? i18n("Still being measured") : i18n("Other used space"),
                                      size: remaining, color: "#82929C", action: "other"})
        return parts
    }

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: view.tone.wash2 }
    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: i18n("Used space at last scan")
            color: view.tone.ink; font.bold: true; font.pixelSize: 16
        }
        Text {
            text: view.formatSize(view.used)
            color: view.tone.ink; font.bold: true; font.pixelSize: 16
        }
    }
    Row {
        objectName: "storageEstimateBar"
        Layout.fillWidth: true
        Layout.preferredHeight: 10
        visible: view.remaining >= 0 && view.used > 0
        Repeater {
            model: view.categories
            Rectangle {
                required property var modelData
                width: parent.width * (modelData.size || 0) / Math.max(1, view.used)
                height: parent.height
                color: modelData.color
            }
        }
    }
    GridLayout {
        Layout.fillWidth: true
        columns: width >= 960 ? 3 : width >= 620 ? 2 : 1
        uniformCellWidths: true
        columnSpacing: 28
        rowSpacing: 8
        Repeater {
            // Keep the focused disclosure alive while the background check
            // replaces the pending amount with the measured size.
            model: view.categories.length
            QQC2.AbstractButton {
                id: category
                required property int index
                readonly property var modelData: view.categories[index] || ({name: "", color: "transparent"})
                readonly property bool expandable: !!modelData.action
                objectName: expandable ? "storageCategory-" + modelData.action : ""
                Layout.fillWidth: true
                padding: 4
                hoverEnabled: expandable
                enabled: expandable
                focusPolicy: expandable ? Qt.StrongFocus : Qt.NoFocus
                Accessible.role: expandable ? Accessible.Button : Accessible.StaticText
                Accessible.name: modelData.name + ", " + categorySize.text
                onClicked: view.otherOpen = !view.otherOpen
                background: Rectangle {
                    radius: 6
                    color: category.expandable && (category.hovered || view.otherOpen) ? view.tone.wash2 : "transparent"
                    border.width: category.activeFocus ? 2 : 0
                    border.color: view.tone.lily
                }
                contentItem: RowLayout {
                    spacing: 8
                    Rectangle {
                        implicitWidth: 10; implicitHeight: 10; radius: 5
                        color: category.modelData.color
                    }
                    Text {
                        Layout.fillWidth: true; Layout.minimumWidth: 0
                        wrapMode: Text.Wrap
                        text: category.modelData.name
                        color: category.expandable ? view.tone.ink : view.tone.dim; font.pixelSize: 15
                    }
                    Text {
                        id: categorySize
                        text: Number.isFinite(category.modelData.size) ? view.formatSize(category.modelData.size)
                            : view.info.historyRequest ? i18n("Measuring…") : i18n("Unavailable")
                        color: view.tone.ink; font.pixelSize: 15; font.bold: true
                    }
                    Text {
                        visible: category.expandable
                        text: view.otherOpen ? "▴" : "▾"
                        color: view.tone.ink; font.pixelSize: 15
                    }
                }
            }
        }
    }
    Text {
        Layout.fillWidth: true
        visible: view.remaining < 0 && !view.info.overcounted
        text: i18n("Estimates exceed used space by %1. Shared data can appear in more than one item.", view.formatSize(Math.abs(view.remaining)))
        color: view.tone.dim; font.pixelSize: 14; wrapMode: Text.Wrap
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        Text {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: (view.partial ? i18n("Partial scan.") + " " : "")
                + (view.info.historyRequest ? i18n("Checking saved search indexes across %1 snapshots…", view.info.versions)
                   : view.info.versions && view.remaining > 0
                   ? i18n("Other used space can include protected files and older versions of files.")
                   : view.partial ? i18n("Some items could not be measured.")
                   : i18n("Shared files can count more than once in these estimates."))
            color: view.tone.dim; font.pixelSize: 14; wrapMode: Text.Wrap
        }
        SettingsControls.Pill {
            objectName: "storageScanDetails"
            tone: view.tone
            text: i18n("Scan details") + (view.detailsOpen ? "  ▴" : "  ▾")
            onClicked: view.detailsOpen = !view.detailsOpen
        }
    }
    StorageOther {
        Layout.fillWidth: true
        visible: view.otherOpen
        info: view.info
        host: view.host
        tone: view.tone
        formatSize: view.formatSize
        remaining: view.remaining
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: view.detailsOpen
        spacing: 6
        Text {
            Layout.fillWidth: true
            text: i18n("The drive reports the total. The breakdown uses rounded estimates. Shared files can count more than once, so deleting an item may free less than its size.")
            color: view.tone.dim; font.pixelSize: 14; wrapMode: Text.Wrap
        }
        Text {
            Layout.fillWidth: true
            visible: !!view.info.versions
            text: Number.isFinite(view.info.savedIndex)
                ? i18n("Saved search indexes show the extra space that older copies of your search index use across %1 snapshots. Each shared block counts once.", view.info.versions)
                : i18n("The folder scan skips %1 snapshots. These can keep deleted files on the drive.", view.info.versions || 0)
            color: view.tone.dim; font.pixelSize: 14; wrapMode: Text.Wrap
        }
        Text {
            Layout.fillWidth: true
            visible: !!view.info.limited
            text: i18n("The scan reached its limit before it could check all items.")
            color: view.tone.dim; font.pixelSize: 14; wrapMode: Text.Wrap
        }
        Text {
            Layout.fillWidth: true
            visible: !!view.info.blocked?.length
            text: i18n("Examples of folders your account could not read")
            color: view.tone.ink; font.pixelSize: 14; wrapMode: Text.Wrap
        }
        Repeater {
            model: view.info.blocked || []
            Text {
                required property string modelData
                Layout.fillWidth: true
                text: modelData; textFormat: Text.PlainText
                color: view.tone.dim; font.pixelSize: 14; wrapMode: Text.WrapAnywhere
            }
        }
    }
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: view.tone.wash2 }
}
