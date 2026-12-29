pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts

ColumnLayout {
    id: view
    objectName: "storageOtherSpace"
    required property var host
    required property var info
    required property real remaining
    required property QtObject tone
    required property var formatSize
    property bool datesOpen: false
    property bool heldOpen: false
    property string selectedDate: ""
    readonly property var dates: info.checkIndex ? info.snapshotDates || [] : []
    readonly property var indexes: (info.indexRows || []).filter(row => row.present !== false)
    readonly property string date: dates.includes(selectedDate) ? selectedDate : dates[0] || ""
    readonly property var comparison: info.reports?.[date]
    readonly property var protectedReport: info.reports?.protected
    readonly property var held: info.held || ({})
    readonly property real protectedSize: (protectedReport?.rows || []).reduce((n, r) => n + r.size, 0)
    readonly property real unknown: remaining - (held.size || 0) - protectedSize
    readonly property bool canCheck: !info.detailCheck && !host.storageBusy && !host.diskRefreshPending
    spacing: 10

    component Note: Text {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: view.tone.dim
        font.pixelSize: 14
    }
    component Line: RowLayout {
        required property string label
        required property string value
        property bool strong: false
        Layout.fillWidth: true
        spacing: 12
        Text {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: parent.label; textFormat: Text.PlainText; wrapMode: Text.Wrap
            color: view.tone.ink; font.pixelSize: 15; font.bold: parent.strong
        }
        Text {
            text: parent.value; color: view.tone.ink; font.pixelSize: 15; font.bold: true
        }
    }
    component Rule: Rectangle {
        Layout.fillWidth: true; implicitHeight: 1; color: view.tone.wash2
    }

    Rule {}
    Line {
        label: i18n("Outside the folder scan")
        value: view.formatSize(view.remaining + (view.info.savedIndex || 0))
        strong: true
    }
    Line {
        visible: !!view.info.checkIndex
        label: i18n("Saved search indexes")
        value: view.info.historyRequest ? i18n("Measuring…") : Number.isFinite(view.info.savedIndex)
            ? view.formatSize(view.info.savedIndex) : i18n("Unavailable")
    }
    Note {
        objectName: "storageIndexExclusion"
        visible: !!view.info.indexExcluded
        text: view.indexes.length
            ? i18n("New snapshots skip the search index. Older copies disappear as their snapshots expire.")
            : i18n("New snapshots skip the search index. File search still uses the live index.")
    }
    Line {
        visible: !!view.held.count
        label: i18n("Deleted files still open in apps")
        value: view.formatSize(view.held.size)
    }
    Repeater {
        model: view.protectedReport?.rows || []
        Line {
            required property var modelData
            label: modelData.path
            value: view.formatSize(modelData.size)
        }
    }
    Line {
        objectName: "storageUnassigned"
        label: view.unknown < 0 ? i18n("Overlapping estimates") : view.info.historyRequest
            ? i18n("Pending, including saved indexes") : i18n("Still unassigned")
        value: view.formatSize(Math.abs(view.unknown))
        strong: true
    }
    Note {
        text: view.unknown < 0 ? i18n("Shared blocks can appear in more than one estimate.")
            : view.info.historyRequest ? i18n("The pending amount includes saved search indexes until the check finishes.")
            : view.info.versions ? i18n("Unassigned space may include other saved files, protected folders and shared data. It cannot all be attributed to individual files.")
            : i18n("The scan could not assign this space to files. Protected folders and filesystem data can contribute.")
    }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        visible: !!(view.indexes.length || view.held.count || view.info.versions)
        SettingsControls.Pill {
            objectName: "storageIndexDates"
            tone: view.tone
            visible: !!view.indexes.length
            text: i18n("Indexes by date") + (view.datesOpen ? "  ▴" : "  ▾")
            onClicked: view.datesOpen = !view.datesOpen
        }
        SettingsControls.Pill {
            objectName: "storageHeldFiles"
            tone: view.tone
            visible: !!view.held.count
            text: i18n("Files held by apps") + (view.heldOpen ? "  ▴" : "  ▾")
            onClicked: view.heldOpen = !view.heldOpen
        }
        SettingsControls.Pill {
            tone: view.tone
            visible: !!view.info.versions
            text: i18n("Backups")
            onClicked: view.host.open("backups")
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 8
        visible: view.datesOpen && !!view.indexes.length
        Note { text: view.info.indexPath || "" }
        Note {
            text: i18n("The current index is counted in your folders. Each extra block appears under the newest snapshot that holds it. Removing one snapshot may free less.")
        }
        Repeater {
            model: parent.visible ? view.indexes : []
            QQC2.AbstractButton {
                id: version
                required property var modelData
                Layout.fillWidth: true
                padding: 6
                hoverEnabled: true
                enabled: modelData.size > 0
                Accessible.name: i18n("Show %1 in Files", modelData.path)
                background: Rectangle {
                    radius: 6; color: version.hovered || version.activeFocus ? view.tone.wash2 : "transparent"
                }
                contentItem: Line {
                    label: version.modelData.date.replace(".", ":")
                    value: version.modelData.size ? view.formatSize(version.modelData.size) + "   →" : i18n("No extra space")
                }
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: i18n("Show %1 in Files", modelData.path)
                onClicked: view.host.exploreVolume(modelData.path)
            }
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: view.heldOpen && !!view.held.count
        Note { text: i18n("These files stay on disk until the last app closes them. Save your work before quitting an app.") }
        Repeater {
            model: view.held.rows || []
            Line {
                required property var modelData
                label: modelData.apps.join(", ") + "  ·  " + modelData.path
                value: view.formatSize(modelData.size)
            }
        }
        Note {
            visible: !!view.held.partial || view.held.count > 20
            text: i18n("Showing up to 20 files visible to your account. Some apps may be missing.")
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: view.dates.length > 0
        spacing: 8
        Rule {}
        Note { text: i18n("Large files in earlier versions"); font.bold: true; color: view.tone.ink; font.pixelSize: 15 }
        Note {
            text: i18n("Compare one snapshot of Home with today's files. Check for files of at least 64 MB that changed or disappeared from their original location.")
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            QQC2.ComboBox {
                id: picker
                objectName: "storageSnapshotPicker"
                Accessible.name: i18n("Snapshot date")
                width: Math.min(228, parent.width)
                height: 40
                leftPadding: 12
                rightPadding: 32
                background: Rectangle {
                    radius: 10
                    color: picker.hovered ? view.tone.wash2 : "transparent"
                    border.width: picker.activeFocus ? 2 : 1
                    border.color: picker.activeFocus ? view.tone.lily : view.tone.wash2
                }
                contentItem: Text {
                    text: picker.displayText
                    color: view.tone.ink
                    verticalAlignment: Text.AlignVCenter
                    font.pixelSize: 15
                }
                indicator: Text {
                    anchors.right: parent.right; anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: picker.down ? "▴" : "▾"
                    color: view.tone.ink; font.pixelSize: 16
                }
                model: view.dates.map(s => s.replace(".", ":"))
                currentIndex: view.dates.indexOf(view.date)
                onActivated: index => view.selectedDate = view.dates[index]
            }
            SettingsControls.Pill {
                objectName: "compareStorageSnapshot"
                tone: view.tone
                visible: !view.comparison?.ok
                enabledPill: view.canCheck
                text: view.info.detailCheck === view.date ? i18n("Comparing…") : i18n("Compare files")
                onClicked: view.host.inspectOtherSpace(view.date)
            }
        }
        Note {
            visible: view.comparison !== undefined
            text: !view.comparison?.ok ? i18n("This snapshot could not be checked. Try again or choose another date.")
                : (view.comparison.limited || view.comparison.skipped ? i18n("Partial comparison.") + " " : "")
                  + (view.comparison.count ? i18n("Showing %1 of %2 large files. These sizes may overlap with other copies and do not add to the totals above.", view.comparison.rows.length, view.comparison.count)
                                           : i18n("No large changed or missing files found in the items checked."))
        }
        Repeater {
            model: view.comparison?.rows || []
            QQC2.AbstractButton {
                id: file
                required property var modelData
                Layout.fillWidth: true
                padding: 8
                hoverEnabled: true
                Accessible.name: i18n("Show %1 in Files", modelData.path)
                background: Rectangle {
                    radius: 6; color: file.hovered || file.activeFocus ? view.tone.wash2 : "transparent"
                }
                contentItem: ColumnLayout {
                    Line { label: file.modelData.original; value: view.formatSize(file.modelData.size) + "   →" }
                    Note {
                        text: file.modelData.missing ? i18n("Missing from this location today")
                            : file.modelData.extra === 0 ? i18n("All measured blocks are shared with today's copy")
                            : Number.isFinite(file.modelData.extra)
                            ? i18n("%1 of this version is separate from today’s copy", view.formatSize(file.modelData.extra))
                            : i18n("Changed since this snapshot")
                    }
                }
                onClicked: view.host.exploreVolume(modelData.path)
            }
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: !!view.info.protectedFolders?.length && !view.protectedReport?.ok
        spacing: 8
        Rule {}
        Note { text: i18n("Protected system folders"); font.bold: true; color: view.tone.ink; font.pixelSize: 15 }
        Note { text: (view.info.protectedFolders || []).join("\n") }
        Note {
            text: view.protectedReport ? i18n("Could not measure these folders. You can try again.")
                : i18n("Requires administrator approval. Only folder totals are requested. Nothing is deleted.")
        }
        SettingsControls.Pill {
            objectName: "measureProtectedFolders"
            tone: view.tone
            enabledPill: view.canCheck
            text: view.info.detailCheck === "protected" ? i18n("Measuring…") : i18n("Measure protected folders")
            onClicked: view.host.inspectOtherSpace("")
        }
    }
}
