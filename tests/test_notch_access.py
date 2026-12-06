"""Bounded geometry, peer credentials, and reversible Zen packaging."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch,MagicMock

try:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtNetwork import QLocalSocket
    from PySide6.QtTest import QTest
except ImportError as error:
    raise unittest.SkipTest('requires the native Qt desktop runtime') from error
from tests.test_native_preview import load

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('notch_access_test',ROOT/'linux/share/monet/monet_runtime/notch_access.py')
n=importlib.util.module_from_spec(spec);spec.loader.exec_module(n)


def row():return dict(id='own',pid=os.getpid(),rect=dict(x=100,y=0,width=700,height=800),hidden=False,fullscreen=False,current=True)


class Geometry(unittest.TestCase):
    def test_only_unique_intersecting_notch_is_reported(self):
        notch=dict(x=400,y=0,width=300,height=40)
        self.assertEqual(n.packet(row(),[notch])['notch'],notch)
        self.assertIsNone(n.packet(row(),[notch,notch])['notch'])
        self.assertIsNone(n.packet(row(),[dict(notch,x=1000)])['notch'])
        for change in ({'hidden':True},{'fullscreen':True},{'current':False}):
            self.assertEqual(n.packet(dict(row(),**change),[notch]),dict(version=1,rect=None,notch=None))

    def test_malformed_and_unbounded_geometry_is_rejected(self):
        good=dict(windows=[row()],notches=[])
        self.assertIn('own',n.snapshot(json.dumps(good))[0])
        for value in (dict(good,windows=[row(),row()]),dict(good,notches=[dict(x=0,y=0,width=True,height=10)]),
                      dict(good,notches=[dict(x=float('nan'),y=0,width=1,height=10)]),
                      dict(good,windows=[dict(row(),pid=True)]),dict(good,notches=[dict(x=0,y=0,width=1,height=0)])):
            with self.assertRaises(ValueError):n.snapshot(json.dumps(value))
        with self.assertRaises(ValueError):n.snapshot(' '*131073)


class Socket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.native=MagicMock();self.native.call_blocking.return_value='own'
        self.patch=patch.object(n.dbus,'SessionBus',return_value=self.native);self.patch.start()
        self.bridge=n.Bridge(QDBusConnection.sessionBus(),Path(self.temp.name));self.bridge.windows={'own':row()}
        self.socket=QLocalSocket();self.socket.connectToServer(str(Path(self.temp.name)/'geometry.sock'));QTest.qWait(20)

    def tearDown(self):
        self.socket.abort();QTest.qWait(10);self.bridge.server.close();self.bridge.deleteLater();self.patch.stop();self.temp.cleanup()

    def test_identity_comes_from_kernel_peer_not_a_claimed_pid(self):
        self.socket.write(b'{"version":1,"surface":42}\n');QTest.qWait(30)
        args=self.native.call_blocking.call_args.args
        self.assertEqual(args[-1],(os.getpid(),42))
        result=json.loads(bytes(self.socket.readAll()))
        self.assertEqual(result['rect'],row()['rect'])
        self.bridge.windows={'own':dict(row(),pid=os.getpid()+1)}
        for client in tuple(self.bridge.clients):client.send()
        QTest.qWait(30);self.assertEqual(self.socket.state(),QLocalSocket.UnconnectedState)

    def test_extra_fields_and_oversized_handshake_disconnect(self):
        self.socket.write(b'{"version":1,"surface":42,"pid":1}\n');QTest.qWait(30)
        self.native.call_blocking.assert_not_called();self.assertEqual(self.socket.state(),QLocalSocket.UnconnectedState)
        self.socket.connectToServer(str(Path(self.temp.name)/'geometry.sock'));QTest.qWait(20)
        self.socket.write(b'x'*257);QTest.qWait(30)
        self.assertEqual(self.socket.state(),QLocalSocket.UnconnectedState)


class Preview(unittest.TestCase):
    @unittest.skipUnless(shutil.which('systemd-tmpfiles'), 'requires systemd-tmpfiles')
    def test_cli_installs_browser_integration_and_prepares_first_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            env=dict(os.environ)
            for key,leaf in [('HOME','home'),('XDG_DATA_HOME','data'),('XDG_CONFIG_HOME','config'),
                             ('XDG_STATE_HOME','state'),('XDG_RUNTIME_DIR','runtime')]:
                path=root/leaf;path.mkdir(mode=0o700);env[key]=str(path)
            result=subprocess.run([sys.executable,str(ROOT/'tools/install-desktop-preview.py'),
                                   '--zen-notch','--apply'],env=env,capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            receipt=json.loads(result.stdout)
            self.assertGreater(receipt['installed_files'],0)
            installed=root/'data/monet-desktop-preview/zen-notch/systemconfig/monet-notch.cfg'
            self.assertEqual(installed.read_bytes(),(ROOT/'linux/share/monet/zen/systemconfig/monet-notch.cfg').read_bytes())
            directory=root/'runtime/monet-notch'
            self.assertTrue(directory.is_dir())
            self.assertEqual(directory.stat().st_mode & 0o777,0o700)

    def test_scoped_permission_preserves_other_overrides_and_profiles(self):
        p=load('zen_preview','install-desktop-preview.py')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);p.DATA=root/'data';p.CONFIG=root/'config';p.PRIVATE=root/'private';p.HELPERS=root/'helpers'
            override=p.DATA/'flatpak/overrides/app.zen_browser.zen';override.parent.mkdir(parents=True)
            original='[Context]\nfilesystems=xdg-download;\n[Environment]\nPERSONAL_CHOICE=yes\n'
            override.write_text(original)
            files=p.zen_notch_plan(root/'system',architecture='x86_64')
            self.assertEqual(override.read_text(),original)
            self.assertIn(b'xdg-download;',files[override][0]);self.assertIn(b'xdg-run/monet-notch:ro;',files[override][0])
            self.assertIn(b'PERSONAL_CHOICE=yes',files[override][0])
            self.assertFalse(any('.zen' in path.parts or path.name in ('prefs.js','user.js') for path in files))
            extension=p.DATA/'flatpak/extension/app.zen_browser.zen.systemconfig/x86_64/stable'
            self.assertEqual(files[extension][0],p.PRIVATE/'zen-notch/systemconfig')
            self.assertEqual(files[p.DATA/'user-tmpfiles.d/monet-notch.conf'][0],
                             (ROOT/'linux/share/user-tmpfiles.d/monet-notch.conf').read_bytes())
            extension.mkdir(parents=True);(extension/'admin.cfg').write_text('administrator owns this')
            with self.assertRaisesRegex(ValueError,'Preserving'):p.zen_notch_plan(root/'system',architecture='x86_64')
            self.assertEqual((extension/'admin.cfg').read_text(),'administrator owns this')
