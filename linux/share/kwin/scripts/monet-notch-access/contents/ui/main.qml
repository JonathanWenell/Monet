import QtQuick
import org.kde.kwin
import org.kde.plasma.workspace.dbus as Bus

Item {
    id: root
    property var watches: Object.create(null)
    property string last: ""
    function supported(w) {
        // The socket authenticates each client against its exact wl_surface.
        // Include native Monet windows too, including editors hosted by Plasma.
        return w && !w.deleted && w.normalWindow && !w.specialWindow
    }
    function rect(r) { return {x:r.x,y:r.y,width:r.width,height:r.height} }
    function changed() { if (!settle.running) settle.start() }
    function watch(w) {
        if (!w || (!supported(w) && !w.dock)) return
        const id=String(w.internalId)
        if (!watches[id]) watches[id]=watcher.createObject(root,{window:w})
    }
    function publish() {
        const windows=[],notches=[]
        for (const w of Workspace.stackingOrder) {
            if (!w || w.deleted || !w.output) continue
            const screen=w.output.geometry,frame=w.frameGeometry
            if (supported(w)) windows.push({id:String(w.internalId),pid:w.pid,rect:rect(w.clientGeometry),
                fullscreen:w.fullScreen,hidden:w.hidden||w.minimized,
                current:w.onAllDesktops||w.desktops.includes(Workspace.currentDesktop)})
            if (w.dock && !w.hidden && !w.minimized && Math.abs(frame.y-screen.y)<1
                    && frame.width<screen.width/2 && Math.abs(frame.x+frame.width/2-screen.x-screen.width/2)<2)
                notches.push(rect(frame))
        }
        const next=JSON.stringify({windows:windows,notches:notches})
        if (next===last || (!windows.length && !last)) return
        last=next; report.arguments=[next]; report.call()
    }
    Component.onCompleted: { Workspace.stackingOrder.forEach(watch); changed() }
    Connections {
        target: Workspace
        function onWindowAdded(w) { root.watch(w); root.changed() }
        function onWindowRemoved(w) {
            const id=String(w.internalId)
            if(root.watches[id]) { root.watches[id].destroy(); delete root.watches[id] }
            root.changed()
        }
        function onCurrentDesktopChanged() { root.changed() }
        function onScreensChanged() { root.changed() }
    }
    Component {
        id: watcher
        Connections {
            required property var window
            target: window
            ignoreUnknownSignals: true
            function onFrameGeometryChanged() { root.changed() }
            function onClientGeometryChanged() { root.changed() }
            function onHiddenChanged() { root.changed() }
            function onMinimizedChanged() { root.changed() }
            function onFullScreenChanged() { root.changed() }
            function onDesktopsChanged() { root.changed() }
            function onOutputChanged() { root.changed() }
        }
    }
    Timer { id:settle; interval:16; onTriggered:root.publish() }
    Bus.DBusServiceWatcher {
        busType: Bus.BusType.Session; watchedService:"org.monet.NotchAccess"
        onRegisteredChanged: if (registered) { root.last=""; root.changed() }
    }
    DBusCall {
        id:report
        service:"org.monet.NotchAccess"; path:"/NotchAccess"
        dbusInterface:"org.monet.NotchAccess"; method:"Geometry"
        onFailed: root.last=""
    }
}
