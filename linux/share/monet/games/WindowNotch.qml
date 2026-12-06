import QtQuick
import QtQuick.Window
import org.monet.activity 1.0 as Monet

Item {
    id: root
    property Window surface
    readonly property rect obstruction: client.obstruction
    Monet.NotchAccess { id: client; surface: root.surface }
}
