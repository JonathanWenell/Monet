/* A banner can stand in for missing artwork. Don't queue it ahead of
 * another game's cover while the primary image is still loading. */
import QtQuick

Image {
    property string address
    property string localCopy
    property Image primary: null
    property string failedCopy
    readonly property bool needed: !primary || !primary.source.toString() || primary.status === Image.Error
    readonly property bool useLocal: localCopy !== "" && failedCopy !== localCopy
    source: !needed ? "" : useLocal ? localCopy : address
    fillMode: Image.PreserveAspectCrop
    asynchronous: true
    visible: status === Image.Ready

    // Steam may remove or replace a file after the library scan.
    onStatusChanged: {
        if (status === Image.Error && needed && useLocal)
            failedCopy = localCopy
    }
}
