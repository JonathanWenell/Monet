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
    function cancelConfirmation() {
        if (sheet.profileReview !== null) {
            if (!sheet.profileRestoring) {
                const id = sheet.profileReview.id
                sheet.profileReview = null
                sheet.focusControl("reviewProfile-" + id)
            }
        } else return false
        return true
    }
    spacing: 20
    SettingsControls.PageTitle {
        tone: look; entry: sheet.entry("recovery"); art: sheet.art
        text: i18n("Recovery")
        detail: i18n("Recover your files, return to an earlier system, or undo desktop changes.")
    }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            tone: look; divider: false
            title: i18n("Files and earlier versions")
            detail: i18n("Find a backup or restore an earlier copy of a file.")
            SettingsControls.Pill { tone: look; text: i18n("Open Backups"); onClicked: sheet.page = "backups" }
        }
        SettingsControls.SettingRow {
            tone: look; divider: false
            title: i18n("An earlier Monet system")
            detail: i18n("Check whether the previous system is available in Updates.")
            SettingsControls.Pill { tone: look; text: i18n("Open Updates"); onClicked: sheet.page = "updates" }
        }
    }
    SettingsControls.Caption { tone: look; text: i18n("Monet Health") }
    SettingsControls.Card {
        tone: look
        objectName: "search-health"
        SettingsControls.SettingRow {
            tone: look; divider: false; wrapTitle: true
            title: sheet.health.checked ? i18n("Last checked %1", sheet.moment(sheet.health.checked / 1000))
                                        : i18n("Check this PC")
            detail: i18n("Check storage, backups, updates and app reliability. Nothing is changed or sent.")
            SettingsControls.Pill {
                tone: look; objectName: "checkRecoveryHealth"
                text: sheet.healthBusy ? i18n("Checking…") : i18n("Check now")
                enabledPill: !sheet.healthBusy
                onClicked: sheet.checkHealth()
            }
        }
        SettingsControls.MaintenanceText {
            tone: look; Layout.margins: 16
            visible: sheet.healthError !== ""; text: sheet.healthError
        }
        SettingsControls.SettingRow {
            tone: look; objectName: "healthStorage"; visible: sheet.health.ok === true
            title: sheet.health.low ? i18n("Low disk space") : i18n("Storage")
            detail: {
                const h = sheet.health
                if (h.low === null) return i18n("Free space could not be measured. Check Storage before installing updates.")
                if (!h.checked) return h.low ? i18n("Storage is running low. Review Storage before installing updates.")
                                            : i18n("There is room on the system disk.")
                const change = h.growth === undefined ? i18n("Check again in this window to compare space used.")
                    : h.growth === 0 ? i18n("Space used has not changed.")
                    : h.growth > 0 ? i18n("Space used grew by %1 since the previous check.", sheet.bytes(h.growth))
                                   : i18n("Space used fell by %1 since the previous check.", sheet.bytes(-h.growth))
                return i18n("%1 free of %2.", sheet.bytes(h.free), sheet.bytes(h.total)) + " " + change
                    + (h.low ? " " + i18n("Updates may need more room.") : "")
            }
            SettingsControls.Pill { tone: look; objectName: "healthOpenStorage"; text: i18n("Open Storage"); onClicked: sheet.open("storage") }
        }
        SettingsControls.SettingRow {
            tone: look; objectName: "healthBackups"; visible: sheet.health.ok === true
            title: i18n("Backups")
            detail: {
                const copy = sheet.health.backup
                if (!copy) return (sheet.health.services || []).some(s => s.area === "backups" && s.state === "failed")
                    ? i18n("A backup task failed. Open Backups to review it.") : i18n("Check the last copy in Backups.")
                const last = copy.last ? i18n("Last copy %1.", sheet.moment(copy.last / 1000)) + " " : ""
                switch (copy.state) {
                case "failed": return last + i18n("A backup task failed. Recent changes may be missing.")
                case "overdue": return last + i18n("No copy in the past day. Recent changes may be missing.")
                case "never": return i18n("There is no completed copy on record for the chosen drive.")
                case "unconfigured": return i18n("No backup drive is set up. You can choose one in Backups.")
                case "running": return last + i18n("A backup task is running.")
                case "recent": return last + i18n("A copy finished in the past day.")
                default: return last + i18n("Backup status is unavailable. Check the drive in Backups.")
                }
            }
            SettingsControls.Pill { tone: look; objectName: "healthOpenBackups"; text: i18n("Open Backups"); onClicked: sheet.open("backups") }
        }
        SettingsControls.SettingRow {
            tone: look; objectName: "healthUpdates"; visible: sheet.health.ok === true
            title: i18n("Updates")
            detail: {
                const update = sheet.health.updates
                if (!update) return (sheet.health.services || []).some(s => s.area === "updates" && s.state === "failed")
                    ? i18n("An update task failed. Open Updates to review and retry.") : i18n("Review update history in Updates.")
                const last = update.last ? i18n("Last recorded attempt %1.", sheet.moment(update.last / 1000)) + " " : ""
                switch (update.state) {
                case "failed": return last + i18n("An update failed. Some fixes may be missing.")
                case "stale": return last + i18n("The history is more than a week old. Check for newer updates.")
                case "running": return i18n("An update task is running.")
                case "skipped": return last + i18n("The latest automatic update was skipped.")
                case "done": return last + i18n("The latest automatic update finished.")
                default: return last + i18n("The latest update could not be confirmed.")
                }
            }
            SettingsControls.Pill { tone: look; objectName: "healthOpenUpdates"; text: i18n("Update history"); onClicked: sheet.open("updates#update-history") }
        }
        SettingsControls.SettingRow {
            tone: look; objectName: "healthApps"; visible: !!sheet.health.apps
            title: i18n("App reliability")
            detail: {
                const apps = sheet.health.apps
                if (!apps || apps.state === "unavailable") return i18n("No app failure records are available to check.")
                if (apps.state === "repeated")
                    return i18n("One app recorded %1 failures in 24 hours. An update may help.", apps.count)
                return i18n("No repeated app failures were found in the last 24 hours of available records.")
            }
            SettingsControls.Pill { tone: look; objectName: "healthAppUpdates"; text: i18n("Open Updates"); onClicked: sheet.open("updates") }
        }
        SettingsControls.SettingRow {
            tone: look; objectName: "healthPressure"; visible: !!sheet.health.pressure
            title: i18n("Responsiveness")
            detail: {
                const p = sheet.health.pressure
                if (!p || p.state === "unavailable") return i18n("Resource pressure could not be checked.")
                if (p.state === "memory") return i18n("Apps waited for memory %1% of the last minute. Switching apps may feel slow.", Math.round(p.memory))
                if (p.state === "cpu") return i18n("Tasks waited for the processor %1% of the last minute. Apps may respond slowly.", Math.round(p.cpu))
                return i18n("No sustained processor or memory delays detected in the last minute.")
            }
            SettingsControls.Pill {
                tone: look; objectName: "healthTaskManager"; text: i18n("Task Manager")
                onClicked: sheet.ask("search-open system-monitor", (out, code) => {
                    if (code !== 0 || sheet.json(out, {})?.ok !== true) sheet.healthError = i18n("Couldn't open Task Manager.")
                })
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; Layout.margins: 18; spacing: 12
            visible: sheet.health.ok === true
            SettingsControls.MaintenanceText {
                tone: look
                text: sheet.health.rollback === true ? i18n("An earlier system is available in Updates.")
                    : sheet.health.rollback === false ? i18n("No earlier system is available yet.")
                    : i18n("System rollback availability could not be checked.")
            }
            SettingsControls.MaintenanceText {
                tone: look; text: i18n("Review before copying. The report leaves out account names, file paths and log contents.")
            }
            QQC2.TextArea {
                id: recoveryReport; objectName: "recoveryReport"
                Layout.fillWidth: true
                readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText; text: sheet.health.report || ""
                color: look.ink; background: Rectangle { color: look.wash; radius: 12 }
                Accessible.name: i18n("Diagnostic report preview")
            }
            SettingsControls.Pill {
                tone: look; text: i18n("Copy report")
                onClicked: { recoveryReport.selectAll(); recoveryReport.copy(); recoveryReport.deselect() }
            }
        }
    }
    SettingsControls.Caption { tone: look; text: i18n("Undo desktop changes") }
    SettingsControls.Card {
        tone: look
        ColumnLayout {
            Layout.fillWidth: true; Layout.margins: 20; spacing: 12
            Text {
                Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1); color: look.dim
                text: i18n("Review changes Monet made to this account's settings and shortcuts. Newer personal choices are protected. This does not restore documents or change the installed system.")
            }
            SettingsControls.Pill {
                tone: look; objectName: "refreshProfileHistory"
                text: sheet.profileLoading ? i18n("Loading…") : i18n("Refresh")
                enabledPill: !sheet.profileLoading && !sheet.profileRestoring
                onClicked: sheet.loadProfileHistory()
            }
            Text {
                Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1); color: look.dim
                objectName: "profileHistoryStatus"
                text: sheet.profileLoading ? i18n("Loading saved desktop changes…")
                    : sheet.profileState === "busy" ? i18n("Desktop settings are being updated. Wait for that to finish, then refresh.")
                    : sheet.profileState !== "ready" ? i18n("Saved desktop changes could not be read. The record has been kept; try refreshing.")
                    : sheet.profileHistory.length === 0 ? i18n("No saved desktop changes yet.")
                    : i18n("Recent changes, newest first. Review one before undoing it.")
            }
            Text {
                Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1); color: look.ink
                objectName: "profileRecoveryResult"
                visible: text !== ""; text: sheet.profileMessage
                Accessible.role: Accessible.StaticText
            }
        }
    }
    Repeater {
        model: sheet.profileHistory
        SettingsControls.Card {
            required property var modelData
            id: historyCard
            tone: look
            ColumnLayout {
                Layout.fillWidth: true; Layout.margins: 20; spacing: 12
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1); color: look.ink; font.bold: true
                    text: new Date(historyCard.modelData.time).toLocaleString(Qt.locale(), Locale.ShortFormat)
                        + " · " + sheet.profileStatus(historyCard.modelData)
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1); color: look.dim
                    text: sheet.profileAreas(historyCard.modelData)
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1); color: look.dim
                    text: [i18np("%1 setting", "%1 settings", historyCard.modelData.settings),
                           i18np("%1 shortcut", "%1 shortcuts", historyCard.modelData.shortcuts),
                           i18np("%1 change remaining", "%1 changes remaining", historyCard.modelData.remaining)].join(" · ")
                }
                SettingsControls.Pill {
                    id: reviewChanges
                    tone: look; objectName: "reviewProfile-" + historyCard.modelData.id
                    text: i18n("Review changes")
                    visible: historyCard.modelData.remaining > 0
                    enabledPill: !sheet.profileLoading && !sheet.profileRestoring
                    onClicked: { sheet.reviewProfile(historyCard.modelData); Qt.callLater(() => cancelUndo.forceActiveFocus()) }
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 12
                    visible: sheet.profileReview !== null && sheet.profileReview.id === historyCard.modelData.id
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1); color: look.ink
                        text: i18n("Undo this set of desktop changes? Only settings and shortcuts that still match the saved changes will be restored. Your apps stay open. Save your work before signing out later.")
                    }
                    Flow {
                        Layout.fillWidth: true; spacing: 8
                        SettingsControls.Pill {
                            id: cancelUndo
                            tone: look; text: i18n("Cancel"); objectName: "cancelProfileUndo-" + historyCard.modelData.id
                            enabledPill: !sheet.profileRestoring
                            onClicked: { sheet.profileReview = null; reviewChanges.forceActiveFocus() }
                        }
                        SettingsControls.Pill {
                            tone: look; kind: "lily"; objectName: "confirmProfileUndo-" + historyCard.modelData.id
                            text: sheet.profileRestoring ? i18n("Undoing…") : i18n("Undo these changes")
                            enabledPill: !sheet.profileLoading && !sheet.profileRestoring
                            onClicked: sheet.undoProfile()
                        }
                    }
                }
            }
        }
    }
}
