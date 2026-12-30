"""Clip Fusion's unmanaged Wine palettes to the visible part of the editor.

Only the KWin side knows about native Wayland windows. X11 SHAPE bounds
affect both drawing and input, including a palette's transparent holes.
Never move, unmap, activate or change the input mask of a Wine window.
"""
import json
import math
import os
from pathlib import Path
import select
import signal
import sys
import time

from cairo import RectangleInt, Region
from Xlib import X, Xatom, error
from Xlib.ext import res, shape
from Xlib.protocol import event as xevent


def palettes(display, designs, pid):
    """Require the actual XRes owner and the direct editor parent, not a guest PID."""
    kind = display.intern_atom("_NET_WM_WINDOW_TYPE")
    dialog = display.intern_atom("_NET_WM_WINDOW_TYPE_DIALOG")
    state = display.intern_atom("_NET_WM_STATE")
    modal = display.intern_atom("_NET_WM_STATE_MODAL")
    for w in display.screen().root.query_tree().children:
        try:
            design = w.get_wm_transient_for()
            if design not in designs:
                continue
            attrs = w.get_attributes()
            if not attrs.override_redirect or attrs.map_state != X.IsViewable:
                continue
            types = w.get_property(kind, Xatom.ATOM, 0, 1)
            flags = w.get_property(state, Xatom.ATOM, 0, 64)
            if not types or list(types.value) != [dialog] or (flags and (flags.bytes_after or modal in flags.value)):
                continue
            if w.get_wm_class() != design.get_wm_class():
                continue
            owners = display.res_query_client_ids([{"client": w.id, "mask": res.LocalClientPIDMask}]).ids
            if len(owners) == 1 and list(owners[0].value) == [pid]:
                g = w.get_geometry()
                if min(g.width, g.height) > 2:
                    yield w, design
        except error.XError:
            continue


def occlusion(design, origin, frame, layout):
    """Transform from KWin logical client coordinates to local XWayland pixels."""
    width, height, cuts = layout
    if cuts is None:
        return Region(RectangleInt(0, 0, frame.width, frame.height))
    sx, sy = design.width / width, design.height / height
    blocked = Region()
    for x, y, w, h in cuts:
        left = origin.x - frame.x + math.floor(x * sx)
        top = origin.y - frame.y + math.floor(y * sy)
        right = origin.x - frame.x + math.ceil((x + w) * sx)
        bottom = origin.y - frame.y + math.ceil((y + h) * sy)
        blocked.union(RectangleInt(left, top, right - left, bottom - top))
    return blocked


def bounds(window):
    if not window.shape_query_extents().bounding_shaped:
        return None  # The default grows with the window. Restore it as a mask.
    return Region([RectangleInt(r.x, r.y, r.width, r.height)
                   for r in window.shape_get_rectangles(shape.SK.Bounding).rectangles])


def rectangles(region):
    if region is None:
        return None
    return [(r.x, r.y, r.width, r.height)
            for r in (region.get_rectangle(i) for i in range(region.num_rectangles()))]


def set_bounds(window, region):
    if region is None:
        window.shape_mask(shape.SO.Set, shape.SK.Bounding, 0, 0, X.NONE)
    else:
        window.shape_rectangles(shape.SO.Set, shape.SK.Bounding, X.Unsorted, 0, 0, rectangles(region))


