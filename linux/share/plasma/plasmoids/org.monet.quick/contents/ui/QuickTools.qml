import QtQuick
import org.kde.plasma.plasma5support as P5Support
import org.kde.plasma.workspace.dbus as DBus

// Only query these optional tools while the popup is visible. One request per
// tool prevents a pre-toggle snapshot from overwriting its confirmed result.
Item {
    id: tools
    required property string helper
    property bool initialized: false
    property bool active: false
    property bool wantAwake: false
    property bool wantMicrophone: false
    property var awake: ({})
    property bool awakeReady: false
    property var microphone: null
    property string awakeRequest: ""
    property string microphoneRequest: ""
    property bool awakeChanging: false
    property int awakeRevision: 0
    property int requestRevision: 0
    property bool microphoneChanging: false
    readonly property bool awakeBusy: awakeChanging
    readonly property bool microphoneBusy: microphoneChanging
    property string awakeError: ""
    property string microphoneError: ""
    readonly property string error: [wantAwake ? awakeError : "", wantMicrophone ? microphoneError : ""].filter(Boolean).join("\n")
    readonly property bool displayHeld: awake.active === true && awake.display !== false
    readonly property string awakeCaption: !awakeReady ? i18n("Checking…") : awakeChanging ? i18n("Updating…")
        : awake.error ? i18n("Unavailable") : awake.pending ? i18n("Turning on…")
        : awake.rulesPaused ? i18n("Paused") : !awake.active ? i18n("Off")
        : awake.duration === 0 ? i18n("Automatic")
        : awake.duration > 0 ? i18n("%1 min left", Math.max(1, Math.ceil(awake.remaining / 60))) : i18n("Until turned off")
    function receiveAwake(state) {
        awake = state
        awakeReady = true
        minute.stop()
        if (active && wantAwake && state.active && state.duration > 0 && state.remaining > 0) {
            minute.interval = ((state.remaining - 1) % 60 + 1) * 1000
            minute.start()
        }
        awakeError = state.error === "inhibition-blocked" ? i18n("Power management blocked Keep awake.")
            : state.error ? i18n("Keep awake is unavailable. Try again shortly.") : ""
    }
    DBus.SignalWatcher {
        enabled: tools.active && tools.wantAwake
        busType: DBus.BusType.Session; service: "org.monet.KeepAwake"
        path: "/org/monet/KeepAwake"; iface: service
        function dbusStatusChanged(value) {
            let state
            try { state = JSON.parse(value) } catch (_) { return }
            if (typeof state?.active !== "boolean") return
            tools.awakeRevision++
            tools.receiveAwake(state)
        }
    }
    DBus.DBusServiceWatcher {
        watchedService: "org.monet.KeepAwake"; busType: DBus.BusType.Session
        onRegisteredChanged: {
            if (!tools.active || !tools.wantAwake) return
            if (registered) { tools.refreshAwake(); return }
            const interrupted = tools.awake.active || tools.awake.pending
            tools.awakeRevision++
            tools.receiveAwake({active:false, error:interrupted ? "interrupted" : ""})
        }
    }
    property int serial: 0
    function source(command) { return helper + " " + command + " # quick-tool-" + (++serial) }
    function refresh() {
        refreshAwake()
        refreshMicrophone()
    }
    function refreshAwake() {
        if (initialized && active && wantAwake && !awakeRequest) {
            requestRevision = awakeRevision
            awakeRequest = source("keep-awake-status")
            runner.connectSource(awakeRequest)
        }
    }
    function refreshMicrophone() {
        if (initialized && active && wantMicrophone && !microphoneRequest) {
            microphoneRequest = source("sound devices")
            runner.connectSource(microphoneRequest)
        }
    }
    function setAwake(mode) {
        if (awakeChanging || !["off","stop","30","60","120","on"].includes(mode)) return
        awakeChanging = true; awakeError = ""
        requestRevision = awakeRevision
        awakeRequest = source("keep-awake " + mode)
        runner.connectSource(awakeRequest)
    }
    function toggleMicrophone() {
        if (microphoneChanging || !microphone || !Number.isInteger(microphone.id)) return
        const key = microphone.key || ""
        if (key && !/^(?:[0-9a-f]{2}){1,1024}$/.test(key)) return
        microphoneChanging = true; microphoneError = ""
        microphoneRequest = source("mic-mute " + microphone.id + (microphone.muted ? " off" : " on") + (key ? " " + key : ""))
        runner.connectSource(microphoneRequest)
    }
    Component.onCompleted: { initialized = true; refresh() }
    onActiveChanged: if (active) refresh(); else minute.stop()
    onWantAwakeChanged: if (wantAwake) refreshAwake(); else minute.stop()
    onWantMicrophoneChanged: if (wantMicrophone) refresh()
    Timer { id: minute; onTriggered: tools.refreshAwake() }
    Timer { interval: 5000; repeat: true; running: tools.active && tools.wantMicrophone; onTriggered: tools.refreshMicrophone() }
    P5Support.DataSource {
        id: runner
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source)
            let result = {}
            try { result = JSON.parse(data.stdout || "{}") || {} } catch (_) {}
            const good = data["exit code"] === 0
            if (source === tools.awakeRequest) {
                const state = result.state || result
                // A late helper response must not overwrite a newer notch or Settings event.
                if (tools.requestRevision === tools.awakeRevision) {
                    if (typeof state.active === "boolean") tools.receiveAwake(state)
                    if (tools.awakeChanging && (!good || result.ok !== true)) tools.awakeError = i18n("Keep awake could not be changed. Try again.")
                    else if (!good || typeof state.active !== "boolean") { tools.awakeReady = false; tools.awakeError = i18n("Keep awake is unavailable. Try again shortly.") }
                }
                tools.awakeChanging = false; tools.awakeRequest = ""
            } else if (source === tools.microphoneRequest) {
                const state = result.sound || result
                if ("microphone" in state) tools.microphone = state.microphone
                else tools.microphone = null
                if (tools.microphoneChanging) tools.microphoneError = good && result.ok === true ? "" : i18n("The microphone changed or could not be updated. Check it and try again.")
                else if (!good) tools.microphoneError = i18n("The microphone is unavailable. Try again shortly.")
                tools.microphoneChanging = false; tools.microphoneRequest = ""
            }
        }
    }
}
