import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import "../games"

QQC2.Popup {
    id: popup
    objectName: "fusionSetup"
    required property var tone
    property string reviewed: ""
    property string status: ""
    signal refresh()

    function review(fingerprint) {
        reviewed = fingerprint
        status = ""
        browser.checked = false
        open()
        cancel.forceActiveFocus()
    }

    Connections {
        target: shop
        function onFusionFinished(result) {
            popup.status = result
            popup.refresh()
            cancel.forceActiveFocus()
        }
    }

    width: Math.min(484, parent.width - 32)
    anchors.centerIn: parent
    padding: 22
    modal: true
    focus: true
    closePolicy: status === "working" ? QQC2.Popup.NoAutoClose : QQC2.Popup.CloseOnEscape
    background: Rectangle {
        color: popup.tone.paper
        radius: 18
        border.color: popup.tone.line
    }
    contentItem: ColumnLayout {
        spacing: 14
        Text {
            Layout.fillWidth: true
            text: "Autodesk Fusion"
            color: popup.tone.ink
            font.pixelSize: 20
            font.weight: Font.DemiBold
        }
        Text {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: 15
            color: popup.tone.ink
            text: {
                switch (popup.status) {
                case "": return i18n("Quit Bottles first. Monet will back up the Autodesk Fusion 360 bottle settings, disable bcp47langs for compatibility and add Fusion to Applications. Continue only if you installed Fusion from a trusted source.")
                case "working": return i18n("Setting up Fusion…")
                case "busy": return i18n("Quit Bottles and its running programs, then try again.")
                case "handler": return i18n("Another app handles Autodesk sign-in. Clear the browser option to keep your current settings.")
                case "changed": return i18n("The installation changed. Close this window and review it again.")
                case "refresh": return i18n("The shortcut was saved. Sign out of Monet and back in to refresh Applications.")
                case "ready": return i18n("Fusion is ready to open. You can sign in with Autodesk when it starts.")
                default: return i18n("Setup could not finish. Check that the Fusion installation is complete and the bottle is writable.")
                }
            }
        }
        QQC2.CheckBox {
            id: browser
            objectName: "fusionBrowserReturn"
            Layout.fillWidth: true
            visible: confirm.visible
            text: i18n("Return browser sign-in to Autodesk Identity Manager")
            contentItem: Text {
                text: browser.text
                leftPadding: browser.indicator.width + browser.spacing
                verticalAlignment: Text.AlignVCenter
                wrapMode: Text.Wrap
                font.pixelSize: 14
                color: popup.tone.ink
            }
        }
        Flow {
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            spacing: 8
            Pill {
                id: cancel
                objectName: "fusionSetupClose"
                tone: popup.tone
                visible: popup.status !== "working"
                text: i18n("Close")
                onClicked: popup.close()
            }
            Pill {
                id: confirm
                objectName: "fusionSetupConfirm"
                tone: popup.tone
                kind: "lily"
                visible: ["", "busy", "handler"].includes(popup.status)
                text: i18n("Finish setup")
                onClicked: {
                    popup.status = "working"
                    shop.finishFusion(popup.reviewed, browser.checked)
                }
            }
        }
    }
}