class Palette:
    def __init__(self, window, marker):
        self.window = window
        self.marker = marker
        self.original = self.applied = None
        self.listening = False
        window.change_attributes(event_mask=X.StructureNotifyMask)
        # Keep a reversible record on this exact X window in case the worker
        # is killed. X11 itself discards the record when the window dies.
        saved = window.get_property(marker, Xatom.STRING, 0, 16384)
        if saved is not None and not saved.bytes_after and saved.format == 8:
            try:
                original, applied = json.loads(saved.value)
                self.original = None if original is None else Region([RectangleInt(*r) for r in original])
                self.applied = Region([RectangleInt(*r) for r in applied])
                self.restore()
            except (TypeError, ValueError, OverflowError, RecursionError):
                window.delete_property(marker)

    def update(self, design, origin, layout):
        g = self.window.get_geometry()
        full = Region(RectangleInt(0, 0, g.width, g.height))
        covered = occlusion(design, origin, g, layout)
        covered.intersect(full)
        if covered.is_empty():
            self.restore()
            return
        if not self.listening:
            self.window.shape_select_input(True)
            self.listening = True
        current = bounds(self.window)
        # Wine can rebuild the Browser tree while covered. Always preserve
        # its most recent shape and ignore notifications from our own write.
        if self.applied is None or current != self.applied:
            self.original = current
        if self.original is not None:
            full.intersect(self.original)
        clipped = full.copy()
        clipped.subtract(covered)
        # Cairo can retain a nonzero origin on an empty region. X11 returns
        # an empty rectangle list, so compare the same canonical empty shape.
        if clipped.is_empty():
            clipped = Region()
        if full.is_empty() or clipped == full:
            # A tree row may later expand into the covered area.
            self.restore(keep_listening=True)
        elif current != clipped:
            saved = json.dumps([rectangles(self.original), rectangles(clipped)]).encode()
            if len(saved) > 65536:
                self.restore()
                return
            self.window.change_property(self.marker, Xatom.STRING, 8, saved)
            self.applied = clipped
            set_bounds(self.window, clipped)

    def restore(self, keep_listening=False):
        if self.listening and not keep_listening:
            self.window.shape_select_input(False)
            self.listening = False
        if self.applied is not None:
            if bounds(self.window) == self.applied:
                set_bounds(self.window, self.original)
            self.window.delete_property(self.marker)
        self.original = self.applied = None


def ordered_designs(display, designs):
    """Match KWin's bottom-to-top order without looking at window titles."""
    if len(designs) < 2:
        return list(designs)
    order = display.screen().root.get_property(display.intern_atom("_NET_CLIENT_LIST_STACKING"),
                                               Xatom.WINDOW, 0, 4096)
    if not order or order.bytes_after:
        return []
    by_id = {w.id: w for w in designs}
    windows = [by_id[xid] for xid in order.value if xid in by_id]
    return windows if len(windows) == len(designs) and set(windows) == set(designs) else []


def repaint(window):
    """Ask Wine to invalidate the whole editor without clearing it or faking input."""
    if window.get_attributes().map_state != X.IsViewable:
        return
    g = window.get_geometry()
    # NoEventMask delivers only to the client that created this window.
    window.send_event(xevent.Expose(window=window, x=0, y=0, width=g.width, height=g.height,
                                    count=0), event_mask=X.NoEventMask)


