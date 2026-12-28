// Optional, and only loaded with the popup open. Pulse notifies us about
// changes. WirePlumber still supplies the device names and IDs for commands.
import QtQuick
import org.kde.plasma.private.volume 0.1 as Audio

QtObject {
    id: watch
    signal devicesChanged()
    readonly property var speaker: Audio.PreferredDevice.sink
    readonly property var microphone: Audio.PreferredDevice.source
    readonly property int speakerPort: speaker?.activePortIndex ?? -1
    readonly property int microphonePort: microphone?.activePortIndex ?? -1
    readonly property bool microphoneMuted: microphone?.muted ?? false
    onSpeakerChanged: devicesChanged()
    onMicrophoneChanged: devicesChanged()
    onSpeakerPortChanged: devicesChanged()
    onMicrophonePortChanged: devicesChanged()
    onMicrophoneMutedChanged: devicesChanged()

    // When individual app levels are hidden, observe speaker additions and
    // removals here instead of keeping the entire stream mixer open.
    property bool watchOutputs: false
    readonly property Loader outputs: Loader {
        active: watch.watchOutputs
        sourceComponent: Audio.SinkModel {
            onRowsInserted: watch.devicesChanged()
            onRowsRemoved: watch.devicesChanged()
            onModelReset: watch.devicesChanged()
        }
    }
    // An extra input need not become the default. Ignore level changes.
    readonly property Audio.SourceModel sources: Audio.SourceModel {
        onRowsInserted: watch.devicesChanged()
        onRowsRemoved: watch.devicesChanged()
        onModelReset: watch.devicesChanged()
    }
}
