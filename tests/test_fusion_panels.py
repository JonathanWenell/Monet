"""Real X11 palettes in a disposable display. No user windows or Wine required."""
import importlib.util
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import time
import unittest

STORE = Path(__file__).resolve().parents[1] / "linux/share/monet/store-app"


@unittest.skipUnless(shutil.which("Xvfb") and importlib.util.find_spec("Xlib") and importlib.util.find_spec("cairo"),
                     "Needs a private X server, python-xlib and cairo")
class EditorPalettes(unittest.TestCase):
    def setUp(self):
        from Xlib import X, display
        reader, writer = os.pipe()
        with os.fdopen(reader) as number, os.fdopen(writer, "w") as out:
            server = subprocess.Popen(["Xvfb", "-displayfd", str(writer), "-screen", "0", "1200x900x24",
                                       "-nolisten", "tcp"], pass_fds=(writer,), stderr=subprocess.DEVNULL)
            self.addCleanup(server.wait, 5)
            self.addCleanup(server.terminate)
            out.close()
            self.assertTrue(select.select([reader], [], [], 5)[0])
            self.address = ":" + number.readline().strip()
            self.assertTrue(self.address[1:].isdigit())
        self.d = display.Display(self.address)
        self.addCleanup(self.d.close)
        self.root = self.d.screen().root
        self.design = self.editor()
        self.designs = [self.design]

    def editor(self):
        from Xlib import X
        design = self.root.create_window(20, 40, 1000, 800, 0, X.CopyFromParent)
        design.set_wm_class("steam_proton", "steam_proton")
        design.map()
        self.d.sync()
        return design

    def panel(self, *, unmanaged=True, modal=False, owner=True, parent=None):
        from Xlib import X, Xatom
        atom = self.d.intern_atom
        win = self.root.create_window(40, 80, 200, 320, 0, X.CopyFromParent, override_redirect=unmanaged)
        win.set_wm_class("steam_proton", "steam_proton")
        if owner:
            win.set_wm_transient_for(parent or self.design)
        win.change_property(atom("_NET_WM_WINDOW_TYPE"), Xatom.ATOM, 32, [atom("_NET_WM_WINDOW_TYPE_DIALOG")])
        if modal:
            win.change_property(atom("_NET_WM_STATE"), Xatom.ATOM, 32, [atom("_NET_WM_STATE_MODAL")])
        win.map()
        self.d.sync()
        return win

    def start(self, pid=None):
        code = """import sys
sys.path.insert(0,sys.argv[1])
from Xlib import display
from fusion_panels import watch
d = display.Display(sys.argv[2])
watch(d, int(sys.argv[3]), 0, lambda: [d.create_resource_object("window", int(n)) for n in sys.argv[4:]])
d.close()
"""
        self.worker = subprocess.Popen([sys.executable, "-IB", "-c", code, str(STORE), self.address,
                                        str(pid or os.getpid()), *(str(w.id) for w in self.designs)], stdin=subprocess.PIPE)
        self.addCleanup(self.worker.wait, 5)
        self.addCleanup(self.worker.stdin.close)

    def layout(self, cuts, revision=1):
        self.layouts([cuts], revision)

    def layouts(self, cuts, revision):
        frames = [[500, 400, c] for c in cuts]
        self.worker.stdin.write((json.dumps([revision, frames]) + "\n").encode())
        self.worker.stdin.flush()

    def wait_shape(self, window, expected):
        from Xlib.ext import shape
        deadline = time.monotonic() + 3
        while True:
            actual = None
            if window.shape_query_extents().bounding_shaped:
                actual = [(r.x, r.y, r.width, r.height)
                          for r in window.shape_get_rectangles(shape.SK.Bounding).rectangles]
            if actual == expected or time.monotonic() >= deadline:
                self.assertEqual(actual, expected)
                return
            self.assertIsNone(self.worker.poll(), (actual, expected))
            time.sleep(.01)

    def redraws(self, duration):
        from Xlib import X
        deadline = time.monotonic() + duration
        received = []
        while True:
            while self.d.pending_events():
                event = self.d.next_event()
                if event.type == X.Expose and event.send_event:
                    received.append((event.window, event.x, event.y, event.width, event.height, event.count))
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.d], [], [], remaining)[0]:
                if duration:
                    self.assertIsNone(self.worker.poll())
                return received

    def close_last_tool(self, tool):
        # KWin removes this PID from FusionPanels as soon as the last tool
        # disappears. The service then closes the worker's input channel.
        tool.unmap()
        self.d.sync()
        self.worker.stdin.close()
        self.assertEqual(self.worker.wait(5), 0)
        self.d.sync()
        return self.redraws(0)

    def test_last_tool_close_repaints_even_when_its_worker_exits_immediately(self):
        tool = self.panel()
        self.start()
        self.layout(None)
        self.wait_shape(tool, [])
        self.layout([])
        self.wait_shape(tool, None)
        self.assertEqual(self.redraws(.3), [(self.design, 0, 0, 1000, 800, 0)])
        self.assertEqual(self.close_last_tool(tool), [(self.design, 0, 0, 1000, 800, 0)])

    def test_last_tool_close_leaves_hidden_editor_alone(self):
        tool = self.panel()
        self.start()
        self.layout(None)
        self.wait_shape(tool, [])
        self.assertEqual(self.close_last_tool(tool), [])

    def test_last_tool_close_skips_an_editor_that_was_unmapped_during_shutdown(self):
        tool = self.panel()
        self.start()
        self.layout(None)
        self.wait_shape(tool, [])
        self.layout([])
        self.wait_shape(tool, None)
        self.design.unmap()
        self.assertEqual(self.close_last_tool(tool), [])

    def test_restore_and_resize_repaint_once_without_polling_or_feedback(self):
        from Xlib import X
        from Xlib.protocol import event
        tool = self.panel()
        self.design.change_attributes(event_mask=X.ExposureMask)
        self.start()
        self.layout(None)
        self.wait_shape(tool, [])
        self.assertEqual(self.redraws(.2), [])
        self.layout([])
        self.wait_shape(tool, None)
        for width in range(960, 980):
            self.design.configure(width=width)
            self.layout([])
        self.d.sync()
        self.assertEqual(self.redraws(.45), [(self.design, 0, 0, 979, 800, 0)])
        self.layout([])
        self.design.send_event(event.Expose(window=self.design, x=1, y=2, width=3, height=4, count=0),
                               event_mask=X.ExposureMask)
        self.d.sync()
        self.assertEqual(self.redraws(.3), [(self.design, 1, 2, 3, 4, 0)])
        tool.unmap()
        self.d.sync()
        self.assertEqual(self.redraws(.4), [(self.design, 0, 0, 979, 800, 0)])

    def test_hidden_editor_and_disappearing_window_cancel_pending_redraw(self):
        tool = self.panel()
        self.start()
        self.layout(None)
        self.wait_shape(tool, [])
        self.layout([])
        self.wait_shape(tool, None)
        self.layout(None)
        self.wait_shape(tool, [])
        self.assertEqual(self.redraws(.3), [])
        self.layout([])
        self.wait_shape(tool, None)
        self.design.unmap()
        self.d.sync()
        self.assertEqual(self.redraws(.3), [])

    def test_partial_cover_preserves_holes_and_wine_updates_and_restores_on_disconnect(self):
        from Xlib import Xatom
        from Xlib.ext import shape
        tool = self.panel()
        others = [self.panel(unmanaged=False), self.panel(modal=True), self.panel(owner=False)]
        original = [(0, 0, 180, 45), (30, 60, 170, 90)]
        tool.shape_rectangles(shape.SO.Set, shape.SK.Bounding, 0, 0, 0, original)
        self.d.sync()
        self.start()
        self.layout([[10, 20, 40, 200]])  # At 2x, the first 80 pixels of this palette.
        self.wait_shape(tool, [(80, 0, 100, 45), (80, 60, 120, 90)])
        self.layout([])
        self.wait_shape(tool, original)
        self.layout(None)
        self.wait_shape(tool, [])
        for other in others:
            self.wait_shape(other, None)
        latest = [(10, 10, 125, 35)]
        tool.shape_rectangles(shape.SO.Set, shape.SK.Bounding, 0, 0, 0, latest)
        self.d.sync()
        self.wait_shape(tool, [])
        self.worker.stdin.close()
        self.assertEqual(self.worker.wait(5), 0)
        self.wait_shape(tool, latest)
        marker = self.d.intern_atom("_MONET_FUSION_PANEL_SHAPE")
        self.assertIsNone(tool.get_property(marker, Xatom.STRING, 0, 16384))

    def test_new_popups_and_recovery_after_worker_loss(self):
        tool = self.panel()
        self.start()
        self.layout(None)
        self.wait_shape(tool, [])
        toast = self.panel()
        self.layout(None, 2)
        self.wait_shape(toast, [])
        self.worker.kill()
        self.worker.wait(5)
        self.start()
        self.layout([])
        self.wait_shape(toast, None)
        self.wait_shape(tool, None)
        self.layout(None)
        self.wait_shape(toast, [])
        toast.unmap()
        self.d.sync()
        self.wait_shape(toast, None)
        self.worker.stdin.close()
        self.assertEqual(self.worker.wait(5), 0)
        self.wait_shape(tool, None)

    def test_identical_editors_restack_with_only_their_own_tools(self):
        from Xlib import Xatom
        other = self.editor()
        self.designs.append(other)
        first, second = self.panel(), self.panel(parent=other)

        def order(*editors):
            self.root.change_property(self.d.intern_atom("_NET_CLIENT_LIST_STACKING"), Xatom.WINDOW,
                                      32, [w.id for w in editors])
            self.d.sync()

        order(self.design, other)
        self.start()
        self.layouts([None, []], 1)
        self.wait_shape(first, [])
        self.wait_shape(second, None)
        # Same geometry and clips. Only the X11 stack order changes.
        order(other, self.design)
        self.wait_shape(second, [])
        self.wait_shape(first, None)
        self.layouts([[], [[10, 20, 40, 200]]], 3)
        self.wait_shape(first, [(80, 0, 120, 320)])
        self.wait_shape(second, None)
        # During a close the two stacks can briefly disagree. Do not copy
        # the previous front window's clipping onto the surviving design.
        order(other)
        self.wait_shape(first, None)
        self.wait_shape(second, None)

    def test_guest_class_and_parent_are_insufficient_without_the_host_pid(self):
        import runpy
        discover = runpy.run_path(str(STORE / "fusion_panels.py"))["palettes"]
        tool = self.panel()
        self.assertEqual(list(discover(self.d, self.designs, os.getpid())), [(tool, self.design)])
        self.assertEqual(list(discover(self.d, self.designs, os.getpid() + 1)), [])
