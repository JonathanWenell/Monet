"""The compact wave stays bounded, settles on pause and honors reduced motion."""
import json
from pathlib import Path
import tempfile
import unittest

try:
    from PySide6.QtCore import QElapsedTimer, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QSignalSpy, QTest
except ImportError:
    QQuickView = None

UI = Path(__file__).resolve().parents[1] / 'linux/share/plasma/plasmoids/org.monet.notch/contents/ui'


@unittest.skipUnless(QQuickView, 'requires Qt Quick')
class AudioWave(unittest.TestCase):
    def test_live_silent_paused_and_reduced_motion_shapes(self):
        app = QGuiApplication.instance() or QGuiApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'Wave.qml'
            path.write_text('import QtQuick\nimport "' + UI.as_uri() + '''" as Monet
Monet.IslandAudioBars {
    id: wave
    width: implicitWidth; height: 16; live: true; motion: false
    function snapshot() {
        let bars = []
        function visit(item) {
            if (item.objectName.startsWith("notchAudioBar-")) {
                const p = item.mapToItem(wave,0,0)
                bars.push({x:p.x,y:p.y,width:item.width,height:item.height})
            }
            for (const child of item.children) visit(child)
        }
        visit(wave)
        return JSON.stringify(bars)
    }
}''')
            view = QQuickView()
            errors = []
            view.engine().warnings.connect(lambda values: errors.extend(e.toString() for e in values))
            view.setSource(QUrl.fromLocalFile(str(path)))
            self.assertEqual(view.status(), QQuickView.Ready, [e.toString() for e in view.errors()])
            view.show(); QTest.qWait(40)
            wave = view.rootObject()
            for level in (0, 0.5, 1, 12):
                wave.setProperty('level', level); QTest.qWait(30)
                bars = json.loads(wave.snapshot())
                self.assertEqual(len(bars), 9)
                for bar in bars:
                    self.assertGreaterEqual(bar['x'], -0.01)
                    self.assertGreaterEqual(bar['y'], -0.01)
                    self.assertLessEqual(bar['x'] + bar['width'], wave.width()+0.01)
                    self.assertLessEqual(bar['y'] + bar['height'], wave.height()+0.01)
            before = json.loads(wave.snapshot()); QTest.qWait(120)
            self.assertEqual(json.loads(wave.snapshot()), before)
            wave.setProperty('motion', True); wave.setProperty('level', 0); QTest.qWait(150)
            self.assertTrue(all(abs(bar['height']-bar['width']) < .01 for bar in json.loads(wave.snapshot())))
            # Tiny peak changes should not keep the notch redrawing. Gradual
            # drift still accumulates relative to the last displayed target.
            wave.setProperty('level', .32); QTest.qWait(150)
            steady = json.loads(wave.snapshot())
            self.assertAlmostEqual(max(b['height'] for b in steady), 16 * .32 * 1.8)
            for level in (.324, .316, .323, .317):
                wave.setProperty('level', level); QTest.qWait(32)
                self.assertEqual(json.loads(wave.snapshot()), steady)
            for step in range(1, 11):
                wave.setProperty('level', .32 + .004 * step)
            QTest.qWait(150)
            self.assertAlmostEqual(max(b['height'] for b in json.loads(wave.snapshot())), 16 * .36 * 1.8, delta=1/3)
            wave.setProperty('level', 1)
            wave.setProperty('playing', False)
            self.assertTrue(all(abs(b['height']-b['width']) < .01 for b in json.loads(wave.snapshot())))
            wave.setProperty('playing', True); QTest.qWait(150)
            self.assertAlmostEqual(max(b['height'] for b in json.loads(wave.snapshot())), 16)
            changes = QSignalSpy(wave.phaseChanged)
            elapsed = QElapsedTimer(); elapsed.start()
            wave.setProperty('live', False); QTest.qWait(120)
            moving = json.loads(wave.snapshot()); QTest.qWait(120)
            self.assertNotEqual(json.loads(wave.snapshot()), moving)
            # The decorative fallback needs only one sample per 32 ms.
            # Allow a few ticks for alignment with the Qt animation clock.
            self.assertLessEqual(changes.count(), elapsed.elapsed() // 32 + 3)
            for name, stopped in [('visible', False), ('motion', False), ('live', True)]:
                wave.setProperty(name, stopped)
                count = changes.count()
                QTest.qWait(120)
                self.assertEqual(changes.count(), count, name)
                wave.setProperty(name, not stopped)
                QTest.qWait(120)
                self.assertGreater(changes.count(), count, name)
            wave.setProperty('playing', False); QTest.qWait(40)
            paused = json.loads(wave.snapshot()); QTest.qWait(120)
            self.assertEqual(json.loads(wave.snapshot()), paused)
            self.assertTrue(all(abs(bar['height']-bar['width']) < .01 for bar in paused))
            view.close()
            self.assertFalse(errors, errors)
