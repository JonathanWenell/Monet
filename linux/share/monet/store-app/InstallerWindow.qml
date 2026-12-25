// A direct download needs neither the catalog nor a running panel.
import QtQuick
import QtQuick.Window
import org.kde.kirigami as Kirigami

Window {
    id: window
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
    title: i18n("Windows program")
    color: look.paper
    width: Math.min(564, Screen.desktopAvailableWidth - 32)
    height: Math.ceil(review.implicitHeight + 32)
    onClosing: shop.discardInstaller()

    QtObject {
        id: look
        readonly property bool dark: Kirigami.Theme.backgroundColor.hslLightness < 0.5
        readonly property color ink: dark ? "#F1EEE8" : "#1C1B19"
        readonly property color dim: dark ? "#C3BEB6" : "#615D57"
        readonly property color line: "transparent"
        readonly property color paper: dark ? "#262523" : "#FBFAF7"
        readonly property color lily: dark ? "#4DB4A0" : "#357F72"
        readonly property real speed: Kirigami.Units.longDuration / 200
    }
    InstallerReview {
        id: review
        parent: window.contentItem
        width: window.width - 40
        tone: look
        standalone: true
        dim: false
        onClosed: window.close()
    }
    Component.onCompleted: {
        review.review(downloadUrl)
        if (typeof downloadOptions !== "undefined" && downloadOptions) review.checkWindows()
        // Let wrapped text and actions settle before mapping the dialog.
        Qt.callLater(() => {
            review.settle()
            window.show()
        })
    }
}
