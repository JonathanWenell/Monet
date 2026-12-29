// Loaded by the Settings page loader; shares its window context.
import QtCore
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Templates as T
import QtQuick.Window
import org.kde.kirigami as Kirigami
import "../games" as Shared
import "FocusNavigation.js" as FocusNavigation


ColumnLayout {
    id: backupsColumn
    readonly property var versions: sheet.earlier.versions || []
    readonly property var issues: sheet.backup.issues || []
    readonly property bool canChange: !sheet.backupLoading && !sheet.diskRefreshPending
        && !sheet.backupProblem && !sheet.diskBusy && !sheet.backup.copying
    spacing: 20
    // A copy in progress: how far along, every two seconds.
    Timer {
        interval: 2000
        repeat: true
        running: sheet.pollingActive && sheet.backup.copying === true && !sheet.backupProblem
        onTriggered: sheet.backupProgress()
    }
    SettingsControls.PageTitle {
        tone: look
        entry: sheet.entry("backups")
        art: sheet.art
        text: i18n("Backups")
        detail: sheet.backup.versions === true ? i18n("Monet keeps your files as they were, every hour.")
            : i18n("Copies of your files, for when something goes wrong.")
    }

    GuidedRestore { tone: look }

    // From Files' menu: this file's earlier versions.
    SettingsControls.Caption {
        tone: look
        visible: (sheet.earlier.file || "") !== ""
        text: i18n("Earlier versions of %1", sheet.earlier.name || "")
    }
    SettingsControls.Card {
        tone: look
        visible: (sheet.earlier.file || "") !== ""
        SettingsControls.SettingRow {
            tone: look
            divider: false
            visible: backupsColumn.versions.length === 0
            title: i18n("No earlier versions yet")
            detail: i18n("Monet keeps one every hour from now on.")
        }
        Repeater {
            model: backupsColumn.versions.slice(0, 12)
            SettingsControls.SettingRow {
                required property var modelData
                required property int index
                tone: look
                divider: index > 0
                title: sheet.moment(modelData.time)
                detail: modelData.folder ? i18n("Folder") : sheet.bytes(modelData.size)
                Row {
                    spacing: 8
                    SettingsControls.Pill {
                        tone: look
                        text: i18n("Show")
                        enabledPill: !sheet.earlierBusy
                        onClicked: sheet.useEarlier("version-open", modelData)
                    }
                    SettingsControls.Pill {
                        tone: look
                        text: i18n("Put back")
                        enabledPill: !sheet.earlierBusy
                        onClicked: sheet.useEarlier("put-back", modelData)
                    }
                }
            }
        }
    }
    Text {
        horizontalAlignment: Text.AlignLeft
        Layout.fillWidth: true
        visible: (sheet.earlier.file || "") !== "" && backupsColumn.versions.length > 0
        text: sheet.earlierMessage || i18n("Put back keeps both: the earlier version goes beside it, with its time in the name.")
        color: look.dim
        font.pixelSize: Math.max(16, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) + 0)
        lineHeight: 1.3
        wrapMode: Text.Wrap
    }
    SettingsControls.Pill {
        tone: look
        visible: (sheet.earlier.file || "") !== ""
        text: i18n("Done")
        enabledPill: !sheet.earlierBusy
        onClicked: sheet.ask("versions-done", () => { sheet.earlier = {}; sheet.earlierMessage = "" })
    }

    SettingsControls.Caption {
        tone: look
        text: i18n("Earlier versions")
    }
    SettingsModal {
        id: stopVersions
        objectName: "stopVersionsDialog"
        tone: look
        width: Math.min(460, parent ? parent.width - 32 : 460)
        title: i18n("Turn off earlier versions?")
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
        contentItem: QQC2.Label {
            text: i18n("This permanently deletes saved versions for every account on this PC. Current files and copies on external drives stay where they are.")
            wrapMode: Text.Wrap
        }
        onAboutToShow: {
            const confirm = standardButton(QQC2.Dialog.Ok)
            confirm.objectName = "confirmStopVersions"
            confirm.text = i18n("Turn off and delete")
            confirm.enabled = Qt.binding(() => !sheet.backupLoading && sheet.backup.versions === true)
            const cancel = standardButton(QQC2.Dialog.Cancel)
            cancel.objectName = "cancelStopVersions"
            cancel.text = i18n("Cancel")
        }
        onOpened: standardButton(QQC2.Dialog.Cancel).forceActiveFocus()
        onAccepted: sheet.setKeep(false)
    }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            tone: look
            divider: false
            visible: sheet.keepMessage !== ""
            title: sheet.keepMessage
            wrapTitle: true
        }
        SettingsControls.SettingRow {
            objectName: "keepVersions"
            checkable: typeof sheet.backup.versions === "boolean"
            checked: sheet.backup.versions === true
            tone: look
            divider: false
            tappable: checkable && !sheet.backupLoading
            title: i18n("Keep earlier versions")
            detail: i18n("Hourly copies become daily, then weekly. Deleted files can still use space for up to nine weeks.")
            onTapped: {
                if (!tappable) return
                if (checked) stopVersions.open()
                else sheet.setKeep(true)
            }
            SettingsControls.Switch {
                tone: look
                visible: typeof sheet.backup.versions === "boolean"
                active: sheet.backup.versions === true
            }
        }
        SettingsControls.SettingRow {
            objectName: "backupCoverage"
            tone: look
            visible: sheet.backup.versions === true
            title: i18n("Your files as they were")
            detail: sheet.backup.cacheFiltered === true
                ? i18n("The latest backup skipped the search index, app caches and Trash.")
                : (sheet.backup.kept || 0) > 0 ? i18n("Opens in Files: copy back what you need.")
                : i18n("The first one is kept within the hour.")
            Row {
                spacing: 8
                Repeater {
                    model: [["hour", i18n("An hour ago")], ["day", i18n("Yesterday")], ["week", i18n("Last week")]]
                    SettingsControls.Pill {
                        required property var modelData
                        readonly property var snapshot: (sheet.backup.lookBack || {})[modelData[0]]
                        tone: look
                        visible: !!snapshot
                        text: modelData[1]
                        onClicked: sheet.ask("backup-open " + snapshot.time)
                    }
                }
            }
        }
    }

    SettingsControls.Caption {
        tone: look
        text: i18n("A copy on a drive")
    }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            tone: look
            divider: false
            visible: sheet.backupProblem || sheet.backupMessage !== ""
            title: sheet.backupProblem ? i18n("Couldn't read the drives. Try refreshing.") : sheet.backupMessage
            SettingsControls.Pill {
                tone: look
                objectName: "backupRefresh"
                text: i18n("Refresh")
                enabledPill: !sheet.backupLoading
                onClicked: sheet.loadBackup()
            }
        }
        // The drive chosen for copies.
        SettingsControls.SettingRow {
            tone: look
            divider: false
            visible: !!sheet.backup.drive
            title: sheet.backup.label || i18n("Your backup drive")
            detail: sheet.backup.copying ? i18n("Copying… %1%", sheet.backup.percent || 0)
                : sheet.backup.interrupted ? i18n("The last backup was interrupted. Reconnect the drive and choose Copy now.")
                : (sheet.backup.error || "") !== "" ? sheet.backup.error
                : sheet.backup.last ? i18n("Last copy: %1", sheet.moment(sheet.backup.last))
                : sheet.backup.plugged ? i18n("Not copied yet") : i18n("Plug it in to copy your files")
            Row {
                spacing: 8
                SettingsControls.Pill {
                    tone: look
                    objectName: "backupCopy"
                    visible: sheet.backup.plugged === true && !sheet.backup.copying
                    enabledPill: backupsColumn.canChange
                    text: i18n("Copy now")
                    onClicked: sheet.copyBackup()
                }
                SettingsControls.Pill {
                    tone: look
                    objectName: "backupOpen"
                    visible: sheet.backup.plugged === true
                    enabledPill: !sheet.backupLoading && !sheet.backupProblem && !sheet.diskRefreshPending
                    text: i18n("Open")
                    onClicked: sheet.openBackupDrive()
                }
            }
        }
        SettingsControls.SettingRow {
            tone: look
            visible: !!sheet.backup.drive
            title: i18n("Stop copying to this drive")
            detail: i18n("What's on it stays there")
            SettingsControls.Pill {
                tone: look
                objectName: "backupStop"
                enabledPill: backupsColumn.canChange
                text: i18n("Stop")
                onClicked: sheet.readBackup("backup-drive none", false)
            }
        }
        // No drive chosen: the ones plugged in, or how to start.
        Repeater {
            model: sheet.backup.drive ? [] : (sheet.backup.drives || [])
            SettingsControls.SettingRow {
                required property var modelData
                required property int index
                tone: look
                divider: index > 0
                title: modelData.label || i18n("USB drive")
                detail: sheet.bytes(modelData.size)
                SettingsControls.Pill {
                    tone: look
                    objectName: "backupChoose-" + modelData.uuid
                    enabledPill: backupsColumn.canChange
                    text: i18n("Copy to this drive")
                    onClicked: sheet.readBackup("backup-drive " + modelData.uuid, false)
                }
            }
        }
        SettingsControls.SettingRow {
            tone: look
            divider: false
            objectName: "backupDriveHint"
            visible: !sheet.backupProblem && !sheet.backup.plugged
                && (!sheet.backup.drive && (sheet.backup.drives || []).length === 0 || backupsColumn.issues.length > 0)
            title: sheet.backupLoading || sheet.diskRefreshPending ? i18n("Checking connected drives…")
                : backupsColumn.issues.includes("ambiguous") ? i18n("Connect just one backup drive at a time")
                : backupsColumn.issues.includes("setup") ? i18n("Use a separate USB drive for backups")
                : backupsColumn.issues.includes("readonly") ? i18n("This drive is read-only")
                : i18n("Plug in a USB drive")
            detail: backupsColumn.issues.includes("ambiguous") ? i18n("Two volumes have the same ID or a volume is mounted twice. Disconnect the extra copy and try again.")
                : backupsColumn.issues.includes("setup") ? i18n("Setup sticks are reserved for installing Monet or Windows.")
                : backupsColumn.issues.includes("readonly") ? i18n("Choose a writable drive or turn off write protection.")
                : i18n("Monet copies your files to it whenever it's plugged in, at most once a day.")
        }
    }
    Text {
        horizontalAlignment: Text.AlignLeft
        Layout.fillWidth: true
        text: i18n("Games aren't copied: Steam and the other stores download them again. Neither is the Trash.")
        color: look.dim
        font.pixelSize: Math.max(16, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) + 0)
        lineHeight: 1.3
        wrapMode: Text.Wrap
    }
}
