import QtQuick
import org.kde.plasma.plasma5support as P5Support

Item {
    id: model
    visible: false
    required property int panelId
    required property string helper
    property bool watching: false
    property bool busy: false
    property bool changing: false
    property var applets: []
    property var rows: []
    property var catalog: []
    property int selectedId: 0
    property string problem: ""
    property int serial: 0
    property int selectionRevision: 0
    property int requestRevision: 0
    property var queued: []
    readonly property var selected: rows.find(row => row.id === selectedId) || null
    signal focusRequested()
    function refresh() { if (!busy) request([]) }
    function select(id) { ++selectionRevision; selectedId = id; focusRequested() }
    function request(args, revision = selectionRevision) {
        if (busy) { queued = queued.concat([{args, revision}]); return }
        requestRevision = revision
        busy = true
        changing = args.length > 0
        problem = ""
        const quoted = args.map(value => "'" + String(value).replace(/'/g, "'\\''") + "'").join(" ")
        runner.connectSource(helper + " panel-items " + panelId + " " + quoted + " # item-edit-" + (++serial))
    }
    function set(key, value) { if (selected) request(["set", selected.id, key, String(value)]) }
    function enabled(key, fallback) { return selected?.settings[key] ?? fallback }
    P5Support.DataSource {
        id: runner
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source)
            model.busy = false
            model.changing = false
            try {
                const result = JSON.parse(data.stdout)
                if (data["exit code"] !== 0 || result.ok !== true) throw new Error()
                const applets = Array.from(model.applets || [])
                const rows = (result.items || []).map(row => {
                    const applet = applets.find(applet => applet.id === row.id)
                    return Object.assign({}, row, {name: applet?.title || row.name, icon: applet?.icon || row.icon})
                })
                if (JSON.stringify(model.rows) !== JSON.stringify(rows)) model.rows = rows
                if (JSON.stringify(model.catalog) !== JSON.stringify(result.catalog || [])) model.catalog = result.catalog || []
                // A save may finish after the user has selected another
                // widget. Apply the saved rows without taking focus back.
                const requested = model.requestRevision === model.selectionRevision && result.selected
                model.selectedId = requested || (model.rows.some(row => row.id === model.selectedId)
                    ? model.selectedId : model.rows[0]?.id || 0)
                if (requested) model.focusRequested()
            } catch (_) { model.problem = qsTr("This item could not be changed. Try again.") }
            if (model.queued.length) {
                const next = model.queued[0]; model.queued = model.queued.slice(1); model.request(next.args, next.revision)
            }
        }
    }
    Timer { interval: 2000; running: model.watching; repeat: true; onTriggered: model.refresh() }
    Component.onCompleted: refresh()
}
