import QtQuick
import org.kde.plasma.plasma5support as P5Support
import "appnames.js" as Names

// Names for the apps (and web app windows) KDE's Task Manager couldn't name: a Steam game
// started before Monet made its entry, a Flatpak app whose entry KDE missed. monet-quick
// app-names looks each up once; the answers go into KDE's model as its own overrides, beside
// KDE's (Background Services), so search, Quit and the details sidebar say them too. So do the
// sums of rows that gained processes their app started (numbers, from Accounting).
QtObject {
    id: names
    // KDE's ApplicationDataModel (org.kde.ksysguard.process).
    property QtObject model
    property bool active: false
    property var windows: []
    property string helper: "@LIBEXECDIR@/monet-quick"
    // {id: {name, icon}}, and every id asked (answered or not), so none is asked twice.
    property var found: ({})
    property var asked: ({})
    property var base: null
    // {row id: {attribute: value}}: rows with the processes they gained.
    property var numbers: ({})
    property bool busy: false
    property bool pending: true
    property int serial: 0
    // Roles of KDE's model, from org.kde.ksysguard.process's ProcessDataModel.
    property int valueRole: Qt.UserRole

    // Collect arrivals without postponing the first lookup whenever another
    // app starts. A change during an in-flight lookup gets one follow-up.
    property Timer lookup: Timer {
        interval: 400
        running: names.active && names.model !== null && names.pending && !names.busy
        onTriggered: names.look(names.windows)
    }
    property Connections arrivals: Connections {
        target: names.model
        function onRowsInserted() { names.pending = true }
        function onModelReset() { names.pending = true }
    }
    onActiveChanged: if (active) pending = true
    onModelChanged: pending = true
    onWindowsChanged: {
        // A new document title, window order or focused app needs no lookup.
        if (active && !pending && windows.some(window => {
            const id = String(window.appId || "").replace(/\.desktop$/, "")
            return Names.webAppId(id) && !(id in asked)
        })) pending = true
    }

    function column(attribute) {
        return model && model.enabledAttributes ? model.enabledAttributes.indexOf(attribute) : -1
    }
    // The raw ids of the rows KDE couldn't name.
    function unnamed() {
        const ids = [], nameColumn = column("appName"), menuColumn = column("menuId"), iconColumn = column("iconName")
        if (!model || nameColumn < 0 || menuColumn < 0 || iconColumn < 0) return ids
        const named = new Set(Object.values(found).map(f => f && f.name))
        const count = model.rowCount()
        for (let row = 0; row < count; ++row) {
            const value = c => model.data(model.index(row, c), valueRole)
            const name = String(value(nameColumn) || "")
            // A name Monet gave already (one without an icon still has no menu entry or icon).
            if (name && !(name in asked) && !named.has(name) && Names.unresolved(name, value(menuColumn), value(iconColumn)))
                ids.push(name)
        }
        return ids
    }
    function look(windows) {
        if (!active || busy || !model) return
        pending = false
        const ids = unnamed()
        for (const window of windows || []) {
            // A web app's window, whatever KDE called it (it may say its browser's name).
            if (Names.webAppId(String(window.appId || ""))) ids.push(String(window.appId).replace(/\.desktop$/, ""))
        }
        const wanted = Names.toAsk(ids, asked)
        if (!wanted.length) return
        busy = true
        // monet-quick accepts at most 64 IDs. Drain any overflow on the next pass.
        pending = wanted.length === 64
        const now = Object.assign({}, asked)
        for (const id of wanted) now[id] = true
        asked = now
        reader.connectSource("'" + helper.replace(/'/g, "'\\''") + "' app-names " + wanted.map(Names.hex).join(" ")
            + " # app-names-" + (++serial))
    }
    function answer(text) {
        busy = false
        let result = {}
        try {
            result = JSON.parse(text)
        } catch (_) {
            return
        }
        if (!result || typeof result !== "object") return
        found = Object.assign({}, found, result)
        apply()
    }
    function apply() {
        if (!model) return
        if (base === null) base = model.applicationOverrides || {}
        model.applicationOverrides = Names.overrides(base, found, numbers)
    }
    onNumbersChanged: if (base !== null || Object.keys(numbers).length) apply()
    // The id KDE files a row under, for its overrides.
    function key(name, menuId) {
        return Names.rowKey(name, menuId, found)
    }
    property QtObject reader: P5Support.DataSource {
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            disconnectSource(source)
            names.answer(data["exit code"] === 0 ? String(data.stdout || "") : "")
        }
    }
}
