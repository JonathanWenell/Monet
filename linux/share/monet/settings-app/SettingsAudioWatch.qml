// Optional, like the app mixer. The device lists use WirePlumber's names
// and IDs. Pulse tells us when to read those lists and supplies live levels.
import QtQuick
import org.kde.plasma.private.volume 0.1 as Audio

QtObject {
    id: watch
    readonly property bool ready: Audio.Context.state === Audio.Context.Ready
    readonly property var speaker: Audio.PreferredDevice.sink
    readonly property var microphone: Audio.PreferredDevice.source?.name.endsWith(".monitor")
        ? null : Audio.PreferredDevice.source
    // A built-in jack can change ports without adding or removing a device.
    readonly property int outputPort: speaker?.activePortIndex ?? -1
    readonly property int inputPort: microphone?.activePortIndex ?? -1
    readonly property var volume: level(speaker)
    readonly property var mic: level(microphone)
    function level(device) {
        return ready && device && device.name !== "auto_null" && Number.isFinite(device.volume)
            ? Math.round(device.volume * 100 / Audio.PulseAudio.NormalVolume) : null
    }
    // Send to the device shown on the slider. A delayed command targeting
    // the default could reach a different device after an unplug.
    function setLevel(device, percent) {
        if (level(device) === null || device.volumeWritable === false) return false
        const next = Math.round(Math.max(0, Math.min(100, percent)) * Audio.PulseAudio.NormalVolume / 100)
        if (device.volume !== next) device.volume = next
        if (device.muted) device.muted = false
        return true
    }

    // A second microphone can appear without becoming the default. Avoid
    // listening to dataChanged, which also fires on every volume change.
    signal inputsChanged()
    readonly property Audio.SourceModel sources: Audio.SourceModel {
        onRowsInserted: watch.inputsChanged()
        onRowsRemoved: watch.inputsChanged()
        onModelReset: watch.inputsChanged()
    }
    // Normally the mixer already observes non-default outputs. Keep that
    // coverage when only the simpler level controls are available.
    property bool watchOutputs: false
    signal outputsChanged()
    readonly property Loader outputWatch: Loader {
        active: watch.watchOutputs
        sourceComponent: Audio.SinkModel {
            onRowsInserted: watch.outputsChanged()
            onRowsRemoved: watch.outputsChanged()
            onModelReset: watch.outputsChanged()
        }
    }
}
