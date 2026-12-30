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
    id: windowsColumn
    property bool advancedOpen: sheet.currentAnchor === "windows-usb"
    Connections {
        target: sheet
        function onCurrentAnchorChanged() {
            if (sheet.currentAnchor === "windows-usb") windowsColumn.advancedOpen = true
        }
    }
    property var recovery: ({})
    property int reviewNumber: 0
    readonly property string recoveryMode: sheet.windowsSetup.recovery || ""
    readonly property bool recoveryPending: sheet.windowsSetup.status === "pending"
        && ["repair", "reinstall"].includes(recoveryMode)
    readonly property bool canRecover: setupCurrent && sheet.windowsSetup.recoveryPlan === true
        && !setupActive && !sheet.asking && !sheet.switching && !sheet.windowsCheckFailed
        && ["installed", "staged", "failed", "not-found", "no-space", "download-failed"].includes(sheet.windowsSetup.status)
    readonly property bool needsRepair: canRecover && (canFindWindows || partitionConflict || recoveryMode.endsWith("-failed")
        || (sheet.windowsSetup.status === "failed" && ["repair", "reinstall"].includes(recoveryMode)))
    readonly property bool reviewing: !!recovery.action
    readonly property bool showGames: sheet.pc.windows === "Ready" && !reviewing && !setupActive && !recoveryPending
    readonly property bool replacing: recovery.action === "reinstall"
    onCanRecoverChanged: if (!canRecover && reviewing) closeRecovery()
    function closeRecovery() {
        const button = replacing ? "reinstallWindows" : (needsRepair ? "repairWindows" : "repairWindowsReady")
        ++reviewNumber
        recovery = ({})
        eraseConsent.checked = false
        if (canRecover) sheet.focusControl(button)
    }
    function reviewRecovery(action) {
        if (!canRecover || reviewing) return
        const ticket = ++reviewNumber
        sheet.windowsSetupProblem = ""
        eraseConsent.checked = false
        recovery = { action: action, state: "checking" }
        sheet.ask("windows-recovery-review " + action, (out, code) => {
            if (!windowsColumn || ticket !== reviewNumber || !canRecover) return
            const result = code === 0 ? sheet.json(out, {}) : {}
            if (result.state === "available" && (!/^[a-f0-9]{64}$/.test(result.token || "")
                    || !result.windows || !result.setup || !result.windowsGiB || !result.setupGiB))
                result.state = "unknown"
            recovery = Object.assign({}, result, { action: action })
            sheet.focusControl("cancelWindowsRecovery")
        })
    }
    function confirmRecovery() {
        if (!canRecover || recovery.state !== "available" || (replacing && !eraseConsent.checked)) return
        const command = "windows-recovery-start " + recovery.action + " " + recovery.token
        closeRecovery()
        sheet.startWindowsRecovery(command)
    }
    readonly property string recoveryDetail: {
        const data = recovery
        if (data.state === "checking") return i18n("Checking the internal drive…")
        if (data.state === "busy") return i18n("Close the Windows drive in Files and wait for other setup tasks to finish. Then try again.")
        if (data.state === "update") return replacing
            ? i18n("This preview needs the updated Monet system installer to reinstall Windows. Nothing has been erased.")
            : i18n("This version can look for an existing Windows boot file and restart if it finds one. Rebuilding missing files needs the updated Monet system installer.")
        if (data.state !== "available") return i18n("Monet couldn’t verify the reserved Windows and setup partitions. Check the drive in Storage. No files were changed.")
        if (replacing) return i18n("This erases Windows, apps and all files on %1 (%2 GiB). Back up your Windows files first.", data.windows, data.windowsGiB)
            + "\n" + i18n("Monet also clears the reserved setup partition %1 (%2 GiB). Your Monet files stay on this PC.", data.setup, data.setupGiB)
        return i18n("Keep your Windows apps and files on %1. Monet restores the boot entry first. If startup files need rebuilding, Monet replaces the contents of the reserved setup partition %2. You choose when to restart.", data.windows, data.setup)
    }
    function cancelConfirmation() {
        if (reviewing) {
            closeRecovery()
            return true
        }
        if (sheet.asking === null) return false
        sheet.asking = null
        sheet.focusControl("windowsSwitch")
        return true
    }
    // A running preview may load this page before its main window is updated.
    readonly property bool setupCurrent: sheet.windowsSetupCurrent ?? (typeof sheet.windowsSetup.status === "string")
    readonly property bool setupCheckFailed: sheet.windowsSetupMisses > 1 && sheet.pc.windows !== "Ready"
    readonly property bool checkingSetup: !setupCurrent && sheet.pc.windows !== "Ready" && !reviewDrive
    readonly property string setupState: sheet.pc.windows === "Ready" && !recoveryPending && !sheet.windowsSetup.active ? ""
        : sheet.windowsSetup.interrupted ? "interrupted" : (sheet.windowsSetup.status ?? sheet.pc.setup ?? "")
    readonly property bool setupActive: sheet.windowsSetupStarting || sheet.windowsSetup.active === true || setupState === "preparing"
    readonly property int setupPercent: setupState === "preparing" ? Math.max(0, Math.min(100, sheet.windowsSetup.percent || 0)) : 0
    readonly property bool missingReservation: setupState === "reserved" && sheet.windowsSetup.reservationMissing === true
    readonly property bool partitionConflict: setupState === "failed" && sheet.windowsSetup.partitionConflict === true
    readonly property bool reviewDrive: setupState === "failed" && (partitionConflict || sheet.windowsSetup.reviewDrive === true)
    readonly property var reviewVolume: partitionConflict ? sheet.windowsSetup.reviewVolume : null
    readonly property var mediaLimit: setupState === "no-space" ? sheet.windowsSetup.mediaLimit : null
    readonly property bool reviewSetupSpace: !!mediaLimit && sheet.windowsSetup.reviewSetupSpace === true
    readonly property bool needsSetup: windowsColumn.setupCurrent && !needsRepair && (reviewToken !== "" || (!missingReservation && !partitionConflict
        && (setupState !== "failed" || sheet.windowsSetup.status === "failed")
        && (setupState !== "no-space" || sheet.windowsSetup.status === "no-space")
        && ["reserved", "waiting", "preparing", "download-failed", "failed", "no-space", "interrupted"].includes(setupState)))
    readonly property bool noWindows: sheet.pc.windows === "Not found" && ["", "not-found"].includes(setupState)
    readonly property bool canFindWindows: sheet.pc.windows === "Not found"
        && (space.state === "existing" || ["staged", "installed", "bitlocker", "hibernated"].includes(setupState))
    property var space: ({})
    readonly property bool canCheckSpace: noWindows || reviewSetupSpace
    property bool recoveredSetup: false
    readonly property string reviewToken: canCheckSpace && space.state === "available" && /^[a-f0-9]{64}$/.test(space.token || "") ? space.token : ""
    onCanCheckSpaceChanged: space = ({})
    function checkSpace() {
        if (!windowsColumn.setupCurrent || !canCheckSpace || setupActive || space.state === "checking") return
        if (space.state === "reset" && reviewSetupSpace) {
            space = {state: "resetting"}
            sheet.ask("windows-reset-failed", (out, code) => {
                if (sheet.page !== "windows") return
                space = code === 0 ? {} : {state: "reset"}
                if (code !== 0) return
                sheet.ask("windows-setup-status", (status, error) => {
                    if (sheet.page !== "windows" || error !== 0) return
                    sheet.windowsSetup = sheet.json(status, sheet.windowsSetup)
                    if (windowsColumn.noWindows) {
                        windowsColumn.recoveredSetup = true
                        Qt.callLater(windowsColumn.checkSpace)
                    }
                })
            })
            return
        }
        space = {state: "checking"}
        sheet.windowsSetupProblem = ""
        sheet.switchProblem = ""
        sheet.ask("windows-check-space", (out, code) => {
            if (!windowsColumn.canCheckSpace || sheet.page !== "windows") return
            const result = code === 0 ? sheet.json(out, {}) : {}
            space = result && result.state ? result : {state: "unknown"}
        })
    }
    readonly property string spaceDetail: {
        if (reviewToken)
            return i18n("Use %1 GiB for Windows and %2 GiB for setup on %3. Existing partitions stay intact. Back up your files first.", space.windowsGiB, space.setupGiB, space.drive)
        switch (space.state) {
        case "reset": return i18n("Allow Monet to clear the failed attempt and check the drive again. This keeps the Windows download and doesn’t change any partitions.")
        case "resetting": return i18n("Waiting for authorization…")
        case "checking": return i18n("Checking the drive without making changes…")
        case "short": return i18n("Only %1 GiB is unallocated at the end of the drive. Setup needs about 110 GiB there. Free space inside Monet doesn’t count. Back up before changing partitions.", space.availableGiB)
        case "existing": return i18n("A Windows or data partition may already exist. If Windows is installed, try finding its boot entry before installing another copy.")
        case "unsupported": return i18n("Monet couldn’t identify a suitable UEFI drive for automatic setup. Check your drives before continuing.")
        case "update": return i18n("Update Monet to use unallocated space on this drive. No changes were made.")
        case undefined: return i18n("Check whether this drive has room for Windows 11. The check won’t change your files or start a download.")
        default: return i18n("Monet couldn’t check the drive. Try again.")
        }
    }
    readonly property string setupIso: String(sheet.windowsIso) || (sheet.windowsSetup.iso || "")
    readonly property string capacityDetail: {
        if (!mediaLimit) return ""
        if (space.state && reviewSetupSpace) return spaceDetail
        if (setupIso) return i18n("Monet will check the selected ISO before making any changes.")
        const sizes = mediaLimit.required
            ? i18n("Setup needs %1 MiB. The setup area holds %2 MiB.", mediaLimit.required, mediaLimit.available)
            : i18n("The Windows image and drivers didn’t fit in the setup area.")
        return sizes + " " + (reviewSetupSpace
            ? i18n("Check the drive for a larger setup area. Your partitions stay intact.")
            : i18n("Choose a smaller Windows 11 ISO. Freeing space inside Monet won’t help."))
    }
    readonly property string isoName: decodeURIComponent(setupIso.split("/").pop())
    spacing: 20
    FileDialog {
        id: windowsIsoPicker
        title: i18n("Choose a Windows 11 ISO")
        nameFilters: [i18n("Disk images") + " (*.iso *.ISO)"]
        onAccepted: {
            sheet.windowsIso = selectedFile
            sheet.windowsSetupProblem = ""
        }
    }
    SettingsControls.PageTitle {
        tone: look
        entry: sheet.entry("windows")
        art: sheet.art
        text: i18n("Play on Windows")
        detail: windowsColumn.needsRepair || windowsColumn.reviewing ? i18n("Repair or reinstall Windows on this PC without a USB stick.")
            : sheet.pc.windows === "Ready" ? i18n("Games that need Windows, a restart away.")
            : i18n("Windows is optional. You can play compatible games directly in Monet.")
    }
    SettingsControls.Card {
        tone: look
        visible: sheet.windowsCheckFailed || (windowsColumn.setupCheckFailed
            && !sheet.windowsChecking && !sheet.windowsRetryPending)
        SettingsControls.SettingRow {
            tone: look
            divider: false
            wrapTitle: true
            title: i18n("Monet couldn’t check Windows. Try again.")
            SettingsControls.Pill {
                objectName: "retryWindowsCheck"
                tone: look
                enabledPill: !sheet.windowsChecking && !(windowsColumn.setupCheckFailed && sheet.windowsSetupLoading)
                text: !enabledPill ? i18n("Checking…") : i18n("Try again")
                onClicked: {
                    if (sheet.windowsCheckFailed) sheet.checkWindows(false)
                    if (windowsColumn.setupCheckFailed) sheet.refreshWindowsSetup()
                }
            }
        }
    }
    SettingsControls.Card {
        tone: look
        visible: !windowsColumn.reviewing && (!sheet.windowsCheckFailed || !!sheet.pc.windows || !!windowsColumn.setupState)
            && (!windowsColumn.setupCheckFailed || windowsColumn.setupActive || windowsColumn.reviewDrive)
        GridLayout {
            Layout.fillWidth: true
            Layout.margins: 18
            columns: width < 600 || (windowsColumn.reviewDrive && windowsColumn.needsSetup) ? 1 : 2
            columnSpacing: 18
            rowSpacing: 14
            RowLayout {
                Layout.fillWidth: true
                spacing: 18
                Kirigami.Icon {
                    Layout.preferredWidth: 56
                    Layout.preferredHeight: 56
                    source: "monet-windows"
                    visible: valid && windowsColumn.width >= 600 && !windowsColumn.setupActive
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    Text {
                        horizontalAlignment: Text.AlignLeft
                        Layout.fillWidth: true
                        text: sheet.switching ? i18n("Restarting in Windows…")
                            : sheet.switchProblem !== "" ? i18n("Couldn't open Windows")
                            : sheet.asking && sheet.asking.id ? i18n("Play %1?", sheet.asking.name)
                            : sheet.asking && sheet.asking.task === "launchers" ? i18n("Sign in to your game launchers?")
                            : sheet.asking && sheet.asking.task === "update" ? i18n("Update Windows games?")
                            : sheet.asking ? i18n("Restart in Windows?")
                            : windowsColumn.setupActive ? (sheet.windowsSetup.message || i18n("Getting Windows ready"))
                            : windowsColumn.checkingSetup ? i18n("Checking Windows…")
                            : windowsColumn.needsRepair ? i18n("Check Windows startup")
                            : windowsColumn.setupState === "pending" && windowsColumn.recoveryMode === "repair" ? i18n("Windows repair is ready")
                            : windowsColumn.setupState === "pending" ? i18n("Windows is ready to install")
                            : windowsColumn.setupState === "interrupted" ? i18n("Windows setup did not finish")
                            : windowsColumn.reviewDrive ? i18n("Check the space reserved for Windows")
                            : windowsColumn.setupState === "failed" ? i18n("Windows setup stopped")
                            : windowsColumn.mediaLimit ? (windowsColumn.reviewToken ? i18n("Space available for Windows") : i18n("Windows setup files didn’t fit"))
                            : windowsColumn.setupState === "no-space" ? i18n("Windows needs more disk space")
                            : windowsColumn.needsSetup && windowsColumn.setupIso !== "" ? i18n("Windows ISO ready to use")
                            : windowsColumn.setupState === "download-failed" ? (sheet.windowsSetup.mediaError
                                ? i18n("Windows couldn't read that ISO") : i18n("Windows download didn't finish"))
                            : windowsColumn.missingReservation ? i18n("Windows setup stopped")
                            : windowsColumn.setupState === "reserved" ? i18n("Space saved for Windows")
                            : windowsColumn.reviewToken ? i18n("Space available for Windows")
                            : windowsColumn.needsSetup ? i18n("Set up Windows")
                            : windowsColumn.canFindWindows ? i18n("Check for an existing Windows installation")
                            : (sheet.pc.notice || "") !== "" ? i18n("The last trip didn't reach Windows")
                            : windowsColumn.noWindows ? i18n("No Windows on this PC")
                            : sheet.pc.windows === "Ready" ? i18n("Windows is ready")
                            : (sheet.pc.windows || "") === "" ? i18n("Checking Windows…")
                            : i18n("Windows isn't ready")
                        color: look.ink
                        font.pixelSize: Math.max(17, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) + 1)
                        font.weight: Font.DemiBold
                        wrapMode: Text.Wrap
                    }
                    Text {
                        objectName: "windowsSetupDetail"
                        textFormat: Text.PlainText
                        horizontalAlignment: Text.AlignLeft
                        Layout.fillWidth: true
                        text: sheet.switching ? i18n("Your PC restarts in a moment.")
                            : sheet.switchProblem !== "" ? sheet.switchProblem
                            : windowsColumn.setupActive ? i18n("You can keep using Monet while Windows is prepared. Monet asks before restarting.")
                            : windowsColumn.checkingSetup ? ""
                            : windowsColumn.needsRepair ? i18n("Try repairing startup first. Your Windows files and apps stay in place.")
                            : !sheet.asking && windowsColumn.recoveryMode === "repaired" && sheet.pc.windows === "Ready" ? i18n("Windows startup has been repaired. Restart when you’re ready.")
                            : windowsColumn.setupState === "pending" && windowsColumn.recoveryMode === "repair" ? i18n("Save your work. Windows will rebuild its startup files and return to Monet.")
                            : windowsColumn.setupState === "pending" ? i18n("Restart to install Windows. Your PC may restart several times. Choose your local password when Windows opens, then return to Monet.")
                                + (typeof sheet.info.battery === "number" && !sheet.info.plugged ? " " + i18n("Plug in the charger first.") : "")
                            : windowsColumn.setupState === "interrupted" ? i18n("This PC returned to Monet before Windows setup finished. Try again to resume the prepared installation.")
                            : windowsColumn.reviewVolume ? i18n("“%1” (%2) may already contain files. Monet stopped before formatting it. Review the drive and back up anything you need. A different ISO won’t fix this.", windowsColumn.reviewVolume.name, sheet.bytes(windowsColumn.reviewVolume.size))
                            : windowsColumn.reviewDrive ? i18n("The space reserved for Windows may already contain files. Monet stopped before formatting it. Review the drive and back up anything you need. A different ISO won’t fix this.")
                            : windowsColumn.setupState === "failed" ? (sheet.windowsSetup.message
                                || i18n("Open Advanced options and choose Check Monet for details."))
                            : windowsColumn.mediaLimit ? windowsColumn.capacityDetail
                            : windowsColumn.setupState === "no-space" ? (sheet.windowsSetup.message || i18n("Check that your disk has room reserved for Windows and enough free space in Monet to download it."))
                            : windowsColumn.reviewToken ? windowsColumn.spaceDetail
                            : windowsColumn.needsSetup && windowsColumn.setupIso !== "" ? i18n("Monet will prepare Windows in the reserved space and ask before restarting.")
                            : windowsColumn.setupState === "download-failed" ? (sheet.windowsSetup.message
                                || i18n("Try the download again or choose a Windows 11 x64 ISO from any folder or connected drive."))
                            : windowsColumn.missingReservation ? i18n("Monet could not verify the space saved for Windows.")
                            : windowsColumn.setupState === "reserved" && sheet.windowsSetup.reservedMiB > 0
                                ? i18n("About %1 GiB for Windows and %2 GiB for setup files. Download Windows 11 from Microsoft or choose an ISO. Monet asks before restarting.", Math.floor(sheet.windowsSetup.reservedMiB / 1024), Math.floor((sheet.windowsSetup.setupMiB || 8192) / 1024))
                            : windowsColumn.needsSetup ? i18n("Download Windows 11 from Microsoft for games that need it. Monet asks before restarting.")
                            : sheet.asking && windowsColumn.canFindWindows ? i18n("Monet will look for Windows Boot Manager and restore its boot entry if needed. If found, this PC will restart in Windows. Save your work first.")
                            : windowsColumn.noWindows ? windowsColumn.spaceDetail
                            : windowsColumn.canFindWindows ? i18n("Windows was detected before, but its boot entry is missing.")
                            : !sheet.asking && (sheet.pc.notice || "") !== "" ? i18n(sheet.pc.notice)
                            : sheet.asking && sheet.asking.id ? i18n("Your PC restarts in Windows and opens the game. When you quit, you're back here. Save your work first.")
                            : sheet.asking && sheet.asking.task === "launchers" ? i18n("Your PC restarts in Windows with your game launchers ready. Sign in to each once, then choose Back to Monet. Save your work first.")
                            : sheet.asking && sheet.asking.task === "update" ? i18n("Your PC restarts in Windows, updates it and your games, and switches off when they're done, within an hour and a half. Save your work first.")
                                + (typeof sheet.info.battery === "number" && !sheet.info.plugged ? " " + i18n("Plug in the charger first.") : "")
                            : sheet.asking ? i18n("Your PC restarts in Windows. Open apps close, so save your work first.")
                            : sheet.pc.windows === "Ready" || (sheet.pc.windows || "") === "" ? i18n("Games that need Windows start there, and you come back here when you quit.")
                            : i18n("Windows status is %1. Open Advanced options to check Monet.", i18n(sheet.pc.windows))
                        color: look.dim
                        font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1)
                        wrapMode: Text.Wrap
                    }
                    Text {
                        visible: windowsColumn.needsSetup && !windowsColumn.setupActive && windowsColumn.setupState !== "interrupted"
                            && (!windowsColumn.mediaLimit || !!windowsColumn.reviewToken || !!sheet.windowsSetupProblem || !!windowsColumn.isoName)
                        Layout.fillWidth: true
                        text: sheet.windowsSetupProblem || (windowsColumn.isoName ? windowsColumn.isoName
                            : windowsColumn.reviewDrive ? i18n("If the drive check passes, setup will continue and may download Windows.")
                            : windowsColumn.reviewToken && (windowsColumn.mediaLimit || windowsColumn.recoveredSetup)
                                ? i18n("Monet checks the saved download first and reuses it if it matches.")
                            : i18n("About 7 GB to download. Keep 17 GiB free in Monet."))
                        textFormat: Text.PlainText
                        color: look.dim
                        font.pixelSize: 14
                        wrapMode: Text.Wrap
                    }
                    Text {
                        Layout.fillWidth: true
                        visible: sheet.asking !== null && !sheet.switching
                        text: i18n("Unsaved changes and private tabs aren't captured. Downloads stop during the restart; check Store's Downloads when you return.")
                        color: look.dim
                        font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1)
                        wrapMode: Text.Wrap
                    }
                }
            }
            RowLayout {
                visible: sheet.asking !== null || switchButton.available || windowsColumn.needsRepair
                    || ((windowsColumn.noWindows || windowsColumn.needsSetup || windowsColumn.reviewDrive) && !windowsColumn.setupActive)
                Layout.alignment: Qt.AlignRight
                spacing: 10
                SettingsControls.Pill {
                    objectName: "repairWindows"
                    tone: look
                    kind: "sun"
                    text: i18n("Repair Windows…")
                    visible: windowsColumn.needsRepair
                    onClicked: windowsColumn.reviewRecovery("repair")
                }
                SettingsControls.Pill {
                    objectName: "reviewWindowsDrive"
                    visible: windowsColumn.reviewDrive && !windowsColumn.needsRepair && !windowsColumn.setupActive && !sheet.asking && !sheet.switching
                    tone: look
                    kind: windowsColumn.partitionConflict ? "sun" : "plain"
                    text: i18n("Review drive")
                    onClicked: sheet.open("storage#disks")
                }
                SettingsControls.Pill {
                    id: checkButton
                    objectName: "checkWindowsSpace"
                    visible: windowsColumn.setupCurrent && windowsColumn.canCheckSpace && !windowsColumn.setupActive && !sheet.asking && !sheet.switching && !windowsColumn.needsRepair
                        && !(windowsColumn.mediaLimit && (windowsColumn.reviewToken || windowsColumn.setupIso))
                    tone: look
                    kind: windowsColumn.space.state ? "plain" : "sun"
                    enabledPill: !["checking", "resetting"].includes(windowsColumn.space.state)
                    text: !windowsColumn.space.state ? (windowsColumn.reviewSetupSpace ? i18n("Check space") : i18n("Install Windows…"))
                        : windowsColumn.space.state === "reset" ? i18n("Reset failed setup")
                        : windowsColumn.space.state === "resetting" ? i18n("Waiting…")
                        : windowsColumn.space.state === "checking" ? i18n("Checking…") : i18n("Check again")
                    onClicked: windowsColumn.checkSpace()
                }
                SettingsControls.Pill {
                    objectName: "startWindowsSetup"
                    tone: look
                    kind: "sun"
                    visible: windowsColumn.needsSetup && !windowsColumn.setupActive && (windowsColumn.setupState === "interrupted" || windowsColumn.setupIso === "")
                        && (!windowsColumn.mediaLimit || !!windowsColumn.reviewToken)
                    enabledPill: !windowsColumn.setupActive
                    text: windowsColumn.setupState === "interrupted" ? i18n("Try setup again")
                        : windowsColumn.reviewDrive ? i18n("Check and continue")
                        : windowsColumn.reviewToken && (windowsColumn.mediaLimit || windowsColumn.recoveredSetup) ? i18n("Continue setup")
                        : windowsColumn.setupState === "download-failed" ? i18n("Retry download")
                        : i18n("Download Windows 11")
                    onClicked: sheet.startWindowsSetup("", ["interrupted", "download-failed"].includes(windowsColumn.setupState), windowsColumn.reviewToken)
                }
                SettingsControls.Pill {
                    objectName: "prepareWindowsIso"
                    visible: windowsColumn.needsSetup && !windowsColumn.setupActive
                        && windowsColumn.setupState !== "interrupted" && windowsColumn.setupIso !== ""
                    tone: look
                    kind: "sun"
                    text: i18n("Set up Windows…")
                    onClicked: sheet.startWindowsSetup(windowsColumn.setupIso, false, windowsColumn.reviewToken)
                }
                SettingsControls.Pill {
                    tone: look
                    visible: sheet.asking !== null
                    text: i18n("Cancel")
                    onClicked: sheet.asking = null
                }
                SettingsControls.Pill {
                    tone: look
                    kind: "sun"
                    id: switchButton
                    objectName: "windowsSwitch"
                    visible: available
                    readonly property bool available: !windowsColumn.needsRepair && (sheet.pc.windows === "Ready" || (windowsColumn.setupCurrent && (windowsColumn.setupState === "pending" || windowsColumn.canFindWindows)))
                        && !sheet.switching && !windowsColumn.setupActive && !windowsColumn.needsSetup
                    text: windowsColumn.canFindWindows ? (sheet.asking ? i18n("Find & restart") : i18n("Find Windows…"))
                        : sheet.asking && sheet.asking.id ? i18n("Restart & Play")
                        : sheet.asking ? i18n("Restart")
                        : windowsColumn.setupState === "pending" && windowsColumn.recoveryMode === "repair" ? i18n("Restart and repair")
                        : windowsColumn.setupState === "pending" ? i18n("Restart and install")
                        : i18n("Restart in Windows")
                    onClicked: {
                        if (windowsColumn.setupState === "pending" && !sheet.asking) {
                            sheet.ask("restart")
                        } else if (sheet.asking) {
                            sheet.restart()
                        } else {
                            sheet.switchProblem = ""
                            sheet.asking = ({})
                        }
                    }
                }
            }
        }
        Text {
            visible: windowsColumn.setupActive && windowsColumn.setupPercent > 0
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            Layout.bottomMargin: 8
            color: look.ink
            text: i18n("Setup progress: %1%", windowsColumn.setupPercent)
        }
        T.ProgressBar {
            id: preparation
            objectName: "windowsPreparation"
            visible: windowsColumn.setupActive
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            Layout.bottomMargin: 18
            implicitHeight: 6
            Accessible.name: i18n("Windows setup")
            to: 100
            value: windowsColumn.setupPercent
            indeterminate: value === 0
            background: Rectangle { radius: 3; color: look.wash2 }
            contentItem: Item {
                Rectangle {
                    visible: !preparation.indeterminate
                    anchors.left: parent.left
                    width: parent.width * preparation.position
                    height: parent.height
                    radius: 3
                    color: look.lily
                }
                SettingsControls.Busy {
                    anchors.fill: parent
                    tone: look
                    visible: preparation.indeterminate
                    active: look.speed > 0
                }
            }
        }
    }
    SettingsControls.Card {
        tone: look
        visible: windowsColumn.canRecover && !windowsColumn.reviewing
        SettingsControls.SettingRow {
            tone: look
            visible: !windowsColumn.needsRepair
            title: i18n("Windows startup")
            detail: i18n("Fix startup problems and keep your Windows apps and files.")
            SettingsControls.Pill {
                tone: look
                objectName: "repairWindowsReady"
                text: i18n("Repair Windows…")
                onClicked: windowsColumn.reviewRecovery("repair")
            }
        }
        SettingsControls.SettingRow {
            tone: look
            divider: false
            title: i18n("Start over")
            detail: i18n("Reinstalling erases your Windows files and apps. You can review the drive first.")
            SettingsControls.Pill {
                tone: look
                objectName: "reinstallWindows"
                text: i18n("Reinstall Windows…")
                onClicked: windowsColumn.reviewRecovery("reinstall")
            }
        }
    }
    SettingsControls.Card {
        tone: look
        visible: windowsColumn.reviewing && windowsColumn.canRecover
        SettingsControls.SettingRow {
            objectName: "windowsRecoverySummary"
            tone: look
            wrapTitle: true
            title: windowsColumn.replacing ? i18n("Reinstall Windows 11?") : i18n("Repair Windows startup?")
            detail: windowsColumn.recoveryDetail
            divider: false
        }
        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            visible: windowsColumn.recovery.state === "available"
            text: windowsColumn.replacing
                ? i18n("Keep this PC plugged in with 20 GiB free in Monet. The download is checked before Windows is erased.")
                : i18n("If boot files are missing, Monet downloads repair files from Microsoft. No USB stick is needed.")
            color: look.dim
            wrapMode: Text.Wrap
        }
        QQC2.CheckBox {
            id: eraseConsent
            objectName: "windowsEraseConsent"
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.fillWidth: true
            visible: windowsColumn.replacing && windowsColumn.recovery.state === "available"
            text: i18n("I understand that all my Windows files will be erased.")
            contentItem: Text {
                leftPadding: eraseConsent.mirrored ? 0 : eraseConsent.indicator.width + eraseConsent.spacing
                rightPadding: eraseConsent.mirrored ? eraseConsent.indicator.width + eraseConsent.spacing : 0
                verticalAlignment: Text.AlignVCenter
                text: eraseConsent.text
                color: look.ink
                wrapMode: Text.Wrap
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            spacing: 10
            Item { Layout.fillWidth: true }
            SettingsControls.Pill {
                tone: look
                objectName: "cancelWindowsRecovery"
                text: i18n("Cancel")
                onClicked: windowsColumn.closeRecovery()
            }
            SettingsControls.Pill {
                tone: look
                objectName: "confirmWindowsRecovery"
                visible: windowsColumn.recovery.state === "available"
                enabledPill: !windowsColumn.replacing || eraseConsent.checked
                kind: windowsColumn.replacing ? "sun" : "lily"
                text: windowsColumn.replacing ? i18n("Erase and reinstall") : i18n("Repair startup")
                onClicked: windowsColumn.confirmRecovery()
            }
            SettingsControls.Pill {
                tone: look
                objectName: "legacyWindowsRecovery"
                visible: windowsColumn.recovery.state === "update"
                text: windowsColumn.replacing || !windowsColumn.canFindWindows ? i18n("Updates") : i18n("Find Windows…")
                onClicked: {
                    if (windowsColumn.replacing || !windowsColumn.canFindWindows) sheet.open("updates")
                    else {
                        windowsColumn.closeRecovery()
                        sheet.asking = ({})
                    }
                }
            }
        }
    }
    SettingsControls.Card {
        tone: look
        visible: windowsColumn.canRecover && !windowsColumn.reviewing && (!!sheet.windowsSetupProblem || windowsColumn.recoveryMode.endsWith("-failed"))
        SettingsControls.SettingRow {
            tone: look
            wrapTitle: true
            divider: false
            title: i18n("Windows recovery stopped")
            detail: sheet.windowsSetupProblem || sheet.windowsSetup.message || i18n("Check the drive before trying again.")
        }
    }
    SettingsControls.Card {
        tone: look
        visible: !windowsColumn.reviewing && windowsColumn.canCheckSpace && ["existing", "short", "unsupported", "update"].includes(windowsColumn.space.state)
        SettingsControls.SettingRow {
            tone: look
            id: spaceOptions
            readonly property bool needsUpdate: windowsColumn.space.state === "update"
            title: needsUpdate ? i18n("Monet updates") : i18n("Other installation options")
            detail: needsUpdate ? "" : i18n("You can also install Windows separately on another drive. Monet checks for Windows at startup.")
            SettingsControls.Pill {
                tone: look
                objectName: "windowsSpaceNext"
                text: spaceOptions.needsUpdate ? i18n("Updates") : i18n("View drives")
                onClicked: sheet.open(spaceOptions.needsUpdate ? "updates" : "storage#disks")
            }
        }
        SettingsControls.SettingRow {
            tone: look
            title: i18n("Windows 11 installation media")
            SettingsControls.Pill {
                tone: look
                text: i18n("Open Microsoft’s download page")
                onClicked: sheet.ask("windows-setup-download-page")
            }
        }
    }
    SettingsControls.Card {
        tone: look
        visible: !windowsColumn.reviewing && windowsColumn.needsSetup && !windowsColumn.setupActive
        SettingsControls.SettingRow {
            tone: look
            visible: !windowsColumn.setupActive && windowsColumn.setupState !== "interrupted"
            title: i18n("Local Windows account")
            detail: i18n("When Windows opens, choose a password for your new local administrator account. Your Monet password stays separate. Windows needs a license and may still ask for a Microsoft account.")
        }
        SettingsControls.SettingRow {
            visible: !windowsColumn.setupActive && windowsColumn.setupState !== "interrupted"
            tone: look
            title: i18n("Windows 11 ISO")
            detail: windowsColumn.isoName
            SettingsControls.Pill {
                objectName: "chooseWindowsIso"
                tone: look
                kind: windowsColumn.setupState === "download-failed" && windowsColumn.isoName === "" ? "sun" : "plain"
                text: windowsColumn.isoName === "" ? i18n("Choose ISO…") : i18n("Change ISO…")
                onClicked: windowsIsoPicker.open()
            }
        }
        SettingsControls.SettingRow {
            visible: !windowsColumn.setupActive && windowsColumn.setupState !== "interrupted" && windowsColumn.setupIso === ""
            tone: look
            divider: false
            title: i18n("Need an ISO?")
            SettingsControls.Pill {
                objectName: "windowsIsoPage"
                tone: look
                text: i18n("Open Microsoft’s download page")
                onClicked: sheet.ask("windows-setup-download-page", (out, code) => {
                    if (code !== 0) sheet.windowsSetupProblem = i18n("Monet couldn't open Microsoft’s download page.")
                })
            }
        }
    }
    Shared.LibraryStatus {
        id: gameStatus
        objectName: "windowsLibraryStatus"
        Layout.fillWidth: true
        // ColumnLayout owns the row height here, including when Retry appears.
        height: undefined
        tone: look
        visible: windowsColumn.showGames && !sheet.windowsCheckFailed && (!loaded || failed)
        busy: sheet.windowsGamesLoading || (!loaded && !failed)
        loaded: sheet.windowsGamesLoaded
        failed: sheet.windowsGamesFailed
        onRetry: sheet.loadWindowsGames()
        onRecovered: sheet.focusControl("windowsSwitch")
        Connections {
            target: sheet
            function onWindowsGamesRead(ok) { gameStatus.finish(ok) }
        }
    }
    GridLayout {
        Layout.fillWidth: true
        visible: sheet.games.length > 0 && windowsColumn.showGames
        columns: 4
        columnSpacing: 12
        rowSpacing: 12
        Repeater {
            model: sheet.games
            SettingsControls.Cover {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.preferredHeight: implicitHeight
                name: modelData.name
                artwork: modelData.art
                glaze: sheet.glaze(modelData.name)
                // Plays in Monet too: no restart needed.
                here: modelData.here === true
                onPicked: {
                    sheet.switchProblem = ""
                    sheet.asking = modelData
                }
            }
        }
    }
    Text {
        horizontalAlignment: Text.AlignLeft
        Layout.fillWidth: true
        objectName: "windowsGamesEmpty"
        visible: sheet.windowsGamesLoaded && !sheet.windowsGamesFailed && sheet.games.length === 0 && windowsColumn.showGames
        text: i18n("Your Windows games show up here once Windows has started with Monet Bridge.")
        color: look.dim
        font.pixelSize: Math.max(16, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) + 0)
        wrapMode: Text.Wrap
    }
    // Trips that make the next ones smoother: signed in everywhere, everything up to date.
    SettingsControls.Card {
        tone: look
        visible: windowsColumn.showGames
        SettingsControls.SettingRow {
            tone: look
            title: i18n("Install each game once")
            detail: i18n("After Windows starts with Monet Bridge, add Windows games to Steam here. Choose it when installing or move a download there from Steam’s Installed Files.")
            SettingsControls.Pill {
                tone: look
                objectName: "windowsSharedGames"
                text: i18n("Windows games")
                onClicked: sheet.open("games#shared")
            }
        }
        SettingsControls.SettingRow {
            tone: look
            title: i18n("Game launchers")
            detail: i18n("Sign in once to Steam, Riot, Battle.net and the rest in Windows, and the games you play from here start without asking. If you use Discord here, it comes along, so a call carries on in Windows.")
            SettingsControls.Pill {
                tone: look
                text: i18n("Sign in…")
                enabledPill: !sheet.switching
                onClicked: {
                    sheet.switchProblem = ""
                    sheet.asking = { task: "launchers" }
                }
            }
        }
        SettingsControls.SettingRow {
            tone: look
            divider: false
            title: i18n("Update Windows games")
            detail: (sheet.gamesUpdated > 0
                     ? i18n("Last done %1.", Qt.formatDate(new Date(sheet.gamesUpdated * 1000), Locale.ShortFormat)) + " " : "")
                + i18n("Windows updates itself and your games, then switches the PC off. Good before you go to bed.")
            SettingsControls.Pill {
                tone: look
                text: i18n("Update & switch off")
                enabledPill: !sheet.switching
                onClicked: {
                    sheet.switchProblem = ""
                    sheet.asking = { task: "update" }
                }
            }
        }
    }
    Loader {
        Layout.fillWidth: true
        visible: windowsColumn.showGames || (sheet.returnInfo.available === true && !windowsColumn.reviewing && !windowsColumn.recoveryPending)
        sourceComponent: returnSummary
    }
    SettingsControls.Card {
        tone: look
        visible: !windowsColumn.setupActive && !windowsColumn.reviewing && !sheet.asking && !sheet.switching
        SettingsControls.SettingRow {
            tone: look
            divider: false
            title: i18n("Advanced options")
            detail: i18n("Optional installation media and diagnostics")
            SettingsControls.Pill {
                tone: look
                objectName: "windowsAdvanced"
                text: windowsColumn.advancedOpen ? i18n("Hide options") : i18n("Show options")
                onClicked: windowsColumn.advancedOpen = !windowsColumn.advancedOpen
            }
        }
    }
    SettingsControls.Card {
        id: usb
        tone: look
        visible: windowsColumn.advancedOpen && !windowsColumn.reviewing && !windowsColumn.setupActive && !sheet.asking && !sheet.switching
        property var info: ({})
        property bool busy: false
        property bool failed: false
        property int missed: 0
        // A restart confirmation briefly hides the row. Cancelling it
        // should only restore focus, without repeating the inventory.
        readonly property bool observing: sheet.pollingActive && sheet.page === "windows" && windowsColumn.advancedOpen && !windowsColumn.setupActive
        readonly property bool ready: info.state === "ready"
        readonly property bool working: info.state === "working"
        function refresh(full = false) {
            if (busy) return
            busy = true
            const progressOnly = working && !full
            sheet.ask(progressOnly ? "windows-usb-progress" : "windows-usb-status", (out, code) => {
                if (!usb) return
                const next = code === 0 ? sheet.json(out, {}) : {}
                if (progressOnly && next.state === "idle") {
                    // Confirm the file and receipt before enabling the writer.
                    usb.busy = false
                    usb.refresh(true)
                    return
                }
                if (next.state === "working" || (!progressOnly && ["new", "ready", "exists",
                        "no-space", "download-failed", "too-large", "failed", "interrupted"].includes(next.state))) {
                    if (next.state === "working" && next.percent === undefined && usb.working)
                        next.percent = usb.info.percent
                    if (next.state !== usb.info.state) usb.failed = false
                    usb.info = next
                    usb.missed = 0
                } else {
                    usb.missed++
                }
                usb.busy = false
            })
        }
        onObservingChanged: if (observing) refresh(true)
        Timer {
            interval: usb.missed ? 1000 : usb.working ? 3000 : 15000
            running: usb.observing && usb.visible && !usb.busy && (usb.missed === 1 ||
                     (usb.missed === 0 && (usb.working || usb.info.state === "exists")))
            onTriggered: usb.refresh()
        }
        SettingsControls.SettingRow {
            objectName: "search-windows-usb"
            tone: look
            divider: false
            title: i18n("Windows 11 USB installer")
            detail: {
                if (usb.missed > 1) return i18n("Couldn’t check the USB image. Check again to see the latest progress.")
                if (!usb.info.state) return i18n("Checking…")
                if (usb.failed) return i18n("Couldn’t open the USB tool. Check your downloads and try again.")
                switch (usb.info.state) {
                case "working": return usb.info.retryPercent !== undefined
                    ? i18n("Download paused at %1%. Retrying automatically…", usb.info.retryPercent)
                    : i18n("Preparing the USB image in Downloads · %1%", usb.info.percent || 0)
                case "ready": return i18n("%1 is ready in Downloads. Choose a blank USB stick of 16 GB or more in Disks. Restoring the image erases the selected drive.", usb.info.edition)
                case "exists": return i18n("Move or rename %1 before creating another image.", usb.info.file)
                case "no-space":
                    if (!usb.info.missingMB) return i18n("Check free space in Monet and Downloads, then try again.")
                    return usb.info.location === "downloads"
                        ? i18n("Free at least %1 MB on the drive containing Downloads, then try again.", usb.info.missingMB)
                        : i18n("Free at least %1 MB in Monet, then try again.", usb.info.missingMB)
                case "interrupted": return i18n("USB image creation was interrupted. Try again to reuse any verified download.")
                case "download-failed": return i18n("The Windows download could not be verified. Try again.")
                case "too-large": return i18n("This edition is too large for the USB image.")
                case "failed": return i18n("Couldn’t prepare the Windows USB image. Check your free space and try again.")
                default: return i18n("Create an installer in Downloads using Microsoft’s Windows files. Allow 28 GiB of free space. You’ll choose a USB stick separately.")
                }
            }
            SettingsControls.Pill {
                objectName: "windowsUsb"
                tone: look
                enabledPill: !usb.busy && (usb.missed > 1 || (usb.missed === 0 && !!usb.info.state
                             && !usb.working && !["exists", "too-large"].includes(usb.info.state)))
                text: usb.missed > 1 ? i18n("Check again") : !usb.info.state ? i18n("Checking…")
                    : usb.ready ? i18n("Open USB writer…") : usb.working ? i18n("Preparing…")
                    : ["interrupted", "no-space", "download-failed", "failed"].includes(usb.info.state)
                        ? i18n("Try again") : i18n("Create USB image")
                onClicked: {
                    if (!enabledPill) return
                    if (usb.missed) {
                        usb.missed = 0
                        usb.refresh(true)
                        return
                    }
                    usb.busy = true
                    sheet.ask(usb.ready ? "windows-usb-open" : "windows-usb-start", (out, code) => {
                        if (!usb) return
                        usb.busy = false
                        usb.failed = code !== 0
                        usb.refresh(true)
                    })
                }
            }
        }
    }
    SettingsControls.Card {
        tone: look
        visible: windowsColumn.advancedOpen && !windowsColumn.reviewing && !sheet.asking && !sheet.switching
            && !windowsColumn.setupActive && (!["pending", "reserved", "waiting"].includes(windowsColumn.setupState)
            || windowsColumn.missingReservation)
        SettingsControls.SettingRow {
            tone: look
            divider: false
            title: i18n("Check Monet")
            detail: i18n("See that Windows, Secure Boot and switching are all set up")
            SettingsControls.Pill {
                tone: look
                text: sheet.checkingDoctor ? i18n("Checking…") : i18n("Check")
                enabledPill: !sheet.checkingDoctor
                onClicked: sheet.checkMonet()
            }
        }
        Text {
            horizontalAlignment: Text.AlignLeft
            Layout.fillWidth: true
            Layout.leftMargin: 18
            Layout.rightMargin: 18
            Layout.bottomMargin: 16
            visible: sheet.doctorReport !== ""
            textFormat: Text.StyledText
            text: sheet.report(sheet.doctorReport)
            color: look.ink
            font.pixelSize: Math.max(15, Math.round(Kirigami.Theme.defaultFont.pointSize * 4 / 3) - 1)
            lineHeight: 1.35
            wrapMode: Text.Wrap
        }
    }
    // Ready when you come back: off until it's chosen, as it signs in without asking first.
    SettingsControls.Card {
        tone: look
        visible: windowsColumn.showGames
        SettingsControls.SettingRow {
            checkable: true
            checked: sheet.ready.on === true
            tone: look
            divider: false
            tappable: true
            title: i18n("Ready when you come back")
            detail: i18n("After Windows, Monet starts your desktop behind the lock screen, so it's there as soon as you type your password.")
            onTapped: {
                const on = sheet.ready.on !== true
                sheet.ready = sheet.changed(sheet.ready, ["on"], on)
                sheet.ask(on ? "ready-on" : "ready-off", out => sheet.ready = sheet.json(out, sheet.ready))
            }
            SettingsControls.Switch {
                tone: look
                active: sheet.ready.on === true
            }
        }
        // The apps that were open before the trip start again (monet-quick remembers them),
        // as after a restart: the same switch as Power & Sleep's.
        SettingsControls.SettingRow {
            tone: look
            tappable: true
            checkable: true
            checked: sheet.ready.apps !== false
            title: i18n("Reopen your work")
            detail: i18n("After Windows or a restart, your apps come back where they were, with saved documents and Files tabs. Zen follows its tab-restore preference. Unsaved changes and private tabs aren't kept.")
            onTapped: sheet.setReopenWork(sheet.ready.apps === false)
            SettingsControls.Switch {
                tone: look
                active: sheet.ready.apps !== false
            }
        }
    }
}
