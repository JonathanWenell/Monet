import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: view
    objectName: "storageDetailsView"
    required property var host
    required property QtObject tone
    property var info: ({})
    readonly property var searchIndex: info.searchIndex || ({})
    // Keep ownership of each result separate. A late read must never undo a
    // cleanup or replace a search-index choice made while it was running.
    readonly property var fields: ({
        index: ["searchIndex"], apps: ["unused", "unusedKnown", "token"],
        downloads: ["downloads", "oldDownloads", "downloadsKnown", "downloadsLimited"],
        cache: ["cache", "cacheSize"]
    })
    property var loading: []
    property var failed: []
    readonly property bool checking: loading.length > 0
    property bool busy: false
    property bool confirming: false
    property string message: ""
    signal finished()
    function refresh(retry = false) {
        if (busy || checking) return
        const requested = retry ? failed : Object.keys(fields)
        const next = Object.assign({}, info)
        for (const section of requested)
            for (const key of fields[section]) delete next[key]
        info = next
        failed = []; loading = requested
        message = ""; confirming = false
        for (const section of requested) {
            host.ask("storage-details " + section, (out, code) => {
                const result = host.json(out, {}) || {}
                const valid = code === 0 && result.ok === true
                if (valid) {
                    const updated = Object.assign({}, info)
                    for (const key of fields[section]) updated[key] = result[key]
                    info = updated
                }
                if (!valid || (section === "index" && !result.searchIndex)
                        || (section === "apps" && result.unusedKnown !== true)
                        || (section === "downloads" && result.downloadsKnown === false)
                        || (section === "cache" && typeof result.cacheSize !== "number"))
                    failed = failed.concat(section)
                loading = loading.filter(key => key !== section)
            })
        }
    }
    function changeSearchCleanup() {
        if (busy || (!searchIndex.pending && !searchIndex.token)) return
        busy = true; message = ""
        const action = searchIndex.pending ? "cancel" : "schedule " + searchIndex.token
        host.ask("storage-index " + action, out => {
            busy = false
            const result = host.json(out, {})
            if (result.searchIndex) info = Object.assign({}, info, {searchIndex: result.searchIndex})
            if (result.ok !== true) message = i18n("Couldn't update the search cleanup. Refresh and try again.")
        })
    }
    function clean() {
        if (busy || !confirming || !info.token) return
        busy = true; confirming = false
        host.ask("storage-unused-clean " + info.token, out => {
            busy = false
            const result = host.json(out, {})
            message = result.ok === true ? i18n("Unused app support files were removed.")
                : result.problem === "changed" ? i18n("The installed apps changed. Refresh and review the cleanup again.")
                : i18n("Cleanup couldn't finish. Check permissions and try again.")
            if (result.ok === true) info = Object.assign({}, info, {unused: [], token: ""})
            else if (result.problem === "changed") info = Object.assign({}, info, {token: ""})
        })
    }
    spacing: 12
    Flow {
        Layout.fillWidth: true
        spacing: 8
        SettingsControls.Pill {
            id: refreshButton
            tone: view.tone
            objectName: "storageDetailsRefresh"
            text: i18n("Refresh")
            enabledPill: !view.busy && !view.checking
            onClicked: view.refresh()
        }
        SettingsControls.Pill {
            tone: view.tone
            kind: "lily"
            objectName: "storageDetailsRetry"
            width: Math.min(implicitWidth, parent.width)
            visible: !view.checking && view.failed.length > 0
            text: i18n("Retry failed checks")
            enabledPill: !view.busy
            onClicked: view.refresh(true)
        }
        QQC2.BusyIndicator {
            running: view.visible && (view.busy || view.checking)
            visible: running
            height: refreshButton.height
            width: 28
        }
        QQC2.Label {
            height: refreshButton.height
            verticalAlignment: Text.AlignVCenter
            visible: view.checking
            text: i18n("Checking storage…")
        }
    }
    QQC2.Label { Layout.fillWidth: true; visible: view.failed.includes("index"); text: i18n("Storage details couldn't be read. Try again."); wrapMode: Text.WordWrap }
    QQC2.Label { Layout.fillWidth: true; visible: view.message !== ""; text: view.message; wrapMode: Text.WordWrap }
    QQC2.ScrollView {
        id: scroll
        Layout.fillWidth: true; Layout.fillHeight: true
        contentWidth: availableWidth
        QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
        ColumnLayout {
            width: scroll.availableWidth
            spacing: 14
            QQC2.Label { text: i18n("See exactly where the space goes"); font.bold: true; Layout.fillWidth: true; wrapMode: Text.WordWrap }
            QQC2.Label { Layout.fillWidth: true; text: i18n("See your biggest folders and files, review cleanup ideas and move selected items to Trash."); wrapMode: Text.WordWrap }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                SettingsControls.Pill { tone: view.tone; kind: "lily"; objectName: "storageMapHome"; text: i18n("Analyze your files"); onClicked: view.host.ask("storage-map home", view.openedMap) }
                SettingsControls.Pill { tone: view.tone; objectName: "storageMapDisk"; text: i18n("Analyze the whole disk"); onClicked: view.host.ask("storage-map disk", view.openedMap) }
                SettingsControls.Pill { tone: view.tone; text: i18n("Manage apps"); onClicked: view.host.ask("launch " + view.host.hex("monet-apps.desktop")) }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: !!view.searchIndex.token || view.searchIndex.pending === true
                spacing: 8
                QQC2.Label { text: i18n("File search index"); font.bold: true; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                QQC2.Label {
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    text: view.searchIndex.pending ? i18n("Cleanup is scheduled for your next sign-in. If the index is in use, Monet will leave it in place.")
                        : view.searchIndex.estimated ? i18n("Free about %1 by removing empty space in the search index. Your files and search results are kept.", view.host.bytes(view.searchIndex.estimated)) : ""
                }
                QQC2.Label {
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    visible: view.searchIndex.skipped === true
                    text: i18n("Monet skipped the last cleanup. You can try again at your next sign-in.")
                }
                SettingsControls.Pill {
                    tone: view.tone
                    objectName: "storageIndexCleanup"
                    enabledPill: !view.busy
                    text: view.searchIndex.pending ? i18n("Cancel cleanup") : i18n("Reduce size at next sign-in")
                    onClicked: view.changeSearchCleanup()
                }
            }
            QQC2.Label { text: i18n("Unused app support files"); font.bold: true; Layout.fillWidth: true; wrapMode: Text.WordWrap }
            QQC2.Label {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: view.loading.includes("apps") ? i18n("Checking app support…")
                    : view.info.unusedKnown !== true ? i18n("App support files couldn't be checked.")
                    : (view.info.unused || []).length === 0 ? i18n("No unused app support files were found.")
                    : i18n("These components are not needed by installed apps. Pinned components and personal files are kept. Shared data means the space freed can be smaller than the listed sizes.")
            }
            Repeater {
                model: view.info.unused || []
                QQC2.Label {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.name + " · " + view.host.bytes(modelData.size)
                    textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                }
            }
            SettingsControls.Pill {
                tone: view.tone
                confirmationButton: removeSupport
                objectName: "storageUnusedReview"
                visible: view.info.unusedKnown === true && !!view.info.token && (view.info.unused || []).length > 0 && !view.confirming
                enabledPill: !view.busy
                text: i18n("Review cleanup…"); onClicked: view.confirming = true
            }
            RowLayout {
                visible: view.confirming
                SettingsControls.Pill { tone: view.tone; text: i18n("Cancel"); enabledPill: !view.busy; onClicked: view.confirming = false }
                SettingsControls.Pill {
                    id: removeSupport
                    tone: view.tone
                    objectName: "storageUnusedConfirm"
                    text: i18n("Remove unused support files")
                    enabledPill: !view.busy && view.confirming
                    onClicked: view.clean()
                }
            }
            QQC2.Label { text: i18n("App cache"); font.bold: true; Layout.fillWidth: true }
            QQC2.Label {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: view.loading.includes("cache") ? i18n("Checking storage…")
                    : view.failed.includes("cache") ? i18n("Folder sizes couldn't be measured. Try again.")
                    : (typeof view.info.cacheSize === "number" ? view.host.bytes(view.info.cacheSize) + " · " : "")
                    + i18n("Temporary files that apps can recreate. Review the folders before removing anything; apps may need to download cached files again.")
            }
            SettingsControls.Pill { tone: view.tone; text: i18n("Review cache folders"); enabledPill: !!view.info.cache; onClicked: Qt.openUrlExternally(view.info.cache) }
            QQC2.Label { text: i18n("Older downloads to review"); font.bold: true; Layout.fillWidth: true }
            QQC2.Label {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: view.loading.includes("downloads") ? i18n("Checking downloads…")
                    : i18n("These downloads haven't changed for at least 90 days. That doesn't mean they are unused—choose which ones you still need.")
            }
            QQC2.Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: view.failed.includes("downloads"); text: i18n("Some files could not be read.") }
            QQC2.Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: view.info.downloadsLimited === true; text: i18n("Only the first 5,000 items were checked. Open Downloads to review the rest.") }
            Repeater {
                model: view.info.oldDownloads || []
                QQC2.Label { required property var modelData; Layout.fillWidth: true; text: modelData.name + " · " + view.host.bytes(modelData.size); textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere }
            }
            SettingsControls.Pill { tone: view.tone; text: i18n("Review Downloads"); enabledPill: !!view.info.downloads; onClicked: Qt.openUrlExternally(view.info.downloads) }
        }
    }
    function openedMap(out) { if (host.json(out, {}).ok !== true) message = i18n("Disk Usage couldn't open. Try again.") }
}
