/* Shared preferences and a cached forecast, watched across every weather card. */
import QtCore
import QtQuick
import QtQml.Models
import Qt.labs.folderlistmodel
import org.kde.plasma.plasma5support as P5Support

QtObject {
    id: store
    property var config: ({place: "", latitude: 0, longitude: 0, places: [], fahrenheit: false})
    property var weather: null
    property bool loaded: false
    property bool stale: false
    property string problem: ""
    property double updated: 0
    property double validUntil: 0
    property string helper: "@LIBEXECDIR@/monet-weather"
    property var queue: []
    property string inFlight: ""
    property bool active: true
    onActiveChanged: if (active) { sendNext(); refresh(); }
    readonly property P5Support.DataSource runner: P5Support.DataSource {
        engine: "executable"
        connectedSources: []
        onSourceRemoved: source => {
            if (store.reconnect.running && store.queue[0] === source) {
                store.reconnect.stop();
                Qt.callLater(store.sendNext);
            }
        }
        onNewData: (source, data) => {
            disconnectSource(source);
            store.inFlight = "";
            try {
                if (data["exit code"] !== 0) throw new Error("weather helper");
                const result = JSON.parse(data.stdout);
                store.config = result.config;
                store.weather = result.weather;
                store.updated = result.updated;
                store.validUntil = result.validUntil || 0;
                store.stale = result.stale;
                store.problem = result.problem ? i18n("Weather is unavailable. Try again.") : "";
                store.loaded = true;
            } catch (e) {
                store.problem = i18n("Weather could not be updated. Try again.");
            }
            // Plasma can replay the previous result if the same source is
            // reconnected while its disconnect is still being processed.
            if (store.queue[0] === source) store.reconnect.restart();
            else store.sendNext();
        }
    }
    function hex(text) {
        return Array.from(unescape(encodeURIComponent(text))).map(c => c.charCodeAt(0).toString(16).padStart(2, "0")).join("");
    }
    function sendNext() {
        if (inFlight || !queue.length || reconnect.running) return;
        // Pending preference writes must still finish if the screen locks.
        // Reads, legacy seeding and forecast fetches can wait for a visible view.
        const index = active ? 0 : queue.findIndex(command => command.startsWith(helper + " set "));
        if (index < 0) return;
        inFlight = queue[index];
        queue = queue.filter((command, at) => at !== index);
        runner.connectSource(inFlight);
    }
    function run(args) {
        const command = helper + " " + args;
        if (!queue.includes(command)) queue = queue.concat([command]);
        sendNext();
    }
    function write(patch) { run("set " + hex(JSON.stringify(patch))); }
    function seed(legacy) {
        if (legacy.place) run("seed " + hex(JSON.stringify(legacy)));
    }
    function refresh(force) {
        if (!active) return;
        if (!force && inFlight === helper + " status") return;
        run("status");
    }
    function retry() { run("refresh"); }
    function pollForecast() {
        // Only skip routine checks. Remounts, resume, opening the details and
        // changes to either file still read immediately, even with a warm cache.
        const now = Date.now() / 1000;
        if (weather && !stale && !problem && updated > 0 && now >= updated && now < validUntil
            && preferences.status === FolderListModel.Ready && preferences.count === 1
            && forecasts.status === FolderListModel.Ready && forecasts.count === 1) return;
        refresh();
    }
    readonly property FolderListModel preferences: FolderListModel {
        folder: StandardPaths.writableLocation(StandardPaths.ConfigLocation) + "/monet"
        nameFilters: ["weather.json"]; showDirs: false
        onCountChanged: if (!count && (store.loaded || store.inFlight)) debounce.restart()
    }
    readonly property FolderListModel forecasts: FolderListModel {
        folder: StandardPaths.writableLocation(StandardPaths.GenericCacheLocation) + "/monet"
        nameFilters: ["weather.json"]; showDirs: false
        onCountChanged: if (!count && (store.loaded || store.inFlight)) debounce.restart()
    }
    readonly property Instantiator prefChanges: Instantiator {
        model: store.preferences
        delegate: QtObject {
            required property date fileModified
            onFileModifiedChanged: debounce.restart()
            Component.onCompleted: debounce.restart()
        }
    }
    readonly property Instantiator forecastChanges: Instantiator {
        model: store.forecasts
        delegate: QtObject {
            required property date fileModified
            onFileModifiedChanged: debounce.restart()
            Component.onCompleted: debounce.restart()
        }
    }
    readonly property Timer debounce: Timer { interval: 150; onTriggered: store.refresh(true) }
    // Bound the wait if another widget keeps the shared source connected.
    readonly property Timer reconnect: Timer { interval: 150; onTriggered: store.sendNext() }
    readonly property Timer poll: Timer { interval: 60000; running: store.active; repeat: true; onTriggered: store.pollForecast() }
    // Let initial file discovery share the first read. A legacy seed already
    // returns a complete snapshot. Only discard events preceding a fresh read.
    readonly property Timer initialRead: Timer {
        interval: 24
        running: true
        onTriggered: {
            if (!store.active || store.loaded || store.inFlight) return;
            debounce.stop();
            store.refresh();
        }
    }
}
