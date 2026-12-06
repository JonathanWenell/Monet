"""Publish only a connected Zen window's geometry, never titles or page data."""
import json
import math
import os
from pathlib import Path
import socket
import struct
import sys
import dbus

from PySide6.QtCore import QCoreApplication, QLockFile, QObject, QTimer
from PySide6.QtDBus import QDBusConnection, QDBusServiceWatcher, QDBusVirtualObject
from PySide6.QtNetwork import QLocalServer

SERVICE='org.monet.NotchAccess'


def rectangle(value):
    if not isinstance(value,dict) or set(value)!={'x','y','width','height'}:raise ValueError('Invalid rectangle')
    if any(type(n) not in (int,float) or not math.isfinite(n) or abs(n)>100000 for n in value.values()):raise ValueError('Invalid coordinates')
    if value['width']<=0 or value['height']<=0:raise ValueError('Empty rectangle')
    return value


def snapshot(text):
    if len(text)>131072:raise ValueError('Oversized geometry')
    value=json.loads(text)
    if not isinstance(value,dict) or set(value)!={'windows','notches'}:raise ValueError('Invalid snapshot')
    if not isinstance(value['windows'],list) or not isinstance(value['notches'],list) or len(value['windows'])>128 or len(value['notches'])>16:raise ValueError('Too many surfaces')
    result={}
    for row in value['windows']:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str) or len(row['id'])>64 or row['id'] in result:raise ValueError('Invalid window')
        if type(row.get('pid')) is not int or row['pid']<=0:raise ValueError('Invalid process')
        rectangle(row['rect'])
        if any(type(row.get(key)) is not bool for key in ('hidden','fullscreen','current')):raise ValueError('Invalid state')
        result[row['id']]=row
    return result,[rectangle(r) for r in value['notches']]


def packet(row,notches):
    if not row or row['hidden'] or row['fullscreen'] or not row['current']:
        return {'version':1,'rect':None,'notch':None}
    r=row['rect']
    overlaps=[n for n in notches if n['x']<r['x']+r['width'] and n['x']+n['width']>r['x']
              and n['y']<r['y']+r['height'] and n['y']+n['height']>r['y']]
    return {'version':1,'rect':r,'notch':overlaps[0] if len(overlaps)==1 else None}


class Client(QObject):
    def __init__(self,owner,connection):
        super().__init__(owner);self.owner=owner;self.connection=connection;self.buffer=b'';self.ident='';self.last=b''
        connection.setParent(self)
        with socket.socket(fileno=os.dup(connection.socketDescriptor())) as native:
            self.pid,uid,_=struct.unpack('3i',native.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        self.deadline=QTimer(self);self.deadline.setSingleShot(True);self.deadline.timeout.connect(self.abort);self.deadline.start(3000)
        connection.readyRead.connect(self.read)
        connection.disconnected.connect(self.closed)
        if uid!=os.getuid():QTimer.singleShot(0,self.abort)
        elif connection.bytesAvailable():QTimer.singleShot(0,self.read)

    def abort(self):
        self.connection.abort()

    def closed(self):
        self.deadline.stop()
        self.owner.clients.discard(self);self.connection.deleteLater();self.deleteLater()

    def read(self):
        data=bytes(self.connection.readAll())
        if not data:return
        self.buffer+=data
        if len(self.buffer)>256 or self.ident:self.connection.abort();return
        if b'\n' not in self.buffer:return
        try:
            request=json.loads(self.buffer)
            if not isinstance(request,dict) or set(request)!={'version','surface'} or type(request['version']) is not int or request['version']!=1:raise ValueError('Invalid request')
            surface=request['surface']
            if type(surface) is not int or not 0<surface<2**32:raise ValueError('Invalid surface')
        except (ValueError,TypeError):self.connection.abort();return
        self.buffer=b''
        try:
            self.ident=str(self.owner.native_bus.call_blocking('org.kde.KWin','/MonetWindowIdentity',
                'org.monet.WindowIdentity','resolve','uu',(self.pid,surface),timeout=.5))
        except dbus.DBusException:
            self.ident=''
        if not self.ident:self.connection.abort();return
        self.deadline.stop();self.send()

    def send(self):
        if not self.ident:return
        row=self.owner.windows.get(self.ident)
        if row and row['pid']!=self.pid:self.connection.abort();return
        data=json.dumps(packet(row,self.owner.notches),separators=(',',':')).encode()+b'\n'
        if data==self.last:return
        if self.connection.bytesToWrite()>8192:self.connection.abort();return
        self.last=data;self.connection.write(data)


class Bridge(QDBusVirtualObject):
    def __init__(self,bus,folder):
        super().__init__();self.bus=bus;self.clients=set();self.windows={};self.notches=[]
        self.native_bus=dbus.SessionBus(private=True)
        self.watcher=QDBusServiceWatcher('org.kde.KWin',bus,QDBusServiceWatcher.WatchForOwnerChange,self)
        self.watcher.serviceOwnerChanged.connect(self.reset)
        self.server=QLocalServer(self);self.server.setSocketOptions(QLocalServer.UserAccessOption)
        path=str(folder/'geometry.sock');QLocalServer.removeServer(path)
        if not self.server.listen(path):raise RuntimeError(self.server.errorString())
        self.server.newConnection.connect(self.accept)

    def reset(self,*_):
        self.windows={};self.notches=[]
        for client in tuple(self.clients):client.connection.abort()

    def accept(self):
        while self.server.hasPendingConnections():
            connection=self.server.nextPendingConnection()
            if len(self.clients)>=64:connection.abort();connection.deleteLater();continue
            self.clients.add(Client(self,connection))

    def introspect(self,path):
        return '<interface name="org.monet.NotchAccess"><method name="Geometry"><arg direction="in" type="s"/></method></interface>'

    def handleMessage(self,message,bus):
        if message.interface()!=SERVICE or message.member()!='Geometry':return False
        owner=bus.interface().serviceOwner('org.kde.KWin')
        if not owner.isValid() or message.service()!=owner.value():
            bus.send(message.createErrorReply('org.freedesktop.DBus.Error.AccessDenied','Only the compositor may publish geometry'));return True
        try:
            args=message.arguments()
            if len(args)!=1 or not isinstance(args[0],str):raise ValueError('Invalid arguments')
            self.windows,self.notches=snapshot(args[0])
        except (ValueError,KeyError,TypeError):
            bus.send(message.createErrorReply('org.freedesktop.DBus.Error.InvalidArgs','Invalid geometry'));return True
        for client in tuple(self.clients):client.send()
        bus.send(message.createReply());return True


def main():
    app=QCoreApplication(sys.argv);bus=QDBusConnection.sessionBus()
    if not bus.isConnected() or not bus.registerService(SERVICE):return 1
    folder=Path(os.environ['XDG_RUNTIME_DIR'])/'monet-notch';folder.mkdir(mode=0o700,exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid!=os.getuid():return 1
    folder.chmod(0o700)
    lock=QLockFile(str(folder/'bridge.lock'))
    if not lock.tryLock(0):return 1
    bridge=Bridge(bus,folder)
    if not bus.registerVirtualObject('/NotchAccess',bridge):return 1
    return app.exec()