def watch(display, pid, pipe, discover):
    marker = display.intern_atom("_MONET_FUSION_PANEL_SHAPE")
    stacking = display.intern_atom("_NET_CLIENT_LIST_STACKING")
    panels, parents = {}, {}
    designs = set()
    ordered = []
    layouts = {}
    redraws = {}

    def invalidate(w):
        # Wine can finish swapping surfaces after the last native expose.
        # Coalesce a burst of window changes, then go back to sleeping.
        redraws[w] = time.monotonic() + 0.1

    def redraw(due):
        # The editor may have closed or its XID been reused during the delay.
        visible = {w for w in due if w in layouts and layouts[w][2] == []}
        if visible:
            for w in visible.intersection(discover()):
                try:
                    repaint(w)
                except error.XError:
                    pass
            display.flush()

    revision = layout = None
    pending = b""
    root = display.screen().root
    try:
        while True:
            timeout = max(0, min(redraws.values()) - time.monotonic()) if redraws else None
            ready, _, _ = select.select([pipe, display], [], [], 0 if display.pending_events() else timeout)
            changed = restacked = False
            disconnected = False
            if pipe in ready:
                chunk = os.read(pipe, 65536)
                if not chunk:
                    # KWin stops sending layouts as soon as the last tool
                    # closes. Its notification can beat X11's UnmapNotify.
                    disconnected = True
                    display.sync()
                pending += chunk
                if b"\n" in pending:
                    lines, pending = pending.rsplit(b"\n", 1)
                    layout = json.loads(lines.rsplit(b"\n", 1)[-1])
                    changed = True
            while display.pending_events():
                event = display.next_event()
                if event.type in (X.DestroyNotify, X.UnmapNotify):
                    if event.window in parents:
                        invalidate(parents[event.window])
                        parents.pop(event.window)
                        revision = None
                        changed = True
                    if event.type == X.DestroyNotify and event.window in designs:
                        redraws.pop(event.window, None)
                        revision = None
                        changed = True
                    if event.type == X.DestroyNotify:
                        panels.pop(event.window, None)
                elif event.type in (X.MapNotify, X.FocusIn, X.Expose) and event.window in designs:
                    if not event.send_event and (event.type != X.Expose or not event.count):
                        invalidate(event.window)
                elif event.type == X.PropertyNotify and event.atom == stacking:
                    restacked = True
                elif event.type == X.ConfigureNotify or getattr(event, "shape_kind", None) == shape.SK.Bounding:
                    changed = True
            if disconnected:
                # The worker won't run its debounce timer again. Deliver the
                # pending repaint only to a still-visible, verified editor.
                redraw(redraws)
                break
            if not (changed or restacked):
                due = {w for w, deadline in redraws.items() if deadline <= time.monotonic()}
                for w in due:
                    del redraws[w]
                redraw(due)
                continue
            if layout is None:
                continue
            version, frames = layout
            if revision != version:
                changed = restacked = True
                revision = version
                current = set(discover())
                for w in current - designs:
                    w.change_attributes(event_mask=X.StructureNotifyMask | X.FocusChangeMask | X.ExposureMask)
                if (len(current) > 1) != (len(designs) > 1):
                    root.change_attributes(event_mask=X.PropertyChangeMask if len(current) > 1 else 0)
                designs = current
                parents = dict(palettes(display, designs, pid))
                for window in panels.keys() - parents.keys():
                    panel = panels.pop(window)
                    try:
                        panel.restore()
                        window.change_attributes(event_mask=0)
                    except error.XError:
                        pass
                for window in parents.keys() - panels.keys():
                    try:
                        panels[window] = Palette(window, marker)
                    except error.XError:
                        continue
            if restacked:
                new_order = ordered_designs(display, designs)
                if new_order == ordered and not changed:
                    continue  # Restacking an unrelated window.
                ordered = new_order
            # A mapping/close can race the compositor. Never guess which
            # parent owns a clip if the two window lists disagree.
            previous = layouts
            layouts = dict(zip(ordered, frames)) if len(ordered) == len(frames) else {}
            for w, frame in layouts.items():
                if frame[2] == [] and w in previous and previous[w] != frame:
                    invalidate(w)
            if not layouts:
                revision = None
            geometry = {}
            for window, panel in panels.items():
                design = parents[window]
                item = layouts.get(design)
                try:
                    if not item or item[2] == []:
                        # Unobstructed editors need no shape notifications.
                        if panel.listening:
                            panel.restore()
                        continue
                    if design not in geometry:
                        geometry[design] = design.get_geometry(), root.translate_coords(design, 0, 0)
                    panel.update(*geometry[design], item)
                except error.XError:
                    continue  # Closed between discovery and the update.
            display.flush()
    finally:
        for panel in panels.values():
            try:
                panel.restore()
            except error.XError:
                pass
        # A flush can leave the final shape and marker deletion in flight
        # when this short-lived connection closes. Wait only on shutdown.
        display.sync()


def main(pid):
    # Launched with -I. Load only the paired Store helper, never the cwd.
    sys.path.insert(0, str(Path(__file__).absolute().parent))
    import fusion

    def stop(*_):
        raise SystemExit

    home = Path.home()
    apps = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share") / "applications"
    if not fusion.owns_fusion_window(home, apps, pid):
        return
    signal.signal(signal.SIGTERM, stop)
    connection = fusion.window_display()
    try:
        if not connection.has_extension(shape.extname):
            return

        def discover():
            if not fusion.owns_fusion_window(home, apps, pid):
                return []
            return [w for w, _, unnamed in fusion.fusion_windows(connection, lambda owner: owner == int(pid))
                    if not unnamed]

        watch(connection, int(pid), sys.stdin.fileno(), discover)
    finally:
        connection.close()


if __name__ == "__main__":
    main(sys.argv[1])
