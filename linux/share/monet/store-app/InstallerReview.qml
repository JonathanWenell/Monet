import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import "../games"

QQC2.Popup {
    id: popup
    objectName: "installerReview"
    required property var tone
    property var request: ({})
    signal showApp(string appId)
    signal searchFor(string name)

    function review(value) {
        const info = shop.reviewInstaller(value)
        if (info.kind === "catalog") {
            close()
            showApp(info.id)
            return
        }
        request = info
        open()
        cancel.forceActiveFocus()
    }

    function explain(id) {
        request = { kind: id ? "unavailable" : "invalid", id: id }
        open()
        cancel.forceActiveFocus()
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
            Layout.fillWidth: true
            textFormat: Text.PlainText
            text: {
                switch (popup.request.kind) {
                case "windows":
                    if (popup.request.offer) return i18n("The Store has %1 for Monet. You can install it without running this Windows file. Only open the file if you trust its source.", popup.request.title)
                    if (popup.request.fusion) return i18n("Fusion is designed for Windows. Running it on Monet is experimental. Only open this installer if you got it from Autodesk.")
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
            text: popup.request.source || ""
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
                objectName: "installerAlternative"
                tone: popup.tone
                kind: "lily"
                visible: !!popup.request.offer || !!popup.request.fusion
                text: popup.request.fusion ? i18n("Fusion options") : i18n("View in Store")
                onClicked: {
                    popup.close()
                    if (popup.request.fusion) popup.searchFor("Autodesk Fusion")
                    else popup.showApp(popup.request.offer)
                }
            }
            Pill {
                objectName: "installerContinue"
                tone: popup.tone
                kind: popup.request.offer || popup.request.fusion ? "plain" : "lily"
                visible: ["windows", "external", "bundle", "unavailable"].includes(popup.request.kind)
                text: popup.request.kind === "windows" ? i18n("Open Windows program")
                    : popup.request.kind === "unavailable" ? i18n("Find an app") : i18n("Review in Bazaar")
                onClicked: {
                    if (popup.request.kind === "unavailable") {
                        popup.close()
                        popup.searchFor(popup.request.id)
                    } else if (shop.continueInstaller()) {
                        popup.close()
                    } else {
                        popup.request = { kind: "failed" }
                        cancel.forceActiveFocus()
                    }
                }
            }
        }
    }
}
