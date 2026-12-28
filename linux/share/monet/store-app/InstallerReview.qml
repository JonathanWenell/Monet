import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import "../games"

QQC2.Popup {
    id: popup
    objectName: "installerReview"
    required property var tone
    property var request: ({})
    property string selectedFile: ""
    property string windowsState: ""
    property bool standalone: false
    readonly property bool windows: request.kind === "windows"
    readonly property bool settingsOnly: !!request.games || !!request.usb
    readonly property bool alternative: !!request.offer || !!request.fusion || settingsOnly
        || (standalone && !!request.suggest)
    signal showApp(string appId)
    signal searchFor(string name)

    property bool reading: false
    property bool submitting: false
    property bool startOptions: false
    signal presented()

    function review(value, options = false) {
        if (reading || submitting) return
        selectedFile = value
        windowsState = ""
        reading = true
        startOptions = options
        request = {kind: "reading"}
        // Let normal downloads open at their final size. A slow drive
        // still gets a responsive dialog with a Close button.
        waiting.restart()
        shop.prepareInstaller(value)
    }
    Timer {
        id: waiting
        interval: 150
        onTriggered: if (popup.reading) popup.present()
    }
    function present() {
        open()
        cancel.forceActiveFocus()
        presented()
    }
    function received(info) {
        if (!reading) return
        waiting.stop()
        if (info.kind === "catalog") {
            reading = false
            selectedFile = ""
            shop.discardInstaller()
            close()
            showApp(info.id)
            return
        }
        request = info
        present()
        reading = false
        if (startOptions) checkWindows()
    }

    function explain(id) {
        selectedFile = ""
        windowsState = ""
        request = { kind: id ? "unavailable" : "invalid", id: id }
        open()
        cancel.forceActiveFocus()
    }

    function settle() {
        contentItem.ensurePolished()
        for (const item of contentItem.children) {
            if (item.forceLayout) item.forceLayout()
        }
        contentItem.ensurePolished()
    }

    function proceed(action) {
        if (reading || submitting || !visible) return
        submitting = true
        cancel.forceActiveFocus()
        shop.submitInstaller(action)
    }

    function submitted(status) {
        if (!submitting) return
        submitting = false
        if (status === "started") {
            close()
        } else {
            windowsState = ""
            request = { kind: status, name: request.name, folder: request.folder }
            cancel.forceActiveFocus()
        }
    }

    function checkWindows() {
        if (reading || submitting || !windows || settingsOnly || windowsState === "checking") return
        windowsState = "checking"
        cancel.forceActiveFocus()
        shop.checkWindows()
    }

    Connections {
        target: shop
        function onInstallerReady(info) { popup.received(info) }
        function onInstallerFinished(status) { popup.submitted(status) }
        function onWindowsChecked(state) {
            if (popup.windowsState === "checking") popup.windowsState = state
        }
    }
    onAboutToHide: {
        waiting.stop()
        reading = false
        submitting = false
        windowsState = ""
        selectedFile = ""
        shop.discardInstaller()
    }

    width: Math.min(484, parent.width - 32)
    anchors.centerIn: parent
    padding: 22
    modal: true
    focus: true
    closePolicy: QQC2.Popup.CloseOnEscape
    background: Rectangle {
        color: popup.tone.paper
        radius: 18
        border.color: popup.tone.line
    }
    contentItem: ColumnLayout {
        spacing: 14
        Text {
            objectName: "installerName"
            Layout.fillWidth: true
            textFormat: Text.PlainText
            text: popup.request.name || popup.request.id || i18n("Open installer")
            font.pixelSize: 20
            font.weight: Font.DemiBold
            color: popup.tone.ink
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideMiddle
        }
        Text {
            objectName: "installerDetail"
            Layout.fillWidth: true
            textFormat: Text.PlainText
            text: {
                if (popup.reading || popup.submitting) return i18n("Checking…")
                switch (popup.windowsState) {
                case "checking": return i18n("Checking Windows…")
                case "no-windows": return i18n("Windows isn’t set up on this PC.")
                case "closed": return i18n("Windows can't get it this time, because its drive isn't open to Monet. After your next trip to Windows, it can.")
                case "full": return i18n("There isn't room for it on Windows' drive.")
                case "not-yours": return i18n("Only the person who set up this PC can send programs to Windows.")
                case "changed": return i18n("The download changed. Review it again before opening it.")
                case "failed": return i18n("Monet couldn’t check Windows. Try again.")
                case "ok": return i18n("Save your work first. Monet will share this file with Windows, restart the PC and open the file there. Only open files you trust.")
                }
                switch (popup.request.kind) {
                case "timeout": return i18n("The folder is taking too long to respond. Reconnect its drive or network, then try again.")
                case "changed": return i18n("The download changed. Review it again before opening it.")
                case "windows":
                    if (popup.request.usb) return i18n("Create a Windows 11 USB installer directly in Monet Settings. This opens Settings without running the downloaded program.")
                    if (popup.request.games) return i18n("Use Epic’s Linux launcher for Fortnite or Steam’s anti-cheat runtimes for supported games. Game setup opens Settings and leaves this download untouched.")
                    if (popup.request.offer) return i18n("The Store has %1 for Monet. You can install it without running this Windows file. Only open the file if you trust its source.", popup.request.title)
                    if (popup.request.fusion) return i18n("Fusion is designed for Windows. Running it on Monet is experimental. Only open this installer if you got it from Autodesk.")
                    if (popup.alternative) return i18n("Look for the Monet version in the Store or run this Windows file with Proton. Only run files you trust.")
                    if (popup.request.here) return i18n("Monet opens Windows programs with Proton. Only run programs you trust. They can change your files.")
                    return i18n("This Windows program may make changes to your files. Only open it if you trust the publisher.")
                case "external": return i18n("This app comes from outside Flathub. Review the source and permissions in Bazaar before installing.")
                case "bundle": return i18n("This file contains an app. Review it in Bazaar and install only if you trust the source.")
                case "unavailable": return i18n("This version is missing from the Store catalog. Search for another version or check the publisher’s website.")
                case "failed": return i18n("The installer could not open. Check that the download is complete and try again.")
                default: return i18n("The Store could not read this installer. Choose a Flatpak app, a Flatpak reference or a Windows installer.")
                }
            }
            font.pixelSize: 15
            color: popup.tone.ink
            wrapMode: Text.Wrap
        }
        Text {
            Layout.fillWidth: true
            visible: text !== ""
            textFormat: Text.PlainText
            text: popup.request.folder || popup.request.source || ""
            font.pixelSize: 14
            color: popup.tone.dim
            wrapMode: Text.WrapAnywhere
            maximumLineCount: 3
            elide: Text.ElideRight
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Pill {
                id: cancel
                objectName: "installerCancel"
                tone: popup.tone
                text: i18n("Close")
                onClicked: popup.close()
            }
            Pill {
                objectName: "installerBack"
                enabled: !popup.submitting
                tone: popup.tone
                visible: popup.windowsState !== "" && popup.windowsState !== "changed"
                text: i18n("Back")
                onClicked: {
                    if (!visible) return
                    shop.cancelWindowsCheck()
                    popup.windowsState = ""
                    cancel.forceActiveFocus()
                }
            }
            Pill {
                objectName: "installerRetry"
                enabled: !popup.submitting
                tone: popup.tone
                visible: !!popup.selectedFile && (["changed", "failed"].includes(popup.windowsState)
                    || ["failed", "invalid", "changed", "timeout"].includes(popup.request.kind))
                text: popup.windowsState === "failed" ? i18n("Check again") : i18n("Review again")
                onClicked: {
                    if (!visible) return
                    if (popup.windowsState === "failed") popup.checkWindows()
                    else popup.review(popup.selectedFile)
                }
            }
            Pill {
                objectName: "installerSettings"
                enabled: !popup.submitting
                tone: popup.tone
                visible: ["no-windows", "closed", "full"].includes(popup.windowsState)
                text: i18n("Windows settings")
                onClicked: if (visible) popup.proceed("settings")
            }
            Pill {
                objectName: "installerWindows"
                enabled: !popup.submitting
                tone: popup.tone
                visible: popup.windowsState === "ok"
                text: i18n("Restart in Windows")
                onClicked: if (visible) popup.proceed("windows")
            }
            Pill {
                objectName: "installerAlternative"
                enabled: !popup.submitting
                tone: popup.tone
                kind: "lily"
                visible: popup.alternative && !popup.windowsState
                text: popup.request.usb ? i18n("Windows USB setup") : popup.request.games ? i18n("Game setup") : popup.request.fusion ? i18n("Fusion options") : i18n("View in Store")
                onClicked: {
                    if (popup.standalone || popup.settingsOnly) {
                        popup.proceed("alternative")
                        return
                    }
                    popup.close()
                    if (popup.request.fusion) popup.searchFor("Autodesk Fusion")
                    else popup.showApp(popup.request.offer)
                }
            }
            Pill {
                objectName: "installerOptions"
                enabled: !popup.submitting
                tone: popup.tone
                visible: popup.windows && !popup.settingsOnly && !popup.windowsState && !!popup.request.here
                text: i18n("More options…")
                onClicked: if (visible) popup.checkWindows()
            }
            Pill {
                objectName: "installerContinue"
                enabled: !popup.submitting
                tone: popup.tone
                kind: popup.alternative ? "plain" : "lily"
                visible: !popup.windowsState && !popup.settingsOnly
                         && ["windows", "external", "bundle", "unavailable"].includes(popup.request.kind)
                text: popup.windows ? (popup.request.here ? i18n("Run in Monet") : i18n("Open Windows program"))
                    : popup.request.kind === "unavailable" ? i18n("Find an app") : i18n("Review in Bazaar")
                onClicked: {
                    if (!visible) return
                    if (popup.windows && !popup.request.here) {
                        popup.checkWindows()
                    } else if (popup.request.kind === "unavailable") {
                        popup.close()
                        popup.searchFor(popup.request.id)
                    } else {
                        popup.proceed(popup.windows && popup.request.here ? "monet" : "options")
                    }
                }
            }
        }
    }
}
