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
    property var options: ({})
    property int screenDpi: 96
    readonly property bool installed: !!options.installed
    readonly property bool canScale: screenDpi > 96 && (options.dpi === 96 || options.dpi === screenDpi)
    readonly property bool canChooseGraphics: typeof options.dedicated === "boolean"
    signal refresh()

    function review(fingerprint, settings, scale) {
        reviewed = fingerprint
        options = settings
        screenDpi = Math.min(240, Math.max(96, Math.round(96 * scale)))
        matchDisplay.checked = !installed || settings.dpi === screenDpi
        automatic.checked = !!settings.automatic
        dedicated.checked = settings.dedicated === true
        software.checked = !!settings.web
        status = ""
        browser.checked = false
        choices.contentY = 0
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

    width: Math.min(504, parent.width - 32)
    height: Math.min(implicitHeight, parent.height - 24)
    anchors.centerIn: parent
    padding: parent.height < 500 ? 16 : 22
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
        Flickable {
            id: choices
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            implicitHeight: fields.implicitHeight
            contentHeight: fields.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            QQC2.ScrollBar.vertical: QQC2.ScrollBar {}
            ColumnLayout {
                id: fields
                spacing: 10
                width: choices.width - 10
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    font.pixelSize: 15
                    color: popup.tone.ink
                    text: {
                        switch (popup.status) {
                        case "": return popup.installed
                            ? i18n("Close Fusion and Bottles first. Monet will back up the Fusion settings, refresh the shortcut and skip unused game components.")
                            : i18n("Quit Bottles first. Monet will back up the Fusion settings, disable bcp47langs, skip unused game components and add Fusion to Applications. Only continue if you trust this installation.")
                        case "working": return i18n("Setting up Fusion…")
                        case "busy": return i18n("Quit Bottles and its running programs, then try again.")
                        case "handler": return i18n("Another app handles Autodesk sign-in. Clear the browser option to keep your current settings.")
                        case "changed": return i18n("The installation changed. Close this window and review it again.")
                        case "display": return i18n("Check the display size in Bottles. Monet could not confirm the change.")
                        case "refresh": return i18n("The shortcut was saved. Sign out of Monet and back in to refresh Applications.")
                        case "ready": return i18n("Fusion is ready to open. You can sign in with Autodesk when it starts.")
                        default: return i18n("Setup could not finish. Check that the Fusion installation is complete and the bottle is writable.")
                        }
                    }
                }
                component Choice: QQC2.CheckBox {
                    id: choice
                    property real focusBottom: y + height
                    onActiveFocusChanged: {
                        if (!activeFocus) return
                        if (y < choices.contentY) choices.contentY = y
                        else if (focusBottom > choices.contentY + choices.height)
                            choices.contentY = Math.min(y, focusBottom - choices.height)
                    }
                    Layout.fillWidth: true
                    contentItem: Text {
                        text: choice.text
                        leftPadding: choice.indicator.width + choice.spacing
                        verticalAlignment: Text.AlignVCenter
                        wrapMode: Text.Wrap
                        font.pixelSize: 14
                        color: popup.tone.ink
                    }
                }
                Choice {
                    id: matchDisplay
                    objectName: "fusionScale"
                    visible: confirm.visible && popup.canScale
                    text: i18n("Match this screen’s scale (%1%)", Math.round(popup.screenDpi * 100 / 96))
                }
                Choice {
                    id: automatic
                    objectName: "fusionAutomaticGraphics"
                    visible: confirm.visible && popup.canChooseGraphics
                    text: i18n("Automatic graphics for Fusion")
                    focusBottom: automaticHelp.y + automaticHelp.height
                    Accessible.description: automaticHelp.text
                }
                Text {
                    id: automaticHelp
                    Layout.fillWidth: true
                    Layout.leftMargin: automatic.leftPadding + automatic.indicator.width + automatic.spacing
                    Layout.topMargin: -8
                    visible: automatic.visible
                    text: i18n("When Fusion starts, use integrated graphics on battery and dedicated graphics when plugged in.")
                    color: popup.tone.dim
                    font.pixelSize: 13
                    wrapMode: Text.Wrap
                }
                Choice {
                    id: dedicated
                    objectName: "fusionDedicated"
                    visible: automatic.visible && !automatic.checked
                    text: i18n("Use dedicated graphics for Fusion")
                    focusBottom: graphicsHelp.y + graphicsHelp.height
                    Accessible.description: graphicsHelp.text
                }
                Text {
                    id: graphicsHelp
                    Layout.fillWidth: true
                    Layout.leftMargin: dedicated.leftPadding + dedicated.indicator.width + dedicated.spacing
                    Layout.topMargin: -8
                    visible: dedicated.visible
                    text: i18n("Turn off to use integrated graphics the next time Fusion opens.")
                    color: popup.tone.dim
                    font.pixelSize: 13
                    wrapMode: Text.Wrap
                }
                Choice {
                    id: software
                    objectName: "fusionSoftware"
                    visible: confirm.visible && !!popup.options.canWeb
                    text: i18n("Use software rendering for blank web dialogs")
                    focusBottom: softwareHelp.y + softwareHelp.height
                    Accessible.description: softwareHelp.text
                }
                Text {
                    id: softwareHelp
                    objectName: "fusionSoftwareHelp"
                    Layout.fillWidth: true
                    Layout.leftMargin: software.leftPadding + software.indicator.width + software.spacing
                    Layout.topMargin: -8
                    visible: software.visible
                    text: i18n("This can increase CPU use. It only affects web content.")
                    color: popup.tone.dim
                    font.pixelSize: 13
                    wrapMode: Text.Wrap
                }
                Choice {
                    id: browser
                    objectName: "fusionBrowserReturn"
                    visible: confirm.visible && !popup.installed
                    text: i18n("Return browser sign-in to Autodesk Identity Manager")
                }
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
                text: popup.installed ? i18n("Save changes") : i18n("Finish setup")
                onClicked: {
                    let gpu = -1
                    if (popup.canChooseGraphics) {
                        if (automatic.checked && !popup.options.automatic) gpu = 2
                        else if (!automatic.checked && (popup.options.automatic || dedicated.checked !== popup.options.dedicated))
                            gpu = dedicated.checked ? 1 : 0
                    }
                    popup.status = "working"
                    shop.finishFusion(popup.reviewed, !popup.installed && browser.checked,
                                      popup.canScale ? (matchDisplay.checked ? popup.screenDpi : 96) : 0,
                                      popup.options.canWeb ? (software.checked ? 1 : 0) : -1, gpu)
                }
            }
        }
    }
}
