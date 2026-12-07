import QtQuick

// These tables select whole rows. Arrows navigate their cells; Tab must leave
// the table for the next control instead of cycling through read-only cells.
Item {
    id: navigation
    required property Item view

    function advance(forward, event) {
        const next = view.nextItemInFocusChain(forward)
        event.accepted = !!next && next !== view
        if (event.accepted)
            next.forceActiveFocus(forward ? Qt.TabFocusReason : Qt.BacktabFocusReason)
    }
    Keys.onTabPressed: event => advance(!(event.modifiers & Qt.ShiftModifier), event)
    Keys.onBacktabPressed: event => advance(false, event)

    Component.onCompleted: {
        view.Keys.priority = Keys.BeforeItem
        view.Keys.forwardTo = Array.from(view.Keys.forwardTo).concat([navigation])
    }
}
