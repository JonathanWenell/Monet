"""Temporary hiding removes the native surface and restores it without a strut."""
from pathlib import Path
import unittest
try:
    from PySide6.QtCore import QObject, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtTest import QTest
except ImportError as error:
    raise unittest.SkipTest('requires the native Qt desktop runtime') from error

UI=Path(__file__).resolve().parents[1]/'linux/share/plasma/plasmoids/org.monet.notch/contents/ui'


class TemporaryHide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.engine=QQmlEngine();self.errors=[]
        self.engine.warnings.connect(lambda rows:self.errors.extend(row.toString() for row in rows))
        self.component=QQmlComponent(self.engine)
        self.component.setData(('''import QtQuick
import "'''+UI.as_uri()+'''" as Monet
Window {
    id:panel; visible:true; x:320; y:0; width:180; height:44
    property alias controller: hide
    Monet.NotchTemporaryHide { id:hide; objectName:"hide"; panel:panel; allowed:true; duration:150 }
}''').encode(),QUrl())
        self.panel=self.component.create()
        self.assertIsNotNone(self.panel,self.errors)
        self.hide=self.panel.findChild(QObject,'hide')

    def tearDown(self):
        self.panel.close();self.panel.deleteLater();QTest.qWait(20)
        self.assertFalse(self.errors,self.errors)

    def test_explicit_and_timed_restore_preserve_geometry(self):
        before=self.panel.geometry()
        self.hide.hide();QTest.qWait(30)
        self.assertFalse(self.panel.isVisible())
        self.hide.restore();QTest.qWait(20)
        self.assertTrue(self.panel.isVisible())
        self.hide.hide();QTest.qWait(200)
        self.assertTrue(self.panel.isVisible())
        self.assertEqual(self.panel.geometry(),before)

    def test_shared_panels_and_editing_cannot_be_left_hidden(self):
        self.hide.setProperty('allowed',False);self.hide.hide()
        self.assertTrue(self.panel.isVisible())
        self.hide.setProperty('allowed',True);self.hide.hide()
        self.assertFalse(self.panel.isVisible())
        self.hide.setProperty('allowed',False)
        self.assertTrue(self.panel.isVisible())
        self.assertFalse(self.hide.property('hidden'))
