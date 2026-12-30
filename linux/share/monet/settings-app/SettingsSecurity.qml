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
    id: safetyCard
    spacing: 20
    readonly property var s: sheet.safety
    readonly property var network: s.network || ({})
    readonly property var rules: network.sharing || ({ apps: [], ports: [] })
    readonly property bool canChangeNetwork: s.networkActions === true
    readonly property bool confirmingFirmware: sheet.securityConfirmation === "firmware"
    readonly property bool confirmingBoot: ["certificate", "enable"].includes(sheet.securityConfirmation)
    readonly property bool bootBusy: sheet.securityFixing !== "" || sheet.securityChecking || sheet.systemChangeBusy
        || sheet.firmwareState === "installing" || (sheet.firmwareState === "done" && sheet.firmwareRestart)
    property bool recoverySaved: false
    property bool recheckingBoot: false
    onBootBusyChanged: {
        if (bootBusy || !recheckingBoot) return
        recheckingBoot = false
        Qt.callLater(() => {
            if (bootRow.activeFocus && bootRecheck.visible && bootRecheck.enabled)
                bootRecheck.forceActiveFocus(Qt.OtherFocusReason)
        })
    }
    readonly property bool recoveryReady: s.encrypted === false
        || (s.encrypted === true && s.encryptionSetup === "complete" && recoverySaved)
    onSChanged: recoverySaved = false
    readonly property bool confirmingLegacy: sheet.securityConfirmation === "legacy"
    readonly property var overview: sheet.securityOverview()
    readonly property var apps: [
        ["games", i18n("Games you host")],
        ["localsend", "LocalSend"],
        ["syncthing", "Syncthing"],
        ["sunshine", i18n("Streaming this PC")],
        ["deskflow", "Deskflow"]
    ]

    function cancelConfirmation() {
        if (!sheet.securityConfirmation) return false
        const review = confirmingBoot ? bootReview : confirmingFirmware ? firmwareReview : legacyReview
        if (confirmingFirmware || confirmingBoot) recoverySaved = false
        sheet.securityConfirmation = ""
        if (review.visible && review.enabled) review.forceActiveFocus(Qt.OtherFocusReason)
        return true
    }

    SettingsControls.PageTitle {
        tone: look
        entry: sheet.entry("security")
        art: sheet.art
        text: i18n("Security")
    }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            objectName: "security-overview"
            tone: look
            divider: false
            wrapTitle: true
            title: safetyCard.overview.title
            detail: safetyCard.overview.detail || ""
            SettingsControls.Pill {
                objectName: "security-overview-action"
                tone: look
                kind: ["restart", "firewall-on"].includes(safetyCard.overview.command) ? "sun" : "plain"
                visible: !!(safetyCard.overview.action || safetyCard.overview.anchor)
                enabledPill: sheet.securityFixing === "" && !sheet.securityChecking
                text: safetyCard.overview.action || i18n("Review")
                onClicked: {
                    const next = safetyCard.overview
                    if (next.anchor) {
                        sheet.pendingAnchor = next.anchor
                        sheet.revealSearchTarget()
                    } else if (next.command === "check") {
                        sheet.loadSecurity()
                        sheet.checkFirmware()
                    } else {
                        sheet.fixSecurity(next.command)
                    }
                }
            }
        }
        SettingsControls.SettingRow {
            visible: !sheet.requestingBoot && !sheet.bootRequestFailed && (sheet.securityProblem !== "" || sheet.securityFixing !== "")
            tone: look
            title: sheet.securityProblem || i18n("Waiting for the change…")
        }
    }

    SettingsControls.Caption { tone: look; text: i18n("Device security") }
    SettingsControls.Card {
        id: deviceCard
        tone: look
        // Firmware authenticates shim. Shim must also trust Monet's kernel key.
        SettingsControls.SettingRow {
            id: bootRow
            objectName: "search-security-device"
            tone: look
            divider: false
            minimumTextWidth: 350
            title: i18n("Secure Boot")
            readonly property bool needsKey: safetyCard.s.secureBoot === "off" && safetyCard.s.keyTrusted !== true
            readonly property bool canRestartToFirmware: safetyCard.s.firmwareRestartAvailable === true
            readonly property string stage: safetyCard.s.secureBootStage || ""
            readonly property bool pending: stage === "pending"
            // A failed check is different from hardware without a Settings
            // control. Don't steer someone into the BIOS to skip that check.
            readonly property string hold: {
                if (sheet.keyAsked) return ""
                switch (stage) {
                case "requesting":
                    return i18n("A Secure Boot request is in progress. Finish any approval prompt, then check again.")
                case "check-controls":
                    return i18n("Monet couldn’t read the Secure Boot settings. Check again before changing the firmware.")
                case "check-certificate":
                    return i18n("Monet couldn’t verify Microsoft’s third-party UEFI certificate. Leave Secure Boot off and check again.")
                case "update":
                    return i18n("An OS update is waiting. Save your work and restart normally. Then return here to set up Secure Boot.")
                case "check-update":
                    return i18n("Monet couldn’t check for a pending OS update. Check again before changing Secure Boot.")
                case "check-recovery":
                    return safetyCard.s.encryptionSetup === "pending"
                        ? i18n("Finish setting up disk encryption before changing Secure Boot.")
                        : i18n("Monet couldn’t verify disk recovery. Check again before changing Secure Boot.")
                case "check-firmware":
                    return i18n("Monet couldn’t confirm that the firmware is ready for changes. This PC may be managed by an administrator.")
                case "check-boot":
                    return i18n("Monet couldn’t verify the normal startup path and signed kernel. Leave Secure Boot off until these checks pass.")
                default:
                    if (safetyCard.s.secureBoot === "unknown") return i18n("Couldn’t check Secure Boot.")
                    if (bootRow.needsKey && safetyCard.s.keyTrusted !== false)
                        return i18n("Couldn’t verify Monet’s kernel key. Leave Secure Boot off until you can confirm enrollment.")
                    return ""
                }
            }
            readonly property bool direct: (stage === "certificate" || stage === "enable")
                && safetyCard.s.keyTrusted === true && !sheet.keyAsked
                && (safetyCard.s.encrypted === false || (safetyCard.s.encrypted === true && safetyCard.s.encryptionSetup === "complete"))
            function review(step) {
                safetyCard.recoverySaved = false
                sheet.securityConfirmation = step
                firmwareCancel.forceActiveFocus(Qt.OtherFocusReason)
                // Keep the entire warning in view, even when the button was
                // reached by scrolling up from the recovery key controls.
                Qt.callLater(() => {
                    if (sheet.securityConfirmation === step && bootRow.visible)
                        sheet.scrollToRow(deviceCard)
                })
            }
            readonly property string directions: safetyCard.s.thirdPartyCA === false
                ? (safetyCard.s.thinkPad
                    ? i18n("Leave Secure Boot off. Under Security → Secure Boot, enable only Allow Microsoft 3rd Party UEFI CA. Press F10 to save, then return to Security in Monet.")
                    : i18n("Leave Secure Boot off. If available, allow the Microsoft third-party UEFI CA. Save and restart, then return to Security in Monet."))
                : i18n("Find Secure Boot in the firmware settings, turn it on, then save and exit.")
            // The page summary can be offscreen when a request finishes.
            // Keep the result with the control, including on narrow screens.
            detail: sheet.requestingBoot
                ? (sheet.securityChecking ? i18n("Checking the firmware response…")
                    : stage === "certificate" ? i18n("Requesting permission to allow Microsoft’s third-party UEFI certificate…")
                    : i18n("Requesting permission to enable Secure Boot…"))
                : sheet.bootRequestFailed && !safetyCard.confirmingBoot && !safetyCard.confirmingFirmware
                    ? sheet.securityProblem + "\n" + statusText : statusText
            readonly property string statusText: !sheet.securityChecked ? ""
                : safetyCard.s.secureBoot === "on" ? i18n("On. The PC checks the boot software against keys it trusts.")
                : safetyCard.s.secureBoot === "unavailable" ? i18n("This PC didn't start in UEFI mode, so Secure Boot can't be on.")
                : safetyCard.s.secureBoot !== "off" ? i18n("Couldn’t check Secure Boot.")
                : hold ? hold
                : sheet.keyAsked ? i18n("On the blue screen, choose Enroll MOK, Continue and Yes. Type monetsetup and choose Reboot. Return here to check enrollment before changing Secure Boot.")
                : bootRow.needsKey ? i18n("Off. Before it goes on, the PC has to trust Monet, or Monet won't start: a blue screen asks once, at the next restart.")
                : safetyCard.s.encrypted !== true && safetyCard.s.encrypted !== false
                    ? i18n("Couldn’t check disk encryption. Confirm how to unlock your disk before changing the firmware.")
                : pending && safetyCard.s.secureBootRequested === "certificate"
                    ? i18n("Certificate requested. Save your work and restart. Then return here to check the certificate and enable Secure Boot.")
                : pending && safetyCard.s.secureBootRequested === "enable"
                    ? i18n("Secure Boot requested. Save your work and restart. Monet will check whether Secure Boot is on when you sign in.")
                : pending ? i18n("A firmware change is pending. Save your work and restart normally. Then return to Security to check Secure Boot and finish any remaining step.")
                : safetyCard.confirmingBoot ? (stage === "certificate"
                    ? i18n("Allow the Microsoft third-party UEFI certificate? This also trusts other bootloaders it signs. Restart, then return here to enable Secure Boot.")
                    : i18n("Enable Secure Boot at the next restart? Boot software that the firmware does not trust may stop working."))
                    + " " + i18n("Keep recovery keys for all encrypted drives, including Windows, outside this PC. The system will ask for approval. You choose when to restart.")
                : safetyCard.confirmingFirmware ? directions
                    + "\n" + i18n("Open apps close, so save your work first.")
                : direct ? (stage === "certificate"
                    ? i18n("Off. First allow Microsoft’s third-party UEFI certificate. Restart and return here to turn on Secure Boot. Each step needs a restart.")
                    : i18n("Off. You can enable Secure Boot here. Restart afterwards to verify it."))
                : i18n("Off. Monet’s kernel key is enrolled.")
                    + (safetyCard.s.thirdPartyCA === false ? " " + i18n("Microsoft’s third-party UEFI certificate is missing.") : "")
                    + (!bootRow.canRestartToFirmware ? " " + i18n("Open the PC’s firmware settings at startup.") : "")
                    + (safetyCard.s.thirdPartyCA === false || !bootRow.canRestartToFirmware ? " " + directions : "")
            lead: SettingsControls.Mark {
                tone: look
                visible: !safetyCard.confirmingBoot && !safetyCard.confirmingFirmware
                width: visible ? implicitWidth : 0
                known: safetyCard.s.secureBoot === "on" || safetyCard.s.secureBoot === "off"
                good: safetyCard.s.secureBoot === "on"
            }
            Grid {
                // SettingRow sizes its slot from childrenRect, including hidden items.
                width: visible ? implicitWidth : 0
                height: visible ? implicitHeight : 0
                readonly property real pairWidth: bootReview.implicitWidth + firmwareReview.implicitWidth
                columns: pairWidth + spacing <= parent.controlsAvailableWidth ? 2 : 1
                spacing: 8
                visible: !sheet.requestingBoot && !firmwareCancel.visible && ((safetyCard.s.secureBoot === "unknown" && !!bootRow.hold)
                         || (safetyCard.s.secureBoot === "off"
                         && (!!bootRow.hold || sheet.keyAsked || bootRow.needsKey || bootRow.canRestartToFirmware || bootRow.direct || bootRow.pending)))
                SettingsControls.Pill {
                    id: bootRecheck
                    objectName: "security-boot-recheck"
                    tone: look
                    visible: !!bootRow.hold
                    enabledPill: !safetyCard.bootBusy
                    text: bootRow.stage === "update" ? i18n("View update") : i18n("Check again")
                    onClicked: {
                        if (!visible || !enabledPill) return
                        if (bootRow.stage === "update") {
                            sheet.pendingAnchor = "security-updates"
                            sheet.revealSearchTarget()
                        } else {
                            // Disabling a focused button can scroll to the next
                            // section. Keep the whole explanation in view while
                            // the check runs. Never focus a new firmware action.
                            bootRow.forceActiveFocus(Qt.OtherFocusReason)
                            safetyCard.recheckingBoot = true
                            sheet.loadSecurity()
                        }
                    }
                }
                SettingsControls.Pill {
                    id: bootReview
                    objectName: "security-boot-review"
                    confirmationButton: bootConfirm
                    tone: look
                    kind: "sun"
                    visible: (bootRow.direct || bootRow.pending) && !safetyCard.confirmingBoot && !safetyCard.confirmingFirmware
                    enabledPill: !safetyCard.bootBusy
                    text: bootRow.pending ? i18n("Restart…") : bootRow.stage === "certificate" ? i18n("Set up…") : i18n("Enable…")
                    onClicked: {
                        if (!visible || !enabledPill) return
                        if (bootRow.pending) {
                            sheet.fixSecurity("restart")
                            return
                        }
                        bootRow.review(bootRow.stage)
                    }
                }
                SettingsControls.Pill {
                    id: firmwareReview
                    objectName: "security-firmware-review"
                    confirmationButton: firmwareConfirm
                    tone: look
                    visible: !bootRow.pending && !bootRow.hold
                             && (sheet.keyAsked || bootRow.needsKey || bootRow.canRestartToFirmware)
                    kind: sheet.keyAsked ? "sun" : "plain"
                    enabledPill: !safetyCard.bootBusy
                        && (!(bootRow.needsKey || sheet.keyAsked) || safetyCard.recoveryReady)
                    text: sheet.securityFixing === "trust-key" ? i18n("Asking…")
                        : sheet.keyAsked ? i18n("Restart")
                        : bootRow.needsKey ? i18n("Trust Monet…")
                        : i18n("Firmware settings…")
                    onClicked: {
                        if (!visible || !enabledPill) return
                        if (sheet.keyAsked) {
                            sheet.fixSecurity("restart")
                        } else if (bootRow.needsKey) {
                            sheet.fixSecurity("trust-key")
                        } else {
                            bootRow.review("firmware")
                        }
                    }
                }
            }
        }
        // Keep Cancel first in the tab order. The recovery checkbox enables
        // the next action, so it must precede that action in the focus chain.
        GridLayout {
            id: reviewGrid
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.bottomMargin: reviewing ? 14 : 0
            readonly property bool reviewing: (safetyCard.confirmingFirmware || safetyCard.confirmingBoot)
                && !sheet.keyAsked && !bootRow.needsKey
            readonly property bool needsRecovery: safetyCard.s.secureBoot === "off" && safetyCard.s.encrypted === true
                && !bootRow.hold && safetyCard.s.encryptionSetup === "complete" && (bootRow.needsKey || reviewing)
            readonly property bool stacked: firmwareCancel.implicitWidth + columnSpacing
                + (bootConfirm.visible ? bootConfirm.implicitWidth : firmwareConfirm.implicitWidth) > width - 36
            columns: stacked ? 2 : 3
            rowSpacing: stacked ? 8 : 0
            columnSpacing: 8
            visible: reviewing || needsRecovery
            Item {
                visible: firmwareCancel.visible
                Layout.fillWidth: true
                Layout.row: 1
                Layout.column: 0
            }
            SettingsControls.Pill {
                id: firmwareCancel
                Layout.row: 1
                Layout.column: 1
                Layout.alignment: Qt.AlignRight
                Layout.rightMargin: reviewGrid.stacked ? 18 : 0
                objectName: "security-firmware-cancel"
                tone: look
                visible: reviewGrid.reviewing
                text: i18n("Cancel")
                onClicked: safetyCard.cancelConfirmation()
            }
            SettingsControls.SettingRow {
                objectName: "security-recovery-saved"
                Layout.row: 0
                Layout.column: 0
                Layout.columnSpan: reviewGrid.columns
                divider: bootRow.needsKey
                tone: look
                visible: reviewGrid.needsRecovery
                title: i18n("I have my disk recovery key outside this PC")
                checkable: true
                tappable: true
                checked: safetyCard.recoverySaved
                onTapped: safetyCard.recoverySaved = !safetyCard.recoverySaved
                lead: SettingsControls.Check { tone: look; active: safetyCard.recoverySaved }
            }
            SettingsControls.Pill {
                id: firmwareConfirm
                Layout.row: reviewGrid.stacked ? 2 : 1
                Layout.column: reviewGrid.columns - 1
                Layout.rightMargin: 18
                Layout.alignment: Qt.AlignRight
                objectName: "security-firmware-confirm"
                tone: look
                kind: "sun"
                visible: firmwareCancel.visible && safetyCard.confirmingFirmware
                enabledPill: !safetyCard.bootBusy && !bootRow.hold
                    && safetyCard.recoveryReady && safetyCard.s.keyTrusted === true && bootRow.canRestartToFirmware
                text: i18n("Restart")
                onClicked: {
                    if (!visible || !enabledPill) return
                    safetyCard.cancelConfirmation()
                    sheet.fixSecurity("firmware-setup")
                }
            }
            SettingsControls.Pill {
                id: bootConfirm
                Layout.row: reviewGrid.stacked ? 2 : 1
                Layout.column: reviewGrid.columns - 1
                Layout.rightMargin: 18
                Layout.alignment: Qt.AlignRight
                objectName: "security-boot-confirm"
                tone: look
                kind: "sun"
                visible: safetyCard.confirmingBoot && bootRow.direct && sheet.securityConfirmation === bootRow.stage
                enabledPill: !safetyCard.bootBusy && safetyCard.recoveryReady
                text: bootRow.stage === "certificate" ? i18n("Allow certificate") : i18n("Enable Secure Boot")
                onClicked: {
                    if (!visible || !enabledPill) return
                    const review = safetyCard.s.encrypted ? "recovery-confirmed" : "unencrypted"
                    const stage = bootRow.stage
                    // The review button disappears while fwupd runs. Focusing
                    // it here would move the viewport to the next enabled row.
                    bootRow.forceActiveFocus(Qt.OtherFocusReason)
                    safetyCard.recoverySaved = false
                    sheet.securityConfirmation = ""
                    sheet.fixSecurity("secure-boot-apply " + stage + " " + review)
                }
            }
        }
        SettingsControls.SettingRow {
            id: recoveryRow
            objectName: "search-security-recovery"
            tone: look
            minimumTextWidth: 330
            visible: safetyCard.s.encrypted === true && safetyCard.s.encryptionSetup === "complete"
            title: i18n("Disk recovery key")
            detail: i18n("Changing Secure Boot can stop automatic unlock. Keep the eight groups of letters from Monet Setup outside this PC. Enter them with the dashes if asked at startup.")
                + (safetyCard.s.canAddRecovery ? " " + i18n("If you lost the original, you can add another key without replacing it.") : "")
            function openWindow(command) {
                safetyCard.cancelConfirmation()
                safetyCard.recoverySaved = false
                sheet.fixSecurity(command)
            }
            Grid {
                columns: checkRecovery.implicitWidth + addRecovery.implicitWidth + spacing
                         <= parent.controlsAvailableWidth ? 2 : 1
                spacing: 8
                SettingsControls.Pill {
                    id: checkRecovery
                    objectName: "security-check-recovery"
                    tone: look
                    visible: safetyCard.s.canCheckRecovery === true
                    enabledPill: sheet.securityFixing === "" && !sheet.securityChecking
                    text: i18n("Check key…")
                    onClicked: if (visible && enabledPill) recoveryRow.openWindow("disk-recovery-check")
                }
                SettingsControls.Pill {
                    id: addRecovery
                    objectName: "security-add-recovery"
                    tone: look
                    visible: safetyCard.s.canAddRecovery === true
                    enabledPill: sheet.securityFixing === "" && !sheet.securityChecking
                    text: i18n("Add key…")
                    onClicked: if (visible && enabledPill) recoveryRow.openWindow("disk-recovery")
                }
            }
        }
        SettingsControls.SettingRow {
            objectName: "search-security-encryption"
            tone: look
            title: i18n("Encryption")
            detail: !sheet.securityChecked ? ""
                : safetyCard.s.encryptionSetup === "pending" ? i18n("Setup is still using a temporary key. Keep your recovery key safe.")
                : safetyCard.s.encrypted === true && safetyCard.s.encryptionSetup === "complete" ? i18n("Monet’s system disk is encrypted.")
                : safetyCard.s.encrypted === true ? i18n("The system disk is encrypted. Monet couldn’t verify that setup finished.")
                : safetyCard.s.encrypted === false ? i18n("Off: someone who takes the disk out can read your files. Monet Setup encrypts the disk when it installs Monet.")
                : i18n("Couldn’t check disk encryption.")
            lead: SettingsControls.Mark {
                tone: look
                known: typeof safetyCard.s.encrypted === "boolean"
                good: safetyCard.s.encrypted === true && safetyCard.s.encryptionSetup === "complete"
            }
        }
        SettingsControls.SettingRow {
            tone: look
            title: i18n("App isolation")
            detail: !sheet.securityChecked ? ""
                : safetyCard.s.selinux === "enforcing" ? i18n("SELinux limits what system services and apps can access.")
                : safetyCard.s.selinux === "permissive" ? i18n("SELinux records violations but doesn’t block them.")
                : safetyCard.s.selinux === "disabled" ? i18n("SELinux is off.")
                : safetyCard.s.selinux === "unavailable" ? i18n("SELinux is unavailable on this installation.")
                : i18n("Couldn’t check SELinux.")
            lead: SettingsControls.Mark {
                tone: look
                known: ["enforcing", "permissive", "disabled"].includes(safetyCard.s.selinux)
                good: safetyCard.s.selinux === "enforcing"
            }
        }
    }

    SettingsControls.Caption { tone: look; text: i18n("Download protection") }
    SettingsControls.Card {
        id: downloadCard
        tone: look
        readonly property var info: safetyCard.s.downloads || ({})
        readonly property bool available: !!info.state && info.state !== "unavailable"
        readonly property bool ready: available && !sheet.securityChecking && !sheet.securityFixing
        property double requested: 0
        property double lastCheck: 0
        property bool polling: false

        Timer {
            interval: 3000
            repeat: true
            running: downloadCard.requested > 0 && sheet.page === "security"
            onTriggered: {
                if (Date.now() - downloadCard.requested > 150000 || sheet.securityProblem
                        || downloadCard.info.checked > downloadCard.lastCheck) {
                    downloadCard.requested = 0
                } else if (downloadCard.ready && !downloadCard.polling) {
                    downloadCard.polling = true
                    const checkId = sheet.securityCheckId
                    sheet.ask("download-status", (out, code) => {
                        downloadCard.polling = false
                        if (checkId !== sheet.securityCheckId || !downloadCard.ready) return
                        const info = code === 0 ? sheet.json(out, {}) : {}
                        if (info.checked > downloadCard.lastCheck || !info.state || info.state === "error") {
                            downloadCard.requested = 0
                            sheet.safety = Object.assign({}, sheet.safety, { downloads: info.state ? info : { state: "error" } })
                        }
                    })
                }
            }
        }
        SettingsControls.SettingRow {
            objectName: "search-security-downloads"
            tone: look
            divider: false
            title: i18n("Scan downloads")
            detail: {
                const d = downloadCard.info
                if (!sheet.securityChecked) return i18n("Checking this PC…")
                if (d.state === "unavailable") return i18n("Download scanning is not installed on this system.")
                if (d.state === "missing") return i18n("ClamAV is missing. Check for system updates.")
                if (d.state === "waiting") return i18n("Waiting for the first malware definitions. Connect to the internet.")
                if (d.state === "stale") return i18n("Malware definitions are out of date.")
                if (d.state === "inactive") return i18n("No recent scan. Check downloads now.")
                if (d.state === "disabled") return i18n("Automatic scans or definition updates are off. Restart and check again.")
                if (d.state === "periodic") return i18n("Only scheduled scans are running. New downloads may take longer to check.")
                if (d.state === "limited") return i18n("Only part of the Downloads folder could be checked.")
                if (d.state !== "active") return i18n("A scan failed. Check again before opening downloaded files.")
                return i18n("ClamAV checks files in Downloads on this PC. Files are not uploaded.")
            }
            SettingsControls.Pill {
                objectName: "security-download-scan"
                tone: look
                visible: downloadCard.available
                enabledPill: downloadCard.ready && !downloadCard.requested
                    && !["waiting", "missing"].includes(downloadCard.info.state)
                text: downloadCard.requested ? i18n("Checking…") : i18n("Scan now")
                onClicked: {
                    downloadCard.lastCheck = downloadCard.info.checked || 0
                    downloadCard.requested = Date.now()
                    sheet.fixSecurity("download-protection scan")
                }
            }
        }
        SettingsControls.SettingRow {
            tone: look
            visible: downloadCard.available
            title: downloadCard.info.updated ? i18n("Definitions from %1", new Date(downloadCard.info.updated).toLocaleString(Qt.locale(), Locale.ShortFormat))
                                             : i18n("Malware definitions")
            detail: (downloadCard.info.checked ? i18n("Last check: %1", new Date(downloadCard.info.checked).toLocaleString(Qt.locale(), Locale.ShortFormat)) + "\n" : "")
                + i18n("Pending: %1   Incomplete: %2   In quarantine: %3", downloadCard.info.pending || 0,
                       downloadCard.info.incomplete || 0, downloadCard.info.count || 0)
                + ((downloadCard.info.incomplete || 0) > 0 ? "\n" + i18n("Some files may be encrypted, unreadable or larger than 512 MiB.") : "")
            SettingsControls.Pill {
                tone: look
                text: i18n("Check again")
                enabledPill: downloadCard.ready
                onClicked: sheet.loadSecurity()
            }
        }
        Repeater {
            model: downloadCard.info.events || []
            SettingsControls.SettingRow {
                id: detection
                required property var modelData
                property string action: ""
                objectName: "security-detection-" + modelData.id
                tone: look
                minimumTextWidth: 280
                wrapTitle: true
                title: modelData.name
                detail: {
                    if (action === "delete") return i18n("Permanently delete this quarantined file?")
                    if (action === "restore") return i18n("Return a non-executable copy to Downloads with a .blocked extension? It may still be dangerous.")
                    const labels = { quarantined: i18n("In quarantine"), blocked: i18n("Threat detected. File could not be isolated."),
                                     restored: i18n("Restored as a .blocked file"), deleted: i18n("Deleted") }
                    return (labels[modelData.result] || "") + "\n" + modelData.signature + " · "
                        + new Date(modelData.time).toLocaleString(Qt.locale(), Locale.ShortFormat)
                }
                Row {
                    spacing: 8
                    visible: detection.modelData.result === "quarantined"
                    SettingsControls.Pill {
                        objectName: "security-restore-" + detection.modelData.id
                        tone: look
                        text: detection.action ? i18n("Cancel") : i18n("Restore")
                        enabledPill: downloadCard.ready
                        onClicked: detection.action = detection.action ? "" : "restore"
                    }
                    SettingsControls.Pill {
                        objectName: "security-delete-" + detection.modelData.id
                        tone: look
                        visible: !detection.action
                        text: i18n("Delete")
                        enabledPill: downloadCard.ready
                        onClicked: detection.action = "delete"
                    }
                    SettingsControls.Pill {
                        objectName: "security-confirm-" + detection.modelData.id
                        tone: look
                        visible: !!detection.action
                        text: i18n("Confirm")
                        enabledPill: downloadCard.ready
                        onClicked: {
                            if (!detection.action) return
                            sheet.fixSecurity("download-protection " + detection.action + " " + detection.modelData.id)
                            detection.action = ""
                        }
                    }
                }
            }
        }
    }

    SettingsControls.Caption { tone: look; text: i18n("Firewall & networks") }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            objectName: "search-security-network"
            tone: look
            divider: false
            title: i18n("Firewall")
            detail: !sheet.securityChecked ? ""
                : safetyCard.s.firewall === "on" ? (safetyCard.network.complete === true
                    ? i18n("On. See the active connections below.") : i18n("On. Monet couldn’t check all firewall rules."))
                : safetyCard.s.firewall === "off" ? i18n("Off. Other devices can try to connect to this PC.")
                : safetyCard.s.firewall === "unavailable" ? i18n("Firewalld is unavailable on this installation.")
                : i18n("Couldn’t check the firewall.")
            lead: SettingsControls.Mark {
                tone: look
                known: ["on", "off"].includes(safetyCard.s.firewall)
                good: safetyCard.s.firewall === "on"
            }
            SettingsControls.Pill {
                tone: look
                visible: safetyCard.s.firewall === "on"
                enabledPill: !sheet.securityChecking && sheet.securityFixing === ""
                text: i18n("Check again")
                onClicked: sheet.loadSecurity()
            }
        }
        SettingsControls.SettingRow {
            id: defaultFirewallRow
            objectName: "security-default-firewall"
            tone: look
            title: i18n("Use Monet’s default rules")
            detail: i18n("These rules cover nearby printers, your phone, and Steam on your local network.")
            visible: safetyCard.s.firewall === "on" && typeof safetyCard.s.firewallStrict === "boolean"
            tappable: safetyCard.canChangeNetwork && sheet.securityFixing === ""
            checkable: true
            checked: safetyCard.s.firewallStrict === true
            onTapped: sheet.fixSecurity("firewall-strict " + (checked ? "off" : "on"))
            SettingsControls.Switch { tone: look; active: defaultFirewallRow.checked }
        }
        SettingsControls.SettingRow {
            tone: look
            visible: safetyCard.s.firewall === "on" && !safetyCard.canChangeNetwork
            title: i18n("Network changes need the updated system helper.")
            detail: i18n("You can still see the active connections and rules here.")
        }
        SettingsControls.SettingRow {
            tone: look
            visible: safetyCard.network.sharingAsDefault === true
            title: i18n("Shared ports may be open on other connections.")
            detail: i18n("Choose Monet’s default rules to keep sharing on selected profiles.")
        }
        SettingsControls.SettingRow {
            tone: look
            visible: safetyCard.s.firewall === "on" && (safetyCard.network.devices || []).length === 0
            title: safetyCard.network.known ? i18n("No active firewall zones found.") : i18n("Couldn’t read the active firewall zones.")
        }
        Repeater {
            model: safetyCard.network.devices || []
            SettingsControls.SettingRow {
                required property var modelData
                tone: look
                title: modelData.name || modelData.interface || i18n("Source addresses")
                detail: (modelData.zone ? i18n("Zone: %1", modelData.zone) : i18n("Couldn’t check this connection’s zone."))
                    + (modelData.sources ? " · " + modelData.sources.join(", ") : "")
                    + (modelData.ports ? "\n" + i18n("Zone ports: %1", modelData.ports) : "")
                    + (modelData.services ? "\n" + i18n("Zone services: %1", modelData.services) : "")
                SettingsControls.Pill {
                    tone: look
                    objectName: modelData.interface ? "security-sharing-profile-" + modelData.interface : ""
                    visible: modelData.changeable === true
                    enabledPill: safetyCard.canChangeNetwork && sheet.securityFixing === ""
                        && (modelData.zone === "monet-shared" || safetyCard.network.sharingAsDefault === false)
                    text: modelData.zone === "monet-shared" ? i18n("Stop sharing") : i18n("Share on this profile")
                    onClicked: sheet.fixSecurity("firewall-network " + modelData.uuid
                                                  + (modelData.zone === "monet-shared" ? " off" : " on"))
                }
            }
        }
        SettingsControls.SettingRow {
            visible: safetyCard.network.legacy === true
            tone: look
            title: i18n("Older firewall rules")
            detail: i18n("These rules open ports across firewall zones.")
                + ((safetyCard.network.legacyApps || []).length ? "\n" + safetyCard.network.legacyApps.join(", ") : "")
                + ((safetyCard.network.legacyPorts || []).length ? "\n" + safetyCard.network.legacyPorts.map(rule => rule.port).join(", ") : "")
                + (safetyCard.confirmingLegacy ? "\n" + i18n("Remove all of these rules? You can add the ports you still use under Shared ports.") : "")
            Row {
                spacing: 8
                visible: safetyCard.canChangeNetwork
                SettingsControls.Pill {
                    id: legacyReview
                    confirmationButton: legacyConfirm
                    objectName: "security-legacy-review"
                    tone: look
                    visible: !safetyCard.confirmingLegacy
                    enabledPill: sheet.securityFixing === "" && safetyCard.s.firewall === "on"
                    text: i18n("Review")
                    onClicked: {
                        sheet.securityConfirmation = "legacy"
                        legacyCancel.forceActiveFocus(Qt.OtherFocusReason)
                    }
                }
                SettingsControls.Pill {
                    id: legacyCancel
                    objectName: "security-legacy-cancel"
                    tone: look
                    visible: safetyCard.confirmingLegacy
                    text: i18n("Cancel")
                    onClicked: safetyCard.cancelConfirmation()
                }
                SettingsControls.Pill {
                    id: legacyConfirm
                    objectName: "security-legacy-confirm"
                    tone: look
                    visible: safetyCard.confirmingLegacy
                    enabledPill: sheet.securityFixing === "" && safetyCard.s.firewall === "on"
                    text: i18n("Remove all")
                    onClicked: {
                        safetyCard.cancelConfirmation()
                        sheet.fixSecurity("firewall-clear-legacy")
                    }
                }
            }
        }
    }

    SettingsControls.Caption { tone: look; text: i18n("Shared ports") }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            tone: look
            divider: false
            title: i18n("Ports for nearby devices")
            detail: !sheet.securityChecked ? ""
                : !safetyCard.network.sharing ? i18n("Couldn’t read Monet’s sharing rules.")
                : i18n("These ports open on connection profiles you choose to share with. Any app listening on one of them can receive connections. A wired profile may be used on more than one network.")
        }
        Repeater {
            model: safetyCard.network.appPorts ? safetyCard.apps : []
            SettingsControls.SettingRow {
                id: shareRow
                required property var modelData
                objectName: "security-sharing-app-" + modelData[0]
                tone: look
                title: modelData[1]
                detail: safetyCard.network.appPorts[modelData[0]].join(", ")
                checkable: true
                checked: safetyCard.rules.apps.includes(modelData[0])
                tappable: safetyCard.canChangeNetwork && safetyCard.s.firewall === "on"
                          && (checked || safetyCard.network.sharingAsDefault === false)
                          && !!safetyCard.network.sharing && sheet.securityFixing === ""
                onTapped: sheet.fixSecurity("firewall-sharing " + modelData[0] + (checked ? " off" : " on"))
                SettingsControls.Switch { tone: look; active: shareRow.checked }
            }
        }
        Repeater {
            model: safetyCard.rules.ports
            SettingsControls.SettingRow {
                required property var modelData
                tone: look
                title: modelData.name
                detail: modelData.port
                SettingsControls.Pill {
                    objectName: "security-sharing-port-" + modelData.port
                    tone: look
                    enabledPill: safetyCard.canChangeNetwork && safetyCard.s.firewall === "on" && sheet.securityFixing === ""
                    text: i18n("Remove")
                    onClicked: sheet.fixSecurity("firewall-remove-port " + modelData.port)
                }
            }
        }
    }

    SettingsControls.Caption { tone: look; text: i18n("Sign-in") }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            tone: look
            divider: false
            title: i18n("Sign-in and screen lock")
            detail: i18n("Manage your account or choose when Monet asks you to unlock the screen.")
            SettingsControls.Pill { tone: look; text: i18n("Accounts"); onClicked: sheet.open("users") }
        }
        SettingsControls.SettingRow {
            tone: look
            title: i18n("Lock when you step away")
            SettingsControls.Pill { tone: look; text: i18n("Screen lock"); onClicked: sheet.open("power#lock") }
        }
    }

    SettingsControls.Caption { tone: look; text: i18n("Updates & recovery") }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            id: updateRow
            tone: look
            objectName: "search-security-updates"
            divider: false
            readonly property string automatic: safetyCard.s.autoUpdates || "unknown"
            readonly property bool ready: safetyCard.s.updateWaiting === true
            readonly property bool failed: safetyCard.s.lastUpdateFailed === true
            readonly property bool nothingStaged: safetyCard.s.updateWaiting === false
            title: i18n("Automatic updates")
            detail: !sheet.securityChecked ? ""
                : ready ? i18n("An update is ready. It's used from the next restart.")
                : failed ? i18n("The last automatic update failed.")
                : automatic === "off" ? i18n("Only when you ask, so fixes for security holes wait until then.")
                : automatic === "on" && nothingStaged ? i18n("Monet checks for updates in the background.")
                : automatic === "unavailable" ? i18n("Automatic updates are unavailable on this installation.")
                : i18n("Couldn’t check automatic updates.")
            lead: SettingsControls.Mark {
                objectName: "security-update-mark"
                tone: look
                known: updateRow.ready || updateRow.failed || updateRow.automatic === "off" || good
                good: updateRow.automatic === "on" && updateRow.nothingStaged && !updateRow.failed
            }
            SettingsControls.Pill {
                objectName: "security-update-action"
                tone: look
                visible: updateRow.ready || updateRow.failed || updateRow.automatic === "off"
                enabledPill: sheet.securityFixing === ""
                text: updateRow.ready ? i18n("Restart") : updateRow.failed ? i18n("Open Updates") : i18n("Turn on")
                onClicked: {
                    if (updateRow.ready) {
                        sheet.fixSecurity("restart")
                    } else if (updateRow.failed) {
                        sheet.open("updates#update-history")
                    } else {
                        sheet.fixSecurity("auto-updates on")
                    }
                }
            }
        }
        SettingsControls.SettingRow {
            tone: look
            title: i18n("Firmware")
            detail: sheet.firmwareState === "unavailable" ? i18n("Firmware updates are unavailable on this installation.")
                : sheet.firmwareState === "none" ? i18n("No firmware updates were offered for this PC.")
                : sheet.firmwareState === "available" ? sheet.firmwareTitle() + ". " + sheet.firmwareDetail()
                : sheet.firmwareState === "checking" || sheet.firmwareState === "" ? i18n("Looking for updates for this PC's own parts…")
                : sheet.firmwareDetail()
            lead: SettingsControls.Mark {
                tone: look
                known: sheet.firmwareState !== "checking" && sheet.firmwareState !== "" && sheet.firmwareState !== "failed" && sheet.firmwareState !== "unavailable"
                good: sheet.firmwareState === "none" || (sheet.firmwareState === "done" && !sheet.firmwareRestart)
            }
            SettingsControls.Pill {
                tone: look
                visible: sheet.firmwareState === "available" || sheet.firmwareState === "installing"
                    || sheet.firmwareState === "failed" || (sheet.firmwareState === "done" && sheet.firmwareRestart)
                enabledPill: sheet.firmwareState !== "installing" && (sheet.firmwareState !== "done" || sheet.securityFixing === "")
                    && (sheet.firmwareState !== "available" || sheet.firmware.some(f => !f.blocked))
                text: sheet.firmwareState === "installing" ? i18n("Installing…")
                    : sheet.firmwareState === "done" ? i18n("Restart now")
                    : sheet.firmwareState === "failed" ? i18n("Try again")
                    : i18n("Install")
                onClicked: sheet.firmwareState === "done" ? sheet.fixSecurity("restart")
                    : sheet.firmwareState === "failed" ? sheet.checkFirmware()
                    : sheet.installFirmware()
            }
        }
        SettingsControls.SettingRow {
            tone: look
            title: i18n("Backups")
            detail: safetyCard.s.versions === false ? i18n("Earlier versions of files are turned off.")
                : safetyCard.s.versions === true && safetyCard.s.drive ? i18n("Earlier versions of your files every hour, and copies on %1.", safetyCard.s.drive)
                : safetyCard.s.versions === true ? i18n("Earlier versions of your files every hour. Copies on a USB drive keep them safe from a broken disk too.")
                : ""
            lead: SettingsControls.Mark {
                tone: look
                known: typeof safetyCard.s.versions === "boolean"
                good: safetyCard.s.versions === true
            }
            SettingsControls.Pill {
                tone: look
                visible: safetyCard.s.versions === false || (safetyCard.s.versions === true && !safetyCard.s.drive)
                enabledPill: sheet.securityFixing === ""
                text: safetyCard.s.versions === false ? (sheet.securityFixing === "keep on" ? i18n("Turning on…") : i18n("Turn on"))
                    : i18n("Add a drive…")
                onClicked: {
                    if (safetyCard.s.versions === false) {
                        sheet.fixSecurity("keep on")
                    } else {
                        sheet.page = "backups"
                    }
                }
            }
        }
    }

    SettingsControls.Caption { tone: look; text: i18n("Protection history") }
    SettingsControls.Card {
        tone: look
        SettingsControls.SettingRow {
            tone: look
            divider: false
            title: i18n("Recent activity")
            detail: !sheet.securityChecked ? ""
                : safetyCard.s.historyAvailable !== true ? i18n("Monet couldn’t read all of the local security log.")
                : (safetyCard.s.history || []).length ? i18n("Changes recorded on this PC.")
                : i18n("No recent security activity was found in the local log.")
        }
        Repeater {
            model: safetyCard.s.history || []
            SettingsControls.SettingRow {
                required property var modelData
                tone: look
                visible: title !== ""
                title: sheet.securityEvent(modelData.event)
                detail: new Date(modelData.time).toLocaleString(Qt.locale(), Locale.ShortFormat)
            }
        }
    }
    Text {
        Layout.fillWidth: true
        text: i18n("For Windows protections, open Windows Security in Windows.")
        color: look.dim
        font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1)
        wrapMode: Text.Wrap
    }
}
