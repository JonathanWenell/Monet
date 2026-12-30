// Observe hit targets in an isolated panel. The test only sends pointer events.
import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: probe
    preferredRepresentation: fullRepresentation
    fullRepresentation: Item { Layout.minimumWidth: 1; Layout.preferredWidth: 1; Layout.maximumWidth: 1 }

    function walk(item) {
        let rows = [item]
        for (const child of item.children || []) rows = rows.concat(walk(child))
        return rows
    }
    function center(item) {
        if (!item || !item.visible || !item.Window.window || item.width <= 0 || item.height <= 0) return null
        const point = item.mapToItem(item.Window.window.contentItem, item.width / 2, item.height / 2)
        return [point.x, point.y]
    }
    function report() {
        const panel = probe.Window.window
        if (!panel) return
        const parts = walk(panel.contentItem).filter(n => n.isAppletContainer && n.applet)
        function app(id) {
            return parts.find(n => (n.applet.plasmoid?.pluginName || n.applet.Plasmoid?.pluginName) === id)?.applet
        }
        const dock = app("org.kde.plasma.icontasks")
        const menu = app("org.monet.menu")
        if (!dock || !menu) { console.warn("Missing panel", parts.length, !!dock, !!menu); return }
        const icons = walk(dock).filter(n => n.inPopup === false && n.index >= 0)
        const task = icons.find(n => String(n.appId).startsWith("monet-load-probe"))
        const page = menu.expanded && menu.fullRepresentationItem
        const items = page ? walk(page) : []
        const list = items.find(n => n.objectName === "menuOtherList")
        const row = items.find(n => n.visible && n.name === "AAA Monet launch probe")
        const window = page && page.Window.window
        Plasmoid.configuration.report = JSON.stringify({
            request: Plasmoid.configuration.request,
            dock: center(task), native: !!dock.monetLauncher?.client, menu: center(menu),
            icons: icons.map(n => [n.appId, center(n)]), expanded: menu.expanded,
            all: center(list), row: center(row), popup: window ? [window.width, window.height] : null
        })
    }
    Connections {
        target: Plasmoid.configuration
        function onRequestChanged() { Qt.callLater(probe.report) }
    }
}
