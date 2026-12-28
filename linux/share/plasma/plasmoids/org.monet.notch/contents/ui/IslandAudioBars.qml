import QtQuick
import org.kde.kirigami as K

// A centered, rounded wave. A real peak controls its envelope when available;
// the quiet fallback only indicates playback, never claims to be a spectrum.
Item {
    id: wave
    property int bars: 9
    property real barWidth: 2.2
    property color tint: "#dedee5"
    property bool playing: true
    property bool motion: K.Units.longDuration > 1
    property bool live: false
    property real level: 0
    property real phase: 0
    readonly property bool moving: playing && visible && motion
    // Share a single peak across the wave. Keep a stable target when a
    // nearly constant signal moves by less than a third of a logical pixel.
    readonly property real nextPeak: moving && live ? height * Math.min(1, Math.max(0, level) * 1.8) : 0
    property real targetPeak: 0
    onNextPeakChanged: {
        if (nextPeak === 0 || nextPeak === height || Math.abs(nextPeak - targetPeak) >= 1 / 3)
            targetPeak = nextPeak
    }
    property real peakHeight: targetPeak
    Behavior on peakHeight {
        enabled: wave.live && wave.moving && Math.abs(targetValue - wave.peakHeight) > 1
        NumberAnimation { duration: 75; easing.type: Easing.OutQuad }
    }
    implicitWidth: bars * barWidth + Math.max(0, bars - 1) * barWidth * 0.85
    implicitHeight: 16
    clip: true
    Accessible.ignored: true
    // At 16 px tall the fallback travels at most 0.6 px in 32 ms. Sample
    // the same 1.8 s cycle without redrawing the panel at display refresh.
    // Matched streams still follow the live meter above.
    Timer {
        property real startedAt: 0
        interval: 32; repeat: true
        running: wave.moving && !wave.live
        onRunningChanged: if (running) {
            startedAt = Date.now()
            wave.phase = 0
        }
        onTriggered: wave.phase = ((Date.now() - startedAt) % 1800) * (2 * Math.PI / 1800)
    }
    Row {
        anchors.centerIn: parent; spacing: wave.barWidth * 0.85
        Repeater {
            model: wave.bars
            Rectangle {
                required property int index
                objectName: "notchAudioBar-" + index
                readonly property real envelope: 0.18 + 0.82 * Math.pow(1 - Math.abs(index - (wave.bars - 1) / 2) / Math.max(1, (wave.bars - 1) / 2), 0.85)
                readonly property real amplitude: !wave.motion ? wave.height * 0.65 : wave.live ? wave.peakHeight
                    : wave.height * (0.35 + 0.65 * (0.5 + 0.5 * Math.sin(wave.phase + index * 0.9)))
                width: wave.barWidth; radius: width / 2; color: wave.tint
                anchors.verticalCenter: parent.verticalCenter
                height: !wave.playing ? width : Math.max(width, envelope * amplitude)
            }
        }
    }
}
